"""Placeify inside the launcher: the audio engine, the player page and the import window.

Based on Placeify by oofdec (MIT License, see PLACEIFY_LICENSE.txt). The original's
features (a library of songs and folders, covers, shuffle and loop, importing from YouTube
and Spotify) are re-drawn here in the launcher's own look. The music logic is in
``placeify.py``; playback uses Qt's built-in audio player, so nothing is launched.
"""

import random
import threading
from pathlib import Path

from PySide6.QtCore import QObject, QRectF, QSettings, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer  # ImportError -> app hides Placeify
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from . import placeify as backend
from .themes import map_hex, set_style

PLACEIFY_ID = -100  # the built-in tile's id; real library games always have positive ids

PAGE_STYLE = """
QPushButton[row="true"] {
    text-align: left; padding: 8px 16px; border-radius: 16px;
    background: rgba(255, 255, 255, 0.05); font-size: 15px; font-weight: 600;
}
QPushButton[row="true"]:hover { background: rgba(255, 255, 255, 0.11); }
QPushButton[row="true"]:focus { background: rgba(94, 226, 63, 0.16); border: 2px solid #5ee23f; }
QPushButton[row="true"][playing="true"] { background: rgba(94, 226, 63, 0.13); color: #8df074; }
QPushButton[ctl="true"] {
    min-width: 50px; max-width: 50px; min-height: 50px; max-height: 50px;
    padding: 0; border-radius: 25px; font-size: 20px;
}
QPushButton[ctl="true"]:checked { background: rgba(94, 226, 63, 0.24); border: 2px solid #5ee23f; }
QSlider::groove:horizontal { height: 6px; background: rgba(255, 255, 255, 0.14); border-radius: 3px; }
QSlider::sub-page:horizontal { background: #5ee23f; border-radius: 3px; }
QSlider::handle:horizontal { background: #ffffff; width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; }
QSlider::handle:horizontal:focus { background: #5ee23f; width: 20px; height: 20px; margin: -8px 0; border-radius: 10px; }
"""


# -- little drawing helpers -----------------------------------------------------------


def _round(pixmap: QPixmap, size: int, radius: int) -> QPixmap:
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.setClipPath(clip)
    painter.drawPixmap(0, 0, pixmap)
    painter.end()
    return out


def _placeholder(size: int, radius: int) -> QPixmap:
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    painter = QPainter(out)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient = QLinearGradient(0, 0, size, size)
    gradient.setColorAt(0, QColor(map_hex("#2a3a52")))
    gradient.setColorAt(1, QColor(map_hex("#16202e")))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), radius, radius)
    painter.fillPath(path, gradient)
    painter.setPen(QColor(map_hex("#5ee23f")))
    font = painter.font()
    font.setPixelSize(int(size * 0.45))
    painter.setFont(font)
    painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, "♪")
    painter.end()
    return out


def _square(pixmap: QPixmap, size: int) -> QPixmap:
    scaled = pixmap.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    return scaled.copy((scaled.width() - size) // 2, (scaled.height() - size) // 2, size, size)


# -- background job for imports ---------------------------------------------------------


class ImportWorker(QObject):
    """Runs one import on a background thread; reports back on the UI thread."""

    message = Signal(str)
    progress = Signal(int, int)
    finished = Signal(object, object)  # (result, error)

    def __init__(self, job, parent: QObject) -> None:
        super().__init__(parent)
        self._job = job
        self._cancel = threading.Event()

    def cancel(self) -> None:
        self._cancel.set()

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        result = error = None
        try:
            result = self._job(self.message.emit, self.progress.emit, self._cancel.is_set)
        except backend.ImportCancelled as caught:
            error = caught
        except Exception as caught:
            error = caught
        try:
            self.finished.emit(result, error)
        except RuntimeError:
            pass  # the window closed while the job was running


# -- the audio engine (one per launcher; keeps playing while you browse other pages) ------


class PlaceifyEngine(QObject):
    changed = Signal()  # song, queue, play state or modes changed
    position = Signal(int, int)  # position ms, length ms
    failed = Signal(str)

    def __init__(self, library: backend.Library, settings: QSettings, parent=None) -> None:
        super().__init__(parent)
        self.library = library
        self.settings = settings
        self.browse_dir: Path = library.root
        self.queue: list[Path] = []
        self.index = -1
        self.history: list[int] = []
        self.shuffle = settings.value("placeify/shuffle", False, type=bool)
        loop = str(settings.value("placeify/loop", "off"))
        self.loop = loop if loop in {"off", "all", "one"} else "off"
        self._covers: dict[tuple[str, int, int], QPixmap | None] = {}

        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.audio.setVolume(float(settings.value("placeify/volume", 0.5)))
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(self._on_duration)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.playbackStateChanged.connect(lambda _state: self.changed.emit())
        self.player.errorOccurred.connect(self._on_error)

    # state
    def current(self) -> Path | None:
        return self.queue[self.index] if 0 <= self.index < len(self.queue) else None

    def is_playing(self) -> bool:
        return self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState

    def volume(self) -> float:
        return float(self.audio.volume())

    # playback
    def play_queue(self, tracks: list[Path], index: int) -> None:
        self.queue = list(tracks)
        self.history.clear()
        self._load(index)

    def _load(self, index: int) -> None:
        if not 0 <= index < len(self.queue):
            return
        path = self.queue[index]
        if not path.is_file():
            self.failed.emit(f"“{path.name}” is no longer there.")
            return
        self.index = index
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        self.player.play()
        self.changed.emit()

    def toggle(self) -> None:
        if self.current() is None:
            return
        if self.is_playing():
            self.player.pause()
        else:
            self.player.play()

    def pause(self) -> None:
        if self.is_playing():
            self.player.pause()

    def stop(self) -> None:
        self.player.stop()
        self.changed.emit()

    def seek(self, ms: int) -> None:
        self.player.setPosition(max(0, int(ms)))

    def next(self, auto: bool = False) -> None:
        if not self.queue:
            return
        if auto and self.loop == "one":
            self.player.setPosition(0)
            self.player.play()
            return
        if self.shuffle and len(self.queue) > 1:
            choices = [i for i in range(len(self.queue)) if i != self.index]
            target = random.choice(choices)
        else:
            target = self.index + 1
            if target >= len(self.queue):
                if auto and self.loop != "all":
                    self.player.stop()  # end of the list
                    self.changed.emit()
                    return
                target = 0
        if self.index >= 0:
            self.history.append(self.index)
        self._load(target)

    def previous(self) -> None:
        if not self.queue:
            return
        if self.player.position() > 3000:  # like most players: restart first
            self.player.setPosition(0)
            return
        if self.history:
            self._load(self.history.pop())
        else:
            self._load((self.index - 1) % len(self.queue))

    # modes
    def set_volume(self, value: float) -> None:
        value = min(1.0, max(0.0, value))
        self.audio.setVolume(value)
        self.settings.setValue("placeify/volume", value)

    def set_shuffle(self, on: bool) -> None:
        self.shuffle = on
        self.settings.setValue("placeify/shuffle", on)
        self.changed.emit()

    def cycle_loop(self) -> None:
        self.loop = {"off": "all", "all": "one", "one": "off"}[self.loop]
        self.settings.setValue("placeify/loop", self.loop)
        self.changed.emit()

    # the library changed under the queue (rename / delete)
    def paths_changed(self, old: Path, new: Path | None) -> None:
        current = self.current()

        def moved(path: Path) -> Path | None:
            if path == old or old in path.parents:
                return None if new is None else new / path.relative_to(old)
            return path

        new_current = moved(current) if current is not None else None
        self.queue = [p for p in (moved(p) for p in self.queue) if p is not None]
        if current is not None and new_current is None:
            self.player.stop()
            self.player.setSource(QUrl())
            self.index = -1
            self.history.clear()
        elif new_current is not None:
            self.index = self.queue.index(new_current)
        self.changed.emit()

    # engine events
    def _on_position(self, ms: int) -> None:
        self.position.emit(int(ms), int(self.player.duration()))

    def _on_duration(self, ms: int) -> None:
        self.position.emit(int(self.player.position()), int(ms))

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.next(auto=True)

    def _on_error(self, _error, text: str) -> None:
        self.failed.emit(text or "This file couldn't be played.")

    # covers
    def cover(self, path: Path, size: int, radius: int) -> QPixmap:
        try:
            stamp = path.stat().st_mtime_ns
        except OSError:
            stamp = 0
        key = (str(path), stamp, size)
        if key not in self._covers:
            if len(self._covers) > 700:
                self._covers.clear()
            data = backend.read_cover(path)
            pixmap = QPixmap()
            self._covers[key] = (
                _round(_square(pixmap, size), size, radius)
                if data and pixmap.loadFromData(data)
                else None
            )
        return self._covers[key] or _placeholder(size, radius)


# -- the player page -------------------------------------------------------------------------


class PlaceifyPage(QWidget):
    def __init__(self, engine: PlaceifyEngine, on_back, browse_files, tools_dir: Path) -> None:
        super().__init__()
        self.engine = engine
        self.library = engine.library
        self.on_back = on_back
        self.browse_files = browse_files
        self.tools_dir = tools_dir
        self._updating_sliders = False
        self._song_buttons: dict[Path, QPushButton] = {}
        self._songs: list[Path] = []
        set_style(self, PAGE_STYLE)

        root = QVBoxLayout(self)
        root.setContentsMargins(2, 4, 2, 4)
        root.setSpacing(14)

        header = QHBoxLayout()
        back = QPushButton("←  Back to library")
        back.setProperty("pill", True)
        back.clicked.connect(lambda: self.on_back())
        header.addWidget(back)
        title = QLabel("Placeify")
        set_style(title, "font-size: 30px; font-weight: 900;")
        header.addWidget(title)
        header.addStretch(1)
        for text, callback, primary in (
            ("Add files", self._add_files, False),
            ("New folder", self._new_folder, False),
            ("Import", self._import, True),
        ):
            button = QPushButton(text)
            if primary:
                button.setProperty("primary", True)
            button.clicked.connect(callback)
            header.addWidget(button)
        root.addLayout(header)

        body = QHBoxLayout()
        body.setSpacing(22)
        root.addLayout(body, 1)

        # left: where you are + the list
        left = QVBoxLayout()
        left.setSpacing(10)
        location = QHBoxLayout()
        self.up_button = QPushButton("↑  Up")
        self.up_button.clicked.connect(self._go_up)
        location.addWidget(self.up_button)
        self.crumb = QLabel("")
        self.crumb.setProperty("muted", True)
        location.addWidget(self.crumb, 1)
        left.addLayout(location)
        self.list_host = QWidget()
        self.list_layout = QVBoxLayout(self.list_host)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self.list_host)
        left.addWidget(scroll, 1)
        body.addLayout(left, 3)

        # right: now playing
        now = QFrame()
        now.setProperty("panel", True)
        now.setFixedWidth(370)
        now_layout = QVBoxLayout(now)
        now_layout.setContentsMargins(22, 22, 22, 18)
        now_layout.setSpacing(8)
        self.cover_label = QLabel()
        self.cover_label.setFixedSize(300, 300)
        self.cover_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        now_layout.addWidget(self.cover_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.title_label = QLabel("Nothing playing")
        self.title_label.setWordWrap(True)
        set_style(self.title_label, "font-size: 20px; font-weight: 800;")
        now_layout.addWidget(self.title_label)
        self.artist_label = QLabel("")
        self.artist_label.setProperty("muted", True)
        now_layout.addWidget(self.artist_label)

        self.seek = QSlider(Qt.Orientation.Horizontal)
        self.seek.setTracking(False)  # one seek when you let go, not one per pixel dragged
        self.seek.setSingleStep(5000)
        self.seek.setPageStep(15000)
        self.seek.valueChanged.connect(self._seek_changed)
        now_layout.addWidget(self.seek)
        times = QHBoxLayout()
        self.time_label = QLabel("0:00")
        self.total_label = QLabel("0:00")
        for label in (self.time_label, self.total_label):
            label.setProperty("muted", True)
        times.addWidget(self.time_label)
        times.addStretch(1)
        times.addWidget(self.total_label)
        now_layout.addLayout(times)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.shuffle_button = self._control("Shuffle", checkable=True)
        self.shuffle_button.toggled.connect(self.engine.set_shuffle)
        self.prev_button = self._control("⏮")
        self.prev_button.clicked.connect(self.engine.previous)
        self.play_button = QPushButton("▶")
        self.play_button.setProperty("primary", True)
        self.play_button.setFixedSize(64, 64)
        set_style(self.play_button, "font-size: 24px; padding: 0; border-radius: 32px;")
        self.play_button.clicked.connect(self._play_clicked)
        self.next_button = self._control("⏭")
        self.next_button.clicked.connect(lambda: self.engine.next())
        self.loop_button = self._control("Repeat", checkable=True)
        self.loop_button.clicked.connect(self.engine.cycle_loop)
        controls.addStretch(1)
        for widget in (
            self.shuffle_button, self.prev_button, self.play_button, self.next_button, self.loop_button
        ):
            controls.addWidget(widget)
        controls.addStretch(1)
        now_layout.addLayout(controls)

        volume_row = QHBoxLayout()
        volume_row.addWidget(QLabel("Volume"))
        self.volume = QSlider(Qt.Orientation.Horizontal)
        self.volume.setRange(0, 100)
        self.volume.setSingleStep(5)
        self.volume.setPageStep(10)
        self.volume.setValue(round(self.engine.volume() * 100))
        self.volume.valueChanged.connect(lambda value: self.engine.set_volume(value / 100))
        volume_row.addWidget(self.volume, 1)
        now_layout.addLayout(volume_row)
        credit = QLabel("Based on Placeify by oofdec · MIT license")
        credit.setProperty("muted", True)
        set_style(credit, "font-size: 11px;")
        now_layout.addWidget(credit)
        now_layout.addStretch(1)
        body.addWidget(now)

        engine.changed.connect(self._refresh_now)
        engine.position.connect(self._on_position)
        engine.failed.connect(self._on_failed)
        self.reload()
        self._refresh_now()
        self._on_position(int(engine.player.position()), int(engine.player.duration()))

    # -- building blocks
    @staticmethod
    def _control(text: str, checkable: bool = False) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("ctl", True)
        button.setCheckable(checkable)
        return button

    def _message(self, title: str, text: str) -> None:
        QMessageBox.warning(self, title, text)

    # -- the list
    def reload(self) -> None:
        if not self.library.contains(self.engine.browse_dir) or not self.engine.browse_dir.is_dir():
            self.engine.browse_dir = self.library.root
        folder = self.engine.browse_dir
        crumbs = self.library.breadcrumb(folder)
        self.crumb.setText("  ›  ".join(name for name, _ in crumbs))
        self.up_button.setVisible(folder != self.library.root)
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self._song_buttons.clear()
        try:
            folders, songs = self.library.listing(folder)
        except (OSError, ValueError) as error:
            self._message("Couldn't open this folder", str(error))
            return
        self._songs = songs
        for sub in folders:
            cover = self._folder_cover(sub)
            if cover is not None:
                button = QPushButton(f"   {sub.name}")
                button.setIcon(QIcon(cover))
                button.setIconSize(QSize(52, 52))
                button.setMinimumHeight(68)
            else:
                button = QPushButton(f"{sub.name}")
                button.setMinimumHeight(58)
            button.clicked.connect(lambda checked=False, target=sub: self._open_folder(target))
            self._add_row(button, sub, is_folder=True)
        for index, song in enumerate(songs):
            info = backend.read_tags(song)
            detail = " · ".join(
                part for part in (info.artist, backend.format_duration(info.duration) if info.duration else "") if part
            )
            button = QPushButton(f"{info.title}\n{detail}" if detail else info.title)
            button.setIcon(QIcon(self.engine.cover(song, 52, 10)))
            button.setIconSize(QSize(52, 52))
            button.setMinimumHeight(68)
            button.clicked.connect(lambda checked=False, i=index: self._play_index(i))
            self._song_buttons[song] = button
            self._add_row(button, song, is_folder=False)
        if not folders and not songs:
            empty = QLabel("This folder is empty.\nUse Import to add music from YouTube or Spotify,\nor Add files to copy songs from your computer.")
            empty.setProperty("muted", True)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setMinimumHeight(160)
            self.list_layout.addWidget(empty)
        self.list_layout.addStretch(1)
        self._refresh_playing()

    def _add_row(self, button: QPushButton, path: Path, *, is_folder: bool) -> None:
        button.setProperty("row", True)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        host = QWidget()
        row = QHBoxLayout(host)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        row.addWidget(button, 1)
        more = QPushButton("⋯")
        more.setFixedWidth(56)
        more.setMinimumHeight(button.minimumHeight())
        more.clicked.connect(lambda checked=False, p=path, b=more, f=is_folder: self._row_menu(p, b, f))
        row.addWidget(more)
        self.list_layout.addWidget(host)

    def _refresh_playing(self) -> None:
        current = self.engine.current()
        for path, button in self._song_buttons.items():
            playing = path == current
            if bool(button.property("playing")) != playing:
                button.setProperty("playing", playing)
                button.style().unpolish(button)
                button.style().polish(button)

    # -- navigation and actions
    def _open_folder(self, folder: Path) -> None:
        self.engine.browse_dir = folder
        self.reload()
        QTimer.singleShot(0, self._focus_first_row)

    def _go_up(self) -> None:
        parent = self.engine.browse_dir.parent
        self.engine.browse_dir = parent if self.library.contains(parent) else self.library.root
        self.reload()
        QTimer.singleShot(0, self._focus_first_row)

    def _focus_first_row(self) -> None:
        for button in self.list_host.findChildren(QPushButton):
            if button.property("row"):
                button.setFocus(Qt.FocusReason.OtherFocusReason)
                return

    def _play_index(self, index: int) -> None:
        current = self.engine.current()
        if current is not None and index < len(self._songs) and self._songs[index] == current:
            self.engine.toggle()  # pressing the playing song again pauses / resumes it
            return
        self.engine.play_queue(self._songs, index)

    def _row_menu(self, path: Path, anchor: QPushButton, is_folder: bool) -> None:
        menu = QMenu(self)
        rename = menu.addAction("Rename")
        set_cover = remove_cover = None
        if is_folder:
            set_cover = menu.addAction("Set album cover…")
            if self._folder_cover(path) is not None:
                remove_cover = menu.addAction("Remove album cover")
        delete = menu.addAction("Delete folder" if is_folder else "Delete song")
        chosen = menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        if chosen is None:
            return
        if chosen is rename:
            self._rename(path)
        elif chosen is set_cover:
            self._set_folder_cover(path)
        elif chosen is remove_cover:
            try:
                (path / self.COVER_NAME).unlink()
            except OSError as error:
                self._message("Couldn't remove the cover", str(error))
            self.reload()
        elif chosen is delete:
            self._delete(path, is_folder)

    COVER_NAME = "cover.png"  # not an audio file, so the song list ignores it

    def _folder_cover(self, folder: Path):
        """The folder's album cover as a square pixmap, or None."""
        file = folder / self.COVER_NAME
        if not file.is_file():
            return None
        pixmap = QPixmap(str(file))
        return None if pixmap.isNull() else pixmap

    def _set_folder_cover(self, folder: Path) -> None:
        picked = self.browse_files("Choose an album cover (PNG, JPG…)")
        if not picked:
            return
        source = QPixmap(picked[0])
        if source.isNull():
            self._message("Album cover", "That file isn't a picture Qt can open (try PNG or JPG).")
            return
        side = min(source.width(), source.height())
        square = source.copy((source.width() - side) // 2, (source.height() - side) // 2, side, side)
        square = square.scaled(
            512, 512, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
        if not self.library.contains(folder, strictly_inside=True) or not square.save(
            str(folder / self.COVER_NAME), "PNG"
        ):
            self._message("Album cover", "Couldn't save the cover into that folder.")
            return
        self.reload()

    def _rename(self, path: Path) -> None:
        name, accepted = QInputDialog.getText(
            self, "Rename", "New name", QLineEdit.EchoMode.Normal, path.stem if path.is_file() else path.name
        )
        if not accepted:
            return
        try:
            target = self.library.rename(path, name)
        except (OSError, ValueError) as error:
            self._message("Couldn't rename", str(error))
            return
        self.engine.paths_changed(path, target)
        self.reload()

    def _delete(self, path: Path, is_folder: bool) -> None:
        what = f"the folder “{path.name}” and everything in it" if is_folder else f"“{path.stem}”"
        answer = QMessageBox.question(
            self,
            "Delete",
            f"Delete {what}? This can't be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.engine.paths_changed(path, None)  # stop playing it first so the file is free
        try:
            self.library.delete(path)
        except (OSError, ValueError) as error:
            self._message("Couldn't delete", str(error))
        self.reload()

    def _new_folder(self) -> None:
        name, accepted = QInputDialog.getText(self, "New folder", "Folder name")
        if not accepted:
            return
        try:
            self.library.create_folder(self.engine.browse_dir, name)
        except (OSError, ValueError) as error:
            self._message("Couldn't create the folder", str(error))
            return
        self.reload()

    def _add_files(self) -> None:
        files = self.browse_files("Add music files")
        if not files:
            return
        try:
            added = self.library.add_files(files, self.engine.browse_dir)
        except (OSError, ValueError) as error:
            self._message("Couldn't add files", str(error))
            return
        self.reload()
        if not added:
            self._message("Nothing added", "Only .mp3, .ogg and .wav files can be added.")

    def _import(self) -> None:
        dialog = PlaceifyImportDialog(self.engine.browse_dir, self.tools_dir, self)
        dialog.exec()
        if dialog.imported:
            self.reload()

    # -- now playing
    def _play_clicked(self) -> None:
        if self.engine.current() is None:
            if self._songs:
                self.engine.play_queue(self._songs, 0)
            return
        self.engine.toggle()

    def _seek_changed(self, value: int) -> None:
        if not self._updating_sliders:
            self.engine.seek(value)

    def _on_position(self, position: int, duration: int) -> None:
        self._updating_sliders = True
        self.seek.setMaximum(max(0, duration))
        if not self.seek.isSliderDown():
            self.seek.setValue(min(position, max(0, duration)))
        self._updating_sliders = False
        self.time_label.setText(backend.format_duration(position / 1000))
        self.total_label.setText(backend.format_duration(duration / 1000))

    def _on_failed(self, text: str) -> None:
        self._message("Couldn't play this", text)

    def _refresh_now(self) -> None:
        path = self.engine.current()
        if path is None:
            self.title_label.setText("Nothing playing")
            self.artist_label.setText("Pick a song from the list")
            self.cover_label.setPixmap(_placeholder(300, 28))
        else:
            info = backend.read_tags(path)
            self.title_label.setText(info.title)
            self.artist_label.setText(info.artist)
            self.cover_label.setPixmap(self.engine.cover(path, 300, 28))
        self.play_button.setText("⏸" if self.engine.is_playing() else "▶")
        for button, value in ((self.shuffle_button, self.engine.shuffle), (self.loop_button, self.engine.loop != "off")):
            button.blockSignals(True)
            button.setChecked(value)
            button.blockSignals(False)
        self.loop_button.setText({"off": "Repeat", "all": "Repeat all", "one": "Repeat one"}[self.engine.loop])
        self.loop_button.setToolTip({"off": "Loop: off", "all": "Loop: all songs", "one": "Loop: this song"}[self.engine.loop])
        self._refresh_playing()


# -- the import window ---------------------------------------------------------------------------


class PlaceifyImportDialog(QDialog):
    SOURCES = (
        ("YouTube video", "youtube"),
        ("YouTube playlist", "youtube-playlist"),
        ("Spotify playlist (public)", "spotify"),
    )

    def __init__(self, destination: Path, tools_dir: Path, parent: QWidget) -> None:
        super().__init__(parent)
        self.destination = destination
        self.tools_dir = tools_dir
        self.imported = False
        self._worker: ImportWorker | None = None
        self._closed = False
        self.setWindowTitle("Import music")
        self.setModal(True)
        self.setMinimumWidth(620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(10)
        heading = QLabel("Import music")
        set_style(heading, "font-size: 22px; font-weight: 800;")
        layout.addWidget(heading)
        note = QLabel(f"Songs are saved into the folder you're viewing: {destination.name}")
        note.setProperty("muted", True)
        note.setWordWrap(True)
        layout.addWidget(note)
        self.source = QComboBox()
        for label, value in self.SOURCES:
            self.source.addItem(label, value)
        layout.addWidget(self.source)
        self.url = QLineEdit()
        self.url.setPlaceholderText("Paste the link here")
        self.url.returnPressed.connect(self._start)
        layout.addWidget(self.url)
        self.tools_note = QLabel("")
        self.tools_note.setWordWrap(True)
        self.tools_note.setProperty("muted", True)
        layout.addWidget(self.tools_note)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumHeight(170)
        self.log.setVisible(False)
        layout.addWidget(self.log)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.folder_button = QPushButton("Open tools folder")
        self.folder_button.clicked.connect(self._open_tools_folder)
        buttons.addWidget(self.folder_button)
        buttons.addStretch(1)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self._close_clicked)
        buttons.addWidget(self.close_button)
        self.start_button = QPushButton("Import")
        self.start_button.setProperty("primary", True)
        self.start_button.clicked.connect(self._start)
        buttons.addWidget(self.start_button)
        layout.addLayout(buttons)
        self._check_tools()
        QTimer.singleShot(0, self.url.setFocus)

    def _check_tools(self) -> None:
        missing = [
            name for name in ("ffmpeg", "deno") if backend.find_tool(self.tools_dir, name) is None
        ]
        if not missing:
            self.tools_note.setText("ffmpeg and deno found. Ready to import.")
            self.folder_button.setVisible(False)
            return
        names = " and ".join(f"{name}.exe" for name in missing)
        self.tools_note.setText(
            f"Importing needs {names}. Put {'it' if len(missing) == 1 else 'them'} in the "
            f"tools folder (Open tools folder), named exactly like that. ffmpeg converts the "
            f"audio; deno is only needed for YouTube."
        )

    def _open_tools_folder(self) -> None:
        self.tools_dir.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.tools_dir)))

    def _say(self, text: str, *, error: bool = False) -> None:
        color = "#ff7a7a" if error else "#9aa6ba"
        set_style(self.status, f"color: {color}; font-weight: 600;")
        self.status.setText(text)

    def _append_log(self, text: str) -> None:
        if not self._closed:
            self.log.appendPlainText(text)

    def _set_progress(self, done: int, total: int) -> None:
        if not self._closed:
            self.progress.setMaximum(max(1, total))
            self.progress.setValue(done)

    def _start(self) -> None:
        if self._worker is not None:
            return
        link = self.url.text().strip()
        if not link:
            self._say("Paste a link first.", error=True)
            return
        kind = self.source.currentData()
        destination, tools = self.destination, self.tools_dir
        if kind == "spotify":
            def job(log, progress, cancelled):
                return backend.import_spotify_playlist(
                    link, destination, tools, log=log, progress=progress, cancelled=cancelled
                )
        else:
            def job(log, progress, cancelled):
                return backend.download_youtube(
                    link, destination, tools, playlist=kind == "youtube-playlist",
                    log=log, cancelled=cancelled,
                )
        self.log.clear()
        self.log.setVisible(True)
        self.progress.setVisible(kind == "spotify")
        self.progress.setValue(0)
        for widget in (self.source, self.url, self.start_button):
            widget.setEnabled(False)
        self.close_button.setText("Cancel")
        self._say("Importing. This can take a while…")
        self._worker = ImportWorker(job, self)
        self._worker.message.connect(self._append_log)
        self._worker.progress.connect(self._set_progress)
        self._worker.finished.connect(self._finished)
        self._worker.start()

    def _finished(self, result, error) -> None:
        self._worker = None
        if self._closed:
            return
        for widget in (self.source, self.url, self.start_button):
            widget.setEnabled(True)
        self.close_button.setText("Close")
        if isinstance(error, backend.ImportCancelled):
            self._say("Import cancelled.")
            self.imported = True  # songs finished before cancelling are kept
            return
        if error is not None:
            if isinstance(error, ImportError):
                self._say(
                    f"A needed package is missing ({error.name}). Install it with:  "
                    "pip install yt-dlp mutagen requests",
                    error=True,
                )
            else:
                self._say(str(error), error=True)
            return
        self.imported = True
        if isinstance(result, tuple):  # spotify: (added, failed)
            added, failed = result
            text = f"Imported {len(added)} song(s)."
            if failed:
                text += f" {len(failed)} couldn't be found: " + ", ".join(failed[:5]) + (" …" if len(failed) > 5 else "")
            self._say(text, error=bool(failed and not added))
        else:
            self._say(f"Imported {len(result)} song(s).")
        self.url.clear()

    def _close_clicked(self) -> None:
        if self._worker is not None:
            self._worker.cancel()  # Cancel while importing
            self._say("Cancelling…")
            self.close_button.setEnabled(False)
            QTimer.singleShot(0, lambda: None)
            self._worker.finished.connect(lambda *_: self.close_button.setEnabled(True))
            return
        self.accept()

    def done(self, code: int) -> None:
        if self._worker is not None:
            self._worker.cancel()
        self._closed = True
        super().done(code)

import csv
import json
import datetime as dt
import math
import os
import random
import re
import shutil
import sqlite3
import sys
import threading
import time
import zipfile
import zlib
from pathlib import Path

from PySide6.QtCore import (
    QDir,
    QEasingCurve,
    QEvent,
    QItemSelectionModel,
    QObject,
    QPointF,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSettings,
    QTimer,
    Qt,
    QUrl,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QIcon,
    QMovie,
    QFontMetrics,
    QKeyEvent,
    QKeySequence,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QShortcut,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSlider,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFileSystemModel,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QFileDialog,
    QPlainTextEdit,
    QProgressBar,
    QProgressDialog,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QDoubleSpinBox,
    QSpinBox,
    QStackedWidget,
    QTreeView,
    QVBoxLayout,
    QWidget,
)

from .accounts import AuthError, SupabaseAuth
from .controller import ControllerInput
from .launcher import LaunchManager
from .library import GameLibrary
from .models import EmulatorProfile, Game
from . import artwork, steam, themes, wifi
from .pausing import bring_to_front, fit_windows, process_tree
from .themes import map_hex, set_style
from .storage import LibraryDatabase, StoredAccount
from .wifi import WifiError

try:  # Placeify needs Qt's audio player; the rest of the launcher works without it
    from . import placeify as placeify_backend
    from . import placeify_ui
except ImportError:
    placeify_backend = placeify_ui = None

def accent_color(alpha: int = 255) -> QColor:
    red, green, blue = themes.accent_rgb()
    return QColor(red, green, blue, alpha)


def glow_color(alpha: int = 255) -> QColor:
    red, green, blue = themes.glow_rgb()
    return QColor(red, green, blue, alpha)


PLACEIFY_ID = -100  # the built-in Placeify tile; real library entries always have positive ids
BIG_PICTURE_STYLE = "\nQPushButton { padding: 16px 22px; font-size: 17px; }"

# ---------------------------------------------------------------------------
# Theme: Switch-style big rounded tiles + Xbox-style green glow on dark glass.
# ---------------------------------------------------------------------------
ACCENT_HEX = "#5ee23f"

APP_STYLE = """
QMainWindow, QStatusBar { background: #090c11; color: #8e99ab; }
QDialog, QMessageBox, QInputDialog { background: #121820; }
QWidget {
    background: transparent;
    color: #f4f7fb;
    font-family: "Segoe UI";
    font-size: 14px;
}
QToolTip {
    background: #1b2330; color: #f4f7fb;
    border: 1px solid #2c3a4d; border-radius: 8px; padding: 6px 10px;
}
QLabel[muted="true"] { color: #94a0b3; }
QLabel[eyebrow="true"] { color: #8f9bb0; font-size: 11px; font-weight: 700; }

QPushButton {
    background: rgba(255, 255, 255, 0.055);
    border: 2px solid transparent;
    border-radius: 14px;
    padding: 9px 18px;
    color: #e8eef8;
    font-weight: 600;
}
QPushButton:hover { background: rgba(255, 255, 255, 0.11); }
QPushButton:focus {
    background: rgba(94, 226, 63, 0.16);
    border: 2px solid #5ee23f;
}
QPushButton:pressed { background: rgba(94, 226, 63, 0.28); }

QPushButton[primary="true"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #7df05f, stop:1 #52dc3a);
    color: #04130a;
    border: 2px solid transparent;
    border-radius: 18px;
    font-weight: 800;
    padding: 12px 28px;
}
QPushButton[primary="true"]:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #a4ff84, stop:1 #52dc3a);
}
QPushButton[primary="true"]:focus {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #a4ff84, stop:1 #52dc3a);
    border: 3px solid #ffffff;
}

QPushButton[nav="true"] {
    background: transparent;
    border: 2px solid transparent;
    border-radius: 17px;
    padding: 6px 18px;
    color: #8f9bb0;
    font-size: 14px;
    font-weight: 600;
}
QPushButton[nav="true"]:hover { color: #ffffff; background: rgba(255, 255, 255, 0.06); }
QPushButton[nav="true"]:focus {
    color: #ffffff;
    background: rgba(94, 226, 63, 0.12);
    border: 2px solid #5ee23f;
}
QPushButton[nav="true"]:checked { color: #ffffff; background: rgba(255, 255, 255, 0.11); }

QPushButton[pill="true"] {
    background: rgba(255, 255, 255, 0.06);
    border-radius: 18px;
    padding: 8px 16px;
    color: #c9d2e0;
    font-weight: 600;
}
QPushButton[pill="true"]:hover { background: rgba(255, 255, 255, 0.13); }
QPushButton[pill="true"]:focus {
    border: 2px solid #5ee23f;
    background: rgba(94, 226, 63, 0.16);
}

QPushButton[chip="true"] {
    background: rgba(255, 255, 255, 0.055);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 20px;
    padding: 12px 22px;
    font-weight: 700;
}
QPushButton[chip="true"]:hover { background: rgba(255, 255, 255, 0.12); }
QPushButton[chip="true"]:focus { border: 2px solid #5ee23f; background: rgba(94, 226, 63, 0.14); }

QPushButton[side="true"] {
    background: transparent;
    border: 2px solid transparent;
    border-radius: 14px;
    padding: 13px 16px;
    color: #9aa6ba;
    font-size: 15px;
    font-weight: 700;
    text-align: left;
}
QPushButton[side="true"]:hover { background: rgba(255, 255, 255, 0.08); color: #ffffff; }
QPushButton[side="true"]:checked {
    background: rgba(94, 226, 63, 0.14);
    color: #ffffff;
}
QPushButton[side="true"]:focus {
    background: rgba(94, 226, 63, 0.20);
    border: 2px solid #5ee23f;
    color: #ffffff;
}

QPushButton[tile="true"],
QPushButton[tile="true"]:hover,
QPushButton[tile="true"]:focus,
QPushButton[tile="true"]:pressed {
    background: transparent;
    border: 0;
    padding: 0;
}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: rgba(255, 255, 255, 0.06);
    border: 2px solid transparent;
    border-radius: 12px;
    padding: 9px 12px;
    selection-background-color: #2f8f26;
}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {
    border: 2px solid #5ee23f;
    background: rgba(94, 226, 63, 0.08);
}
QComboBox QAbstractItemView {
    background: #161d27;
    border: 1px solid #2a3647;
    border-radius: 8px;
    selection-background-color: #2b7a25;
    outline: 0;
    padding: 4px;
}

QScrollArea { border: 0; background: transparent; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 4px 2px; }
QScrollBar::handle:vertical { background: rgba(255,255,255,0.14); border-radius: 3px; min-height: 40px; }
QScrollBar::handle:vertical:hover { background: #5ee23f; }
QScrollBar:horizontal { background: transparent; height: 8px; margin: 2px 4px; }
QScrollBar::handle:horizontal { background: rgba(255,255,255,0.14); border-radius: 3px; min-width: 40px; }
QScrollBar::handle:horizontal:hover { background: #5ee23f; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QFrame[panel="true"] {
    background: rgba(255, 255, 255, 0.04);
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 22px;
}

QTreeView {
    background: #0f151c;
    alternate-background-color: #131b24;
    border: 1px solid #243041;
    border-radius: 12px;
    outline: 0;
}
QTreeView::item { padding: 6px; }
QTreeView::item:hover { background: rgba(255, 255, 255, 0.06); }
QTreeView::item:selected { background: rgba(94, 226, 63, 0.28); color: #ffffff; }

QCheckBox { spacing: 10px; }
QCheckBox::indicator {
    width: 20px; height: 20px; border-radius: 6px;
    border: 2px solid #3a485c; background: #121a23;
}
QCheckBox::indicator:checked { background: #5ee23f; border-color: #5ee23f; }
QCheckBox:focus { color: #9bf06d; }
"""

SECTIONS = ("Home", "Library", "Achievements", "Settings")
SETTINGS_TABS = (
    ("General", "General"),
    ("Appearance", "Appearance"),
    ("Library", "Library"),
    ("Accounts", "Accounts"),
    ("Emulators", "Emulators"),
    ("Profiles", "Profiles & collections"),
    ("Steam", "Steam"),
    ("Controller", "Controllers"),
)


def muted_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setProperty("muted", True)
    return label


def eyebrow(text: str) -> QLabel:
    label = QLabel(text.upper())
    label.setProperty("eyebrow", True)
    font = label.font()
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.4)
    label.setFont(font)
    return label


def section_title(text: str) -> QLabel:
    label = QLabel(text)
    set_style(label, "font-size: 21px; font-weight: 800;")
    return label


def settings_card(title: str = "") -> tuple[QFrame, QVBoxLayout]:
    """A calm settings card: a small heading, then rows separated by hairlines."""
    card = panel()
    layout = QVBoxLayout(card)
    layout.setContentsMargins(26, 20, 26, 14)
    layout.setSpacing(0)
    layout._rows = 0  # type: ignore[attr-defined]
    if title:
        head = QLabel(title)
        set_style(head, "font-size: 13px; font-weight: 700; color: #8f9bb0;")
        layout.addWidget(head)
        layout.addSpacing(4)
    return card, layout


def setting_row(card: QVBoxLayout, title: str, hint: str = "", control: QWidget | None = None):
    """One line: the name (and a short hint) on the left, the control on the right."""
    if getattr(card, "_rows", 0):
        line = QFrame()
        line.setFixedHeight(1)
        set_style(line, "background: rgba(255, 255, 255, 0.06); border: 0;")
        card.addWidget(line)
    card._rows = getattr(card, "_rows", 0) + 1  # type: ignore[attr-defined]
    row = QWidget()
    row_layout = QHBoxLayout(row)
    row_layout.setContentsMargins(0, 13, 0, 13)
    row_layout.setSpacing(18)
    text = QVBoxLayout()
    text.setSpacing(2)
    name = QLabel(title)
    set_style(name, "font-size: 14px; font-weight: 600;")
    text.addWidget(name)
    if hint:
        note = muted_label(hint)
        note.setWordWrap(True)
        set_style(note, "font-size: 12px;")
        text.addWidget(note)
    row_layout.addLayout(text, 1)
    if control is not None:
        row_layout.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
    card.addWidget(row)
    return control


def toggle_row(card: QVBoxLayout, title: str, hint: str, checked: bool, handler) -> QCheckBox:
    box = QCheckBox()
    box.setAccessibleName(title)
    box.setChecked(checked)
    box.toggled.connect(handler)
    setting_row(card, title, hint, box)
    return box


def button_row(card: QVBoxLayout, title: str, hint: str, *buttons: QPushButton) -> None:
    holder = QWidget()
    holder_layout = QHBoxLayout(holder)
    holder_layout.setContentsMargins(0, 0, 0, 0)
    holder_layout.setSpacing(8)
    for button in buttons:
        holder_layout.addWidget(button)
    setting_row(card, title, hint, holder)


def panel() -> QFrame:
    frame = QFrame()
    frame.setProperty("panel", True)
    return frame


def play_time(seconds: int) -> str:
    hours, remainder = divmod(max(0, seconds), 3600)
    minutes = remainder // 60
    if hours:
        return f"{hours} hr {minutes} min"
    return f"{minutes} min"


def format_bytes(size: int) -> str:
    value = float(max(0, size))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def draw_cover(painter: QPainter, pixmap: QPixmap, target: QRect) -> None:
    """Draw ``pixmap`` center-cropped to fill ``target``."""
    source_width = pixmap.width()
    source_height = pixmap.height()
    target_ratio = target.width() / max(1, target.height())
    source_ratio = source_width / max(1, source_height)
    source_rect = pixmap.rect()
    if source_ratio > target_ratio:
        crop_width = int(source_height * target_ratio)
        source_rect.setLeft((source_width - crop_width) // 2)
        source_rect.setWidth(crop_width)
    else:
        crop_height = int(source_width / max(0.01, target_ratio))
        source_rect.setTop((source_height - crop_height) // 2)
        source_rect.setHeight(crop_height)
    painter.drawPixmap(target, pixmap, source_rect)


def draw_placeholder(painter: QPainter, rect: QRect, title: str) -> None:
    """A colorful, per-title generated cover for games without artwork."""
    hue = zlib.crc32(title.encode("utf-8")) % 360
    gradient = QLinearGradient(QPointF(rect.topLeft()), QPointF(rect.bottomRight()))
    gradient.setColorAt(0, QColor.fromHsl(hue, 150, 62))
    gradient.setColorAt(1, QColor.fromHsl((hue + 55) % 360, 130, 26))
    painter.fillRect(rect, gradient)
    glow = QRadialGradient(QPointF(rect.center().x(), rect.top()), rect.width())
    glow.setColorAt(0, QColor(255, 255, 255, 60))
    glow.setColorAt(1, QColor(255, 255, 255, 0))
    painter.fillRect(rect, glow)
    letter = (title.strip()[:1] or "?").upper()
    font = QFont(painter.font())
    font.setPixelSize(int(rect.height() * 0.5))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor(255, 255, 255, 52))
    painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, letter)


class AmbientBackground(QWidget):
    """The window's backdrop: soft glows, a custom picture, or the Chudbait sky scene."""

    popped = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._shift = [0.0] * 15  # a popped bubble restarts from the bottom
        self._spots: list[tuple[float, float, float]] = []
        self._rings: list[tuple[float, float, float, float]] = []
        self._image = QPixmap()
        self._dim = 45
        self._scaled: tuple[tuple[int, int], QPixmap] | None = None
        self._aero = False
        rng = random.Random(7)
        # x, y, radius (fractions), rise speed, sway phase
        self._bubbles = [
            (rng.random(), rng.random(), 0.018 + rng.random() * 0.05, 0.012 + rng.random() * 0.03, rng.random() * 6.3)
            for _ in range(15)
        ]
        self._timer = QTimer(self)
        self._timer.setInterval(66)
        self._timer.timeout.connect(self.update)

    def set_image(self, path: str | None, dim: int = 45) -> None:
        self._image = QPixmap(path) if path and Path(path).is_file() else QPixmap()
        self._dim = max(0, min(90, int(dim)))
        self._scaled = None
        self.set_aero(self._aero)  # the scene only animates while no picture covers it

    def set_aero(self, on: bool) -> None:
        self._aero = on
        if on and self._image.isNull():
            self._timer.start()
        else:
            self._timer.stop()
        self.update()

    def has_image(self) -> bool:
        return not self._image.isNull()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect()
        if not self._image.isNull():
            self._paint_image(painter, rect)
        elif self._aero:
            self._paint_aero(painter, rect)
        else:
            self._paint_glow(painter, rect)

    def _paint_image(self, painter: QPainter, rect: QRect) -> None:
        key = (rect.width(), rect.height())
        if self._scaled is None or self._scaled[0] != key:
            scaled = self._image.scaled(
                rect.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            self._scaled = (key, scaled)
        scaled = self._scaled[1]
        painter.drawPixmap(
            (rect.width() - scaled.width()) // 2, (rect.height() - scaled.height()) // 2, scaled
        )
        veil = QColor(255, 255, 255) if themes.current().light else QColor(5, 8, 12)
        veil.setAlpha(round(255 * self._dim / 100))
        painter.fillRect(rect, veil)

    def _paint_glow(self, painter: QPainter, rect: QRect) -> None:
        base = QLinearGradient(0, 0, 0, rect.height())
        base.setColorAt(0, QColor(map_hex("#0e1319")))
        base.setColorAt(1, QColor(map_hex("#080b10")))
        painter.fillRect(rect, base)
        green = QRadialGradient(
            QPointF(rect.width() * 0.10, -rect.height() * 0.05), rect.width() * 0.6
        )
        green.setColorAt(0, accent_color(34))
        green.setColorAt(1, accent_color(0))
        painter.fillRect(rect, green)
        blue = QRadialGradient(
            QPointF(rect.width() * 0.98, rect.height() * 1.02), rect.width() * 0.5
        )
        blue.setColorAt(0, glow_color(30))
        blue.setColorAt(1, glow_color(0))
        painter.fillRect(rect, blue)

    def _paint_aero(self, painter: QPainter, rect: QRect) -> None:
        """Frutiger Aero: bright sky, soft clouds, green hills and drifting glass bubbles."""
        w, h = rect.width(), rect.height()
        now = time.monotonic()
        sky = QLinearGradient(0, 0, 0, h)
        sky.setColorAt(0, QColor("#2fb4f2"))
        sky.setColorAt(0.55, QColor("#9fe3ff"))
        sky.setColorAt(1, QColor("#e9fbff"))
        painter.fillRect(rect, sky)
        sun = QRadialGradient(QPointF(w * 0.84, h * 0.10), w * 0.34)
        sun.setColorAt(0, QColor(255, 255, 235, 235))
        sun.setColorAt(0.35, QColor(255, 250, 200, 90))
        sun.setColorAt(1, QColor(255, 255, 255, 0))
        painter.fillRect(rect, sun)
        for fx, fy, fr, drift in ((0.18, 0.20, 0.20, 4.0), (0.55, 0.12, 0.26, 2.5), (0.80, 0.34, 0.18, 3.2)):
            cx = ((fx * w + now * drift) % (w * 1.4)) - w * 0.2
            cloud = QRadialGradient(QPointF(cx, h * fy), w * fr)
            cloud.setColorAt(0, QColor(255, 255, 255, 170))
            cloud.setColorAt(1, QColor(255, 255, 255, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(cloud)
            painter.drawEllipse(QPointF(cx, h * fy), w * fr, h * fr * 0.45)
        for cx, cy, rx, ry, top, bottom in (
            (0.22, 1.06, 0.80, 0.30, "#b5ef6a", "#46b23c"),
            (0.82, 1.12, 0.85, 0.28, "#8ede55", "#2f9a38"),
        ):
            hill = QLinearGradient(0, h * (cy - ry), 0, h)
            hill.setColorAt(0, QColor(top))
            hill.setColorAt(1, QColor(bottom))
            painter.setBrush(hill)
            painter.drawEllipse(QPointF(w * cx, h * cy), w * rx, h * ry)
        size = min(w, h)
        self._spots = []
        for index, (fx, fy, fr, speed, phase) in enumerate(self._bubbles):
            x = fx * w + math.sin(now * 0.5 + phase) * 18
            y = h * (((fy - now * speed + self._shift[index]) % 1.15) - 0.05)
            r = fr * size
            self._spots.append((x, y, r))
            body = QRadialGradient(QPointF(x - r * 0.3, y - r * 0.35), r * 1.25)
            body.setColorAt(0, QColor(255, 255, 255, 150))
            body.setColorAt(0.7, QColor(190, 235, 255, 45))
            body.setColorAt(1, QColor(120, 205, 250, 70))
            painter.setBrush(body)
            painter.setPen(QPen(QColor(255, 255, 255, 170), 1.4))
            painter.drawEllipse(QPointF(x, y), r, r)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(255, 255, 255, 200))
            painter.drawEllipse(QPointF(x - r * 0.38, y - r * 0.42), r * 0.2, r * 0.13)
        self._rings = [ring for ring in self._rings if now - ring[3] < 0.4]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for x, y, r, born in self._rings:  # the pop: a ring that grows and fades
            age = (now - born) / 0.4
            painter.setPen(QPen(QColor(255, 255, 255, round(210 * (1 - age))), 2))
            painter.drawEllipse(QPointF(x, y), r * (1 + age * 0.9), r * (1 + age * 0.9))

    def mousePressEvent(self, event) -> None:
        if self._aero and self._image.isNull() and event.button() == Qt.MouseButton.LeftButton:
            point = event.position()
            now = time.monotonic()
            for index, (x, y, r) in enumerate(self._spots):
                if math.hypot(point.x() - x, point.y() - y) <= r * 1.1:
                    fx, fy, fr, speed, phase = self._bubbles[index]
                    self._shift[index] = 1.1 - fy + now * speed
                    self._rings.append((x, y, r, now))
                    self.popped.emit()
                    return
        super().mousePressEvent(event)


def _open_menu_for(widget: QWidget) -> None:
    """Right-click on a cover/row: the same card the X button shows."""
    window = widget.window()
    opener = getattr(window, "_open_game_menu", None)
    if opener is not None:
        opener(widget.game.id)


CARD_SHAPES = {"wide": (300, 170, 18), "square": (158, 158, 16), "hub": (200, 200, 22)}
CARD_VIEWS = ("grid", "wide", "square", "hub", "list")


class GameCard(QPushButton):
    """A library card in another shape: wide (landscape), square, or hub (big, grows when selected)."""

    focused = Signal(object)

    def __init__(self, game: Game, open_game, shape: str = "wide") -> None:
        super().__init__()
        self.game = game
        self.shape = shape
        width, height, self._radius = CARD_SHAPES[shape]
        scale = GameTile.SCALE
        self._w, self._h = round(width * scale), round(height * scale)
        self._pad = 22 if shape == "hub" else 8
        art = None
        if shape == "wide":
            art = game.background_artwork_path or game.artwork_path
        else:
            art = game.artwork_path
        self._source = QPixmap(art) if art else QPixmap()
        self._pop = 0.0
        self.setProperty("tile", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(self._w + 2 * self._pad, self._h + 2 * self._pad)
        self.setToolTip(game.title)
        self.clicked.connect(lambda: open_game(game.id))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _pos: _open_menu_for(self))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_pop)

    def _set_pop(self, value) -> None:
        self._pop = float(value)
        self.update()

    def _animate(self) -> None:
        target = 1.0 if (self.hasFocus() or self.underMouse()) else 0.0
        self._anim.stop()
        self._anim.setStartValue(self._pop)
        self._anim.setEndValue(target)
        self._anim.start()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._animate()
        self.focused.emit(self.game)

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._animate()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._animate()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._animate()

    def paintEvent(self, event) -> None:
        del event
        game = self.game
        pop = self._pop
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        grow = round(self._pad * (0.85 if self.shape == "hub" else 0.6) * pop)
        art = self.rect().adjusted(self._pad - grow, self._pad - grow, -(self._pad - grow), -(self._pad - grow))
        art_f = QRectF(art)
        radius = float(self._radius)
        clip = QPainterPath()
        clip.addRoundedRect(art_f, radius, radius)
        painter.setClipPath(clip)
        if not self._source.isNull():
            draw_cover(painter, self._source, art)
        else:
            draw_placeholder(painter, art, game.title)
        if self.shape != "hub":
            shade = QLinearGradient(0, art.top() + art.height() * 0.4, 0, art.bottom())
            shade.setColorAt(0, QColor(5, 8, 12, 0))
            shade.setColorAt(1, QColor(5, 8, 12, 225))
            painter.fillRect(art, shade)
            title_font = QFont(self.font())
            title_font.setPixelSize(16 if self.shape == "wide" else 13)
            title_font.setBold(True)
            painter.setFont(title_font)
            painter.setPen(QColor(map_hex("#ffffff")))
            rect = QRect(art.left() + 14, art.bottom() - (46 if self.shape == "wide" else 32), art.width() - 28, 22)
            painter.drawText(
                rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                QFontMetrics(title_font).elidedText(game.title, Qt.TextElideMode.ElideRight, rect.width()),
            )
            if self.shape == "wide":
                small = QFont(self.font())
                small.setPixelSize(12)
                painter.setFont(small)
                painter.setPen(QColor(map_hex("#b7c2d3")))
                platform = game.platform or ("App" if game.kind == "executable" else "Game")
                seconds = game.total_play_seconds or 0
                line = f"{platform}  ·  {play_time(seconds)} played" if seconds else f"{platform}  ·  not played yet"
                painter.drawText(
                    QRect(art.left() + 14, art.bottom() - 26, art.width() - 28, 18),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    line,
                )
        if game.favorite:
            star_font = QFont(self.font())
            star_font.setPixelSize(15)
            painter.setFont(star_font)
            painter.setPen(QColor(map_hex("#ffd24a")))
            painter.drawText(
                QRect(art.right() - 30, art.top() + 6, 24, 24), Qt.AlignmentFlag.AlignCenter, "★"
            )
        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if pop > 0.01:
            painter.setPen(QPen(accent_color(int(255 * pop)), 3.5))
            painter.drawRoundedRect(art_f.adjusted(1.75, 1.75, -1.75, -1.75), radius, radius)
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 22), 1))
            painter.drawRoundedRect(art_f.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


def _card_width(view: str) -> int:
    if view in CARD_SHAPES:
        return round(CARD_SHAPES[view][0] * GameTile.SCALE) + 2 * (22 if view == "hub" else 8)
    return GameTile.cell_width()


class GameRow(QPushButton):
    """One line of the library in List view: small cover, title, details, star."""

    def __init__(self, game: Game, open_game) -> None:
        super().__init__()
        self.game = game
        self._source = QPixmap(game.artwork_path) if game.artwork_path else QPixmap()
        self.setProperty("game_id", game.id)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(68)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(game.title)
        self.clicked.connect(lambda: open_game(game.id))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _pos: _open_menu_for(self))

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self.update()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        game = self.game
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        lit = self.hasFocus() or self.underMouse()
        body = QRectF(self.rect()).adjusted(2, 3, -2, -3)
        painter.setPen(QPen(accent_color(200), 2) if lit else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(255, 255, 255, 30 if lit else 14))
        painter.drawRoundedRect(body, 14, 14)
        thumb = QRect(int(body.left()) + 8, int(body.top()) + 8, 46, int(body.height()) - 16)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(thumb), 9, 9)
        painter.save()
        painter.setClipPath(clip)
        if not self._source.isNull():
            draw_cover(painter, self._source, thumb)
        else:
            draw_placeholder(painter, thumb, game.title)
        painter.restore()
        left = thumb.right() + 14
        right = int(body.right()) - 16
        title_font = QFont(self.font())
        title_font.setPixelSize(16)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(map_hex("#f4f7fb")))
        name = QFontMetrics(title_font).elidedText(
            game.title, Qt.TextElideMode.ElideRight, max(40, right - left - 30)
        )
        painter.drawText(
            QRect(left, int(body.top()) + 9, right - left, 24),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            name,
        )
        detail_font = QFont(self.font())
        detail_font.setPixelSize(12)
        painter.setFont(detail_font)
        painter.setPen(QColor(map_hex("#8e99ab")))
        platform = game.platform or ("App" if game.kind == "executable" else "Game")
        seconds = game.total_play_seconds or 0
        detail = f"{platform}  ·  {play_time(seconds)} played" if seconds else f"{platform}  ·  not played yet"
        painter.drawText(
            QRect(left, int(body.top()) + 34, right - left, 20),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            detail,
        )
        if game.favorite:
            painter.setFont(title_font)
            painter.setPen(QColor(map_hex("#ffd24a")))
            painter.drawText(
                QRect(right - 24, int(body.top()), 24, int(body.height())),
                Qt.AlignmentFlag.AlignCenter,
                "★",
            )


class CommandPalette(QDialog):
    """Ctrl+K: type to jump to a game, a page, a setting, a theme or an action."""

    def __init__(self, entries: list, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Search everything")
        self.setModal(True)
        self.resize(560, 460)
        self._entries = entries
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        self.box = QLineEdit()
        self.box.setPlaceholderText("Type a game, page, setting, theme or action…")
        self.box.textChanged.connect(self._filter)
        self.box.returnPressed.connect(self._run_current)
        layout.addWidget(self.box)
        self.results = QListWidget()
        self.results.itemActivated.connect(lambda _item: self._run_current())
        self.results.itemClicked.connect(lambda _item: self._run_current())
        layout.addWidget(self.results, 1)
        layout.addWidget(muted_label("Enter opens it  ·  Up / Down to move  ·  Esc closes"))
        self.chosen = None
        self._filter("")
        self.box.setFocus()

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        self.results.clear()
        shown = 0
        for label, kind, callback in self._entries:
            haystack = f"{label} {kind}".lower()
            if all(word in haystack for word in words):
                item = QListWidgetItem(f"{label}   —   {kind}")
                item.setData(Qt.ItemDataRole.UserRole, callback)
                self.results.addItem(item)
                shown += 1
                if shown >= 60:
                    break
        if shown:
            self.results.setCurrentRow(0)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            row = self.results.currentRow() + (1 if key == Qt.Key.Key_Down else -1)
            self.results.setCurrentRow(max(0, min(self.results.count() - 1, row)))
            return
        super().keyPressEvent(event)

    def _run_current(self) -> None:
        item = self.results.currentItem()
        if item is None:
            return
        self.chosen = item.data(Qt.ItemDataRole.UserRole)
        self.accept()


PLAYER_COLORS = ("#19c3e6", "#ff5a5f", "#3ddc84", "#ffb83d", "#b18cff", "#ff8fd0", "#9be15d", "#7aa2ff")


class PadCard(QPushButton):
    """One player slot, like the Switch controllers screen: a drawn controller whose
    buttons light up as you press them, the player lights, and the controller's name."""

    def __init__(self, slot: int, info: dict | None, controller) -> None:
        super().__init__()
        self.slot = slot
        self.info = info
        self.controller = controller
        self.key = info["key"] if info else None
        self.waiting = False  # "Change order": waiting for a press on this controller
        self.assigned: int | None = None  # "Change order": the player number it just got
        self._live: dict | None = None
        self._sig = None
        self.setFixedSize(300, 224)
        self.setCursor(Qt.CursorShape.PointingHandCursor if info else Qt.CursorShape.ArrowCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if info else Qt.FocusPolicy.NoFocus)
        self.setToolTip("Select to make this controller vibrate" if info else "")

    def refresh(self) -> None:
        live = self.controller.pad_live(self.key) if self.key else None
        sig = None
        if live is not None:
            sig = (
                frozenset(live["buttons"]),
                round(live["lx"], 1), round(live["ly"], 1),
                round(live["rx"], 1), round(live["ry"], 1),
            )
        if sig != self._sig:
            self._sig = sig
            self._live = live
            self.update()

    def set_order_state(self, waiting: bool, assigned: int | None) -> None:
        self.waiting, self.assigned = waiting, assigned
        self.update()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        connected = self.info is not None
        player = (self.info or {}).get("player", self.slot)
        if self.assigned is not None:
            player = self.assigned
        color = QColor(PLAYER_COLORS[(player - 1) % len(PLAYER_COLORS)])
        lit_card = self.hasFocus() or (self.underMouse() and connected)
        card = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        painter.setBrush(QColor(255, 255, 255, 30 if lit_card else 15))
        if self.waiting and self.assigned is None:
            painter.setPen(QPen(accent_color(255), 2.5))
        elif lit_card:
            painter.setPen(QPen(accent_color(220), 2))
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
        painter.drawRoundedRect(card, 18, 18)

        cx, cy = self.width() / 2, 84.0
        live = self._live or {"buttons": set(), "lx": 0, "ly": 0, "rx": 0, "ry": 0}
        pressed = live["buttons"] if connected else set()

        def lit(*names: str) -> bool:
            return any(name in pressed for name in names)

        body = QColor(color if connected else QColor(255, 255, 255))
        body.setAlpha(215 if connected else 40)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(body)
        painter.drawRoundedRect(QRectF(cx - 92, cy - 34, 184, 72), 34, 34)
        painter.drawEllipse(QRectF(cx - 104, cy + 2, 54, 66))
        painter.drawEllipse(QRectF(cx + 50, cy + 2, 54, 66))
        dark = QColor(0, 0, 0, 120 if connected else 50)
        glow = QColor(255, 255, 255, 245)

        def bar(x: float, y: float, w: float, h: float, on: bool) -> None:
            painter.setBrush(glow if on else body.darker(135))
            painter.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)

        bar(cx - 82, cy - 44, 46, 9, lit("leftshoulder"))
        bar(cx + 36, cy - 44, 46, 9, lit("rightshoulder"))
        bar(cx - 76, cy - 55, 34, 8, lit("lefttrigger"))
        bar(cx + 42, cy - 55, 34, 8, lit("righttrigger"))

        def stick(x: float, y: float, dx: float, dy: float, down: bool) -> None:
            painter.setBrush(dark)
            painter.drawEllipse(QPointF(x, y), 15, 15)
            painter.setBrush(glow if down else QColor(255, 255, 255, 120 if connected else 40))
            painter.drawEllipse(QPointF(x + dx * 8, y + dy * 8), 9, 9)

        stick(cx - 56, cy - 8, live["lx"], live["ly"], lit("leftstick"))
        stick(cx + 30, cy + 24, live["rx"], live["ry"], lit("rightstick"))
        for name, ox, oy in (("dpup", 0, -11), ("dpdown", 0, 11), ("dpleft", -11, 0), ("dpright", 11, 0)):
            painter.setBrush(glow if lit(name) else dark)
            painter.drawRoundedRect(QRectF(cx - 28 + ox - 5, cy + 24 + oy - 5, 10, 10), 3, 3)
        for name, ox, oy in (("a", 0, 12), ("b", 12, 0), ("x", -12, 0), ("y", 0, -12)):
            painter.setBrush(glow if lit(name) else dark)
            painter.drawEllipse(QPointF(cx + 56 + ox, cy - 8 + oy), 6.5, 6.5)
        for name, x in (("back", cx - 14), ("start", cx + 14)):
            painter.setBrush(glow if lit(name) else dark)
            painter.drawEllipse(QPointF(x, cy - 10), 3.6, 3.6)
        painter.setBrush(glow if lit("guide") else dark)
        painter.drawEllipse(QPointF(cx, cy + 6), 4.6, 4.6)

        base = self.font()
        title_font = QFont(base)
        title_font.setPixelSize(16)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(map_hex("#f4f7fb")))
        if connected:
            heading = f"Player {player}"
        else:
            heading = f"Slot {self.slot}"
        painter.drawText(
            QRect(14, 140, self.width() - 28, 22),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
            heading,
        )
        small = QFont(base)
        small.setPixelSize(12)
        painter.setFont(small)
        painter.setPen(QColor(map_hex("#8e99ab")))
        if self.waiting and self.assigned is None:
            line = "Press any button on this controller"
        elif connected:
            line = QFontMetrics(small).elidedText(
                self.info["name"], Qt.TextElideMode.ElideRight, self.width() - 40
            )
        else:
            line = "No controller connected"
        painter.drawText(
            QRect(14, 162, self.width() - 28, 18),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
            line,
        )
        extra = ""
        if connected:
            power = self.info.get("power", "unknown")
            extra = {
                "full": "Battery full", "max": "Battery full", "medium": "Battery medium",
                "low": "Battery low", "empty": "Battery empty", "wired": "Wired",
            }.get(power, "")
            if not self.info.get("mapped", True):
                extra = (extra + "  ·  " if extra else "") + "generic mapping"
        if extra:
            painter.drawText(
                QRect(14, 178, self.width() - 28, 16),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignHCenter,
                extra,
            )
        for index in range(4):  # the four player lights
            on = connected and index + 1 == player
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color if on else QColor(255, 255, 255, 40))
            painter.drawRoundedRect(QRectF(self.width() / 2 - 38 + index * 20, 202, 14, 6), 3, 3)


class CoverArt(QWidget):
    def __init__(
        self, title: str, platform: str, artwork_path: str | None = None
    ) -> None:
        super().__init__()
        self.title = title
        self.platform = platform or "LIBRARY"
        self.artwork_path = artwork_path
        self._source = QPixmap(artwork_path) if artwork_path else QPixmap()
        self.setMinimumSize(150, 178)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        bounds = self.rect()
        if bounds.isEmpty():
            return
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(bounds), 20, 20)
        painter.setClipPath(clip)
        if not self._source.isNull():
            draw_cover(painter, self._source, bounds)
        else:
            draw_placeholder(painter, bounds, self.title)
            font = QFont(painter.font())
            font.setPixelSize(14)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor(map_hex("#ffffff")))
            painter.drawText(
                bounds.adjusted(16, 16, -16, -16),
                Qt.AlignmentFlag.AlignBottom
                | Qt.AlignmentFlag.AlignLeft
                | Qt.TextFlag.TextWordWrap,
                f"{self.platform}\n{self.title}",
            )
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 30), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(bounds).adjusted(0.5, 0.5, -0.5, -0.5), 20, 20)


class GameBackdrop(QWidget):
    """Wide rounded banner used on the detail page and as the Home hero."""

    def __init__(
        self,
        artwork_path: str | None = None,
        *,
        min_height: int = 190,
        max_height: int = 270,
    ) -> None:
        super().__init__()
        self._source = QPixmap(artwork_path) if artwork_path else QPixmap()
        self.setMinimumHeight(min_height)
        self.setMaximumHeight(max_height)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        bounds = self.rect()
        if bounds.isEmpty():
            return
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(bounds), 24, 24)
        painter.setClipPath(clip)
        if not self._source.isNull():
            draw_cover(painter, self._source, bounds)
        else:
            base = QLinearGradient(QPointF(bounds.topLeft()), QPointF(bounds.bottomRight()))
            base.setColorAt(0, QColor(map_hex("#12351f")))
            base.setColorAt(0.6, QColor(map_hex("#10263a")))
            base.setColorAt(1, QColor(map_hex("#1a1a3d")))
            painter.fillRect(bounds, base)
            glow = QRadialGradient(QPointF(bounds.width() * 0.85, 0), bounds.width() * 0.5)
            glow.setColorAt(0, accent_color(70))
            glow.setColorAt(1, accent_color(0))
            painter.fillRect(bounds, glow)
        side = QLinearGradient(QPointF(bounds.topLeft()), QPointF(bounds.topRight()))
        side.setColorAt(0, QColor(6, 10, 15, 235))
        side.setColorAt(0.55, QColor(6, 10, 15, 140))
        side.setColorAt(1, QColor(6, 10, 15, 40))
        painter.fillRect(bounds, side)
        fade = QLinearGradient(QPointF(bounds.topLeft()), QPointF(bounds.bottomLeft()))
        fade.setColorAt(0.5, QColor(6, 10, 15, 0))
        fade.setColorAt(1, QColor(6, 10, 15, 190))
        painter.fillRect(bounds, fade)
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(bounds).adjusted(0.5, 0.5, -0.5, -0.5), 24, 24)


class FileExplorerDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        *,
        mode: str,
        title: str,
        initial_path: str | None = None,
    ) -> None:
        super().__init__(parent)
        if mode not in {"files", "directory"}:
            raise ValueError(f"Unsupported file explorer mode: {mode}")
        self.mode = mode
        self.selected_paths: list[str] = []
        self.setWindowTitle(title)
        self.resize(900, 650)
        self.setMinimumSize(640, 450)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        location = QHBoxLayout()
        self.drive_picker = QComboBox()
        self.drive_picker.addItem("Drives", "")
        for drive in QDir.drives():
            path = drive.filePath()
            self.drive_picker.addItem(path, path)
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Current folder")
        go = QPushButton("Go")
        up = QPushButton("↑  Up")
        location.addWidget(self.drive_picker)
        location.addWidget(self.path_edit, 1)
        location.addWidget(go)
        location.addWidget(up)
        layout.addLayout(location)

        self.model = QFileSystemModel(self)
        self.model.setFilter(
            QDir.Filter.AllEntries | QDir.Filter.NoDotAndDotDot | QDir.Filter.Drives
        )
        self.tree = QTreeView()
        self.tree.setModel(self.model)
        self.tree.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tree.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection
            if mode == "files"
            else QAbstractItemView.SelectionMode.SingleSelection
        )
        self.tree.setAlternatingRowColors(True)
        for column in range(1, self.model.columnCount()):
            self.tree.hideColumn(column)
        layout.addWidget(self.tree, 1)
        self.status = muted_label()
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        self.choose_button = QPushButton(
            "Import selected files" if mode == "files" else "Choose this folder"
        )
        self.choose_button.setProperty("primary", True)
        cancel = QPushButton("Cancel")
        actions.addStretch(1)
        actions.addWidget(cancel)
        actions.addWidget(self.choose_button)
        layout.addLayout(actions)

        start = Path(initial_path).expanduser() if initial_path else Path.home()
        if start.is_file():
            start = start.parent
        if not start.is_dir():
            start = Path.home()
        self.navigate(str(start))
        go.clicked.connect(lambda: self.navigate(self.path_edit.text()))
        self.path_edit.returnPressed.connect(lambda: self.navigate(self.path_edit.text()))
        up.clicked.connect(self.navigate_up)
        self.drive_picker.currentIndexChanged.connect(self._drive_changed)
        self.tree.doubleClicked.connect(self._activate_index)
        self.tree.clicked.connect(lambda _index: self._update_status())
        self.choose_button.clicked.connect(self._choose)
        cancel.clicked.connect(self.reject)

    def _drive_changed(self, index: int) -> None:
        path = self.drive_picker.itemData(index)
        if path:
            self.navigate(path)

    def navigate(self, path: str) -> None:
        target = Path(path).expanduser()
        if not target.is_dir():
            self.status.setText(f"Folder not found: {target}")
            return
        normalized = str(target.resolve())
        self.path_edit.setText(normalized)
        self.model.setRootPath(normalized)
        self.tree.setRootIndex(self.model.index(normalized))
        self.tree.setFocus(Qt.FocusReason.OtherFocusReason)
        drive = normalized[:3] if len(normalized) >= 3 and normalized[1:3] == ":\\" else ""
        index = self.drive_picker.findData(drive)
        if index >= 0:
            self.drive_picker.blockSignals(True)
            self.drive_picker.setCurrentIndex(index)
            self.drive_picker.blockSignals(False)
        self._update_status()

    def navigate_up(self) -> None:
        current = Path(self.path_edit.text())
        parent = current.parent
        if parent == current:
            self.status.setText("Already at the top of this drive.")
        else:
            self.navigate(str(parent))

    def _update_status(self) -> None:
        if self.mode == "files":
            selected = [
                Path(self.model.filePath(index))
                for index in self.tree.selectionModel().selectedRows(0)
                if Path(self.model.filePath(index)).is_file()
            ]
            self.status.setText(
                f"{len(selected)} file(s) selected" if selected else "Select files or open a folder."
            )
        else:
            self.status.setText(f"Choose the current folder: {self.path_edit.text()}")

    def _activate_index(self, index) -> None:
        path = Path(self.model.filePath(index))
        if path.is_dir():
            self.navigate(str(path))
        elif self.mode == "files":
            self._choose()

    def controller_activate(self) -> None:
        index = self.tree.currentIndex()
        if not index.isValid():
            return
        path = Path(self.model.filePath(index))
        if path.is_dir():
            self.navigate(str(path))
        elif self.mode == "files":
            selection = self.tree.selectionModel()
            selection.select(
                index,
                QItemSelectionModel.SelectionFlag.Select
                | QItemSelectionModel.SelectionFlag.Rows,
            )
            self._update_status()

    def controller_back(self) -> None:
        current = Path(self.path_edit.text())
        if current.parent != current:
            self.navigate_up()
        else:
            self.reject()

    def _choose(self) -> None:
        current = Path(self.path_edit.text())
        if self.mode == "directory":
            selected = self.tree.selectionModel().selectedRows(0)
            candidate = Path(self.model.filePath(selected[0])) if selected else current
            if not candidate.is_dir():
                self.status.setText("Choose a folder.")
                return
            self.selected_paths = [str(candidate.resolve())]
        else:
            selected = self.tree.selectionModel().selectedRows(0)
            self.selected_paths = [
                str(Path(self.model.filePath(index)).resolve())
                for index in selected
                if Path(self.model.filePath(index)).is_file()
            ]
            if not self.selected_paths:
                self.status.setText("Select one or more files to import.")
                return
        self.accept()


class ControllerKeyboardDialog(QDialog):
    """On-screen keyboard for controller and touch use: letters, symbols, cursor keys."""

    LETTERS = ("1234567890", "qwertyuiop", "asdfghjkl@", "zxcvbnm.,_")
    SYMBOLS = ("!@#$%^&*()", "-_=+[]{};:", "'\"<>/?\\|~`", ".,;:()-_@#")

    def __init__(self, target: QLineEdit, parent: QWidget) -> None:
        super().__init__(parent)
        self.target = target
        self.setWindowTitle("Keyboard")
        self.resize(820, 480)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)
        self._hidden = target.echoMode() != QLineEdit.EchoMode.Normal
        self._real = target.text()
        self.preview = QLineEdit()
        self.preview.setReadOnly(True)
        if target.placeholderText():
            self.preview.setPlaceholderText(target.placeholderText())
        layout.addWidget(self.preview)
        show_row = QHBoxLayout()
        self.reveal = QPushButton("Show text")
        self.reveal.setCheckable(True)
        self.reveal.clicked.connect(self._refresh)
        if self._hidden:
            show_row.addWidget(self.reveal)
        show_row.addStretch(1)
        layout.addLayout(show_row)
        self.key_grid = QGridLayout()
        self.key_grid.setSpacing(8)
        layout.addLayout(self.key_grid)
        self._cursor = len(self._real)
        self._symbols = False
        self._shift = not self._real
        self.first_key_button: QPushButton | None = None
        self._letter_buttons: list[tuple[QPushButton, str]] = []
        self._build_keys()
        actions = QHBoxLayout()
        self.shift_button = QPushButton("Shift")
        self.shift_button.setCheckable(True)
        self.shift_button.clicked.connect(lambda: self._set_shift(not self._shift))
        actions.addWidget(self.shift_button)
        self.mode_button = QPushButton("123 / #+=")
        self.mode_button.clicked.connect(self._toggle_symbols)
        actions.addWidget(self.mode_button)
        for label, callback in (
            ("<", lambda: self._move(-1)),
            (">", lambda: self._move(1)),
            ("Space", lambda: self._type(" ")),
            ("Backspace", self._backspace),
            ("Clear", self._clear),
            ("Cancel", self.reject),
            ("Done", self._finish),
        ):
            button = QPushButton(label)
            if label in ("<", ">"):
                button.setMaximumWidth(56)
            if label == "Done":
                button.setProperty("primary", True)
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)
        self._set_shift(self._shift)
        self._refresh()
        if self.first_key_button is not None:
            QTimer.singleShot(0, self.first_key_button.setFocus)

    def _build_keys(self) -> None:
        while self.key_grid.count():
            item = self.key_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self._letter_buttons = []
        self.first_key_button = None
        rows = self.SYMBOLS if self._symbols else self.LETTERS
        for row_index, keys in enumerate(rows):
            for column, key in enumerate(keys):
                button = QPushButton(key)
                button.setMinimumSize(52, 46)
                button.clicked.connect(lambda checked=False, text=key: self._press(text))
                self.key_grid.addWidget(button, row_index, column)
                if key.isalpha():
                    self._letter_buttons.append((button, key))
                if self.first_key_button is None:
                    self.first_key_button = button
        for button, key in self._letter_buttons:
            button.setText(key.upper() if self._shift else key)

    def _toggle_symbols(self) -> None:
        self._symbols = not self._symbols
        self.mode_button.setText("ABC" if self._symbols else "123 / #+=")
        self._build_keys()
        if self.first_key_button is not None:
            self.first_key_button.setFocus()

    def _refresh(self) -> None:
        shown = self._real if (not self._hidden or self.reveal.isChecked()) else "\u2022" * len(self._real)
        self.preview.setText(shown)
        self.preview.setCursorPosition(self._cursor)

    def _set_shift(self, on: bool) -> None:
        self._shift = on
        self.shift_button.setChecked(on)
        for button, key in self._letter_buttons:
            button.setText(key.upper() if on else key)

    def _press(self, key: str) -> None:
        if key.isalpha() and self._shift:
            self._type(key.upper())
            self._set_shift(False)
        else:
            self._type(key)

    def _type(self, text: str) -> None:
        self._real = self._real[: self._cursor] + text + self._real[self._cursor :]
        self._cursor += len(text)
        self._refresh()

    def _backspace(self) -> None:
        if self._cursor:
            self._real = self._real[: self._cursor - 1] + self._real[self._cursor :]
            self._cursor -= 1
            self._refresh()

    def _move(self, step: int) -> None:
        self._cursor = max(0, min(len(self._real), self._cursor + step))
        self._refresh()

    def _clear(self) -> None:
        self._real = ""
        self._cursor = 0
        self._refresh()

    def controller_back(self) -> None:
        self._backspace()

    def _finish(self) -> None:
        self.target.setText(self._real)
        self.accept()


class DayBars(QWidget):
    """A small bar chart: one bar per day."""

    def __init__(self, values: list[int], labels: list[str]) -> None:
        super().__init__()
        self.values = values
        self.labels = labels
        self.setMinimumHeight(150)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        top = max(self.values) if self.values and max(self.values) else 1
        slot = width / max(1, len(self.values))
        bar = max(6.0, slot * 0.58)
        accent = QColor(map_hex("#52dc3a"))
        muted = QColor(map_hex("#b7c2d3"))
        for i, value in enumerate(self.values):
            x = i * slot + (slot - bar) / 2
            bar_height = (height - 34) * value / top
            rect = QRectF(x, height - 22 - bar_height, bar, max(3.0, bar_height))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(accent if value else QColor(muted.red(), muted.green(), muted.blue(), 60))
            painter.drawRoundedRect(rect, 4, 4)
            painter.setPen(muted)
            painter.drawText(QRectF(i * slot, height - 18, slot, 16), Qt.AlignmentFlag.AlignCenter, self.labels[i])
            if value:
                minutes = round(value / 60)
                text = f"{minutes}m" if minutes < 60 else f"{minutes / 60:.1f}h"
                painter.drawText(QRectF(i * slot - 6, rect.top() - 16, slot + 12, 14), Qt.AlignmentFlag.AlignCenter, text)
        painter.end()


class ScreenshotViewer(QDialog):
    def __init__(self, images: list, index: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.images = images
        self.index = index
        self.setWindowTitle("Screenshot")
        self.resize(1000, 640)
        layout = QVBoxLayout(self)
        self.picture = QLabel()
        self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.picture.setMinimumSize(400, 300)
        layout.addWidget(self.picture, 1)
        self.caption = muted_label("")
        layout.addWidget(self.caption)
        row = QHBoxLayout()
        previous = QPushButton("Previous")
        previous.clicked.connect(lambda: self._step(-1))
        following = QPushButton("Next")
        following.clicked.connect(lambda: self._step(1))
        close = QPushButton("Close")
        close.setProperty("primary", True)
        close.clicked.connect(self.accept)
        for button in (previous, following, close):
            row.addWidget(button)
        layout.addLayout(row)
        following.setFocus()
        self._show()

    def _step(self, delta: int) -> None:
        self.index = (self.index + delta) % len(self.images)
        self._show()

    def _show(self) -> None:
        path = self.images[self.index]
        pixmap = QPixmap(str(path))
        if not pixmap.isNull():
            pixmap = pixmap.scaled(
                self.picture.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
        self.picture.setPixmap(pixmap)
        self.caption.setText(f"{self.index + 1} / {len(self.images)}   {path.name}")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._show()


class GameTile(QPushButton):
    """Console-style cover card: full-bleed art, glow ring and pop on focus."""

    WIDTH = 216
    HEIGHT = 296
    INSET = 14  # resting inset; shrinks on focus so the card "pops" forward
    SCALE = 1.0  # Appearance > Tile size (0.8 small, 1.0 medium, 1.2 large)

    @classmethod
    def cell_width(cls) -> int:
        return round(cls.WIDTH * cls.SCALE)

    def __init__(self, game: Game, open_game) -> None:
        super().__init__()
        self.game = game
        self._source = QPixmap(game.artwork_path) if game.artwork_path else QPixmap()
        self._pop = 0.0
        self.setProperty("tile", True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedSize(round(self.WIDTH * self.SCALE), round(self.HEIGHT * self.SCALE))
        self.setToolTip(game.title)
        self.clicked.connect(lambda: open_game(game.id))
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda _pos: _open_menu_for(self))
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._set_pop)

    def _set_pop(self, value) -> None:
        self._pop = float(value)
        self.update()

    def _animate(self) -> None:
        target = 1.0 if (self.hasFocus() or self.underMouse()) else 0.0
        self._anim.stop()
        self._anim.setStartValue(self._pop)
        self._anim.setEndValue(target)
        self._anim.start()

    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        self._animate()

    def focusOutEvent(self, event) -> None:
        super().focusOutEvent(event)
        self._animate()

    def enterEvent(self, event) -> None:
        super().enterEvent(event)
        self._animate()

    def leaveEvent(self, event) -> None:
        super().leaveEvent(event)
        self._animate()

    def paintEvent(self, event) -> None:
        del event
        game = self.game
        pop = self._pop
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        inset = round(self.INSET - 9 * pop)
        art = self.rect().adjusted(inset, inset, -inset, -inset)
        art_f = QRectF(art)
        radius = 20.0

        # soft glow rings (Xbox-style focus bloom)
        if pop > 0.01:
            for step in range(1, 5):
                alpha = int(55 * pop * (1 - step / 5))
                painter.setPen(QPen(accent_color(alpha), 2))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(art_f.adjusted(-step * 2, -step * 2, step * 2, step * 2), radius + step * 2, radius + step * 2)

        clip = QPainterPath()
        clip.addRoundedRect(art_f, radius, radius)
        painter.setClipPath(clip)
        if not self._source.isNull():
            draw_cover(painter, self._source, art)
        else:
            draw_placeholder(painter, art, game.title)

        shade = QLinearGradient(0, art.top() + art.height() * 0.45, 0, art.bottom())
        shade.setColorAt(0, QColor(5, 8, 12, 0))
        shade.setColorAt(1, QColor(5, 8, 12, 238))
        painter.fillRect(art, shade)

        # platform pill
        badge_text = (game.platform or ("APP" if game.kind == "executable" else "GAME")).upper()
        badge_font = QFont(self.font())
        badge_font.setPixelSize(10)
        badge_font.setBold(True)
        badge_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.0)
        painter.setFont(badge_font)
        badge_width = min(art.width() - 60, QFontMetrics(badge_font).horizontalAdvance(badge_text) + 18)
        badge = QRectF(art.left() + 10, art.top() + 10, badge_width, 22)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 150))
        painter.drawRoundedRect(badge, 11, 11)
        painter.setPen(QColor(map_hex("#e8eef8")))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, badge_text)

        if game.favorite:
            star = QRectF(art.right() - 32, art.top() + 10, 22, 22)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, 150))
            painter.drawEllipse(star)
            painter.setPen(QColor(map_hex("#ffd24a")))
            painter.drawText(star, Qt.AlignmentFlag.AlignCenter, "★")

        # title + stats
        title_font = QFont(self.font())
        title_font.setPixelSize(16)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(map_hex("#ffffff")))
        title_rect = QRect(art.left() + 14, art.bottom() - 62, art.width() - 28, 24)
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(title_font).elidedText(game.title, Qt.TextElideMode.ElideRight, title_rect.width()),
        )
        stat_font = QFont(self.font())
        stat_font.setPixelSize(12)
        painter.setFont(stat_font)
        painter.setPen(QColor(map_hex("#b7c2d3")))
        stats = (
            f"{play_time(game.total_play_seconds)} played"
            if game.total_play_seconds > 0
            else "Not played yet"
        )
        stat_rect = QRect(art.left() + 14, art.bottom() - 38, art.width() - 28, 20)
        painter.drawText(
            stat_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(stat_font).elidedText(stats, Qt.TextElideMode.ElideRight, stat_rect.width()),
        )

        # border / focus ring
        painter.setClipping(False)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if pop > 0.01:
            ring = accent_color(int(255 * pop))
            painter.setPen(QPen(ring, 3.5))
            painter.drawRoundedRect(art_f.adjusted(1.75, 1.75, -1.75, -1.75), radius, radius)
        else:
            painter.setPen(QPen(QColor(255, 255, 255, 28), 1))
            painter.drawRoundedRect(art_f.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)


class GameEditDialog(QWidget):
    """The edit-details form. It is a page inside the main window, not a pop-up."""

    saved = Signal()
    cancelled = Signal()

    def accept(self) -> None:
        self.saved.emit()

    def reject(self) -> None:
        self.cancelled.emit()

    def __init__(
        self,
        game: Game,
        profiles: list[EmulatorProfile],
        parent: QWidget | None = None,
        requires_steam: bool = False,
        options: dict | None = None,
        pads: list[dict] | None = None,
    ) -> None:
        super().__init__(parent)
        options = options or {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 14, 20)
        layout.setSpacing(8)
        back = QPushButton("\u2190  Back")
        back.setProperty("pill", True)
        back.clicked.connect(self.reject)
        layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        heading = QLabel("Edit details")
        set_style(heading, "font-size: 24px; font-weight: 800;")
        layout.addWidget(heading)
        self.title_edit = QLineEdit(game.title)
        self.description = QLineEdit(game.description)
        self.developer = QLineEdit(game.developer)
        self.publisher = QLineEdit(game.publisher)
        self.release_date = QLineEdit(game.release_date)
        self.artwork_path = QLineEdit(game.artwork_path or "")
        self.background_artwork_path = QLineEdit(game.background_artwork_path or "")
        artwork_row = QHBoxLayout()
        artwork_row.addWidget(self.artwork_path, 1)
        browse = QPushButton("Browse")
        browse.clicked.connect(lambda: self._browse_artwork(background=False))
        artwork_row.addWidget(browse)
        background_row = QHBoxLayout()
        background_row.addWidget(self.background_artwork_path, 1)
        background_browse = QPushButton("Browse")
        background_browse.clicked.connect(lambda: self._browse_artwork(background=True))
        background_row.addWidget(background_browse)
        self.profile = QComboBox()
        self.profile.addItem("No emulator / direct executable", None)
        for profile in profiles:
            self.profile.addItem(profile.name, profile.id)
        index = self.profile.findData(game.profile_id)
        self.profile.setCurrentIndex(max(0, index))
        self.favorite = QCheckBox("Favorite")
        self.favorite.setChecked(game.favorite)
        self.requires_steam = QCheckBox(
            "Needs Steam running (starts Steam hidden in the background when you play)"
        )
        self.requires_steam.setChecked(requires_steam)
        self.extra_args = QLineEdit(options.get("extra_arguments", ""))
        self.extra_args.setPlaceholderText("Added to the launch command, e.g. --fullscreen")
        self.fullscreen = QComboBox()
        for label, value in (("Follow the global setting", ""), ("Always full screen", "on"), ("Never full screen", "off")):
            self.fullscreen.addItem(label, value)
        self.fullscreen.setCurrentIndex(max(0, self.fullscreen.findData(options.get("fullscreen", ""))))
        self.pad_first = QComboBox()
        self.pad_first.addItem("Default player order", "")
        for pad in pads or []:
            self.pad_first.addItem(f"{pad['name']} (now player {pad['player']})", pad["key"])
        saved_pad = options.get("pad_first", "")
        if saved_pad and self.pad_first.findData(saved_pad) < 0:
            self.pad_first.addItem("Saved controller (not connected)", saved_pad)
        self.pad_first.setCurrentIndex(max(0, self.pad_first.findData(saved_pad)))
        self.status = QComboBox()
        for label, value in (("No status", ""), ("Playing", "playing"), ("Finished", "finished"), ("Dropped", "dropped")):
            self.status.addItem(label, value)
        self.status.setCurrentIndex(max(0, self.status.findData(options.get("status", ""))))
        self.save_path = QLineEdit(options.get("save_path", ""))
        self.save_path.setPlaceholderText("Folder with this game's saves (backed up before each launch)")
        self.tags = QLineEdit(options.get("tags", ""))
        self.tags.setPlaceholderText("Comma separated: co-op, finished, couch")
        self.notes = QPlainTextEdit(options.get("notes", ""))
        self.notes.setPlaceholderText("Your own notes: where you stopped, cheats, settings that work")
        self.notes.setFixedHeight(84)

        for label, field in (
            ("Title", self.title_edit),
            ("Description", self.description),
            ("Developer", self.developer),
            ("Publisher", self.publisher),
            ("Release date", self.release_date),
        ):
            layout.addWidget(eyebrow(label))
            layout.addWidget(field)
        layout.addWidget(eyebrow("Artwork path"))
        layout.addLayout(artwork_row)
        layout.addWidget(eyebrow("Background artwork path"))
        layout.addLayout(background_row)
        layout.addWidget(eyebrow("Emulator profile"))
        layout.addWidget(self.profile)
        layout.addWidget(self.favorite)
        layout.addWidget(self.requires_steam)
        layout.addWidget(eyebrow("Extra launch arguments"))
        layout.addWidget(self.extra_args)
        layout.addWidget(eyebrow("Full screen"))
        layout.addWidget(self.fullscreen)
        layout.addWidget(eyebrow("Progress"))
        layout.addWidget(self.status)
        layout.addWidget(eyebrow("Save folder"))
        layout.addWidget(self.save_path)
        layout.addWidget(eyebrow("Player 1 controller for this game"))
        layout.addWidget(self.pad_first)
        layout.addWidget(eyebrow("Tags"))
        layout.addWidget(self.tags)
        layout.addWidget(eyebrow("Notes"))
        layout.addWidget(self.notes)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save details")
        save.setProperty("primary", True)
        save.clicked.connect(self.accept)
        actions.addWidget(cancel)
        actions.addWidget(save)
        layout.addSpacing(6)
        layout.addLayout(actions)

    def _browse_artwork(self, *, background: bool) -> None:
        target = self.background_artwork_path if background else self.artwork_path
        dialog = FileExplorerDialog(
            self,
            mode="files",
            title="Choose background artwork" if background else "Choose cover artwork",
            initial_path=target.text().strip() or None,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            target.setText(dialog.selected_paths[0])


class AuthTask(QObject):
    """Runs one blocking account call on a background thread so the window never freezes.

    The result comes back on the UI thread through ``done(tag, result, error)``.
    """

    done = Signal(object, object, object)

    def __init__(self, func, parent: QObject, tag: object = None) -> None:
        super().__init__(parent)
        self._func = func
        self.tag = tag

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        result = error = None
        try:
            result = self._func()
        except (AuthError, WifiError) as caught:
            error = caught
        except Exception as caught:  # never let a worker thread die silently
            error = AuthError(f"Unexpected error: {caught}")
        try:
            self.done.emit(self.tag, result, error)
        except RuntimeError:
            pass  # the window was closed while the request was running


class AccountFormDialog(QDialog):
    """Sign in to, or create, a Supabase account."""

    def __init__(self, auth: SupabaseAuth, *, create: bool, email: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.auth = auth
        self.create = create
        self.session = None
        self.notice = ""
        self._closed = False
        self.setWindowTitle("Create account" if create else "Sign in")
        self.setModal(True)
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(10)
        layout.addWidget(eyebrow("ACCOUNT"))
        heading = QLabel("Create a new account" if create else "Sign in to an account")
        set_style(heading, "font-size: 22px; font-weight: 800;")
        layout.addWidget(heading)
        layout.addWidget(
            muted_label(
                "Select a field to type. Your password is sent securely and is never saved."
            )
        )
        self.email = QLineEdit(email)
        self.email.setPlaceholderText("Email")
        layout.addWidget(self.email)
        self.username = QLineEdit()
        self.username.setPlaceholderText("Display name (optional)")
        self.username.setVisible(create)
        layout.addWidget(self.username)
        self.password = QLineEdit()
        self.password.setPlaceholderText("Password (6+ characters)")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.password)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        set_style(self.status, "color: #ff7a7a; font-weight: 600;")
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        self.submit_button = QPushButton("Create account" if create else "Sign in")
        self.submit_button.setProperty("primary", True)
        self.submit_button.clicked.connect(self._submit)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)
        if not create:
            forgot = QPushButton("Forgot password?")
            forgot.setFlat(True)
            forgot.clicked.connect(self._forgot_password)
            layout.addWidget(forgot, 0, Qt.AlignmentFlag.AlignLeft)
        for field in (self.email, self.username, self.password):
            field.returnPressed.connect(self._submit)
        QTimer.singleShot(0, (self.password if email else self.email).setFocus)

    def _forgot_password(self) -> None:
        dialog = PasswordResetDialog(self.auth, email=self.email.text().strip(), parent=self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.session is not None:
            self.session = dialog.session
            self.accept()

    def _set_busy(self, busy: bool) -> None:
        for widget in (self.email, self.username, self.password, self.submit_button):
            widget.setEnabled(not busy)
        if busy:
            set_style(self.status, "color: #9aa6ba; font-weight: 600;")
            self.status.setText("Creating your account…" if self.create else "Signing in…")

    def _submit(self) -> None:
        if not self.submit_button.isEnabled():
            return
        email = self.email.text().strip()
        password = self.password.text()
        username = self.username.text().strip()
        set_style(self.status, "color: #ff7a7a; font-weight: 600;")
        self.status.setText("")
        self._set_busy(True)
        if self.create:
            call = lambda: self.auth.sign_up(email, password, username)
        else:
            call = lambda: self.auth.sign_in(email, password)
        task = AuthTask(call, self)
        task.done.connect(self._finished)
        task.start()

    def _finished(self, _tag, result, error) -> None:
        if self._closed:
            return
        self._set_busy(False)
        set_style(self.status, "color: #ff7a7a; font-weight: 600;")
        if error is not None:
            self.status.setText(str(error))
            self.password.setFocus()
            return
        if result is None:
            self.notice = (
                "Account created. Open the confirmation email we sent you, then come back "
                "and sign in."
            )
        self.session = result
        self.accept()

    def done(self, code: int) -> None:
        self._closed = True
        super().done(code)


class PasswordResetDialog(QDialog):
    """Forgot password: email a one-time code, then set a new password with it."""

    def __init__(self, auth: SupabaseAuth, *, email: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.auth = auth
        self.session = None
        self._code_sent = False
        self._closed = False
        self.setWindowTitle("Reset password")
        self.setModal(True)
        self.setMinimumWidth(520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 22)
        layout.setSpacing(10)
        layout.addWidget(eyebrow("ACCOUNT"))
        heading = QLabel("Reset your password")
        set_style(heading, "font-size: 22px; font-weight: 800;")
        layout.addWidget(heading)
        self.intro = muted_label(
            "Enter your account email and we'll send you a one-time code."
        )
        self.intro.setWordWrap(True)
        layout.addWidget(self.intro)
        self.email = QLineEdit(email)
        self.email.setPlaceholderText("Email")
        layout.addWidget(self.email)
        self.code = QLineEdit()
        self.code.setPlaceholderText("Code or link from the email")
        self.password = QLineEdit()
        self.password.setPlaceholderText("New password (6+ characters)")
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        for field in (self.code, self.password):
            field.setVisible(False)
            layout.addWidget(field)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.resend_button = QPushButton("Send a new code")
        self.resend_button.setVisible(False)
        self.resend_button.clicked.connect(self._send_code)
        buttons.addWidget(self.resend_button)
        buttons.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        self.submit_button = QPushButton("Send code")
        self.submit_button.setProperty("primary", True)
        self.submit_button.clicked.connect(self._submit)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)
        for field in (self.email, self.code, self.password):
            field.returnPressed.connect(self._submit)
        QTimer.singleShot(0, self.email.setFocus)

    def _say(self, text: str, *, error: bool = False) -> None:
        color = "#ff7a7a" if error else "#9aa6ba"
        set_style(self.status, f"color: {color}; font-weight: 600;")
        self.status.setText(text)

    def _set_busy(self, busy: bool) -> None:
        for widget in (
            self.email, self.code, self.password, self.submit_button, self.resend_button
        ):
            widget.setEnabled(not busy)

    def _submit(self) -> None:
        if not self.submit_button.isEnabled():
            return
        if self._code_sent:
            self._reset()
        else:
            self._send_code()

    def _send_code(self) -> None:
        if not self.submit_button.isEnabled():
            return
        email = self.email.text().strip()
        self._say("Sending the code…")
        self._set_busy(True)
        task = AuthTask(lambda: self.auth.request_password_reset(email), self, tag="send")
        task.done.connect(self._finished)
        task.start()

    def _reset(self) -> None:
        email = self.email.text().strip()
        code = self.code.text()
        password = self.password.text()
        self._say("Resetting your password…")
        self._set_busy(True)
        task = AuthTask(
            lambda: self.auth.reset_password(email, code, password), self, tag="reset"
        )
        task.done.connect(self._finished)
        task.start()

    def _finished(self, tag, result, error) -> None:
        if self._closed:
            return
        self._set_busy(False)
        if error is not None:
            self._say(str(error), error=True)
            return
        if tag == "send":
            self._code_sent = True
            self.email.setReadOnly(True)
            self.intro.setText(
                "If that email has an account, a message is on its way (check spam too). "
                "Enter the code from it, or paste the whole link: right-click the link and "
                "choose Copy link address, and don't open it first. Then pick a new password."
            )
            self.code.setVisible(True)
            self.password.setVisible(True)
            self.resend_button.setVisible(True)
            self.submit_button.setText("Reset password")
            self._say("")
            self.code.setFocus()
            return
        self.session = result  # signed in with the new password
        self.accept()

    def done(self, code: int) -> None:
        self._closed = True
        super().done(code)


class GameMenuDialog(QDialog):
    """In-window "more info" card: open details, close, favorite or remove a game."""

    def __init__(
        self,
        game: Game,
        *,
        is_current: bool,
        paused: bool,
        show_details: bool,
        play_label: str | None,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self.action = ""
        self._confirm_remove = False
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("gameMenuCard")
        set_style(card, 
            "#gameMenuCard { background: #151c26; border: 2px solid #5ee23f;"
            " border-radius: 24px; }"
        )
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(6)
        layout.addWidget(eyebrow(game.platform or "More info"))
        title = QLabel(game.title)
        title.setWordWrap(True)
        set_style(title, "font-size: 22px; font-weight: 800;")
        layout.addWidget(title)
        status = "Paused" if paused else "Running now" if is_current else (
            f"{play_time(game.total_play_seconds)} played"
        )
        layout.addWidget(muted_label(status))
        layout.addSpacing(8)

        self.buttons: list[QPushButton] = []
        if play_label:
            self._add("play", play_label)
        if show_details:
            self._add("details", "ⓘ   Open details")
        self._add("edit", "Edit details")
        self._add("collection", "Add to collection")
        if is_current:
            self._add("close", "Close paused game" if paused else "Close game")
        self._add(
            "favorite",
            "Remove from favorites" if game.favorite else "Add to favorites",
        )
        self.remove_button = self._add("remove-ask", "Remove from library")
        self._add("cancel", "Back")
        for button in self.buttons:
            layout.addWidget(button)

    def _focus_first(self) -> None:
        self.buttons[0].setFocus(Qt.FocusReason.OtherFocusReason)

    def _add(self, action: str, text: str) -> QPushButton:
        button = QPushButton(text)
        button.setProperty("side", True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False, name=action: self._clicked(name))
        self.buttons.append(button)
        return button

    def _clicked(self, action: str) -> None:
        if action == "cancel":
            self.reject()
        elif action == "remove-ask":
            if not self._confirm_remove:
                self._confirm_remove = True
                self.remove_button.setText("Press again to confirm")
                set_style(self.remove_button, 
                    "QPushButton { background: rgba(255, 90, 90, 0.20);"
                    " border: 2px solid #ff5a5a; border-radius: 14px; padding: 13px 16px;"
                    " color: #ffffff; font-size: 15px; font-weight: 700; text-align: left; }"
                )
            else:
                self.action = "remove"
                self.accept()
        else:
            self.action = action
            self.accept()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.adjustSize()
        anchor = self.parentWidget().window().geometry() if self.parentWidget() else None
        if anchor is not None:
            self.move(anchor.center() - self.rect().center())
        self.raise_()
        self.activateWindow()
        QTimer.singleShot(50, self._focus_first)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_X and not event.modifiers() and not event.isAutoRepeat():
            self.reject()
            return
        super().keyPressEvent(event)

    def controller_back(self) -> None:
        self.reject()


ASSET_DIR = Path(__file__).resolve().parent


class _Assets:
    """Finds bundled pictures both when run from source and inside a PyInstaller build."""

    @staticmethod
    def folders() -> list[Path]:
        found = [ASSET_DIR]
        bundle = getattr(sys, "_MEIPASS", None)
        if bundle:
            root = Path(bundle)
            found += [root, root / ASSET_DIR.name, root / "assets"]
        exe = Path(sys.argv[0]).resolve().parent if sys.argv and sys.argv[0] else None
        if exe is not None:
            found.append(exe)
        return found

    def __truediv__(self, name: str) -> Path:
        for folder in self.folders():
            candidate = folder / name
            if candidate.is_file():
                return candidate
        return ASSET_DIR / name


ASSETS = _Assets()


class StartupScreen(QWidget):
    """The very first thing on screen. It appears before anything else is built and shows
    the looping loading animation; when the launcher is ready it can play the opening
    animation once and wait for a click (or any key / controller button), like a console's
    start screen, then fades away."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.waiting = False
        self._stage = "loading"
        self._frame = QPixmap()
        self._movie: QMovie | None = None
        self._text_alpha_clock = time.monotonic()
        self._closing = False
        self._fade: QPropertyAnimation | None = None
        screen = QApplication.primaryScreen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self._play("ultima_loading.gif")
        self._clock = QTimer(self)
        self._clock.timeout.connect(self.update)
        self._clock.start(40)
        self.show()
        self.raise_()
        QApplication.processEvents()

    def _play(self, name: str, on_finished=None) -> None:
        if self._movie is not None:
            self._movie.stop()
            self._movie.deleteLater()
            self._movie = None
        path = ASSETS / name
        if not path.is_file():
            self._frame = QPixmap()
            if on_finished is not None:
                QTimer.singleShot(0, on_finished)
            return
        movie = QMovie(str(path))
        movie.setCacheMode(QMovie.CacheMode.CacheAll)
        movie.frameChanged.connect(lambda _n: self._grab_frame())
        if on_finished is not None:
            movie.finished.connect(on_finished)
        self._movie = movie
        movie.start()
        self._grab_frame()

    def _grab_frame(self) -> None:
        if self._movie is not None:
            self._frame = self._movie.currentPixmap()
            self.update()

    def ready(self, show_opening: bool) -> None:
        """The launcher is built. Play the opening animation, or go straight in."""
        if not show_opening:
            self.finish()
            return
        self._stage = "opening"
        self._play("ultima_open.gif", on_finished=self._opening_done)
        QTimer.singleShot(2500, self._opening_done)  # in case the animation file is missing

    def _opening_done(self) -> None:
        if self._stage != "opening" or self._closing:
            return
        self._stage = "waiting"
        self.waiting = True
        self._text_alpha_clock = time.monotonic()
        QApplication.instance().installEventFilter(self)
        self.raise_()

    def activate(self) -> None:
        """A click, key or controller button: leave the start screen."""
        if self.waiting:
            self.finish()

    def eventFilter(self, obj, event) -> bool:
        if self.waiting and event.type() in (
            QEvent.Type.KeyPress,
            QEvent.Type.MouseButtonPress,
        ):
            self.activate()
            return True
        return False

    def mousePressEvent(self, event) -> None:
        del event
        self.activate()

    def keyPressEvent(self, event) -> None:
        del event
        self.activate()

    def finish(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.waiting = False
        try:
            QApplication.instance().removeEventFilter(self)
        except RuntimeError:
            pass
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setDuration(320)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.finished.connect(self._close_now)
        self._fade.start()

    def _close_now(self) -> None:
        self._clock.stop()
        if self._movie is not None:
            self._movie.stop()
        self.hide()
        self.deleteLater()

    def paintEvent(self, event) -> None:
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width, height = self.width(), self.height()
        backdrop = QLinearGradient(0, 0, 0, height)
        backdrop.setColorAt(0.0, QColor("#0b0f16"))
        backdrop.setColorAt(1.0, QColor("#171c29"))
        painter.fillRect(self.rect(), backdrop)
        glow = QRadialGradient(width / 2, height * 0.45, min(width, height) * 0.5)
        glow.setColorAt(0.0, QColor(150, 130, 255, 38))
        glow.setColorAt(1.0, QColor(150, 130, 255, 0))
        painter.fillRect(self.rect(), glow)
        if not self._frame.isNull():
            size = int(min(width, height) * 0.36)
            scaled = self._frame.scaled(
                size, size, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                int((width - scaled.width()) / 2),
                int(height * 0.44 - scaled.height() / 2),
                scaled,
            )
        font = QFont(self.font())
        font.setPixelSize(max(14, height // 42))
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.5)
        painter.setFont(font)
        box = QRect(0, int(height * 0.68), width, max(30, height // 14))
        if self._stage == "waiting":
            pulse = 0.55 + 0.45 * math.sin((time.monotonic() - self._text_alpha_clock) * 3.2)
            painter.setPen(QColor(255, 255, 255, int(120 + 135 * pulse)))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "Click or press any button to start")
        elif self._stage == "loading":
            dots = "." * (int(time.monotonic() * 2.5) % 4)
            painter.setPen(QColor(255, 255, 255, 150))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "Loading" + dots)


class MainWindow(QMainWindow):
    def __init__(
        self,
        database: LibraryDatabase,
        library: GameLibrary,
        launch_manager: LaunchManager,
    ) -> None:
        super().__init__()
        # Show the loading screen before anything else gets built.
        self._splash: StartupScreen | None = StartupScreen()
        self.database = database
        self.library = library
        self.launch_manager = launch_manager
        self.auth = SupabaseAuth()
        self.section = "Home"
        self.profile_filter: int | None = None
        self.kind_filter: str | None = None
        self.big_picture = False
        self._fullscreen_pref = True  # the launcher opens full screen
        self._fullscreen_started = False
        self._cursor_hidden = False
        self._cursor_idle_ms = 0
        self._last_cursor_pos = QCursor.pos()
        self.settings_tab = "Emulators"
        self.is_placeify_page = False
        self._placeify_engine = None
        self._wifi_status: QLabel | None = None
        self._wifi_rows: QVBoxLayout | None = None
        self._wifi_host: QWidget | None = None
        self._wifi_refresh_button: QPushButton | None = None
        self._wifi_disconnect_button: QPushButton | None = None
        self._pad_rows: QGridLayout | None = None
        self._order_active = False
        self._order_picked: list[str] = []
        self._order_token = 0
        self._order_button = None
        self._order_label = None
        self._pad_host: QWidget | None = None
        self._pad_shown: tuple = ()
        self._wifi_busy = False
        self._wifi_task: AuthTask | None = None
        self._wifi_pending = ""
        self.bp_toggle: QPushButton | None = None
        self.controller_status_label: QLabel | None = None
        self._controller_adjust_widget: QAbstractSpinBox | QAbstractSlider | None = None
        self._animation: QPropertyAnimation | None = None
        self.preferences = QSettings("LNKR", "LNKR OS")
        self._fullscreen_pref = self.preferences.value("general/fullscreen", True, type=bool)
        self._load_custom_theme()
        themes.set_current(str(self.preferences.value("general/theme", themes.DEFAULT_THEME)))
        self._theme_buttons: dict[str, QPushButton] = {}
        self._fit: dict | None = None
        self._controller_bindings = {
            action: str(self.preferences.value(f"controller/{action}", default))
            for action, default in (
                ("select", "a"),
                ("back", "b"),
                ("previous-page", "leftshoulder"),
                ("next-page", "rightshoulder"),
                ("more", "x"),
                ("favorite", "y"),
                ("play", "start"),
            )
        }
        self._grid_refresh = None
        self.setWindowTitle("LNKR-SHOCK ULTIMA")
        self.resize(1440, 900)
        self.setMinimumSize(820, 560)
        saved_geometry = self.preferences.value("window/geometry")
        if saved_geometry is not None:
            try:
                self.restoreGeometry(saved_geometry)
            except TypeError:
                pass
        self._load_look()
        self._palette_shortcut = QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_palette)
        self._find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self, activated=self._focus_search)
        self._help_shortcut = QShortcut(QKeySequence("F1"), self, activated=self._show_shortcuts)
        for number, name in enumerate(SECTIONS, start=1):
            QShortcut(QKeySequence(f"Ctrl+{number}"), self, activated=lambda n=name: self.show_section(n))
        self.setStyleSheet(self._window_style())

        root = AmbientBackground()
        self.ambient = root
        root.popped.connect(self._bubble_popped)
        root_layout = QVBoxLayout(root)
        self._root_layout = root_layout
        root_layout.setContentsMargins(36, 22, 36, 24)
        root_layout.setSpacing(18)
        self._bar = self._build_top_bar()
        root_layout.addWidget(self._bar)
        QApplication.processEvents()  # keep the loading animation moving
        self.stack = QStackedWidget()
        self.content_row = QHBoxLayout()
        self.content_row.setSpacing(20)
        self.side_nav = QFrame()
        self.side_nav.setProperty("panel", True)
        self.side_nav.setFixedWidth(200)
        self.side_layout = QVBoxLayout(self.side_nav)
        self.side_layout.setContentsMargins(10, 12, 10, 12)
        self.side_layout.setSpacing(4)
        self.side_layout.addStretch(1)
        self.side_nav.hide()
        self.content_row.addWidget(self.side_nav)
        self.content_row.addWidget(self.stack, 1)
        root_layout.addLayout(self.content_row, 1)
        self.setCentralWidget(root)
        self._apply_nav_position()
        self._apply_background()
        root.set_aero(themes.current().aero)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.timeout.connect(self._check_columns)
        self._built_columns = 0
        self._secret_buffer = ""
        self._konami_pos = 0
        self._party_timer: QTimer | None = None
        QApplication.instance().installEventFilter(self)
        start = str(self.preferences.value("general/start_section", "Home"))
        self.show_section("Library" if start in ("Games", "Apps", "Library") else "Home")
        QApplication.processEvents()

        self.controller = ControllerInput(
            self._queue_controller_action,
            deadzone=float(self.preferences.value("controller/deadzone", 0.25)),
            repeat_interval_ms=int(
                self.preferences.value("controller/repeat_interval_ms", 180)
            ),
            bindings=self._controller_bindings,
        )
        self._apply_player_settings()
        self.launch_manager.auto_pads = self.preferences.value(
            "controller/auto_players", True, type=bool
        )
        self.launch_manager.pad_indices = self.controller.player_indices
        self.launch_manager.pad_indices_first = self.controller.player_indices_first
        self.controller_timer = QTimer(self)
        self.controller_timer.timeout.connect(self.controller.poll)
        self.controller_timer.start(35)
        self.controller_status_timer = QTimer(self)
        self.controller_status_timer.timeout.connect(self._refresh_controller_status)
        self.controller_status_timer.start(1000)
        self.launch_manager.steam_path = str(self.preferences.value("steam/path", "") or "")
        self.launch_manager.close_steam_when_done = self.preferences.value(
            "steam/close_when_done", True, type=bool
        )
        self._steam_wait: dict | None = None
        self._steam_timer = QTimer(self)
        self._steam_timer.timeout.connect(self._steam_tick)
        self._fit_timer = QTimer(self)
        self._fit_timer.timeout.connect(self._fit_tick)
        self._cursor_timer = QTimer(self)
        self._cursor_timer.timeout.connect(self._cursor_tick)
        self._cursor_timer.start(self.CURSOR_TICK_MS)
        self._hide_cursor()  # start with the pointer hidden
        self.launch_timer = QTimer(self)
        self.launch_timer.timeout.connect(self._poll_launches)
        self.launch_timer.start(1000)
        self._refresh_account_badge()
        QTimer.singleShot(2000, self._refresh_accounts)
        QTimer.singleShot(0, self._startup_done)

    def _startup_done(self) -> None:
        splash = self._splash
        if splash is None:
            return
        splash.ready(self.preferences.value("general/show_opening", True, type=bool))
        QTimer.singleShot(5000, self._check_achievements)
        if self.preferences.value("scan/on_start", True, type=bool) and self._watched_folders():
            QTimer.singleShot(3500, lambda: self._scan_watched_folders(quiet=True))
        splash.destroyed.connect(lambda *_: setattr(self, "_splash", None))

    LOGO_STYLE = f"font-size: 24px; font-weight: 900; color: {ACCENT_HEX};"
    RESUME_STYLE = (
        "QPushButton { background: #5ee23f; color: #04130a; border: 2px solid transparent;"
        " border-radius: 18px; padding: 8px 18px; font-weight: 800; }"
        "QPushButton:hover { background: #7df05f; }"
        "QPushButton:focus { border: 3px solid #ffffff; background: #7df05f; }"
    )

    def _build_top_bar(self) -> QWidget:
        bar = QWidget()
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        logo = QLabel()
        self.logo_label = logo
        logo_file = ASSETS / "ultima_logo.png"
        logo_pixmap = QPixmap(str(logo_file)) if logo_file.is_file() else QPixmap()
        if not logo_pixmap.isNull():
            logo.setPixmap(
                logo_pixmap.scaledToHeight(40, Qt.TransformationMode.SmoothTransformation)
            )
            logo.setToolTip("LNKR-SHOCK ULTIMA")
            self.setWindowIcon(QIcon(logo_pixmap))
        else:  # no picture next to the program: fall back to the word
            logo.setText("ULTIMA")
            set_style(logo, self.LOGO_STYLE)
            logo_font = logo.font()
            logo_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
            logo.setFont(logo_font)
        layout.addWidget(logo)
        layout.addSpacing(26)
        self._bar_layout = layout
        self._nav_index = layout.count()
        self.nav_buttons: dict[str, QPushButton] = {}
        for section in SECTIONS:
            button = QPushButton(section)
            button.setProperty("nav", True)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, name=section: self.show_section(name))
            self.nav_buttons[section] = button
            layout.addWidget(button)
        layout.addStretch(1)
        self.resume_button = QPushButton("Resume")
        self.resume_button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_style(self.resume_button, self.RESUME_STYLE)
        self.resume_button.clicked.connect(self._resume_game)
        self.resume_button.hide()
        layout.addWidget(self.resume_button)
        self.now_playing_button = QPushButton("♪")
        self.now_playing_button.setProperty("pill", True)
        self.now_playing_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.now_playing_button.setToolTip("Open Placeify")
        self.now_playing_button.clicked.connect(self.open_placeify)
        self.now_playing_button.hide()
        layout.addWidget(self.now_playing_button)
        self.search_button = QPushButton("Search")
        self.search_button.setProperty("pill", True)
        self.search_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.search_button.setToolTip("Search everything (Ctrl+K)")
        self.search_button.clicked.connect(self.open_palette)
        layout.addWidget(self.search_button)
        self.profile_badge = QPushButton("●  Guest")
        self.profile_badge.setProperty("pill", True)
        self.profile_badge.setCursor(Qt.CursorShape.PointingHandCursor)
        self.profile_badge.setToolTip("Accounts")
        self.profile_badge.clicked.connect(lambda: self.show_settings("Accounts"))
        layout.addWidget(self.profile_badge)
        self.clock_label = QLabel()
        set_style(self.clock_label, "font-size: 15px; font-weight: 700; color: #dfe6f2; padding: 0 12px;")
        layout.addWidget(self.clock_label)
        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self._update_clock)
        self.clock_timer.start(15000)
        self._update_clock()
        self.big_picture_button = QPushButton("Big Picture")
        self.big_picture_button.setProperty("pill", True)
        self.big_picture_button.clicked.connect(self.toggle_big_picture)
        self.big_picture_button.setVisible(  # off unless turned on in General settings
            self.preferences.value("general/show_big_picture_button", False, type=bool)
        )
        layout.addWidget(self.big_picture_button)
        return bar

    def _set_page(self, widget: QWidget) -> None:
        self._end_pad_order()
        while self.stack.count():
            old = self.stack.widget(0)
            self.stack.removeWidget(old)
            old.deleteLater()
        self.stack.addWidget(widget)
        self.stack.setCurrentWidget(widget)
        QTimer.singleShot(0, self._focus_first_control)
        effect = self.stack.graphicsEffect()
        if effect is None:
            effect = QGraphicsOpacityEffect(self.stack)
            self.stack.setGraphicsEffect(effect)
        effect.setOpacity(0.0)
        self._animation = QPropertyAnimation(effect, b"opacity", self)
        self._animation.setDuration(260)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.start()

    def show_section(self, section: str) -> None:
        self.section = section
        self._grid_refresh = None
        self._controller_adjust_widget = None
        if section != "Library":
            self.profile_filter = None
        self.is_detail_page = False
        self.is_placeify_page = False
        for name, button in self.nav_buttons.items():
            button.setChecked(name == section)
        builders = {
            "Home": self._home_page,
            "Library": self._library_page,
            "Achievements": self._achievements_page,
            "Settings": self._settings_hub_page,
        }
        self._set_page(builders[section]())

    def _focus_first_control(self) -> None:
        page = self.stack.currentWidget()
        if page is None:
            return
        candidates = [
            widget
            for widget in page.findChildren(QWidget)
            if widget.isVisible()
            and widget.isEnabled()
            and widget.focusPolicy() != Qt.FocusPolicy.NoFocus
        ]
        if candidates:
            self._focus_widget(candidates[0])

    @staticmethod
    def _focus_widget(widget: QWidget) -> None:
        widget.setFocus(Qt.FocusReason.OtherFocusReason)
        ancestor = widget.parentWidget()
        while ancestor is not None:
            if isinstance(ancestor, QScrollArea):
                ancestor.ensureWidgetVisible(widget, 40, 40)
            ancestor = ancestor.parentWidget()

    def _refresh_controller_status(self) -> None:
        label = getattr(self, "_home_status", None)
        if label is not None:
            try:
                if self.section == "Home":
                    label.setText(self._home_status_text())
            except RuntimeError:
                self._home_status = None
        if self._pad_rows is not None and self._pad_signature() != self._pad_shown:
            self._rebuild_pad_list()
        label = self.controller_status_label
        if label is None:
            return
        if not self.controller.available:
            label.setText("Controller input unavailable")
        elif self.controller.joystick is None:
            label.setText("No controller detected · connect a gamepad and it will be detected automatically")
        else:
            names = [pad["name"] for pad in self.controller.pad_info()]
            label.setText("Connected: " + ", ".join(names))

    def _scroll_area(self, widget: QWidget, *, horizontal: bool = False) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
            if horizontal
            else Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        scroll.setWidget(widget)
        scroll.viewport().setAutoFillBackground(False)
        widget.setAutoFillBackground(False)
        if horizontal:
            scroll.setFixedHeight(widget.sizeHint().height() + 20)
        return scroll

    def _home_page(self) -> QWidget:
        """Home: a status strip on top, a row of cover tiles, and two wide cards below."""
        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(2, 4, 2, 10)
        layout.setSpacing(18)
        games = self.database.list_games()
        recent = self.database.list_games(recently_played=True)[:10]
        favorites = [game for game in games if game.favorite][:4]
        featured = recent[0] if recent else None
        shown = lambda key, default=True: self.preferences.value(  # noqa: E731
            f"home/{key}", default, type=bool
        )

        # -- top strip: continue bar, two quick buttons, status -------------------------
        top = QHBoxLayout()
        top.setSpacing(12)
        bar = panel()
        bar.setFixedHeight(72)
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(22, 8, 14, 8)
        bar_layout.setSpacing(12)
        hour = time.localtime().tm_hour
        greeting = "Good morning" if hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
        greeting = f"{greeting}  ·  {self._profile_line()}"
        text_box = QVBoxLayout()
        text_box.setSpacing(0)
        text_box.addStretch(1)
        if featured is not None:
            text_box.addWidget(eyebrow(f"{greeting} · continue playing"))
            name = QLabel(self._short(featured.title, 38))
            set_style(name, "font-size: 18px; font-weight: 800;")
            text_box.addWidget(name)
        else:
            text_box.addWidget(eyebrow(greeting))
            name = QLabel("Your game space")
            set_style(name, "font-size: 18px; font-weight: 800;")
            text_box.addWidget(name)
        text_box.addStretch(1)
        bar_layout.addLayout(text_box, 1)
        if featured is not None:
            play = QPushButton(self._play_label(featured))
            play.setProperty("primary", True)
            play.setProperty("game_id", featured.id)
            play.clicked.connect(lambda checked=False, game=featured: self._launch_game(game))
            bar_layout.addWidget(play)
        top.addWidget(bar, 5)
        for icon, tip, handler in (
            ("Search", "Search everything (Ctrl+K)", self.open_palette),
            ("Random", "Open a random game", lambda: self._surprise_me(None)),
        ):
            quick = QPushButton(icon)
            quick.setToolTip(tip)
            quick.setProperty("chip", True)
            quick.setFixedSize(104, 72)
            quick.setCursor(Qt.CursorShape.PointingHandCursor)
            quick.clicked.connect(lambda checked=False, h=handler: h())
            top.addWidget(quick)
        status = panel()
        status.setFixedHeight(72)
        status_layout = QHBoxLayout(status)
        status_layout.setContentsMargins(20, 0, 20, 0)
        self._home_status = muted_label(self._home_status_text(games))
        status_layout.addWidget(self._home_status)
        top.addWidget(status, 3)
        layout.addLayout(top)

        # -- cover row ------------------------------------------------------------------
        if shown("show_recent"):
            layout.addWidget(
                self._game_row("Pick up where you left off" if recent else "Your games", recent or games[:6], add_tile=True)
            )
        if shown("show_installed", False) and games:
            layout.addWidget(self._game_row("Installed games", games[:10]))

        # -- two wide cards -------------------------------------------------------------
        cards = QHBoxLayout()
        cards.setSpacing(16)
        if shown("show_favorites"):
            fav = panel()
            fav_layout = QVBoxLayout(fav)
            fav_layout.setContentsMargins(20, 16, 20, 16)
            fav_layout.setSpacing(6)
            fav_layout.addWidget(eyebrow("Favorites"))
            if favorites:
                for game in favorites:
                    fav_layout.addWidget(GameRow(game, self.open_game))
            else:
                fav_layout.addWidget(muted_label("Star a game and it shows up here."))
            fav_layout.addStretch(1)
            cards.addWidget(fav, 1)
        side = panel()
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(20, 16, 20, 16)
        side_layout.setSpacing(8)
        side_layout.addWidget(eyebrow("Music & more"))
        if placeify_ui is not None:
            music = QPushButton("Placeify music player")
            music.setProperty("chip", True)
            music.clicked.connect(lambda: self.open_placeify())
            side_layout.addWidget(music)
        if shown("show_emulators"):
            for profile in self.database.list_profiles()[:4]:
                count = len(self.database.list_games(profile_id=profile.id))
                chip = QPushButton(f"{profile.name}   ·   {count} games")
                chip.setProperty("chip", True)
                chip.clicked.connect(
                    lambda checked=False, profile_id=profile.id: self.show_emulator_games(profile_id)
                )
                side_layout.addWidget(chip)
        pads = QPushButton("Controllers")
        pads.setProperty("chip", True)
        pads.clicked.connect(lambda: self.show_settings("Controller"))
        side_layout.addWidget(pads)
        side_layout.addStretch(1)
        cards.addWidget(side, 1)
        layout.addLayout(cards)
        if not games:
            hint = muted_label(
                "Getting started: press Add files to add games or ROMs, set up an emulator in Settings → Emulators, "
                "and press Ctrl+K any time to search."
            )
            hint.setWordWrap(True)
            layout.addWidget(hint)
        layout.addStretch(1)
        return self._scroll_area(content)

    def _home_status_text(self, games: list | None = None) -> str:
        if games is None:
            games = self.database.list_games()
        controller = getattr(self, "controller", None)
        pads = len(controller.pad_info()) if controller is not None else 0
        seconds = sum(game.total_play_seconds or 0 for game in games)
        pad_text = f"{pads} controller{'s' if pads != 1 else ''}" if pads else "No controller"
        return f"{pad_text}    ·    {len(games)} items    ·    {play_time(seconds)} played"

    def _game_row(self, title: str, games: list[Game], add_tile: bool = False) -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        header.addWidget(section_title(title))
        header.addStretch(1)
        layout.addLayout(header)
        strip = QWidget()
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(0, 0, 0, 0)
        strip_layout.setSpacing(2)
        for game in games:
            strip_layout.addWidget(GameTile(game, self.open_game))
        if add_tile or not games:
            add = QPushButton("+\nAdd a game")
            add.setFixedSize(round(GameTile.WIDTH * GameTile.SCALE) - 28, round(GameTile.HEIGHT * GameTile.SCALE) - 28)
            add.setCursor(Qt.CursorShape.PointingHandCursor)
            set_style(
                add,
                "QPushButton { border: 2px dashed rgba(255,255,255,0.18); border-radius: 22px;"
                " background: rgba(255,255,255,0.03); color: #8f9bb0; font-size: 16px; font-weight: 600; }"
                "QPushButton:hover { background: rgba(255,255,255,0.08); color: #ffffff; }"
                "QPushButton:focus { border: 2px solid #5ee23f; color: #ffffff; }",
            )
            add.clicked.connect(self._import_files)
            strip_layout.addWidget(add)
        strip_layout.addStretch(1)
        layout.addWidget(self._scroll_area(strip, horizontal=True))
        return section

    def _emulator_summary(self) -> QWidget:
        section = QWidget()
        layout = QVBoxLayout(section)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(section_title("Emulator center"))
        strip = QWidget()
        summary = QHBoxLayout(strip)
        summary.setContentsMargins(0, 4, 0, 8)
        summary.setSpacing(12)
        for profile in self.database.list_profiles():
            count = len(self.database.list_games(profile_id=profile.id))
            chip = QPushButton(f"{profile.name}   ·   {count} games")
            chip.setProperty("chip", True)
            chip.clicked.connect(
                lambda checked=False, profile_id=profile.id: self.show_emulator_games(profile_id)
            )
            summary.addWidget(chip)
        summary.addStretch(1)
        layout.addWidget(self._scroll_area(strip, horizontal=True))
        return section

    def _library_page(self) -> QWidget:
        return self._game_library_page(item_kind=None)

    def _game_library_page(self, item_kind: str | None) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(14)
        header = QHBoxLayout()
        heading = QVBoxLayout()
        heading.setSpacing(0)
        title = QLabel("Library")
        set_style(title, "font-size: 28px; font-weight: 800;")
        heading.addWidget(title)
        count_label = muted_label("")
        heading.addWidget(count_label)
        header.addLayout(heading)
        header.addStretch(1)
        folder_button = QPushButton("Add ROM folder")
        folder_button.clicked.connect(self._import_folder)
        header.addWidget(folder_button)
        import_button = QPushButton("Add files")
        import_button.setProperty("primary", True)
        import_button.clicked.connect(self._import_files)
        header.addWidget(import_button)
        layout.addLayout(header)

        controls = QHBoxLayout()
        controls.setSpacing(12)
        search = QLineEdit()
        search.setPlaceholderText("Search your library")
        controls.addWidget(search, 1)
        self._search_box = search
        filters = QComboBox()
        filters.setMinimumWidth(170)
        filters.addItem("All items", ("all", None))
        filters.addItem("Recently played", ("recent", None))
        filters.addItem("Favorites", ("favorites", None))
        for tag in sorted({t for tags in self.database.all_game_tags().values() for t in tags}, key=str.lower):
            filters.addItem(f"#{tag}", ("tag", tag))
        for label, value in (("Playing", "playing"), ("Finished", "finished"), ("Dropped", "dropped")):
            filters.addItem(f"Status: {label}", ("status", value))
        for profile in self.database.list_profiles():
            filters.addItem(profile.name, ("profile", profile.id))
        collections = self.database.list_collections()
        for collection_id, name, count in collections:
            filters.addItem(f"{name} ({count})", ("collection", collection_id))
        if self.profile_filter is not None:
            selected = next(
                (
                    index
                    for index in range(filters.count())
                    if filters.itemData(index) == ("profile", self.profile_filter)
                ),
                -1,
            )
            if selected >= 0:
                filters.setCurrentIndex(selected)
        controls.addWidget(filters)
        sorter = QComboBox()
        sorter.setMinimumWidth(150)
        for label, value in self.SORT_MODES:
            sorter.addItem(label, value)
        sorter.setToolTip("Sort the library")
        sorter.setCurrentIndex(
            max(0, sorter.findData(str(self.preferences.value("library/sort", "default"))))
        )
        controls.addWidget(sorter)
        view_box = QComboBox()
        view_box.setMinimumWidth(150)
        view_box.setToolTip("How the library is shown")
        for label, value in self.VIEW_MODES:
            view_box.addItem(label, value)
        view_box.setCurrentIndex(
            max(0, view_box.findData(str(self.preferences.value("library/view", "grid"))))
        )
        controls.addWidget(view_box)
        layout.addLayout(controls)

        self._built_columns = self._grid_columns()
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 8, 0, 8)
        grid.setSpacing(6)
        layout.addWidget(self._scroll_area(grid_host), 1)

        def refresh_grid() -> None:
            while grid.count():
                item = grid.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            mode, value = filters.currentData()
            games = self.database.list_games(
                favorites_only=mode == "favorites",
                recently_played=mode == "recent",
                query=search.text(),
                profile_id=value if mode == "profile" else None,
                collection_id=value if mode == "collection" else None,
                item_kind=item_kind,
            )
            if mode == "status":
                marked = self.database.all_game_status()
                games = [g for g in games if marked.get(g.id) == value]
            if mode == "tag":
                tagged = self.database.all_game_tags()
                games = [g for g in games if value in tagged.get(g.id, [])]
            query = search.text().strip().lower()
            builtin = (
                placeify_ui is not None
                and mode == "all"
                and (not query or query in "placeify music")
            )
            games = self._sort_games(list(games), str(sorter.currentData()))
            tiles = ([self._placeify_game()] if builtin else []) + games
            view = str(self.preferences.value("library/view", "grid"))
            if view not in CARD_VIEWS:
                view = "grid"
            columns = self._grid_columns()
            self._built_columns = columns
            self._library_games = [game for game in games]
            count_label.setText(f"{len(games)} item{'s' if len(games) != 1 else ''}")
            if tiles and view == "list":
                for index, game in enumerate(tiles):
                    grid.addWidget(GameRow(game, self._open_tile), index, 0)
                grid.setColumnStretch(0, 1)
            elif tiles and view == "hub":
                strip = QWidget()
                strip_layout = QHBoxLayout(strip)
                strip_layout.setContentsMargins(4, 0, 4, 0)
                strip_layout.setSpacing(0)
                hub_cards = [GameCard(game, self._open_tile, "hub") for game in tiles]
                for card in hub_cards:
                    strip_layout.addWidget(card)
                strip_layout.addStretch(1)
                caption = QWidget()
                caption_layout = QVBoxLayout(caption)
                caption_layout.setContentsMargins(14, 0, 0, 0)
                caption_layout.setSpacing(2)
                caption_title = QLabel("")
                set_style(caption_title, "font-size: 26px; font-weight: 800;")
                caption_note = muted_label("")
                caption_layout.addWidget(caption_title)
                caption_layout.addWidget(caption_note)

                def show_caption(game) -> None:
                    try:
                        caption_title.setText(game.title)
                        platform = game.platform or ("App" if game.kind == "executable" else "Game")
                        seconds = game.total_play_seconds or 0
                        caption_note.setText(
                            f"{platform}  ·  {play_time(seconds)} played" if seconds else f"{platform}  ·  not played yet"
                        )
                    except RuntimeError:
                        pass

                for card in hub_cards:
                    card.focused.connect(show_caption)
                show_caption(tiles[0])
                grid.setRowStretch(0, 1)
                grid.addWidget(self._scroll_area(strip, horizontal=True), 1, 0)
                grid.addWidget(caption, 2, 0)
                grid.setRowStretch(3, 2)
            elif tiles:
                for index, game in enumerate(tiles):
                    if view == "grid":
                        widget = GameTile(game, self._open_tile)
                    else:
                        widget = GameCard(game, self._open_tile, view)
                    grid.addWidget(widget, index // columns, index % columns)
                grid.setColumnStretch(columns, 1)
            else:
                message = muted_label("Nothing found. Import a game or change the search.")
                grid.addWidget(message, 0, 0)

        def change_sort() -> None:
            self.preferences.setValue("library/sort", sorter.currentData())
            refresh_grid()

        def change_view() -> None:
            self.preferences.setValue("library/view", view_box.currentData())
            refresh_grid()

        self._grid_refresh = refresh_grid
        sorter.currentIndexChanged.connect(change_sort)
        view_box.currentIndexChanged.connect(change_view)
        filters.currentIndexChanged.connect(refresh_grid)
        typing = QTimer(page)
        typing.setSingleShot(True)
        typing.setInterval(180)
        typing.timeout.connect(refresh_grid)
        search.textChanged.connect(lambda _text: typing.start())
        refresh_grid()
        return page

    VIEW_MODES = (
        ("Covers", "grid"),
        ("Wide cards", "wide"),
        ("Square icons", "square"),
        ("Hub row", "hub"),
        ("List", "list"),
    )

    SORT_MODES = (
        ("Default (A–Z)", "default"),
        ("Name Z–A", "name_desc"),
        ("Recently played", "recent"),
        ("Most played", "most"),
        ("Least played", "least"),
        ("Recently added", "added"),
        ("Favorites first", "favorites"),
        ("Platform", "platform"),
    )

    @staticmethod
    def _sort_games(games: list, mode: str) -> list:
        def title(game) -> str:
            return (game.title or "").lower()

        if mode == "name_desc":
            return sorted(games, key=title, reverse=True)
        if mode == "recent":
            played = [game for game in games if game.last_played]
            played.sort(key=lambda game: str(game.last_played), reverse=True)
            return played + sorted((g for g in games if not g.last_played), key=title)
        if mode == "most":
            return sorted(games, key=lambda game: (-(game.total_play_seconds or 0), title(game)))
        if mode == "least":
            return sorted(games, key=lambda game: ((game.total_play_seconds or 0), title(game)))
        if mode == "added":
            return sorted(games, key=lambda game: str(game.added_at or ""), reverse=True)
        if mode == "favorites":
            return sorted(games, key=lambda game: (not game.favorite, title(game)))
        if mode == "platform":
            return sorted(games, key=lambda game: ((game.platform or "~").lower(), title(game)))
        return sorted(games, key=title)

    def _surprise_me(self, games: list | None = None) -> None:
        pool = games if games else self.database.list_games()
        if not pool:
            self.statusBar().showMessage("Nothing in the library to pick from yet.", 3000)
            return
        game = random.choice(pool)
        self.statusBar().showMessage(f"How about {game.title}?", 4000)
        self.open_game(game.id)

    def _rebuild_view(self) -> None:
        """Rebuild whatever page is showing so new colours, sizes and layout take effect."""
        if self.is_placeify_page:
            self.open_placeify()
        elif getattr(self, "is_detail_page", False) and getattr(self, "_detail_game_id", None) is not None:
            self.open_game(self._detail_game_id)
        else:
            self.show_section(self.section)

    # -- command palette (Ctrl+K) ---------------------------------------------------------

    def open_palette(self) -> None:
        if QApplication.activeModalWidget() is not None:
            return
        entries = []
        for name in SECTIONS:
            entries.append((name, "page", lambda n=name: self.show_section(n)))
        for key, label in SETTINGS_TABS:
            entries.append((f"Settings: {label}", "settings", lambda k=key: self.show_settings(k)))
        entries.append(("Placeify music", "app", self.open_placeify))
        entries.append(("Surprise me with a random game", "action", self._surprise_me))
        entries.append(("Toggle full screen", "action", self._toggle_window_fullscreen))
        entries.append(("Keyboard shortcuts", "help", self._show_shortcuts))
        entries.append(("Reset layout and look", "action", self._reset_look))
        entries.append(("Find duplicate games", "library tool", self._find_duplicates))
        entries.append(("Play history", "page", self.show_history))
        entries.append(("Up next", "page", self.show_up_next))
        entries.append(("Goals and achievements", "page", self.show_goals))
        entries.append(("Export library to CSV", "library tool", self._export_csv))
        entries.append(("Daily play limit", "action", self._pick_daily_limit))
        entries.append(("Sleep timer", "action", self._pick_sleep_timer))
        entries.append(("Scan watched folders now", "library tool", self._scan_watched_folders))
        entries.append(("Screenshot gallery", "page", self.show_gallery))
        entries.append(("Find missing cover art", "library tool", self._find_missing_covers))
        entries.append(("Toggle Big Picture", "action", self.toggle_big_picture))
        entries.append(("Check for missing files", "library tool", self._check_missing_files))
        entries.append(("Back up my data", "library tool", self._backup_data))
        entries.append(("Open the data folder", "library tool", self._open_data_folder))
        for name in self.PRESETS:
            entries.append((f"Style: {name}", "ui preset", lambda n=name: self._apply_preset(n)))
        for theme in self._visible_themes():
            entries.append((f"Theme: {theme.name}", "theme", lambda n=theme.name: self._set_theme(n)))
        for game in self.database.list_games():
            entries.append((game.title, game.platform or "game", lambda g=game.id: self.open_game(g)))
        dialog = CommandPalette(entries, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.chosen is not None:
            QTimer.singleShot(0, dialog.chosen)

    def closeEvent(self, event) -> None:
        try:
            if not self.isFullScreen() and not self.isMaximized():
                self.preferences.setValue("window/geometry", self.saveGeometry())
        except RuntimeError:
            pass
        super().closeEvent(event)

    def _focus_search(self) -> None:
        box = getattr(self, "_search_box", None)
        if self.section != "Library" or box is None or getattr(self, "is_detail_page", False):
            self.show_section("Library")
            box = getattr(self, "_search_box", None)
        try:
            if box is not None:
                box.setFocus()
                box.selectAll()
        except RuntimeError:
            self._search_box = None

    def _toggle_window_fullscreen(self) -> None:
        self._fullscreen_pref = not self.isFullScreen()
        if self._fullscreen_pref:
            self.showFullScreen()
        else:
            self.showNormal()

    # -- accounts --------------------------------------------------------------

    def _active_account(self) -> StoredAccount | None:
        user_id = str(self.preferences.value("accounts/active", "") or "")
        account = self.database.get_account(user_id) if user_id else None
        return account if account is not None and not account.needs_signin else None

    def _refresh_account_badge(self) -> None:
        account = self._active_account()
        name = self._short(account.display_name, 18) if account else "Guest"
        self.profile_badge.setText(f"●  {name}")

    def _reload_accounts_view(self) -> None:
        self._refresh_account_badge()
        if self.section == "Settings" and self.settings_tab == "Accounts":
            self._set_settings_tab("Accounts")
            QTimer.singleShot(0, self._focus_settings_content)

    def _focus_settings_content(self) -> None:
        item = self._settings_content.itemAt(0)
        host = item.widget() if item is not None else None
        if host is None:
            return
        for widget in host.findChildren(QWidget):
            if (
                widget.isVisible()
                and widget.isEnabled()
                and widget.focusPolicy() != Qt.FocusPolicy.NoFocus
            ):
                self._focus_widget(widget)
                return

    def _set_active_account(self, user_id: str | None) -> None:
        self.preferences.setValue("accounts/active", user_id or "")
        account = self.database.get_account(user_id) if user_id else None
        self.statusBar().showMessage(
            f"Now playing as {account.display_name}." if account else "Now playing as Guest.",
            3500,
        )
        self._reload_accounts_view()

    def _open_account_form(self, create: bool, email: str = "") -> None:
        dialog = AccountFormDialog(self.auth, create=create, email=email, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.session is None:
            QMessageBox.information(self, "Check your email", dialog.notice)
            return
        try:
            account = self.database.save_account(dialog.session)
        except (sqlite3.Error, RuntimeError) as error:
            QMessageBox.warning(self, "Account not saved", str(error))
            return
        self._set_active_account(account.user_id)  # a fresh sign-in becomes the active one

    def _sign_out_account(self, account: StoredAccount) -> None:
        answer = QMessageBox.question(
            self,
            "Sign out",
            f"Sign out of {account.display_name} ({account.email})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        token = account.access_token
        self._start_task(lambda: self.auth.sign_out(token), ("signout", None))
        was_active = str(self.preferences.value("accounts/active", "") or "") == account.user_id
        try:
            self.database.delete_account(account.user_id)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Could not sign out", str(error))
            return
        if was_active:
            remaining = [a for a in self.database.list_accounts() if not a.needs_signin]
            self._set_active_account(remaining[0].user_id if remaining else None)
        else:
            self._reload_accounts_view()

    def _start_task(self, func, tag: object) -> None:
        task = AuthTask(func, self, tag=tag)
        task.done.connect(self._on_auth_task)
        task.start()

    def _on_auth_task(self, tag, result, error) -> None:
        sender = self.sender()
        if sender is not None:
            sender.deleteLater()
        if not (isinstance(tag, tuple) and tag and tag[0] == "refresh"):
            return
        user_id = tag[1]
        if result is not None and result.user_id == user_id:
            try:
                self.database.save_account(result)
            except sqlite3.Error:
                pass
        elif error is not None and error.kind == "session":
            try:
                self.database.mark_account_needs_signin(user_id)
            except sqlite3.Error:
                return
            self._reload_accounts_view()

    def _refresh_accounts(self) -> None:
        """Quietly renew sessions that are close to expiring; flag the ones Supabase rejects."""
        now = time.time()
        for account in self.database.list_accounts():
            if account.needs_signin or account.expires_at - now > 600:
                continue
            token = account.refresh_token
            self._start_task(lambda token=token: self.auth.refresh(token), ("refresh", account.user_id))

    def _account_row(self, account: StoredAccount | None, active: bool) -> QWidget:
        row = panel()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(16)
        name = account.display_name if account else "Guest"
        avatar = QLabel(name[:1].upper())
        avatar.setFixedSize(48, 48)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        background = "#5ee23f" if active else "rgba(255, 255, 255, 0.10)"
        color = "#04130a" if active else "#ffffff"
        set_style(avatar, 
            f"background: {background}; color: {color}; border-radius: 24px;"
            " font-size: 20px; font-weight: 900;"
        )
        layout.addWidget(avatar)
        text = QVBoxLayout()
        text.setSpacing(2)
        title = QLabel(name)
        set_style(title, "font-size: 17px; font-weight: 800;")
        text.addWidget(title)
        if account is None:
            detail = "Play without signing in"
        elif account.needs_signin:
            detail = f"{account.email}  ·  session expired, sign in again"
        else:
            detail = account.email
        text.addWidget(muted_label(detail))
        layout.addLayout(text, 1)
        if active:
            badge = QLabel("ACTIVE")
            set_style(badge, "color: #5ee23f; font-weight: 800; letter-spacing: 1px;")
            layout.addWidget(badge)
        elif account is not None and account.needs_signin:
            again = QPushButton("Sign in again")
            again.setProperty("primary", True)
            again.clicked.connect(
                lambda checked=False, mail=account.email: self._open_account_form(False, mail)
            )
            layout.addWidget(again)
        else:
            switch = QPushButton("Use this account" if account else "Use Guest")
            switch.setProperty("primary", True)
            switch.clicked.connect(
                lambda checked=False, uid=account.user_id if account else None: (
                    self._set_active_account(uid)
                )
            )
            layout.addWidget(switch)
        if account is not None:
            sign_out = QPushButton("Sign out")
            sign_out.clicked.connect(lambda checked=False, item=account: self._sign_out_account(item))
            layout.addWidget(sign_out)
        return row

    def _accounts_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell(
            "Accounts", "Stay signed in to as many accounts as you like and pick which one you play as."
        )
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        sign_in = QPushButton("Sign in")
        sign_in.setProperty("primary", True)
        sign_in.clicked.connect(lambda: self._open_account_form(False))
        buttons.addWidget(sign_in)
        create = QPushButton("Create account")
        create.clicked.connect(lambda: self._open_account_form(True))
        buttons.addWidget(create)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        accounts = self.database.list_accounts()
        active = self._active_account()
        layout.addWidget(self._account_row(None, active is None))
        for account in accounts:
            layout.addWidget(self._account_row(account, active is not None and account.user_id == active.user_id))
        layout.addStretch(1)
        return page

    def _settings_hub_page(self) -> QWidget:
        """One Settings page: a sidebar of categories with the content beside it."""
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 4, 2, 4)
        layout.setSpacing(16)
        title = QLabel("Settings")
        set_style(title, "font-size: 28px; font-weight: 800;")
        layout.addWidget(title)

        body = QHBoxLayout()
        body.setSpacing(20)
        sidebar = panel()
        sidebar.setFixedWidth(230)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(14, 16, 14, 16)
        sidebar_layout.setSpacing(6)
        self._settings_buttons: dict[str, QPushButton] = {}
        for key, label in SETTINGS_TABS:
            button = QPushButton(label)
            button.setProperty("side", True)
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(
                lambda checked=False, name=key: self._set_settings_tab(name)
            )
            self._settings_buttons[key] = button
            sidebar_layout.addWidget(button)
        sidebar_layout.addStretch(1)
        body.addWidget(sidebar)

        content_host = QWidget()
        self._settings_content = QVBoxLayout(content_host)
        self._settings_content.setContentsMargins(0, 0, 0, 0)
        body.addWidget(content_host, 1)
        layout.addLayout(body, 1)
        self._set_settings_tab(self.settings_tab)
        return page

    def _set_settings_tab(self, tab: str) -> None:
        if tab not in {key for key, _ in SETTINGS_TABS}:
            tab = SETTINGS_TABS[0][0]
        self.settings_tab = tab
        self._end_pad_order()
        self._order_button = self._order_label = None
        self._controller_adjust_widget = None
        self.controller_status_label = None
        self._wifi_status = self._wifi_rows = self._wifi_host = None
        self._pad_rows = self._pad_host = None
        self._wifi_refresh_button = self._wifi_disconnect_button = None
        self.bp_toggle = None
        for key, button in self._settings_buttons.items():
            button.setChecked(key == tab)
        while self._settings_content.count():
            item = self._settings_content.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        builders = {
            "General": self._general_page,
            "Appearance": self._appearance_page,
            "Library": self._library_settings_page,
            "Accounts": self._accounts_page,
            "Emulators": self._emulators_page,
            "Profiles": self._settings_page,
            "Steam": self._steam_page,
            "Controller": self._controller_page,
        }
        self._settings_content.addWidget(builders[tab](embedded=True))

    def show_settings(self, tab: str) -> None:
        self.settings_tab = tab
        self.show_section("Settings")

    def _steam_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell(
            "Steam",
            "For games marked “Needs Steam running”. Steam starts hidden when you press Play "
            "and closes again afterwards (only if the launcher started it).",
        )
        box, card = settings_card("Steam")
        path = QLineEdit(str(self.preferences.value("steam/path", "") or ""))
        path.setPlaceholderText("Find it automatically")
        path.setMinimumWidth(280)
        browse = QPushButton("Browse")
        detect = QPushButton("Detect")
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.setSpacing(8)
        holder_layout.addWidget(path, 1)
        holder_layout.addWidget(browse)
        holder_layout.addWidget(detect)
        status = muted_label("")
        setting_row(card, "Location", "steam.exe or a shortcut to it.", holder)
        card.addWidget(status)
        status.setWordWrap(True)
        close_when_done = QCheckBox()
        close_when_done.setAccessibleName("Close Steam when the game closes")
        close_when_done.setChecked(self.preferences.value("steam/close_when_done", True, type=bool))
        setting_row(card, "Close Steam when the game closes", "", close_when_done)
        layout.addWidget(box)

        def show_detected() -> None:
            found = steam.detect_steam()
            status.setText(
                f"Found Steam automatically: {found}" if found
                else "Steam wasn't found automatically. Browse to steam.exe or its shortcut."
            )

        def choose() -> None:
            chosen = self._browse_file("Choose Steam (steam.exe or shortcut)", path.text() or None)
            if chosen:
                path.setText(chosen)

        def auto() -> None:
            found = steam.detect_steam()
            if found:
                path.setText(found)
            show_detected()

        def save() -> None:
            value = path.text().strip().strip('"')
            if value:
                target = Path(value).expanduser()
                if not target.is_file():
                    QMessageBox.warning(self, "Steam not found", f"No file at {target}")
                    return
                if os.name == "nt" and target.suffix.lower() not in {".exe", ".lnk"}:
                    QMessageBox.warning(
                        self, "Steam location", "Choose steam.exe or a shortcut (.lnk) to it."
                    )
                    return
            self.preferences.setValue("steam/path", value)
            self.preferences.setValue("steam/close_when_done", close_when_done.isChecked())
            self.launch_manager.steam_path = value
            self.launch_manager.close_steam_when_done = close_when_done.isChecked()
            self.statusBar().showMessage("Steam settings saved.", 3000)

        browse.clicked.connect(choose)
        detect.clicked.connect(auto)
        save_button = QPushButton("Save")
        save_button.setProperty("primary", True)
        save_button.clicked.connect(save)
        layout.addWidget(save_button, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        show_detected()
        return page

    def _emulators_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell("Emulators", "Pick a system to open its library.")
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(16)
        card_columns = 3 if self.width() >= 1500 else 2
        for index, profile in enumerate(self.database.list_profiles()):
            games = self.database.list_games(profile_id=profile.id)
            state_directory = Path(profile.save_state_directory)
            save_states = (
                sorted(path for path in state_directory.rglob("*") if path.is_file())
                if profile.save_state_directory and state_directory.is_dir()
                else []
            )
            storage_size = 0
            unavailable = 0
            for game in games:
                try:
                    storage_size += Path(game.path).stat().st_size
                except OSError:
                    unavailable += 1
            card = panel()
            card.setMinimumHeight(170)
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(24, 20, 24, 20)
            card_layout.setSpacing(4)
            card_layout.addWidget(muted_label(", ".join(profile.platforms) or "No systems assigned"))
            name = QLabel(profile.name)
            set_style(name, "font-size: 20px; font-weight: 700;")
            card_layout.addWidget(name)
            card_layout.addWidget(
                muted_label(
                    f"{len(games)} games  ·  {format_bytes(storage_size)}"
                    + (f"  ·  {unavailable} missing" if unavailable else "")
                )
            )
            emulator_status = (
                Path(profile.executable_path).name if profile.executable_path else "Emulator not set up"
            )
            if profile.save_state_directory and state_directory.is_dir():
                emulator_status += f"  ·  {len(save_states)} save states"
            card_layout.addWidget(muted_label(emulator_status))
            card_layout.addStretch(1)
            buttons = QHBoxLayout()
            buttons.setSpacing(8)
            open_button = QPushButton("Open")
            open_button.setProperty("primary", True)
            open_button.clicked.connect(
                lambda checked=False, profile_id=profile.id: self.show_emulator_games(profile_id)
            )
            buttons.addWidget(open_button)
            save_button = QPushButton("Save states")
            save_button.clicked.connect(
                lambda checked=False, selected=profile: self._show_save_states(selected)
            )
            buttons.addWidget(save_button)
            buttons.addStretch(1)
            card_layout.addLayout(buttons)
            grid.addWidget(card, index // card_columns, index % card_columns)
        grid.addWidget(
            self._new_profile_card(),
            grid.count() // card_columns,
            grid.count() % card_columns,
        )
        for column in range(card_columns):
            grid.setColumnStretch(column, 1)
        layout.addWidget(grid_host)
        layout.addStretch(1)
        return page

    def _new_profile_card(self) -> QWidget:
        card = panel()
        card.setMinimumHeight(170)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(4)
        layout.addWidget(muted_label("New"))
        title = QLabel("Add an emulator")
        set_style(title, "font-size: 20px; font-weight: 700;")
        layout.addWidget(title)
        layout.addWidget(muted_label("Create a profile for another emulator or system."))
        layout.addStretch(1)
        button = QPushButton("Set up a profile")
        layout.addWidget(button, 0, Qt.AlignmentFlag.AlignLeft)
        button.clicked.connect(lambda: self._set_settings_tab("Profiles"))
        return card

    def _controller_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell("Controllers", "")
        self.controller_status_label = muted_label()
        self._refresh_controller_status()
        layout.addWidget(self.controller_status_label)

        players = panel()
        players_layout = QVBoxLayout(players)
        players_layout.setContentsMargins(26, 20, 26, 14)
        players_layout.setSpacing(10)
        head = QLabel("Players")
        set_style(head, "font-size: 13px; font-weight: 700; color: #8f9bb0;")
        players_layout.addWidget(head)
        self._pad_host = QWidget()
        self._pad_rows = QGridLayout(self._pad_host)
        self._pad_rows.setContentsMargins(0, 0, 0, 0)
        self._pad_rows.setSpacing(12)
        players_layout.addWidget(self._pad_host)
        tools = QHBoxLayout()
        tools.setSpacing(10)
        self._order_button = QPushButton("Change order")
        self._order_button.setToolTip("Press a button on each controller in the order you want")
        self._order_button.clicked.connect(self._toggle_pad_order)
        tools.addWidget(self._order_button)
        rescan = QPushButton("Search again")
        rescan.clicked.connect(self._rescan_pads)
        tools.addWidget(rescan)
        tools.addStretch(1)
        players_layout.addLayout(tools)
        self._order_label = muted_label()
        self._order_label.setWordWrap(True)
        self._order_label.hide()
        players_layout.addWidget(self._order_label)
        menu_combo = QComboBox()
        menu_combo.setMinimumWidth(170)
        menu_combo.addItem("Any controller", 0)
        for number in range(1, 5):
            menu_combo.addItem(f"Player {number} only", number)
        saved = int(self.preferences.value("controller/menu_player", 0))
        menu_combo.setCurrentIndex(max(0, menu_combo.findData(saved)))
        menu_combo.currentIndexChanged.connect(
            lambda _index: self._set_menu_player(menu_combo.currentData())
        )
        setting_row(players_layout, "Moves the menus", "Home pauses your game from any controller.", menu_combo)
        toggle_row(
            players_layout, "Set up players for emulators",
            "With two or more controllers, RetroArch starts with your player order.",
            self.preferences.value("controller/auto_players", True, type=bool),
            self._set_auto_players,
        )
        layout.addWidget(players)
        self._rebuild_pad_list()
        self._pad_timer = QTimer(page)
        self._pad_timer.setInterval(70)
        self._pad_timer.timeout.connect(self._tick_pads)
        self._pad_timer.start()

        feel, card = settings_card("Feel")
        deadzone = QDoubleSpinBox()
        deadzone.setRange(0.10, 0.90)
        deadzone.setSingleStep(0.05)
        deadzone.setDecimals(2)
        deadzone.setValue(float(self.preferences.value("controller/deadzone", 0.25)))
        setting_row(card, "Stick deadzone", "Higher ignores small stick movements.", deadzone)
        repeat = QSpinBox()
        repeat.setRange(60, 600)
        repeat.setSingleStep(20)
        repeat.setValue(int(self.preferences.value("controller/repeat_interval_ms", 180)))
        repeat.setSuffix(" ms")
        setting_row(card, "Repeat delay", "How fast a held direction repeats.", repeat)
        layout.addWidget(feel)

        keys, card = settings_card("Buttons")
        bindings = {
            "select": "Confirm",
            "back": "Back",
            "previous-page": "Previous section",
            "next-page": "Next section",
            "more": "More info menu",
            "favorite": "Favorite a game",
            "play": "Play or resume",
        }
        options = [
            ("A / Confirm", "a"),
            ("B / Cancel", "b"),
            ("X", "x"),
            ("Y", "y"),
            ("Start", "start"),
            ("Back / Select", "back"),
            ("Left bumper", "leftshoulder"),
            ("Right bumper", "rightshoulder"),
            ("Left trigger", "lefttrigger"),
            ("Right trigger", "righttrigger"),
        ]
        options.extend((f"Raw button {index}", f"button-{index}") for index in range(16))
        selectors: dict[str, QComboBox] = {}
        for action, label in bindings.items():
            selector = QComboBox()
            selector.setMinimumWidth(190)
            for option, value in options:
                selector.addItem(option, value)
            selected = next(
                (
                    index
                    for index in range(selector.count())
                    if selector.itemData(index) == self._controller_bindings[action]
                ),
                -1,
            )
            selector.setCurrentIndex(max(0, selected))
            setting_row(card, label, "", selector)
            selectors[action] = selector
        save = QPushButton("Save")
        save.setProperty("primary", True)
        setting_row(card, "Apply button changes", "The Home button is fixed: it pauses and resumes your game.", save)
        save.clicked.connect(
            lambda: self._save_controller_settings(
                deadzone.value(),
                repeat.value(),
                {action: selector.currentData() for action, selector in selectors.items()},
            )
        )
        layout.addWidget(keys)
        layout.addStretch(1)
        return page

    def _save_controller_settings(
        self,
        deadzone: float,
        repeat_interval_ms: int,
        bindings: dict[str, str],
    ) -> None:
        try:
            self.controller.set_configuration(
                deadzone=deadzone,
                repeat_interval_ms=repeat_interval_ms,
                bindings=bindings,
            )
        except ValueError as error:
            QMessageBox.warning(self, "Controller settings not saved", str(error))
            return
        self._controller_bindings = bindings
        self.preferences.setValue("controller/deadzone", deadzone)
        self.preferences.setValue("controller/repeat_interval_ms", repeat_interval_ms)
        for old_key in ("controller/home", "controller/home_enabled"):
            self.preferences.remove(old_key)  # Home is no longer a setting
        for action, binding in bindings.items():
            self.preferences.setValue(f"controller/{action}", binding)
        self.controller_status_label.setText("Controller settings saved.")

    def _settings_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell(
            "Profiles & collections",
            "Emulator programs and how they start games. Emulators are not bundled.",
        )
        editor, card = settings_card("Emulator profile")
        profile_combo = QComboBox()
        profile_combo.setMinimumWidth(220)
        for profile in self.database.list_profiles():
            profile_combo.addItem(profile.name, profile.id)
        add_profile = QPushButton("New")
        button_row(card, "Profile", "", profile_combo, add_profile)

        name = QLineEdit()
        platforms = QLineEdit()
        executable = QLineEdit()
        arguments = QLineEdit()
        core = QLineEdit()
        save_states = QLineEdit()
        for edit in (name, platforms, executable, arguments, core, save_states):
            edit.setMinimumWidth(300)
        browse = QPushButton("Browse")
        core_browse = QPushButton("Browse")
        states_browse = QPushButton("Browse")
        setting_row(card, "Name", "", name)
        setting_row(card, "Systems", "Comma-separated, for example NES, SNES.", platforms)
        button_row(card, "Emulator", "The program that runs the games.", executable, browse)
        setting_row(card, "Arguments", "Use {game}, and {core} if needed. Example: -L {core} {game}", arguments)
        button_row(card, "RetroArch core", "Optional.", core, core_browse)
        button_row(card, "Save-state folder", "Optional.", save_states, states_browse)
        save_profile = QPushButton("Save profile")
        save_profile.setProperty("primary", True)
        setting_row(card, "", "", save_profile)
        layout.addWidget(editor)

        def load_profile() -> None:
            profile_id = profile_combo.currentData()
            profile = self.database.get_profile(profile_id) if profile_id is not None else None
            name.setText(profile.name if profile else "")
            platforms.setText(", ".join(profile.platforms) if profile else "")
            executable.setText(profile.executable_path if profile else "")
            arguments.setText(profile.arguments_template if profile else "{game}")
            core.setText(profile.core_path if profile else "")
            save_states.setText(profile.save_state_directory if profile else "")

        def browse_executable() -> None:
            path = self._browse_file("Choose emulator executable", executable.text())
            if path:
                executable.setText(path)

        def browse_core() -> None:
            path = self._browse_file("Choose RetroArch core", core.text())
            if path:
                core.setText(path)

        def browse_save_states() -> None:
            path = self._browse_directory("Choose save-state folder", save_states.text())
            if path:
                save_states.setText(path)

        def add_new_profile() -> None:
            name.setText("")
            platforms.setText("")
            executable.setText("")
            arguments.setText("{game}")
            core.setText("")
            save_states.setText("")
            profile_combo.setCurrentIndex(-1)
            name.setFocus()

        def save_current_profile() -> None:
            profile_id = profile_combo.currentData()
            try:
                saved_id = self.database.save_profile(
                    name.text(),
                    platforms.text().split(","),
                    executable.text(),
                    arguments.text(),
                    core.text(),
                    profile_id=profile_id,
                    save_state_directory=save_states.text(),
                )
            except (ValueError, sqlite3.IntegrityError) as error:
                QMessageBox.warning(self, "Profile not saved", str(error))
                return
            current_profile = self.database.get_profile(saved_id)
            if current_profile is not None:
                index = profile_combo.findData(saved_id)
                if index < 0:
                    profile_combo.addItem(current_profile.name, saved_id)
                    index = profile_combo.findData(saved_id)
                else:
                    profile_combo.setItemText(index, current_profile.name)
                profile_combo.setCurrentIndex(index)
            QMessageBox.information(self, "Profile saved", "Emulator profile updated.")

        browse.clicked.connect(browse_executable)
        core_browse.clicked.connect(browse_core)
        states_browse.clicked.connect(browse_save_states)
        profile_combo.currentIndexChanged.connect(load_profile)
        add_profile.clicked.connect(add_new_profile)
        save_profile.clicked.connect(save_current_profile)
        if profile_combo.count():
            profile_combo.setCurrentIndex(0)
            load_profile()
        else:
            add_new_profile()

        collections_panel, card = settings_card("Collections")
        new_collection = QPushButton("New")
        new_collection.clicked.connect(self._create_collection)
        remove_collection = QPushButton("Remove")
        remove_collection.clicked.connect(self._remove_collection)
        button_row(
            card, "Your collections",
            ", ".join(name_ for _, name_, _ in self.database.list_collections())
            or "Create collections from a game's details.",
            new_collection, remove_collection,
        )
        layout.addWidget(collections_panel)
        layout.addStretch(1)
        return page

    def _show_save_states(self, profile: EmulatorProfile) -> None:
        if not profile.save_state_directory:
            QMessageBox.information(
                self,
                "Save states",
                f"Choose a save-state folder for {profile.name} in Settings.",
            )
            return
        folder = Path(profile.save_state_directory)
        if not folder.is_dir():
            QMessageBox.warning(
                self, "Folder unavailable", f"Save-state folder does not exist: {folder}"
            )
            return
        states = sorted(path for path in folder.rglob("*") if path.is_file())
        dialog = QDialog(self)
        dialog.setWindowTitle(f"{profile.name} save states")
        dialog.resize(640, 500)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(muted_label(str(folder)))
        listing = QWidget()
        listing_layout = QVBoxLayout(listing)
        if states:
            for state in states:
                listing_layout.addWidget(QLabel(str(state.relative_to(folder))))
        else:
            listing_layout.addWidget(muted_label("No save-state files found in this folder."))
        listing_layout.addStretch(1)
        layout.addWidget(self._scroll_area(listing), 1)
        actions = QHBoxLayout()
        open_folder = QPushButton("Open folder")
        open_folder.clicked.connect(
            lambda: self._open_save_state_folder(folder)
        )
        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        actions.addWidget(open_folder)
        actions.addStretch(1)
        actions.addWidget(close)
        layout.addLayout(actions)
        dialog.exec()

    def _open_save_state_folder(self, folder: Path) -> None:
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
            QMessageBox.warning(self, "Could not open folder", str(folder))

    def _browse_file(self, title: str, initial_path: str | None = None) -> str | None:
        dialog = FileExplorerDialog(
            self, mode="files", title=title, initial_path=initial_path or None
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.selected_paths[0]
        return None

    def _browse_directory(
        self, title: str, initial_path: str | None = None
    ) -> str | None:
        dialog = FileExplorerDialog(
            self, mode="directory", title=title, initial_path=initial_path or None
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return dialog.selected_paths[0]
        return None

    def open_game(self, game_id: int) -> None:
        game = self.database.get_game(game_id)
        if game is None:
            QMessageBox.warning(self, "Game unavailable", "This library entry no longer exists.")
            return
        if not getattr(self, "is_detail_page", False):
            self.detail_return_section = self.section
        self._grid_refresh = None
        self.is_detail_page = True
        self.is_placeify_page = False
        self._detail_game_id = game_id
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 10)
        layout.setSpacing(16)
        back = QPushButton("←  Back to library")
        back.setProperty("pill", True)
        back.clicked.connect(
            lambda: self.show_section(
                getattr(self, "detail_return_section", self.section)
            )
        )
        layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        backdrop = GameBackdrop(
            game.background_artwork_path or game.artwork_path
        )
        backdrop_layout = QVBoxLayout(backdrop)
        backdrop_layout.setContentsMargins(36, 26, 36, 26)
        backdrop_layout.addStretch(1)
        backdrop_layout.addWidget(eyebrow(game.platform or "GAME"))
        backdrop_title = QLabel(game.title)
        backdrop_title.setWordWrap(True)
        set_style(backdrop_title, "font-size: 40px; font-weight: 900;")
        backdrop_layout.addWidget(backdrop_title)
        backdrop_layout.addWidget(muted_label(f"{play_time(game.total_play_seconds)} played"))
        layout.addWidget(backdrop)
        body = QHBoxLayout()
        body.setSpacing(24)
        art = CoverArt(game.title, game.platform, game.artwork_path)
        art.setMinimumSize(320, 420)
        art.setMaximumWidth(440)
        body.addWidget(art, 1)
        details = QVBoxLayout()
        details.setSpacing(12)
        details.addWidget(eyebrow(game.platform or ("APPLICATION" if game.kind == "executable" else "GAME")))
        details.addWidget(muted_label(f"{game.kind.title()}  ·  {play_time(game.total_play_seconds)} played"))
        launch_profile = (
            self.database.get_profile(game.profile_id)
            if game.profile_id is not None
            else None
        )
        details.addWidget(muted_label(f"Emulator: {launch_profile.name}" if launch_profile else "Launch type: direct executable"))
        launch = QPushButton(self._play_label(game))
        launch.setProperty("primary", True)
        launch.setMinimumHeight(56)
        launch.clicked.connect(lambda: self._launch_game(game))
        details.addWidget(launch)
        actions = QHBoxLayout()
        edit = QPushButton("Edit details")
        edit.clicked.connect(lambda: self._edit_game(game))
        actions.addWidget(edit)
        collection = QPushButton("Add to collection")
        collection.clicked.connect(lambda: self._add_to_collection(game.id))
        actions.addWidget(collection)
        more = QPushButton("More  ⋯")
        more.clicked.connect(lambda: self._open_game_menu(game.id))
        actions.addWidget(more)
        details.addLayout(actions)
        extras = QHBoxLayout()
        shots = QPushButton("Screenshots")
        shots.clicked.connect(lambda: self.show_gallery(game.id))
        extras.addWidget(shots)
        folder_button = QPushButton("Show in folder")
        folder_button.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(game.path).parent))))
        extras.addWidget(folder_button)
        cover = QPushButton("Find cover art")
        cover.clicked.connect(lambda: self._find_cover_for(game))
        extras.addWidget(cover)
        queued = game.id in self.database.queue_ids()
        queue_button = QPushButton("Remove from Up next" if queued else "Add to Up next")
        queue_button.clicked.connect(lambda: self._toggle_queue(game.id))
        extras.addWidget(queue_button)
        history = QPushButton("Play history")
        history.clicked.connect(self.show_history)
        extras.addWidget(history)
        details.addLayout(extras)
        if options_for_saves := self.database.get_game_options(game.id).get("save_path"):
            saves = QHBoxLayout()
            backup_now = QPushButton("Back up saves now")
            backup_now.clicked.connect(lambda: self._backup_saves(game, announce=True))
            restore = QPushButton("Restore saves")
            restore.clicked.connect(lambda: self._restore_saves(game))
            saves.addWidget(backup_now)
            saves.addWidget(restore)
            details.addLayout(saves)
        metadata = panel()
        metadata_layout = QVBoxLayout(metadata)
        metadata_layout.setContentsMargins(22, 18, 22, 18)
        metadata_layout.setSpacing(6)
        metadata_layout.addWidget(eyebrow("About this game"))
        about = QLabel(game.description or "Add a description in Edit details.")
        about.setWordWrap(True)
        metadata_layout.addWidget(about)
        metadata_layout.addWidget(muted_label(f"Developer: {game.developer or '—'}"))
        metadata_layout.addWidget(muted_label(f"Publisher: {game.publisher or '—'}"))
        metadata_layout.addWidget(muted_label(f"Release date: {game.release_date or '—'}"))
        details.addWidget(metadata)
        options = self.database.get_game_options(game.id)
        if options["status"]:
            details.addWidget(muted_label(f"Progress: {options['status'].title()}"))
        if options["tags"] or options["notes"] or options["extra_arguments"]:
            notes_panel = panel()
            notes_layout = QVBoxLayout(notes_panel)
            notes_layout.setContentsMargins(22, 18, 22, 18)
            notes_layout.setSpacing(6)
            if options["tags"]:
                notes_layout.addWidget(eyebrow("Tags"))
                notes_layout.addWidget(QLabel("   ".join(f"#{t.strip()}" for t in options["tags"].split(",") if t.strip())))
            if options["notes"]:
                notes_layout.addWidget(eyebrow("Notes"))
                note_label = QLabel(options["notes"])
                note_label.setWordWrap(True)
                notes_layout.addWidget(note_label)
            if options["extra_arguments"]:
                notes_layout.addWidget(muted_label(f"Launch arguments: {options['extra_arguments']}"))
            details.addWidget(notes_panel)
        future = panel()
        future_layout = QVBoxLayout(future)
        future_layout.setContentsMargins(22, 18, 22, 18)
        future_layout.addWidget(eyebrow("Activity"))
        recent_sessions = [r for r in self.database.play_sessions_since(3650) if r["game_id"] == game.id][:5]
        if recent_sessions:
            for row in recent_sessions:
                when = self._local_time(row["started_at"])
                future_layout.addWidget(muted_label(f"{when:%a %d %b, %H:%M}   ·   {play_time(row['elapsed_seconds'])}"))
        else:
            future_layout.addWidget(muted_label("No sessions recorded yet."))
        details.addWidget(future)
        details.addStretch(1)
        body.addLayout(details, 2)
        layout.addLayout(body, 1)
        self._set_page(self._scroll_area(page))

    def show_emulator_games(self, profile_id: int) -> None:
        self.profile_filter = profile_id
        self.show_section("Library")

    def _import_profile(self) -> EmulatorProfile | None | bool:
        profiles = self.database.list_profiles()
        labels = ["Direct executable (EXE / Python app)"] + [p.name for p in profiles]
        value, accepted = QInputDialog.getItem(
            self, "Import to library", "Launch using", labels, 0, False
        )
        if not accepted:
            return False
        if value == labels[0]:
            return None
        return next(profile for profile in profiles if profile.name == value)

    def _import_files(self) -> None:
        dialog = FileExplorerDialog(
            self, mode="files", title="Import games and applications"
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        paths = dialog.selected_paths
        shortcuts = [path for path in paths if Path(path).suffix.lower() == ".lnk"]
        paths = [path for path in paths if path not in shortcuts]
        added = 0
        if shortcuts:
            if os.name != "nt":
                QMessageBox.warning(
                    self, "Shortcuts", "Shortcuts (.lnk) can only be launched on Windows."
                )
            else:
                try:
                    added = len([self.database.add_shortcut(path) for path in shortcuts])
                except (OSError, ValueError, RuntimeError, sqlite3.Error) as error:
                    QMessageBox.warning(self, "Import failed", str(error))
                    return
        if not paths:
            self.show_section(self.section)
            if added:
                QMessageBox.information(
                    self, "Import complete", f"Added {added} shortcut(s) to your apps."
                )
            return
        selected = self._import_profile()
        if selected is False:
            if added:
                self.show_section(self.section)
            return
        profile = selected if isinstance(selected, EmulatorProfile) else None
        platform = self._select_platform(profile)
        if platform is False:
            return
        try:
            imported = self.library.import_paths(
                paths,
                profile_id=profile.id if profile else None,
                platform=platform,
            )
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Import failed", str(error))
            return
        self.show_section(self.section)
        QMessageBox.information(
            self, "Import complete", f"Added or updated {len(imported) + added} item(s)."
        )

    def _import_folder(self) -> None:
        folder = self._browse_directory("Choose ROM folder")
        if folder is None:
            return
        selected = self._import_profile()
        if selected is False:
            return
        if not isinstance(selected, EmulatorProfile):
            QMessageBox.warning(
                self, "Emulator required", "Choose an emulator profile to import a ROM folder."
            )
            return
        platform = self._select_platform(selected)
        if platform is False:
            return
        try:
            imported = self.library.import_directory(
                folder, profile_id=selected.id, platform=platform
            )
        except (OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Import failed", str(error))
            return
        self.show_section(self.section)
        QMessageBox.information(
            self, "Folder scan complete", f"Found and added or updated {len(imported)} ROM(s)."
        )

    def _select_platform(self, profile: EmulatorProfile | None) -> str | bool:
        if profile is None or not profile.platforms:
            return ""
        platform, accepted = QInputDialog.getItem(
            self,
            "Choose system",
            f"System for {profile.name}",
            list(profile.platforms),
            0,
            True,
        )
        return platform if accepted else False

    def _game_title(self, game_id: int) -> str:
        game = self.database.get_game(game_id)
        return game.title if game is not None else "this game"

    @staticmethod
    def _short(text: str, limit: int = 20) -> str:
        return text if len(text) <= limit else text[: limit - 1] + "…"

    def _play_label(self, game: Game) -> str:
        current = self.launch_manager.current_launch()
        if current is None:
            return "Play"
        if current.game_id != game.id:
            return f"Close {self._short(self._game_title(current.game_id))} and play"
        return "Resume" if current.paused else "Running"

    def _close_current_game(self, keep_steam: bool = False) -> bool:
        """Close whichever game is open. Returns False if it couldn't be closed."""
        try:
            self.launch_manager.close_current(keep_steam=keep_steam)
        except (RuntimeError, OSError) as error:
            QMessageBox.warning(self, "Could not close the game", str(error))
            return False
        self._refresh_resume_button()
        return True

    def _launch_game(self, game: Game) -> None:
        current = self.launch_manager.current_launch()
        if current is None and not self._within_daily_limit():
            return
        if current is not None:
            if current.game_id == game.id:
                if current.paused:
                    self._resume_game()
                else:
                    self.statusBar().showMessage(f"{game.title} is already running.", 3000)
                return
            # another game is open: close it, then start this one. If both need Steam and
            # the launcher started it, keep that Steam running for the next game.
            inherit_steam = current.started_steam and self.database.get_requires_steam(game.id)
            if not self._close_current_game(keep_steam=bool(inherit_steam)):
                return
            if inherit_steam and steam.is_running():
                self._start_game(game, started_steam=True)
                return
        if self._steam_wait is not None:
            self.statusBar().showMessage("Steam is starting. One moment…", 3000)
            return
        if self.database.get_requires_steam(game.id) and not steam.is_running():
            try:
                steam.start_silent(self.launch_manager.steam_path)
            except (RuntimeError, ValueError, OSError) as error:
                QMessageBox.warning(self, "Could not start Steam", str(error))
                return
            self._steam_wait = {"game": game, "deadline": time.monotonic() + 40, "ready_at": None}
            self.statusBar().showMessage(f"Starting Steam in the background for {game.title}…", 40000)
            self._steam_timer.start(400)
            return
        self._start_game(game, started_steam=False)

    def _steam_tick(self) -> None:
        wait = self._steam_wait
        if wait is None:
            self._steam_timer.stop()
            return
        now = time.monotonic()
        if steam.is_running():
            if wait["ready_at"] is None:
                wait["ready_at"] = now + 4  # give Steam a moment to finish starting up
            elif now >= wait["ready_at"]:
                self._steam_wait = None
                self._steam_timer.stop()
                self._start_game(wait["game"], started_steam=True)
        elif now > wait["deadline"]:
            self._steam_wait = None
            self._steam_timer.stop()
            answer = QMessageBox.question(
                self,
                "Steam didn't start",
                f"Steam didn't start in time. Launch {wait['game'].title} anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self._start_game(wait["game"], started_steam=False)

    def _start_game(self, game: Game, *, started_steam: bool) -> None:
        profile = (
            self.database.get_profile(game.profile_id)
            if game.profile_id is not None
            else None
        )
        self._backup_saves(game)
        try:
            launched = self.launch_manager.launch(game, profile, started_steam=started_steam)
        except (FileNotFoundError, OSError, ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Could not launch", str(error))
            if started_steam and self.launch_manager.close_steam_when_done:
                steam.shutdown(self.launch_manager.steam_path)
            return
        self.statusBar().clearMessage()
        if self._placeify_engine is not None and self.preferences.value(
            "general/pause_music", True, type=bool
        ):
            self._placeify_engine.pause()  # music stops while a game runs
        self._start_window_fit(launched)
        self._start_sleep_timer()
        self.open_game(game.id)

    def _pause_running_game(self) -> bool:
        """Home pressed while a game has focus: hide + freeze it, return to the menu."""
        if self.launch_manager.running_launch() is None:
            return False
        try:
            launch = self.launch_manager.pause_running()
        except (RuntimeError, ValueError, OSError) as error:
            self._bring_launcher_to_front()
            QMessageBox.warning(self, "Could not pause", str(error))
            return True
        if launch is None:
            return False
        self._bring_launcher_to_front()
        # Stay on the menu that was open; only refresh a game page so Play reads Resume.
        if getattr(self, "is_detail_page", False) and getattr(self, "_detail_game_id", None) is not None:
            self.open_game(self._detail_game_id)
        self._refresh_resume_button()
        self.statusBar().showMessage(
            f"{self._game_title(launch.game_id)} is paused. Press Resume to continue.", 5000
        )
        QTimer.singleShot(
            120,
            lambda: self._focus_widget(self.resume_button)
            if self.resume_button.isVisible()
            else None,
        )
        return True

    def _resume_game(self) -> None:
        try:
            launch = self.launch_manager.resume()
        except (RuntimeError, ValueError, OSError) as error:
            QMessageBox.warning(self, "Could not resume", str(error))
            return
        self._refresh_resume_button()
        if launch is None:
            return
        detail_id = getattr(self, "_detail_game_id", None)
        if self.is_placeify_page:
            return
        if getattr(self, "is_detail_page", False) and detail_id is not None:
            self.open_game(detail_id)
        else:
            self.show_section(self.section)

    def _refresh_resume_button(self) -> None:
        paused = self.launch_manager.paused_launch()
        if paused is None:
            self.resume_button.hide()
            return
        self.resume_button.setProperty("game_id", paused.game_id)
        self.resume_button.setText(f"Resume · {self._short(self._game_title(paused.game_id), 22)}")
        self.resume_button.show()

    def _bring_launcher_to_front(self) -> None:
        if self.isMinimized():
            if self._fullscreen_pref:
                self.showFullScreen()
            else:
                self.showNormal()
        self.raise_()
        self.activateWindow()
        bring_to_front(int(self.winId()))

    def _poll_launches(self) -> None:
        finished_games = self.launch_manager.poll()
        self._refresh_resume_button()
        if not finished_games:
            return
        self._check_achievements()
        if getattr(self, "is_detail_page", False):
            detail_id = getattr(self, "_detail_game_id", None)
            if detail_id is not None and self.database.get_game(detail_id) is not None:
                self.open_game(detail_id)
        elif self.section == "Home":
            self.show_section("Home")

    # -- "more info" menu, favorites, removal ---------------------------------

    def _focused_game_id(self) -> int | None:
        widget = QApplication.focusWidget()
        while widget is not None:
            if isinstance(widget, GameTile):
                return widget.game.id
            value = widget.property("game_id")
            if isinstance(value, int):
                return value
            widget = widget.parentWidget()
        if getattr(self, "is_detail_page", False):
            return getattr(self, "_detail_game_id", None)
        return None

    def _open_game_menu(self, game_id: int) -> None:
        game = self.database.get_game(game_id)
        if game is None:
            return
        current = self.launch_manager.current_launch()
        is_current = current is not None and current.game_id == game.id
        dialog = GameMenuDialog(
            game,
            is_current=is_current,
            paused=is_current and current.paused,
            show_details=not getattr(self, "is_detail_page", False),
            play_label=None if is_current and not current.paused else self._play_label(game),
            parent=self,
        )
        dialog.exec()
        if dialog.action == "play":
            self._launch_game(game)
        elif dialog.action == "edit":
            self._edit_game(game)
        elif dialog.action == "collection":
            self._add_to_collection(game.id)
        elif dialog.action == "details":
            self.open_game(game.id)
        elif dialog.action == "close":
            self._close_current_game()
            self._refresh_game_views(game.id)
        elif dialog.action == "favorite":
            try:
                self.database.set_favorite(game.id, not game.favorite)
            except (ValueError, sqlite3.Error) as error:
                QMessageBox.warning(self, "Could not update favorite", str(error))
                return
            self._refresh_game_views(game.id)
        elif dialog.action == "remove":
            self._remove_game(game)

    def _refresh_game_views(self, game_id: int) -> None:
        """Redraw whatever is on screen after a game changed, keeping search/filters."""
        if getattr(self, "is_detail_page", False):
            if self.database.get_game(game_id) is not None:
                self.open_game(game_id)
            else:
                self.show_section(getattr(self, "detail_return_section", self.section))
        elif self._grid_refresh is not None:
            self._grid_refresh()
            QTimer.singleShot(0, self._focus_first_control)
        else:
            self.show_section(self.section)

    def _remove_game(self, game: Game) -> None:
        current = self.launch_manager.current_launch()
        if current is not None and current.game_id == game.id:
            if not self._close_current_game():
                return
        try:
            self.database.delete_game(game.id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Could not remove game", str(error))
            return
        self._refresh_resume_button()
        self.statusBar().showMessage(
            f"Removed {game.title} from your library. The game files were not touched.", 5000
        )
        if getattr(self, "is_detail_page", False):
            self.is_detail_page = False
            self.show_section(getattr(self, "detail_return_section", self.section))
        else:
            self._refresh_game_views(game.id)

    def _remove_collection(self) -> None:
        collections = self.database.list_collections()
        if not collections:
            QMessageBox.information(self, "Remove collection", "There are no collections yet.")
            return
        labels = [f"{name} ({count})" for _, name, count in collections]
        label, accepted = QInputDialog.getItem(
            self, "Remove collection", "Collection to remove", labels, 0, False
        )
        if not accepted:
            return
        collection_id, name, _ = collections[labels.index(label)]
        confirm = QMessageBox.question(
            self,
            "Remove collection",
            f"Remove the collection “{name}”? The games in it stay in your library.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if confirm != QMessageBox.StandardButton.Yes:
            return
        try:
            self.database.delete_collection(collection_id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Could not remove collection", str(error))
            return
        self.show_settings("Profiles")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._fullscreen_started:  # open full screen the first time it is shown
            self._fullscreen_started = True
            QTimer.singleShot(0, self._apply_fullscreen)

    def _apply_fullscreen(self) -> None:
        if self._fullscreen_pref and not self.isFullScreen():
            self.showFullScreen()

    # -- mouse pointer: hidden until the mouse moves -----------------------------------

    CURSOR_TICK_MS = 150

    @property
    def CURSOR_IDLE_MS(self) -> int:
        return int(float(self.preferences.value("general/cursor_seconds", 2.5)) * 1000)

    def _hide_cursor(self) -> None:
        if not self._cursor_hidden:
            QApplication.setOverrideCursor(QCursor(Qt.CursorShape.BlankCursor))
            self._cursor_hidden = True

    def _show_cursor(self) -> None:
        if self._cursor_hidden:
            QApplication.restoreOverrideCursor()
            self._cursor_hidden = False

    def _cursor_tick(self) -> None:
        position = QCursor.pos()
        if position != self._last_cursor_pos:  # the mouse moved: show it again
            self._last_cursor_pos = position
            self._cursor_idle_ms = 0
            self._show_cursor()
        else:
            self._cursor_idle_ms += self.CURSOR_TICK_MS
            if not self.preferences.value("general/hide_cursor", True, type=bool):
                self._show_cursor()
            elif self._cursor_idle_ms >= self.CURSOR_IDLE_MS:
                self._hide_cursor()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        focus = QApplication.focusWidget()
        if not isinstance(focus, (QLineEdit, QAbstractSpinBox, QComboBox)) and self._secret_key(event):
            return
        if event.key() == Qt.Key.Key_F11 and not event.isAutoRepeat():
            self._fullscreen_pref = not self.isFullScreen()
            if self._fullscreen_pref:
                self.showFullScreen()
            else:
                self.showNormal()
            return
        if (
            event.key() == Qt.Key.Key_X
            and not event.modifiers()
            and not event.isAutoRepeat()
            and not isinstance(focus, (QLineEdit, QAbstractSpinBox, QAbstractSlider, QComboBox))
        ):
            self._controller_action("more")
            return
        super().keyPressEvent(event)

    def _store_artwork(self, path: str, game: Game, *, background: bool) -> str:
        """Copy chosen artwork into the library, unless it already is the stored file."""
        current = game.background_artwork_path if background else game.artwork_path
        try:
            if current and os.path.samefile(path, current):
                return current
        except OSError:
            pass
        try:
            if background:
                return self.database.copy_artwork(path, game.id, background=True)
            return self.database.copy_artwork(path, game.id)
        except shutil.SameFileError:
            return path

    def _edit_game(self, game: Game) -> None:
        dialog = GameEditDialog(
            game,
            self.database.list_profiles(),
            self,
            requires_steam=self.database.get_requires_steam(game.id),
            options=self.database.get_game_options(game.id),
            pads=self.controller.pad_info(),
        )
        self._grid_refresh = None
        self.is_detail_page = True
        self.is_placeify_page = False
        dialog.saved.connect(lambda: self._save_game_edit(game, dialog))
        dialog.cancelled.connect(lambda: self.open_game(game.id))
        self._set_page(self._scroll_area(dialog))

    def _save_game_edit(self, game: Game, dialog: "GameEditDialog") -> None:
        new_title = " ".join(dialog.title_edit.text().split())
        if not new_title:
            QMessageBox.warning(self, "Title needed", "The title cannot be empty.")
            return
        artwork = dialog.artwork_path.text().strip() or None
        if artwork and not Path(artwork).is_file():
            QMessageBox.warning(self, "Artwork not found", f"Artwork file does not exist: {artwork}")
            return
        background_artwork = dialog.background_artwork_path.text().strip() or None
        if background_artwork and not Path(background_artwork).is_file():
            QMessageBox.warning(
                self,
                "Background artwork not found",
                f"Background artwork file does not exist: {background_artwork}",
            )
            return
        if artwork:
            try:
                artwork = self._store_artwork(artwork, game, background=False)
            except OSError as error:
                QMessageBox.warning(self, "Artwork not saved", str(error))
                return
        if background_artwork:
            try:
                background_artwork = self._store_artwork(
                    background_artwork, game, background=True
                )
            except OSError as error:
                QMessageBox.warning(self, "Background artwork not saved", str(error))
                return
        try:
            if new_title != game.title:
                self.database.rename_game(game.id, new_title)
            self.database.update_game_metadata(
                game.id,
                description=dialog.description.text(),
                developer=dialog.developer.text(),
                publisher=dialog.publisher.text(),
                release_date=dialog.release_date.text(),
                artwork_path=artwork,
                background_artwork_path=background_artwork,
                favorite=dialog.favorite.isChecked(),
                profile_id=dialog.profile.currentData(),
            )
            self.database.set_requires_steam(game.id, dialog.requires_steam.isChecked())
            tags = ", ".join(dict.fromkeys(t.strip() for t in dialog.tags.text().split(",") if t.strip()))
            self.database.set_game_options(
                game.id,
                extra_arguments=dialog.extra_args.text(),
                fullscreen=str(dialog.fullscreen.currentData() or ""),
                notes=dialog.notes.toPlainText(),
                tags=tags,
            )
            self.database.set_pad_first(game.id, str(dialog.pad_first.currentData() or ""))
            self.database.set_status(game.id, str(dialog.status.currentData() or ""))
            self.database.set_save_path(game.id, dialog.save_path.text())
        except (sqlite3.Error, ValueError) as error:
            QMessageBox.warning(self, "Details not saved", str(error))
            return
        self.open_game(game.id)

    def _create_collection(self) -> None:
        name, accepted = QInputDialog.getText(self, "New collection", "Collection name")
        if not accepted:
            return
        try:
            self.database.create_collection(name)
        except (ValueError, sqlite3.IntegrityError) as error:
            QMessageBox.warning(self, "Collection not created", str(error))
            return
        if not getattr(self, "is_detail_page", False):
            self.show_settings("Profiles")

    def _add_to_collection(self, game_id: int) -> None:
        collections = self.database.list_collections()
        if not collections:
            self._create_collection()
            collections = self.database.list_collections()
            if not collections:
                return
        names = [name for _, name, _ in collections]
        name, accepted = QInputDialog.getItem(
            self, "Add to collection", "Collection", names, 0, False
        )
        if not accepted:
            return
        collection_id = next(item_id for item_id, item_name, _ in collections if item_name == name)
        try:
            self.database.add_game_to_collection(collection_id, game_id)
        except sqlite3.Error as error:
            QMessageBox.warning(self, "Collection update failed", str(error))
            return
        QMessageBox.information(self, "Collection updated", f"Added to {name}.")

    # -- Placeify (built in) -------------------------------------------------------------

    def _placeify_game(self) -> Game:
        icon = ASSETS / "placeify_icon.png"
        return Game(
            id=PLACEIFY_ID,
            title="Placeify",
            path="",
            kind="executable",
            platform="MUSIC",
            profile_id=None,
            artwork_path=str(icon) if icon.is_file() else None,
            description="Built-in music player.",
            developer="",
            publisher="",
            release_date="",
            last_played=None,
            total_play_seconds=0,
            favorite=False,
            background_artwork_path=None,
            added_at="",
        )

    def _open_tile(self, game_id: int) -> None:
        if game_id == PLACEIFY_ID:
            self.open_placeify()
        else:
            self.open_game(game_id)

    def _placeify_tools_dir(self) -> Path:
        return Path(self.database.data_directory) / "placeify" / "tools"

    def _get_placeify_engine(self):
        if placeify_ui is None:
            QMessageBox.warning(
                self,
                "Placeify unavailable",
                "Placeify needs Qt's audio support (PySide6 QtMultimedia) and the 'mutagen' "
                "package. Install them and restart the launcher.",
            )
            return None
        if self._placeify_engine is None:
            try:
                root = Path(self.database.data_directory) / "placeify"
                library = placeify_backend.Library(root / "music")
                self._placeify_tools_dir().mkdir(parents=True, exist_ok=True)
                engine = placeify_ui.PlaceifyEngine(library, self.preferences, self)
            except (OSError, RuntimeError) as error:
                QMessageBox.warning(self, "Placeify couldn't start", str(error))
                return None
            engine.changed.connect(self._refresh_now_playing)
            engine.failed.connect(self._placeify_failed)
            self._placeify_engine = engine
        return self._placeify_engine

    def _placeify_failed(self, text: str) -> None:
        if not self.is_placeify_page:  # the player page shows its own message
            self.statusBar().showMessage(text, 5000)

    def _refresh_now_playing(self) -> None:
        engine = self._placeify_engine
        path = engine.current() if engine is not None else None
        if path is None:
            self.now_playing_button.hide()
            return
        info = placeify_backend.read_tags(path)
        mark = "♪" if engine.is_playing() else "⏸"
        self.now_playing_button.setText(f"{mark}  {self._short(info.title, 24)}")
        self.now_playing_button.show()

    def _pick_music_files(self, title: str = "Add music files") -> list[str]:
        dialog = FileExplorerDialog(self, mode="files", title=title)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            return list(dialog.selected_paths)
        return []

    def _leave_placeify(self) -> None:
        self.show_section(getattr(self, "detail_return_section", "Library"))

    def open_placeify(self, folder: Path | None = None) -> None:
        engine = self._get_placeify_engine()
        if engine is None:
            return
        if folder is not None and Path(folder).is_dir():
            engine.browse_dir = Path(folder)
        if not getattr(self, "is_detail_page", False):
            self.detail_return_section = self.section
        self._grid_refresh = None
        self.is_detail_page = True
        self.is_placeify_page = True
        self._detail_game_id = None
        self._set_page(
            placeify_ui.PlaceifyPage(
                engine, self._leave_placeify, self._pick_music_files, self._placeify_tools_dir()
            )
        )

    # -- General settings: display and Wi-Fi ----------------------------------------------

    def _settings_shell(self, title: str, subtitle: str = ""):
        """The frame every settings page shares: a title, then a scrolling column of cards."""
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(2, 0, 2, 4)
        outer.setSpacing(4)
        head = QLabel(title)
        set_style(head, "font-size: 20px; font-weight: 700;")
        outer.addWidget(head)
        if subtitle:
            outer.addWidget(muted_label(subtitle))
        outer.addSpacing(8)
        host = QWidget()
        layout = QVBoxLayout(host)
        layout.setContentsMargins(0, 0, 10, 8)
        layout.setSpacing(16)
        outer.addWidget(self._scroll_area(host), 1)
        return page, layout

    def _general_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell("General", "Display, start-up and network.")
        prefs = self.preferences

        display, card = settings_card("Display")
        toggle_row(
            card, "Open full screen",
            "Turn off to use a normal window. F11 switches it for now.",
            prefs.value("general/fullscreen", True, type=bool), self._set_fullscreen_setting,
        )
        toggle_row(
            card, "Full screen for games and apps",
            "Presses F11 for you, or stretches the window if that doesn't work.",
            prefs.value("general/fullscreen_games", True, type=bool),
            lambda on: prefs.setValue("general/fullscreen_games", on),
        )
        toggle_row(
            card, "Big Picture button in the top bar", "",
            prefs.value("general/show_big_picture_button", False, type=bool),
            self._set_big_picture_button_setting,
        )
        self.bp_toggle = QPushButton()
        self.bp_toggle.clicked.connect(self.toggle_big_picture)
        self._update_big_picture_controls()
        setting_row(card, "Big Picture", "Larger buttons and text. It always starts off.", self.bp_toggle)
        shortcuts = QPushButton("View")
        shortcuts.clicked.connect(self._show_shortcuts)
        setting_row(card, "Keyboard shortcuts", "", shortcuts)
        layout.addWidget(display)

        behavior, card = settings_card("Start-up and behavior")
        start_combo = QComboBox()
        start_combo.setMinimumWidth(160)
        for name in ("Home", "Library"):
            start_combo.addItem(name)
        start_combo.setCurrentText(
            "Library" if str(prefs.value("general/start_section", "Home")) in ("Games", "Apps", "Library") else "Home"
        )
        start_combo.currentTextChanged.connect(lambda text: prefs.setValue("general/start_section", text))
        setting_row(card, "Open the launcher on", "", start_combo)
        toggle_row(
            card, "Opening screen", "Play the start animation and wait for a click.",
            prefs.value("general/show_opening", True, type=bool),
            lambda on: prefs.setValue("general/show_opening", on),
        )
        toggle_row(
            card, "24-hour clock", "",
            prefs.value("general/clock_24h", False, type=bool), self._set_clock_24h,
        )
        toggle_row(
            card, "Pause music when a game starts", "Placeify resumes when you come back.",
            prefs.value("general/pause_music", True, type=bool),
            lambda on: prefs.setValue("general/pause_music", on),
        )
        toggle_row(
            card, "Hide the mouse pointer when idle", "",
            prefs.value("general/hide_cursor", True, type=bool),
            lambda on: prefs.setValue("general/hide_cursor", on),
        )
        cursor_seconds = QDoubleSpinBox()
        cursor_seconds.setRange(0.5, 30.0)
        cursor_seconds.setSingleStep(0.5)
        cursor_seconds.setDecimals(1)
        cursor_seconds.setSuffix(" s")
        cursor_seconds.setValue(float(prefs.value("general/cursor_seconds", 2.5)))
        cursor_seconds.valueChanged.connect(lambda value: prefs.setValue("general/cursor_seconds", value))
        setting_row(card, "Hide it after", "", cursor_seconds)
        layout.addWidget(behavior)

        box, box_layout = settings_card("Wi-Fi")
        head = QHBoxLayout()
        self._wifi_status = muted_label("Looking for networks…")
        self._wifi_status.setWordWrap(True)
        head.addWidget(self._wifi_status, 1)
        self._wifi_refresh_button = QPushButton("Refresh")
        self._wifi_refresh_button.clicked.connect(lambda: self._wifi_refresh())
        head.addWidget(self._wifi_refresh_button)
        self._wifi_disconnect_button = QPushButton("Disconnect")
        self._wifi_disconnect_button.setEnabled(False)
        self._wifi_disconnect_button.clicked.connect(
            lambda: self._wifi_run("disconnect", wifi.disconnect)
        )
        head.addWidget(self._wifi_disconnect_button)
        holder = QWidget()
        holder.setLayout(head)
        head.setContentsMargins(0, 8, 0, 8)
        box_layout.addWidget(holder)
        self._wifi_host = QWidget()
        self._wifi_rows = QVBoxLayout(self._wifi_host)
        self._wifi_rows.setContentsMargins(0, 4, 0, 6)
        self._wifi_rows.setSpacing(6)
        box_layout.addWidget(self._wifi_host)
        layout.addWidget(box)
        layout.addStretch(1)
        QTimer.singleShot(0, self._wifi_refresh)
        return page

    # -- library tools -----------------------------------------------------------------------

    def _library_stats(self) -> str:
        games = self.database.list_games()
        if not games:
            return "Your library is empty. Import a game to get started."
        seconds = sum(game.total_play_seconds or 0 for game in games)
        favorites = sum(1 for game in games if game.favorite)
        top = max(games, key=lambda game: game.total_play_seconds or 0)
        line = f"{len(games)} items  ·  {favorites} favorites  ·  {play_time(seconds)} played in total"
        if top.total_play_seconds:
            line += f"\nMost played: {top.title} ({play_time(top.total_play_seconds)})"
        return line

    def _check_missing_files(self) -> None:
        missing = []
        for game in self.database.list_games():
            path = str(game.path or "")
            if not path or "://" in path:
                continue  # store links and similar are not files on disk
            if not Path(path).exists():
                missing.append(game)
        if not missing:
            QMessageBox.information(self, "Missing files", "Every item in your library still has its file.")
            return
        names = "\n".join(f"• {game.title}" for game in missing[:15])
        more = f"\n…and {len(missing) - 15} more" if len(missing) > 15 else ""
        answer = QMessageBox.question(
            self,
            "Missing files",
            f"{len(missing)} item(s) point to files that no longer exist:\n\n{names}{more}\n\n"
            "Remove them from the library? (No files are deleted.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = 0
        for game in missing:
            try:
                self.database.delete_game(game.id)
                removed += 1
            except (ValueError, sqlite3.Error):
                pass
        self.statusBar().showMessage(f"Removed {removed} missing item(s).", 4000)
        self._rebuild_view()

    def _ui_settings_dict(self) -> dict:
        data = {}
        for key in self.preferences.allKeys():
            if key.startswith("accounts/"):
                continue  # never export sign-in details
            value = self.preferences.value(key)
            if isinstance(value, (str, int, float, bool)):
                data[key] = value
        return data

    def _backup_data(self) -> None:
        import tempfile

        folder = self._browse_directory("Choose where to save the backup", str(Path.home()))
        if not folder:
            return
        data_dir = Path(self.database.data_directory)
        target = Path(folder) / f"ultima-backup-{time.strftime('%Y%m%d-%H%M%S')}.zip"
        skip_dirs = {"_incoming"}
        skip_prefixes = (("placeify", "music"), ("placeify", "tools"))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            with tempfile.TemporaryDirectory() as temp:
                copy = Path(temp) / "library.sqlite3"
                destination = sqlite3.connect(copy)
                try:
                    self.database.connection.backup(destination)
                finally:
                    destination.close()
                with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.write(copy, "library.sqlite3")
                    archive.writestr("ui-settings.json", json.dumps(self._ui_settings_dict(), indent=2))
                    for path in data_dir.rglob("*"):
                        if not path.is_file():
                            continue
                        relative = path.relative_to(data_dir)
                        parts = relative.parts
                        if parts[0] in skip_dirs or any(parts[: len(p)] == p for p in skip_prefixes):
                            continue
                        if ".sqlite3" in path.name:
                            continue
                        archive.write(path, relative.as_posix())
        except (OSError, sqlite3.Error, zipfile.BadZipFile) as error:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Backup failed", str(error))
            return
        QApplication.restoreOverrideCursor()
        QMessageBox.information(self, "Backup saved", f"Saved to:\n{target}")

    def _export_ui_settings(self) -> None:
        folder = self._browse_directory("Choose where to save your UI settings", str(Path.home()))
        if not folder:
            return
        target = Path(folder) / "ultima-ui-settings.json"
        try:
            target.write_text(json.dumps(self._ui_settings_dict(), indent=2), encoding="utf-8")
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))
            return
        QMessageBox.information(self, "Settings exported", f"Saved to:\n{target}")

    def _import_ui_settings(self) -> None:
        dialog = FileExplorerDialog(self, mode="files", title="Choose a UI settings file (.json)")
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_paths:
            return
        try:
            data = json.loads(Path(dialog.selected_paths[0]).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("the file isn't a settings export")
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "Import failed", f"Couldn't read that file: {error}")
            return
        count = 0
        for key, value in data.items():
            if (
                isinstance(key, str)
                and not key.startswith("accounts/")
                and isinstance(value, (str, int, float, bool))
            ):
                self.preferences.setValue(key, value)
                count += 1
        self._apply_all()
        self.statusBar().showMessage(f"Imported {count} settings.", 4000)


    # -- watched folders, sleep timer, Up next -------------------------------------------

    def _watched_folders(self) -> list[dict]:
        try:
            data = json.loads(str(self.preferences.value("scan/folders", "[]") or "[]"))
        except ValueError:
            return []
        return [e for e in data if isinstance(e, dict) and e.get("path")]

    def _save_watched_folders(self, entries: list[dict]) -> None:
        self.preferences.setValue("scan/folders", json.dumps(entries))

    def _add_watched_folder(self) -> None:
        folder = self._browse_directory("Choose a folder to watch")
        if folder is None:
            return
        selected = self._import_profile()
        if not isinstance(selected, EmulatorProfile):
            QMessageBox.warning(self, "Emulator required", "Choose the emulator profile these ROMs use.")
            return
        platform = self._select_platform(selected)
        if platform is False:
            return
        entries = [e for e in self._watched_folders() if e["path"] != str(folder)]
        entries.append({"path": str(folder), "profile_id": selected.id, "platform": platform or ""})
        self._save_watched_folders(entries)
        self._scan_watched_folders()
        self.show_settings("Library")

    def _remove_watched_folder(self, entry: dict) -> None:
        self._save_watched_folders([e for e in self._watched_folders() if e["path"] != entry["path"]])
        self.show_settings("Library")

    def _scan_watched_folders(self, quiet: bool = False) -> None:
        entries = self._watched_folders()
        if not entries:
            if not quiet:
                QMessageBox.information(self, "Watched folders", "No folders yet. Add one in Settings > Library.")
            return
        before = len(self.database.list_games())
        problems = []
        for entry in entries:
            if not Path(entry["path"]).is_dir():
                problems.append(f"{entry['path']} was not found")
                continue
            try:
                self.library.import_directory(
                    Path(entry["path"]), profile_id=entry.get("profile_id"), platform=entry.get("platform", "")
                )
            except (OSError, ValueError, sqlite3.Error) as error:
                problems.append(f"{entry['path']}: {error}")
        added = len(self.database.list_games()) - before
        if added > 0 and self.section == "Library" and not getattr(self, "is_detail_page", False):
            self.show_section("Library")
        message = f"Watched folders: {added} new item{'s' if added != 1 else ''}"
        if quiet and not problems:
            if added:
                self.statusBar().showMessage(message, 6000)
            return
        if problems:
            message += "\n\n" + "\n".join(problems)
        QMessageBox.information(self, "Watched folders", message)

    def _pick_sleep_timer(self) -> None:
        labels = ["Off", "30 minutes", "45 minutes", "1 hour", "90 minutes", "2 hours", "3 hours"]
        minutes = [0, 30, 45, 60, 90, 120, 180]
        current = minutes.index(int(self.preferences.value("sleep/minutes", 0))) if int(self.preferences.value("sleep/minutes", 0)) in minutes else 0
        value, accepted = QInputDialog.getItem(self, "Sleep timer", "Pause the game after", labels, current, False)
        if accepted:
            self.preferences.setValue("sleep/minutes", minutes[labels.index(value)])
            if self.launch_manager.current_launch() is not None:
                self._start_sleep_timer()

    def _start_sleep_timer(self, minutes: int | None = None) -> None:
        timer = getattr(self, "_sleep_timer", None)
        if timer is None:
            timer = QTimer(self)
            timer.setSingleShot(True)
            timer.timeout.connect(self._sleep_timer_fired)
            self._sleep_timer = timer
        timer.stop()
        minutes = int(self.preferences.value("sleep/minutes", 0)) if minutes is None else minutes
        current = self.launch_manager.current_launch()
        if minutes > 0 and current is not None:
            self._sleep_game_id = current.game_id
            timer.start(minutes * 60 * 1000)

    def _sleep_timer_fired(self) -> None:
        current = self.launch_manager.current_launch()
        if current is None or current.game_id != getattr(self, "_sleep_game_id", None):
            return
        if not current.paused:
            self._pause_running_game()
        box = QMessageBox(self)
        box.setWindowTitle("Sleep timer")
        box.setText("Time is up. Keep playing for 15 more minutes?")
        box.setInformativeText("The game is paused. If you don't answer, it will be closed in 90 seconds.")
        keep = box.addButton("Keep playing 15 min", QMessageBox.ButtonRole.AcceptRole)
        stop = box.addButton("Close the game", QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(keep)
        auto = QTimer(box)
        auto.setSingleShot(True)
        auto.timeout.connect(stop.click)
        auto.start(90_000)
        self.showNormal() if not self.isFullScreen() else None
        self.raise_()
        self.activateWindow()
        box.exec()
        auto.stop()
        if box.clickedButton() is keep:
            if self.launch_manager.current_launch() is not None:
                self._resume_game()
                self._start_sleep_timer(15)
        else:
            self._close_current_game()
            self.statusBar().showMessage("Sleep timer closed the game.", 6000)

    def _toggle_queue(self, game_id: int) -> None:
        if game_id in self.database.queue_ids():
            self.database.queue_remove(game_id)
        else:
            self.database.queue_add(game_id)
            self.database.set_status(game_id, "")
        if getattr(self, "is_detail_page", False) and getattr(self, "_detail_game_id", None) == game_id:
            self.open_game(game_id)

    def show_up_next(self) -> None:
        ids = self.database.queue_ids()
        games = [g for g in (self.database.get_game(i) for i in ids) if g is not None]
        page, layout = self._extra_page("Up next", f"{len(games)} game{'s' if len(games) != 1 else ''} lined up")
        if not games:
            layout.addWidget(muted_label("Nothing queued. Open a game and press Add to Up next."))
        for position, game in enumerate(games):
            card = panel()
            row = QHBoxLayout(card)
            row.setContentsMargins(18, 10, 14, 10)
            row.setSpacing(8)
            number = QLabel(str(position + 1))
            set_style(number, "font-size: 20px; font-weight: 800;")
            number.setMinimumWidth(28)
            row.addWidget(number)
            title_box = QVBoxLayout()
            title_box.setSpacing(0)
            title_box.addWidget(QLabel(self._short(game.title, 40)))
            title_box.addWidget(muted_label(game.platform or game.kind.title()))
            row.addLayout(title_box, 1)
            for label, callback in (
                ("Play", lambda checked=False, g=game: self._launch_game(g)),
                ("Up", lambda checked=False, g=game: (self.database.queue_move(g.id, -1), self.show_up_next())),
                ("Down", lambda checked=False, g=game: (self.database.queue_move(g.id, 1), self.show_up_next())),
                ("Finished", lambda checked=False, g=game: (self.database.queue_remove(g.id), self.database.set_status(g.id, "finished"), self.show_up_next())),
                ("Remove", lambda checked=False, g=game: (self.database.queue_remove(g.id), self.show_up_next())),
            ):
                button = QPushButton(label)
                if label == "Play":
                    button.setProperty("primary", True)
                button.clicked.connect(callback)
                row.addWidget(button)
            layout.addWidget(card)
        layout.addStretch(1)
        self._set_page(self._scroll_area(page))

    # -- goals, achievements, limits, saves, export ------------------------------------------

    def _today_seconds(self) -> int:
        today = dt.date.today()
        return sum(
            int(r["elapsed_seconds"] or 0)
            for r in self.database.play_sessions_since(2)
            if self._local_time(r["started_at"]).date() == today
        )

    def _within_daily_limit(self) -> bool:
        minutes = int(self.preferences.value("limit/daily_minutes", 0))
        if minutes <= 0 or self._today_seconds() < minutes * 60:
            return True
        answer = QMessageBox.question(
            self, "Daily limit reached",
            f"You've played {play_time(self._today_seconds())} today, past your {minutes // 60}h limit. Play anyway?",
        )
        return answer == QMessageBox.StandardButton.Yes

    def _pick_daily_limit(self) -> None:
        labels = ["Off", "1 hour", "2 hours", "3 hours", "4 hours", "6 hours"]
        minutes = [0, 60, 120, 180, 240, 360]
        saved = int(self.preferences.value("limit/daily_minutes", 0))
        value, accepted = QInputDialog.getItem(
            self, "Daily play limit", "Ask before launching after",
            labels, minutes.index(saved) if saved in minutes else 0, False,
        )
        if accepted:
            self.preferences.setValue("limit/daily_minutes", minutes[labels.index(value)])

    def _export_csv(self) -> None:
        target, _ = QFileDialog.getSaveFileName(
            self, "Export library", str(Path.home() / "library.csv"), "CSV files (*.csv)"
        )
        if not target:
            return
        tags = self.database.all_game_tags()
        statuses = self.database.all_game_status()
        try:
            with open(target, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["Title", "Platform", "Type", "Hours played", "Favorite", "Status", "Tags", "Path"])
                for game in self.database.list_games():
                    writer.writerow([
                        game.title, game.platform or "", game.kind,
                        round((game.total_play_seconds or 0) / 3600, 2),
                        "yes" if game.favorite else "", statuses.get(game.id, ""),
                        ", ".join(tags.get(game.id, [])), game.path,
                    ])
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))
            return
        self.statusBar().showMessage(f"Library exported to {target}", 6000)

    # save backups: a zip of the game's save folder before each launch, last five kept

    def _save_backup_dir(self, game: Game) -> Path:
        return Path(self.database.data_directory) / "save_backups" / str(game.id)

    def _backup_saves(self, game: Game, announce: bool = False) -> None:
        source = self.database.get_game_options(game.id).get("save_path", "")
        if not source or not Path(source).is_dir():
            if announce:
                QMessageBox.information(self, "Save backup", "Set an existing save folder in Edit details first.")
            return
        files = [p for p in Path(source).rglob("*") if p.is_file()]
        try:
            size = sum(p.stat().st_size for p in files)
        except OSError:
            size = 0
        if size > 300 * 1024 * 1024:
            if announce:
                QMessageBox.information(self, "Save backup", "That save folder is over 300 MB, so it was not backed up.")
            return
        folder = self._save_backup_dir(game)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"{time.strftime('%Y%m%d-%H%M%S')}.zip"
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
                for path in files:
                    archive.write(path, path.relative_to(source))
            for old in sorted(folder.glob("*.zip"))[:-5]:
                old.unlink()
        except OSError as error:
            if announce:
                QMessageBox.warning(self, "Save backup failed", str(error))
            return
        if announce:
            self.statusBar().showMessage(f"Saves backed up ({len(files)} files)", 5000)

    def _restore_saves(self, game: Game) -> None:
        source = self.database.get_game_options(game.id).get("save_path", "")
        backups = sorted(self._save_backup_dir(game).glob("*.zip"), reverse=True)
        if not source or not backups:
            QMessageBox.information(self, "Restore saves", "No backups yet for this game.")
            return
        names = [b.stem for b in backups]
        choice, accepted = QInputDialog.getItem(self, "Restore saves", "Backup to restore", names, 0, False)
        if not accepted:
            return
        if self.launch_manager.current_launch() is not None:
            QMessageBox.warning(self, "Restore saves", "Close the running game first.")
            return
        if QMessageBox.question(
            self, "Restore saves", "This replaces the current save files with that backup. Continue?"
        ) != QMessageBox.StandardButton.Yes:
            return
        self._backup_saves(game)  # keep what is there now as the newest backup
        root = Path(source).resolve()
        try:
            with zipfile.ZipFile(backups[names.index(choice)]) as archive:
                for member in archive.namelist():
                    destination = (root / member).resolve()
                    if root not in destination.parents and destination != root:
                        continue  # never write outside the save folder
                    if member.endswith("/"):
                        destination.mkdir(parents=True, exist_ok=True)
                        continue
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(archive.read(member))
        except (OSError, zipfile.BadZipFile) as error:
            QMessageBox.warning(self, "Restore failed", str(error))
            return
        self.statusBar().showMessage("Saves restored", 5000)

    # Each achievement: (name, how to earn it, test, reward). Rewards unlock themes and features.
    ACHIEVEMENTS = (
        ("First session", "Play any game", lambda m: m["sessions"] >= 1, "Profile badge on Home"),
        ("Regular", "25 play sessions", lambda m: m["sessions"] >= 25, ""),
        ("Centurion", "100 play sessions", lambda m: m["sessions"] >= 100, ""),
        ("Getting started", "10 hours played in total", lambda m: m["hours"] >= 10, "Aurora theme"),
        ("Dedicated", "50 hours played in total", lambda m: m["hours"] >= 50, "Custom colours editor and the Custom theme"),
        ("Veteran", "100 hours played in total", lambda m: m["hours"] >= 100, "Crimson Night theme"),
        ("Legend", "500 hours played in total", lambda m: m["hours"] >= 500, "Legend rank title"),
        ("On a roll", "Play 7 days in a row", lambda m: m["best_streak"] >= 7, "Citrus theme"),
        ("Unstoppable", "Play 30 days in a row", lambda m: m["best_streak"] >= 30, ""),
        ("Explorer", "Play 10 different games", lambda m: m["distinct"] >= 10, "Glacier theme"),
        ("Collector", "Have 25 items in the library", lambda m: m["library"] >= 25, ""),
        ("Hoarder", "Have 100 items in the library", lambda m: m["library"] >= 100, ""),
        ("Completionist", "Mark 5 games as finished", lambda m: m["finished"] >= 5, "Gold Rush theme"),
        ("Night owl", "Start a session between midnight and 4am", lambda m: m["night"], "Moonlight theme and automatic night theme"),
        ("Early bird", "Start a session between 5am and 8am", lambda m: m["early"], "Daybreak theme"),
        ("Marathon", "A single session over 3 hours", lambda m: m["longest"] >= 3 * 3600, "Nebula theme"),
        ("Multi-platform", "Play on 4 different systems", lambda m: m["platforms"] >= 4, ""),
        ("Goal getter", "Reach your weekly goal", lambda m: m["goal_met"], ""),
        ("Fan favourite", "Favourite 5 games", lambda m: m["favorites"] >= 5, ""),
        ("Curator", "Tag 5 games", lambda m: m["tagged"] >= 5, ""),
        ("Planner", "Have 5 games in Up next", lambda m: m["queued"] >= 5, ""),
        ("Safe keeper", "Back up a game's saves", lambda m: m["backups"], ""),
    )
    RANKS = ((0, "Rookie"), (3, "Regular"), (6, "Enthusiast"), (10, "Veteran"), (15, "Elite"), (21, "Legend"))

    def _achievement_metrics(self) -> dict:
        sessions = self.database.play_sessions_since(3650)
        per_day: dict[dt.date, int] = {}
        for r in sessions:
            day = self._local_time(r["started_at"]).date()
            per_day[day] = per_day.get(day, 0) + int(r["elapsed_seconds"] or 0)
        days = sorted(per_day)
        best = run = 0
        previous = None
        for day in days:
            run = run + 1 if previous is not None and (day - previous).days == 1 else 1
            best = max(best, run)
            previous = day
        goal = int(self.preferences.value("goals/weekly_hours", 10)) * 3600
        goal_met = any(
            sum(per_day.get(day - dt.timedelta(days=k), 0) for k in range(7)) >= goal for day in days
        )
        games = self.database.list_games()
        backups = (Path(self.database.data_directory) / "save_backups")
        return {
            "sessions": len(sessions),
            "hours": sum(g.total_play_seconds or 0 for g in games) / 3600,
            "best_streak": best,
            "distinct": len({r["game_id"] for r in sessions}),
            "library": len(games),
            "finished": sum(1 for v in self.database.all_game_status().values() if v == "finished"),
            "night": any(self._local_time(r["started_at"]).hour < 4 for r in sessions),
            "early": any(5 <= self._local_time(r["started_at"]).hour < 8 for r in sessions),
            "longest": max([int(r["elapsed_seconds"] or 0) for r in sessions] or [0]),
            "platforms": len({r.get("platform") for r in sessions if r.get("platform")}),
            "goal_met": goal_met,
            "favorites": sum(1 for g in games if g.favorite),
            "tagged": len(self.database.all_game_tags()),
            "queued": len(self.database.queue_ids()),
            "backups": backups.is_dir() and any(backups.glob("*/*.zip")),
        }

    def _unlocked_achievements(self) -> set[str]:
        return {n for n in str(self.preferences.value("achievements/unlocked", "") or "").split("|") if n}

    def _check_achievements(self, announce: bool = True) -> None:
        """Record newly earned achievements and tell the player what they unlocked."""
        try:
            metrics = self._achievement_metrics()
        except (sqlite3.Error, OSError):
            return
        known = self._unlocked_achievements()
        first_run = not self.preferences.contains("achievements/unlocked")
        fresh = [a for a in self.ACHIEVEMENTS if a[0] not in known and a[2](metrics)]
        if not fresh and not first_run:
            return
        self.preferences.setValue("achievements/unlocked", "|".join(sorted(known | {a[0] for a in fresh})))
        if fresh and announce and not first_run:
            lines = [f"Achievement unlocked: {a[0]}" + (f"  -  {a[3]}" if a[3] else "") for a in fresh]
            self._toast("\n".join(lines))
            if self.section == "Achievements" and not getattr(self, "is_detail_page", False):
                self.show_section("Achievements")
        elif first_run and fresh:
            self.statusBar().showMessage(f"{len(fresh)} achievements already earned", 5000)

    def _toast(self, text: str) -> None:
        old = getattr(self, "_toast_label", None)
        if old is not None:
            try:
                old.deleteLater()
            except RuntimeError:
                pass
        label = QLabel(text, self)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_style(
            label,
            f"background: rgba(14, 19, 25, 0.96); color: #f4f7fb; border: 1px solid {ACCENT_HEX}; "
            "border-radius: 16px; padding: 14px 26px; font-size: 14px; font-weight: 700;",
        )
        label.adjustSize()
        label.move(max(10, (self.width() - label.width()) // 2), max(10, self.height() - label.height() - 90))
        label.show()
        label.raise_()
        self._toast_label = label
        QTimer.singleShot(7000, label.deleteLater)

    def _rank(self) -> tuple[str, int, int | None]:
        """Rank title, achievements earned, and how many the next rank needs."""
        count = len(self._unlocked_achievements() & {a[0] for a in self.ACHIEVEMENTS})
        title, upcoming = self.RANKS[0][1], None
        for index, (needed, name) in enumerate(self.RANKS):
            if count >= needed:
                title = name
                upcoming = self.RANKS[index + 1][0] if index + 1 < len(self.RANKS) else None
        return title, count, upcoming

    def _profile_line(self) -> str:
        title = self._rank()[0]
        badge = str(self.preferences.value("profile/badge", "") or "")
        if badge and badge in self._unlocked_achievements():
            return f"{title}  ·  {badge}"
        return title

    def _feature_unlocked(self, achievement: str) -> bool:
        return achievement in self._unlocked_achievements()

    def show_goals(self) -> None:
        self.show_section("Achievements")

    def _achievements_page(self) -> QWidget:
        self._check_achievements(announce=False)
        unlocked = self._unlocked_achievements()
        title, count, upcoming = self._rank()
        total = len(self.ACHIEVEMENTS)
        page, layout = self._settings_shell(
            "Achievements", f"{title}  ·  {count} of {total} earned"
        )
        prefs = self.preferences

        rank_box, card = settings_card("Rank")
        bar = QProgressBar()
        bar.setRange(0, max(1, upcoming or count or 1))
        bar.setValue(count if upcoming else max(1, count))
        bar.setTextVisible(False)
        bar.setFixedHeight(10)
        bar.setMinimumWidth(240)
        setting_row(
            card, title,
            f"{upcoming - count} more for the next rank" if upcoming else "Top rank reached.",
            bar,
        )
        today = dt.date.today()
        week = sum(
            int(r["elapsed_seconds"] or 0)
            for r in self.database.play_sessions_since(8)
            if self._local_time(r["started_at"]).date() > today - dt.timedelta(days=7)
        )
        goal_hours = int(prefs.value("goals/weekly_hours", 10))
        goal_bar = QProgressBar()
        goal_bar.setRange(0, max(1, goal_hours * 3600))
        goal_bar.setValue(min(week, goal_hours * 3600))
        goal_bar.setTextVisible(False)
        goal_bar.setFixedHeight(10)
        goal_bar.setMinimumWidth(240)
        change = QPushButton("Change goal")

        def set_goal() -> None:
            value, accepted = QInputDialog.getInt(self, "Weekly goal", "Hours per week", goal_hours, 1, 100)
            if accepted:
                prefs.setValue("goals/weekly_hours", value)
                self.show_section("Achievements")

        change.clicked.connect(set_goal)
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, 0, 0, 0)
        holder_layout.addWidget(goal_bar)
        holder_layout.addWidget(change)
        setting_row(card, "Weekly goal", f"{play_time(week)} of {goal_hours}h this week", holder)
        if "First session" in unlocked:
            badge_box = QComboBox()
            badge_box.setMinimumWidth(190)
            badge_box.addItem("No badge", "")
            for achievement in self.ACHIEVEMENTS:
                if achievement[0] in unlocked:
                    badge_box.addItem(achievement[0], achievement[0])
            badge_box.setCurrentIndex(max(0, badge_box.findData(str(prefs.value("profile/badge", "")))))
            badge_box.currentIndexChanged.connect(lambda _i: prefs.setValue("profile/badge", badge_box.currentData() or ""))
            setting_row(card, "Profile badge", "Shown next to your rank on Home.", badge_box)
        layout.addWidget(rank_box)

        rewards, card = settings_card("Rewards")
        for name, description, _check, reward in self.ACHIEVEMENTS:
            if not reward:
                continue
            state = QLabel("Unlocked" if name in unlocked else f"Needs: {name}")
            if name in unlocked:
                set_style(state, f"font-weight: 800; color: {ACCENT_HEX};")
            setting_row(card, reward, "", state)
        layout.addWidget(rewards)

        board, card = settings_card("All achievements")
        for name, description, _check, reward in self.ACHIEVEMENTS:
            done = name in unlocked
            state = QLabel("Unlocked" if done else "Locked")
            if done:
                set_style(state, f"font-weight: 800; color: {ACCENT_HEX};")
            setting_row(card, name, description, state)
        layout.addWidget(board)
        layout.addStretch(1)
        return page

    # custom colours and automatic night theme (earned features)

    def _load_custom_theme(self) -> None:
        prefs = self.preferences
        themes.set_custom(
            str(prefs.value("custom/accent", "#7aa2f7")),
            float(prefs.value("custom/hue", 225)),
            float(prefs.value("custom/light", 1.0)),
        )

    def _custom_colours_card(self) -> QFrame:
        box, card = settings_card("Custom colours")
        prefs = self.preferences
        if not self._feature_unlocked("Dedicated"):
            setting_row(card, "Locked", "Earn the Dedicated achievement (50 hours played) to design your own theme.")
            return box
        state = {"timer": None}

        def apply_now() -> None:
            self._load_custom_theme()
            if themes.current().name == "Custom":
                self._restyle_chrome()
            else:
                self._set_theme("Custom")
                return
            QTimer.singleShot(0, lambda: None)

        def changed() -> None:
            if state["timer"] is None:
                timer = QTimer(self)
                timer.setSingleShot(True)
                timer.timeout.connect(apply_now)
                state["timer"] = timer
            state["timer"].start(450)

        accent_button = QPushButton("Pick colour")
        swatch = str(prefs.value("custom/accent", "#7aa2f7"))
        set_style(accent_button, f"border-left: 14px solid {swatch};")

        def pick_accent() -> None:
            color = QColorDialog.getColor(QColor(str(prefs.value("custom/accent", "#7aa2f7"))), self, "Accent colour")
            if color.isValid():
                prefs.setValue("custom/accent", color.name())
                apply_now()
                self.show_settings("Appearance")

        accent_button.clicked.connect(pick_accent)
        setting_row(card, "Accent colour", "Buttons, highlights and glows.", accent_button)
        hue = QSlider(Qt.Orientation.Horizontal)
        hue.setRange(0, 359)
        hue.setMinimumWidth(220)
        hue.setValue(int(float(prefs.value("custom/hue", 225))))
        hue.valueChanged.connect(lambda v: (prefs.setValue("custom/hue", v), changed()))
        setting_row(card, "Background tint", "The colour the dark surfaces lean towards.", hue)
        light = QSlider(Qt.Orientation.Horizontal)
        light.setRange(40, 160)
        light.setMinimumWidth(220)
        light.setValue(int(float(prefs.value("custom/light", 1.0)) * 100))
        light.valueChanged.connect(lambda v: (prefs.setValue("custom/light", v / 100), changed()))
        setting_row(card, "Brightness", "Darker for OLED screens, lighter for bright rooms.", light)
        use = QPushButton("Use Custom theme")
        use.clicked.connect(lambda: (self._load_custom_theme(), self._set_theme("Custom")))
        setting_row(card, "Apply", "", use)
        return box

    def _auto_night_card(self) -> QFrame | None:
        if not self._feature_unlocked("Night owl"):
            return None
        box, card = settings_card("Automatic night theme")
        toggle_row(
            card, "Switch to Moonlight at night",
            "From 8pm to 7am the Moonlight theme is used, then your own theme comes back.",
            self.preferences.value("appearance/auto_night", False, type=bool),
            lambda on: (self.preferences.setValue("appearance/auto_night", on), setattr(self, "_auto_state", None), self._auto_theme_tick()),
        )
        return box

    def _auto_theme_tick(self) -> None:
        if getattr(self, "stack", None) is None:
            return
        if not self.preferences.value("appearance/auto_night", False, type=bool):
            return
        if not self._feature_unlocked("Night owl"):
            return
        hour = time.localtime().tm_hour
        state = "night" if (hour >= 20 or hour < 7) else "day"
        if state == getattr(self, "_auto_state", None):
            return
        self._auto_state = state
        current = themes.current().name
        if state == "night" and current != "Moonlight":
            self.preferences.setValue("appearance/day_theme", current)
            self._set_theme("Moonlight")
        elif state == "day" and current == "Moonlight":
            self._set_theme(str(self.preferences.value("appearance/day_theme", themes.DEFAULT_THEME)))

    # -- play history, gallery and cover art -------------------------------------------

    @staticmethod
    def _local_time(stamp: str) -> dt.datetime:
        try:
            moment = dt.datetime.strptime(stamp[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return dt.datetime.now()
        return moment.replace(tzinfo=dt.timezone.utc).astimezone().replace(tzinfo=None)

    def _extra_page(self, title: str, subtitle: str = "") -> tuple[QWidget, QVBoxLayout]:
        self._grid_refresh = None
        self.is_detail_page = True
        self.is_placeify_page = False
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 4, 10)
        layout.setSpacing(14)
        back = QPushButton("\u2190  Back")
        back.setProperty("pill", True)
        back.clicked.connect(lambda: self.show_section(self.section))
        layout.addWidget(back, 0, Qt.AlignmentFlag.AlignLeft)
        heading = QLabel(title)
        set_style(heading, "font-size: 26px; font-weight: 800;")
        layout.addWidget(heading)
        if subtitle:
            layout.addWidget(muted_label(subtitle))
        return page, layout

    def show_history(self) -> None:
        sessions = self.database.play_sessions_since(400)
        today = dt.date.today()
        per_day: dict[dt.date, int] = {}
        per_game: dict[str, int] = {}
        for row in sessions:
            when = self._local_time(row["started_at"])
            seconds = int(row["elapsed_seconds"] or 0)
            per_day[when.date()] = per_day.get(when.date(), 0) + seconds
            if when.date() >= today - dt.timedelta(days=29):
                per_game[row["title"]] = per_game.get(row["title"], 0) + seconds
        week = sum(v for d, v in per_day.items() if d > today - dt.timedelta(days=7))
        month = sum(v for d, v in per_day.items() if d > today - dt.timedelta(days=30))
        streak = 0
        day = today if per_day.get(today) else today - dt.timedelta(days=1)
        while per_day.get(day):
            streak += 1
            day -= dt.timedelta(days=1)
        page, layout = self._extra_page("Play history", "Based on the sessions recorded by this launcher.")
        stats = QHBoxLayout()
        stats.setSpacing(12)
        top_game = max(per_game.items(), key=lambda kv: kv[1])[0] if per_game else "-"
        for label, value in (
            ("Last 7 days", play_time(week)),
            ("Last 30 days", play_time(month)),
            ("Day streak", f"{streak} day{'s' if streak != 1 else ''}"),
            ("Most played (30 days)", self._short(top_game, 22)),
        ):
            card = panel()
            card_layout = QVBoxLayout(card)
            card_layout.setContentsMargins(18, 14, 18, 14)
            card_layout.setSpacing(2)
            card_layout.addWidget(eyebrow(label))
            big = QLabel(value)
            set_style(big, "font-size: 20px; font-weight: 800;")
            card_layout.addWidget(big)
            stats.addWidget(card, 1)
        layout.addLayout(stats)
        days = [today - dt.timedelta(days=13 - i) for i in range(14)]
        layout.addWidget(eyebrow("Last 14 days"))
        layout.addWidget(DayBars([per_day.get(d, 0) for d in days], [f"{d.day}" for d in days]))
        by_platform: dict[str, int] = {}
        for row in sessions:
            if self._local_time(row["started_at"]).date() >= today - dt.timedelta(days=29):
                key = row.get("platform") or "Applications"
                by_platform[key] = by_platform.get(key, 0) + int(row["elapsed_seconds"] or 0)
        if by_platform:
            layout.addWidget(eyebrow("By platform, last 30 days"))
            biggest = max(by_platform.values()) or 1
            for name, seconds in sorted(by_platform.items(), key=lambda kv: -kv[1])[:8]:
                line = QHBoxLayout()
                label = QLabel(self._short(name, 22))
                label.setMinimumWidth(170)
                line.addWidget(label)
                bar = QProgressBar()
                bar.setRange(0, biggest)
                bar.setValue(seconds)
                bar.setTextVisible(False)
                bar.setFixedHeight(10)
                line.addWidget(bar, 1)
                line.addWidget(muted_label(play_time(seconds)))
                holder = QWidget()
                holder.setLayout(line)
                layout.addWidget(holder)
        layout.addWidget(eyebrow("Recent sessions"))
        if not sessions:
            layout.addWidget(muted_label("Nothing recorded yet. Play something and it will show up here."))
        for row in sessions[:30]:
            when = self._local_time(row["started_at"])
            line = QHBoxLayout()
            name = QLabel(self._short(row["title"], 44))
            line.addWidget(name, 1)
            line.addWidget(muted_label(f"{when:%a %d %b, %H:%M}"))
            line.addWidget(muted_label(play_time(row["elapsed_seconds"]) if row["elapsed_seconds"] else "in progress"))
            holder = QWidget()
            holder.setLayout(line)
            layout.addWidget(holder)
        layout.addStretch(1)
        self._set_page(self._scroll_area(page))

    IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".bmp", ".webp"}

    def _gallery_folders(self) -> list[Path]:
        folders: list[Path] = []
        home = Path.home()
        for guess in (home / "Pictures" / "Screenshots", home / "Videos" / "Captures"):
            folders.append(guess)
        saved = str(self.preferences.value("gallery/folders", "") or "")
        folders += [Path(line) for line in saved.split("\n") if line.strip()]
        for profile in self.database.list_profiles():
            exe = getattr(profile, "executable_path", "")
            if exe:
                folders.append(Path(exe).parent / "screenshots")
        seen, result = set(), []
        for folder in folders:
            key = str(folder).lower()
            if key not in seen and folder.is_dir():
                seen.add(key)
                result.append(folder)
        return result

    def _gallery_images(self, game: Game | None) -> list[Path]:
        found: list[tuple[float, Path]] = []
        for folder in self._gallery_folders():
            count = 0
            for path in folder.rglob("*"):
                if path.suffix.lower() in self.IMAGE_TYPES:
                    try:
                        found.append((path.stat().st_mtime, path))
                    except OSError:
                        continue
                    count += 1
                    if count > 4000:
                        break
        found.sort(key=lambda item: item[0], reverse=True)
        images = [path for _, path in found]
        if game is not None:
            words = [w for w in re.split(r"[^a-z0-9]+", game.title.lower()) if len(w) > 1]
            if words:
                def hit(path: Path) -> bool:
                    text = re.sub(r"[^a-z0-9]+", " ", f"{path.parent.name} {path.stem}".lower())
                    return all(w in text for w in words)
                images = [p for p in images if hit(p)]
        return images

    def _choose_gallery_folders(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Add a screenshot folder")
        if not folder:
            return
        saved = [l for l in str(self.preferences.value("gallery/folders", "") or "").split("\n") if l]
        if folder not in saved:
            saved.append(folder)
        self.preferences.setValue("gallery/folders", "\n".join(saved))
        self.statusBar().showMessage(f"Added {folder} to the screenshot gallery", 4000)

    def show_gallery(self, game_id: int | None = None) -> None:
        game = self.database.get_game(game_id) if isinstance(game_id, int) else None
        images = self._gallery_images(game)
        page, layout = self._extra_page(
            f"Screenshots: {game.title}" if game else "Screenshot gallery",
            f"{len(images)} image{'s' if len(images) != 1 else ''} found"
            + ("  \u00b7  matched on the game's title in the file or folder name" if game else ""),
        )
        if not images:
            layout.addWidget(muted_label(
                "No screenshots found. Add a folder in Settings > Library > Screenshot folders."
            ))
            add = QPushButton("Add a folder")
            add.clicked.connect(lambda: (self._choose_gallery_folders(), self.show_gallery(game_id)))
            layout.addWidget(add, 0, Qt.AlignmentFlag.AlignLeft)
        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setSpacing(10)
        layout.addWidget(grid_host)
        more = QPushButton("Show more")
        layout.addWidget(more, 0, Qt.AlignmentFlag.AlignLeft)
        state = {"shown": 0}
        columns = 4

        def add_batch() -> None:
            for path in images[state["shown"] : state["shown"] + 24]:
                index = state["shown"]
                pixmap = QPixmap(str(path)).scaled(
                    240, 135, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
                )
                button = QPushButton()
                button.setIcon(QIcon(pixmap))
                button.setIconSize(pixmap.size())
                button.setFixedSize(256, 150)
                button.setToolTip(path.name)
                button.clicked.connect(lambda checked=False, i=index: ScreenshotViewer(images, i, self).exec())
                grid.addWidget(button, index // columns, index % columns)
                state["shown"] += 1
            more.setVisible(state["shown"] < len(images))

        more.clicked.connect(add_batch)
        add_batch()
        layout.addStretch(1)
        self._set_page(self._scroll_area(page))

    def _save_cover_bytes(self, game: Game, data: bytes) -> None:
        target = self.database.artwork_directory / f"{game.id}_found.png"
        target.write_bytes(data)
        stored = self.database.copy_artwork(target, game.id)
        self.database.update_game_metadata(
            game.id,
            description=game.description, developer=game.developer, publisher=game.publisher,
            release_date=game.release_date, artwork_path=stored,
            background_artwork_path=game.background_artwork_path,
            favorite=game.favorite, profile_id=game.profile_id,
        )
        try:
            target.unlink()
        except OSError:
            pass

    def _find_cover_for(self, game: Game) -> None:
        if artwork.system_folder(game.platform or "") is None:
            QMessageBox.information(
                self, "Cover art",
                "This game's platform isn't one the cover server knows. Set its platform "
                "(for example NES, SNES, Game Boy Advance) or add the art yourself in Edit details.",
            )
            return
        self.statusBar().showMessage(f"Looking for cover art for {game.title}...")
        task = AuthTask(lambda: artwork.find_cover(game.title, game.platform or "", game.path), self, game)
        task.done.connect(self._cover_found)
        self._cover_tasks = getattr(self, "_cover_tasks", []) + [task]
        task.start()

    def _cover_found(self, game, data, error) -> None:
        if error is not None or not data:
            self.statusBar().showMessage(f"No cover found for {game.title}", 5000)
            return
        try:
            self._save_cover_bytes(game, data)
        except (OSError, sqlite3.Error, ValueError) as caught:
            QMessageBox.warning(self, "Cover not saved", str(caught))
            return
        self.statusBar().showMessage(f"Cover added for {game.title}", 5000)
        if getattr(self, "is_detail_page", False) and getattr(self, "_detail_game_id", None) == game.id:
            self.open_game(game.id)

    def _find_missing_covers(self) -> None:
        missing = [
            g for g in self.database.list_games()
            if not g.artwork_path and artwork.system_folder(g.platform or "")
        ]
        if not missing:
            QMessageBox.information(self, "Cover art", "Every game with a known platform already has a cover.")
            return
        if QMessageBox.question(
            self, "Find cover art",
            f"Look up box art online for {len(missing)} game(s)? This can take a while.",
        ) != QMessageBox.StandardButton.Yes:
            return
        progress = QProgressDialog("Finding covers...", "Stop", 0, len(missing), self)
        progress.setWindowModality(Qt.WindowModality.WindowModal)
        progress.setMinimumDuration(0)
        results = {"found": 0, "done": 0}
        queue = list(missing)

        def next_one() -> None:
            if progress.wasCanceled() or not queue:
                progress.close()
                self.statusBar().showMessage(f"Covers found: {results['found']} of {results['done']} looked up", 8000)
                self._rebuild_view()
                return
            game = queue.pop(0)
            progress.setLabelText(game.title)
            task = AuthTask(lambda g=game: artwork.find_cover(g.title, g.platform or "", g.path), self, game)

            def finished(g, data, error) -> None:
                results["done"] += 1
                progress.setValue(results["done"])
                if data and error is None:
                    try:
                        self._save_cover_bytes(g, data)
                        results["found"] += 1
                    except (OSError, sqlite3.Error, ValueError):
                        pass
                next_one()

            task.done.connect(finished)
            self._cover_tasks = getattr(self, "_cover_tasks", []) + [task]
            task.start()

        next_one()

    def _find_duplicates(self) -> None:
        groups: dict[str, list] = {}
        for game in self.database.list_games():
            key = (game.title or "").strip().lower()
            groups.setdefault(key, []).append(game)
        extras = []
        for items in groups.values():
            if len(items) > 1:
                items.sort(key=lambda game: game.id)
                extras.extend(items[1:])  # keep the oldest entry
        if not extras:
            QMessageBox.information(self, "Duplicates", "No duplicate titles found.")
            return
        names = "\n".join(f"• {game.title}" for game in extras[:15])
        more = f"\n…and {len(extras) - 15} more" if len(extras) > 15 else ""
        answer = QMessageBox.question(
            self,
            "Duplicates",
            f"{len(extras)} entries repeat a title that is already in the library:\n\n{names}{more}\n\n"
            "Remove the extra copies? The oldest entry of each is kept. (No files are deleted.)",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = 0
        for game in extras:
            try:
                self.database.delete_game(game.id)
                removed += 1
            except (ValueError, sqlite3.Error):
                pass
        self.statusBar().showMessage(f"Removed {removed} duplicate(s).", 4000)
        self._rebuild_view()

    def _reset_look(self) -> None:
        for prefix in ("appearance/nav", "appearance/corners", "appearance/text_size", "library/", "home/"):
            for key in list(self.preferences.allKeys()):
                if key.startswith(prefix):
                    self.preferences.remove(key)
        self._apply_all()
        self.statusBar().showMessage("Layout and look reset.", 3000)

    def _show_shortcuts(self) -> None:
        QMessageBox.information(
            self,
            "Keyboard shortcuts",
            "Ctrl+K    Search everything\n"
            "Ctrl+F    Search the library\n"
            "Ctrl+1…4  Home, Library, Achievements, Settings\n"
            "F1        This list\n"
            "F11       Full screen on/off\n"
            "X         More info on the selected game\n"
            "Right-click a cover for the same menu\n"
            "Home button on a controller: pause / resume your game",
        )

    def _open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.database.data_directory)))

    AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

    def _autostart_enabled(self) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, self.AUTOSTART_KEY) as key:
                winreg.QueryValueEx(key, "LNKR-SHOCK-ULTIMA")
            return True
        except OSError:
            return False

    def _set_autostart(self, on: bool) -> None:
        if sys.platform != "win32":
            return
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, self.AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE
            ) as key:
                if on:
                    exe = Path(sys.executable)
                    windowless = exe.with_name("pythonw.exe")
                    if getattr(sys, "frozen", False):
                        command = f'"{exe}"'
                    else:
                        runner = windowless if windowless.exists() else exe
                        package = __package__ or ""
                        command = f'"{runner}" -m {package}' if package else f'"{runner}" "{Path(sys.argv[0]).resolve()}"'
                    winreg.SetValueEx(key, "LNKR-SHOCK-ULTIMA", 0, winreg.REG_SZ, command)
                else:
                    try:
                        winreg.DeleteValue(key, "LNKR-SHOCK-ULTIMA")
                    except FileNotFoundError:
                        pass
        except OSError as error:
            QMessageBox.warning(self, "Start with Windows", f"Couldn't change that: {error}")

    def _library_settings_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell("Library", self._library_stats().replace("\n", "  ·  "))
        prefs = self.preferences

        browse, card = settings_card("Browsing")
        tile_box = QComboBox()
        tile_box.setMinimumWidth(170)
        for label, value in self.TILE_SIZES:
            tile_box.addItem(label, value)
        current_tile = float(prefs.value("library/tile_scale", 1.0))
        tile_box.setCurrentIndex(
            max(0, min(range(len(self.TILE_SIZES)), key=lambda i: abs(self.TILE_SIZES[i][1] - current_tile)))
        )
        tile_box.currentIndexChanged.connect(lambda _i: self._set_tile_scale(tile_box.currentData()))
        setting_row(card, "Cover size", "", tile_box)
        view_box = QComboBox()
        view_box.setMinimumWidth(170)
        for label, value in self.VIEW_MODES:
            view_box.addItem(label, value)
        view_box.setCurrentIndex(max(0, view_box.findData(str(prefs.value("library/view", "grid")))))
        view_box.currentIndexChanged.connect(lambda _i: self._set_library_view(view_box.currentData()))
        setting_row(card, "View", "", view_box)
        sort_box = QComboBox()
        sort_box.setMinimumWidth(170)
        for label, value in self.SORT_MODES:
            sort_box.addItem(label, value)
        sort_box.setCurrentIndex(max(0, sort_box.findData(str(prefs.value("library/sort", "default")))))
        sort_box.currentIndexChanged.connect(lambda _i: prefs.setValue("library/sort", sort_box.currentData()))
        setting_row(card, "Sort by", "", sort_box)
        layout.addWidget(browse)

        home, card = settings_card("Home screen")
        for key, label in (
            ("show_recent", "Recently played row"),
            ("show_installed", "Installed games row"),
            ("show_favorites", "Favorites card"),
            ("show_emulators", "Emulators in the side card"),
        ):
            toggle_row(
                card, label, "",
                prefs.value(f"home/{key}", key != "show_installed", type=bool),
                lambda on, k=key: prefs.setValue(f"home/{k}", on),
            )
        layout.addWidget(home)

        activity, card = settings_card("Activity")
        hist = QPushButton("Open")
        hist.clicked.connect(self.show_history)
        button_row(card, "Play history", "Time played per day, streaks and recent sessions.", hist)
        gal = QPushButton("Open")
        gal.clicked.connect(self.show_gallery)
        button_row(card, "Screenshot gallery", "Browse screenshots from your screenshot folders.", gal)
        goals = QPushButton("Open")
        goals.clicked.connect(self.show_goals)
        button_row(card, "Goals and achievements", "Weekly goal, milestones and badges.", goals)
        limit_box = QComboBox()
        for label, minutes in (("Off", 0), ("1 hour", 60), ("2 hours", 120), ("3 hours", 180), ("4 hours", 240), ("6 hours", 360)):
            limit_box.addItem(label, minutes)
        limit_box.setCurrentIndex(max(0, limit_box.findData(int(prefs.value("limit/daily_minutes", 0)))))
        limit_box.currentIndexChanged.connect(lambda _i: prefs.setValue("limit/daily_minutes", int(limit_box.currentData())))
        setting_row(card, "Daily play limit", "Asks before starting a game once you've played this much today.", limit_box)
        nxt = QPushButton("Open")
        nxt.clicked.connect(self.show_up_next)
        button_row(card, "Up next", "Your queue of games to play.", nxt)
        sleep_box = QComboBox()
        for label, minutes in (("Off", 0), ("30 minutes", 30), ("45 minutes", 45), ("1 hour", 60), ("90 minutes", 90), ("2 hours", 120), ("3 hours", 180)):
            sleep_box.addItem(label, minutes)
        sleep_box.setCurrentIndex(max(0, sleep_box.findData(int(prefs.value("sleep/minutes", 0)))))
        sleep_box.currentIndexChanged.connect(lambda _i: prefs.setValue("sleep/minutes", int(sleep_box.currentData())))
        setting_row(card, "Sleep timer", "Pauses the game after this long and asks whether to keep playing.", sleep_box)
        folders = QPushButton("Choose")
        folders.clicked.connect(self._choose_gallery_folders)
        button_row(card, "Screenshot folders", "Extra folders to look in.", folders)
        covers = QPushButton("Find")
        covers.clicked.connect(self._find_missing_covers)
        button_row(card, "Cover art for ROMs", "Download box art for ROMs that have none. Needs internet.", covers)
        layout.addWidget(activity)

        watch, card = settings_card("Watched folders")
        toggle_row(
            card, "Scan on start", "New ROMs in these folders are added when the launcher opens.",
            prefs.value("scan/on_start", True, type=bool),
            lambda on: prefs.setValue("scan/on_start", on),
        )
        for entry in self._watched_folders():
            remove = QPushButton("Remove")
            remove.clicked.connect(lambda checked=False, e=entry: self._remove_watched_folder(e))
            label = entry["path"] + (f"  ({entry['platform']})" if entry.get("platform") else "")
            button_row(card, self._short(label, 46), "", remove)
        add_folder = QPushButton("Add folder")
        add_folder.clicked.connect(self._add_watched_folder)
        scan_now = QPushButton("Scan now")
        scan_now.clicked.connect(self._scan_watched_folders)
        button_row(card, "Folders", "Pick a folder and the emulator it belongs to.", add_folder, scan_now)
        layout.addWidget(watch)

        tools, card = settings_card("Maintenance")
        check = QPushButton("Check")
        check.clicked.connect(self._check_missing_files)
        button_row(card, "Missing files", "Find entries whose file was moved or deleted.", check)
        dupes = QPushButton("Find")
        dupes.clicked.connect(self._find_duplicates)
        button_row(card, "Duplicates", "Find repeated titles. The oldest entry is kept.", dupes)
        csv_button = QPushButton("Export")
        csv_button.clicked.connect(self._export_csv)
        button_row(card, "Library list", "Save your games, play time, tags and status as a CSV file.", csv_button)
        backup = QPushButton("Back up")
        backup.clicked.connect(self._backup_data)
        button_row(card, "Backup", "Zip your library, cover art and settings.", backup)
        export = QPushButton("Export")
        export.clicked.connect(self._export_ui_settings)
        load = QPushButton("Import")
        load.clicked.connect(self._import_ui_settings)
        button_row(card, "Look and layout", "Save or load your UI settings as a file.", export, load)
        folder = QPushButton("Open")
        folder.clicked.connect(self._open_data_folder)
        button_row(card, "Data folder", "", folder)
        if sys.platform == "win32":
            toggle_row(
                card, "Start with Windows", "",
                self._autostart_enabled(), self._set_autostart,
            )
        layout.addWidget(tools)
        layout.addStretch(1)
        return page

    # -- appearance: look, navigation, background, secret mode -------------------------------

    CORNERS = {"sharp": 0.0, "rounded": 1.0, "pill": 1.7}
    TEXT_SIZES = (("Small", 0.9), ("Normal", 1.0), ("Large", 1.15), ("Extra large", 1.3))

    def _load_look(self) -> None:
        corners = str(self.preferences.value("appearance/corners", "rounded"))
        themes.set_look(
            self.CORNERS.get(corners, 1.0),
            float(self.preferences.value("appearance/text_size", 1.0)),
        )
        GameTile.SCALE = max(0.6, min(1.5, float(self.preferences.value("library/tile_scale", 1.0))))

    def _window_style(self) -> str:
        big = BIG_PICTURE_STYLE if getattr(self, "big_picture", False) else ""
        return themes.apply(APP_STYLE + big) + themes.extra_style()

    def _visible_themes(self) -> list:
        unlocked = self._unlocked_names()
        return [theme for theme in themes.THEMES if not theme.secret or theme.name in unlocked]

    def _theme_locked(self, theme) -> bool:
        return bool(theme.unlock) and theme.unlock not in self._unlocked_achievements()

    def _appearance_page(self, embedded: bool = False) -> QWidget:
        page, layout = self._settings_shell("Appearance", "Colours, layout and background.")
        prefs = self.preferences

        theme_box = panel()
        theme_layout = QVBoxLayout(theme_box)
        theme_layout.setContentsMargins(26, 20, 26, 20)
        theme_layout.setSpacing(12)
        head = QLabel("Theme")
        set_style(head, "font-size: 13px; font-weight: 700; color: #8f9bb0;")
        theme_layout.addWidget(head)
        swatches = QGridLayout()
        swatches.setSpacing(8)
        self._theme_buttons = {}
        for index, theme in enumerate(self._visible_themes()):
            swatch = QPushButton(theme.name)
            swatch.setCheckable(True)
            swatch.setChecked(theme.name == themes.current().name)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            # raw colours on purpose: each swatch shows its own theme, whatever is active
            swatch.setStyleSheet(
                f"QPushButton {{ border-left: 10px solid {theme.accent}; text-align: left; padding-left: 14px; }}"
                f"QPushButton:checked {{ background: rgba(255, 255, 255, 0.16); border-color: {theme.accent}; }}"
            )
            if self._theme_locked(theme):
                swatch.setText(f"{theme.name}  (locked)")
                swatch.setEnabled(False)
                swatch.setToolTip(f"Unlocked by the {theme.unlock} achievement")
            swatch.clicked.connect(lambda checked=False, name=theme.name: self._set_theme(name))
            self._theme_buttons[theme.name] = swatch
            swatches.addWidget(swatch, index // 4, index % 4)
        theme_layout.addLayout(swatches)
        layout.addWidget(theme_box)

        style_box, card = settings_card("Style presets")
        preset_row = QWidget()
        preset_layout = QHBoxLayout(preset_row)
        preset_layout.setContentsMargins(0, 10, 0, 10)
        preset_layout.setSpacing(8)
        for name, preset in self.PRESETS.items():
            button = QPushButton(name)
            button.setToolTip(preset["about"])
            button.clicked.connect(lambda checked=False, n=name: self._apply_preset(n))
            preset_layout.addWidget(button)
        preset_layout.addStretch(1)
        card.addWidget(preset_row)
        layout.addWidget(style_box)

        look, card = settings_card("Layout")
        nav = QComboBox()
        nav.setMinimumWidth(170)
        for label, value in (("Top bar", "top"), ("Bottom bar", "bottom"), ("Side menu", "left")):
            nav.addItem(label, value)
        nav.setCurrentIndex(max(0, nav.findData(str(prefs.value("appearance/nav", "top")))))
        nav.currentIndexChanged.connect(lambda _i: self._set_nav(nav.currentData()))
        setting_row(card, "Navigation", "", nav)
        corners = QComboBox()
        corners.setMinimumWidth(170)
        for label, value in (("Sharp", "sharp"), ("Rounded", "rounded"), ("Extra round", "pill")):
            corners.addItem(label, value)
        corners.setCurrentIndex(max(0, corners.findData(str(prefs.value("appearance/corners", "rounded")))))
        corners.currentIndexChanged.connect(lambda _i: self._set_corners(corners.currentData()))
        setting_row(card, "Corners", "", corners)
        sizes = QComboBox()
        sizes.setMinimumWidth(170)
        for label, value in self.TEXT_SIZES:
            sizes.addItem(label, value)
        current_size = float(prefs.value("appearance/text_size", 1.0))
        sizes.setCurrentIndex(
            max(0, min(range(len(self.TEXT_SIZES)), key=lambda i: abs(self.TEXT_SIZES[i][1] - current_size)))
        )
        sizes.currentIndexChanged.connect(lambda _i: self._set_text_size(sizes.currentData()))
        setting_row(card, "Text size", "Big Picture makes it larger still.", sizes)
        reset = QPushButton("Reset")
        reset.clicked.connect(self._reset_look)
        setting_row(card, "Reset layout and look", "Back to the defaults. Theme and background stay.", reset)
        layout.addWidget(look)

        background, card = settings_card("Background")
        saved = str(prefs.value("appearance/background", ""))
        has_bg = bool(saved) and Path(saved).is_file()
        self._bg_button = QPushButton("Choose")
        self._bg_button.clicked.connect(self._choose_background)
        remove = QPushButton("Remove")
        remove.setEnabled(has_bg)
        remove.clicked.connect(self._clear_background)
        button_row(
            card, "Picture",
            Path(saved).name if has_bg else "Using the theme's own background.",
            self._bg_button, remove,
        )
        dim = QSlider(Qt.Orientation.Horizontal)
        dim.setRange(0, 90)
        dim.setSingleStep(5)
        dim.setPageStep(10)
        dim.setMinimumWidth(220)
        dim.setValue(int(prefs.value("appearance/background_dim", 45)))
        dim.valueChanged.connect(self._set_background_dim)
        setting_row(card, "Darken the picture", "Darker keeps text easy to read.", dim)
        layout.addWidget(background)

        layout.addWidget(self._custom_colours_card())
        night_card = self._auto_night_card()
        if night_card is not None:
            layout.addWidget(night_card)
        if self._unlocked_names():
            secret, card = settings_card("Secret themes")
            setting_row(
                card, "Unlocked",
                "Found themes are in the list above. Type a secret's name again anywhere to switch it off.",
            )
            layout.addWidget(secret)
        layout.addStretch(1)
        return page

    TILE_SIZES = (("Small", 0.8), ("Medium", 1.0), ("Large", 1.2))

    PRESETS = {
        "Console": {"nav": "top", "corners": "rounded", "text_size": 1.0, "tile_scale": 1.0, "view": "grid",
                    "about": "The classic launcher: top bar, rounded covers."},
        "Desktop": {"nav": "left", "corners": "sharp", "text_size": 0.9, "tile_scale": 0.8, "view": "grid",
                    "about": "Side menu, sharp corners and small covers: more on screen."},
        "Compact list": {"nav": "left", "corners": "sharp", "text_size": 0.9, "tile_scale": 0.8, "view": "list",
                         "about": "Side menu with the library as a tidy list."},
        "Big screen": {"nav": "bottom", "corners": "pill", "text_size": 1.3, "tile_scale": 1.0, "view": "hub",
                       "about": "Bottom bar, big text and the Switch-style hub row."},
        "Soft": {"nav": "top", "corners": "pill", "text_size": 1.15, "tile_scale": 1.0, "view": "wide",
                 "about": "Extra-round corners and wide cards."},
    }

    def _apply_preset(self, name: str) -> None:
        preset = self.PRESETS.get(name)
        if preset is None:
            return
        prefs = self.preferences
        prefs.setValue("appearance/nav", preset["nav"])
        prefs.setValue("appearance/corners", preset["corners"])
        prefs.setValue("appearance/text_size", float(preset["text_size"]))
        prefs.setValue("library/tile_scale", float(preset["tile_scale"]))
        prefs.setValue("library/view", preset["view"])
        self._apply_all()
        self.statusBar().showMessage(f"Style: {name}", 2500)

    def _apply_all(self) -> None:
        """Re-read every look setting and refresh the whole window."""
        self._load_look()
        self._load_custom_theme()
        themes.set_current(str(self.preferences.value("general/theme", themes.DEFAULT_THEME)))
        self._restyle_chrome()
        self._apply_nav_position()
        self._apply_background()
        self.big_picture_button.setVisible(
            self.preferences.value("general/show_big_picture_button", False, type=bool)
        )
        self._update_clock()
        self._rebuild_view()

    def _set_tile_scale(self, value: float) -> None:
        self.preferences.setValue("library/tile_scale", float(value))
        self._load_look()
        self._rebuild_view()

    def _set_library_view(self, value: str) -> None:
        self.preferences.setValue("library/view", value)

    def _reapply_look(self) -> None:
        self._load_look()
        self._restyle_chrome()
        self._rebuild_view()

    def _set_nav(self, value: str) -> None:
        self.preferences.setValue("appearance/nav", value)
        self._apply_nav_position()

    def _set_corners(self, value: str) -> None:
        self.preferences.setValue("appearance/corners", value)
        self._reapply_look()

    def _set_text_size(self, value: float) -> None:
        self.preferences.setValue("appearance/text_size", float(value))
        self._reapply_look()

    def _apply_nav_position(self) -> None:
        position = str(self.preferences.value("appearance/nav", "top"))
        left = position == "left"
        buttons = list(self.nav_buttons.values())
        for button in buttons:
            self._bar_layout.removeWidget(button)
            self.side_layout.removeWidget(button)
        for index, button in enumerate(buttons):
            button.setProperty("nav", not left)
            button.setProperty("side", left)
            button.style().unpolish(button)
            button.style().polish(button)
            if left:
                self.side_layout.insertWidget(index, button)
            else:
                self._bar_layout.insertWidget(self._nav_index + index, button)
        self.side_nav.setVisible(left)
        self._root_layout.removeWidget(self._bar)
        if position == "bottom":
            self._root_layout.addWidget(self._bar)
        else:
            self._root_layout.insertWidget(0, self._bar)

    def _apply_background(self) -> None:
        path = str(self.preferences.value("appearance/background", ""))
        dim = int(self.preferences.value("appearance/background_dim", 45))
        self.ambient.set_image(path if path and Path(path).is_file() else None, dim)

    def _choose_background(self) -> None:
        dialog = FileExplorerDialog(self, mode="files", title="Choose a background picture")
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_paths:
            return
        source = Path(dialog.selected_paths[0])
        if QPixmap(str(source)).isNull():
            QMessageBox.warning(self, "Background", "That file isn't a picture Qt can open (try PNG or JPG).")
            return
        folder = Path(self.database.data_directory) / "backgrounds"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / f"background{source.suffix.lower()}"
            for old in folder.glob("background.*"):
                if old != target:
                    old.unlink()
            shutil.copyfile(source, target)
        except OSError as error:
            QMessageBox.warning(self, "Background", f"Couldn't save the picture: {error}")
            return
        self.preferences.setValue("appearance/background", str(target))
        self._apply_background()
        self._rebuild_view()
        QTimer.singleShot(80, self._focus_bg_button)

    def _clear_background(self) -> None:
        self.preferences.remove("appearance/background")
        self._apply_background()
        self._rebuild_view()
        QTimer.singleShot(80, self._focus_bg_button)

    def _set_background_dim(self, value: int) -> None:
        self.preferences.setValue("appearance/background_dim", int(value))
        self._apply_background()

    def _focus_bg_button(self) -> None:
        try:
            self._focus_widget(self._bg_button)
        except (RuntimeError, AttributeError):
            pass

    KONAMI = ("up", "up", "down", "down", "left", "right", "left", "right", "b", "a")
    KONAMI_KEYS = {
        Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down", Qt.Key.Key_Left: "left",
        Qt.Key.Key_Right: "right", Qt.Key.Key_B: "b", Qt.Key.Key_A: "a",
    }

    def _secret_phrases(self) -> dict:
        return {
            "chudbait": lambda: self._toggle_secret("Chudbait"),
            "matrix": lambda: self._toggle_secret("Terminal"),
            "vapor": lambda: self._toggle_secret("Vaporwave"),
            "obsidian": lambda: self._toggle_secret("Obsidian"),
            "deepsea": lambda: self._toggle_secret("Deep Sea"),
            "sakura": lambda: self._toggle_secret("Sakura"),
            "party": self._party,
            "stats": self._show_stats,
            "credits": self._show_credits,
        }

    def eventFilter(self, obj, event) -> bool:
        # the Konami code from the keyboard, seen before any button swallows the arrow keys
        if event.type() == QEvent.Type.KeyPress and self.isActiveWindow() and not event.isAutoRepeat():
            focus = QApplication.focusWidget()
            if not isinstance(focus, (QLineEdit, QAbstractSpinBox, QComboBox)):
                key = event.key()
                token = self.KONAMI_KEYS.get(key)
                if token is not None:
                    self._konami(token)
                elif key not in (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
                    self._konami_pos = 0
        return False

    def _konami(self, token: str) -> bool:
        """Feed one input to the code. True when this input should be swallowed."""
        if token != self.KONAMI[self._konami_pos]:
            self._konami_pos = 1 if token == self.KONAMI[0] else 0
            return False
        self._konami_pos += 1
        if self._konami_pos == len(self.KONAMI):
            self._konami_pos = 0
            QTimer.singleShot(0, self._konami_unlocked)
            return True
        return self._konami_pos > 8  # B was entered: don't let it also go "back"

    def _konami_unlocked(self) -> None:
        self._toggle_secret("Chudbait")
        for key in self.controller.player_keys():  # a little rumble on every controller
            self.controller.identify(key)

    def _unlocked_names(self) -> set[str]:
        names = {name for name in str(self.preferences.value("appearance/unlocked", "")).split(",") if name}
        if self.preferences.value("appearance/chudbait_unlocked", False, type=bool):
            names.add("Chudbait")
        return names

    def _secret_key(self, event: QKeyEvent) -> bool:
        text = event.text().lower()
        if not text or not text.isprintable():
            return False
        self._secret_buffer = (self._secret_buffer + text)[-16:]
        for phrase, action in self._secret_phrases().items():
            if self._secret_buffer.endswith(phrase):
                self._secret_buffer = ""
                action()
                return True
        return False

    def _toggle_secret(self, name: str) -> None:
        """Switch a hidden theme on (unlocking it), or back off to the theme you had."""
        if themes.current().name == name:
            self._set_theme(str(self.preferences.value("appearance/previous_theme", themes.DEFAULT_THEME)))
            return
        self.preferences.setValue("appearance/previous_theme", themes.current().name)
        unlocked = self._unlocked_names() | {name}
        self.preferences.setValue("appearance/unlocked", ",".join(sorted(unlocked)))
        self._set_theme(name)
        self.statusBar().showMessage(f"{name} mode unlocked", 4000)

    def _party(self) -> None:
        """Flash through the themes for a few seconds, then go back to yours."""
        if self._party_timer is not None:
            return
        original = themes.current().name
        names = [t.name for t in self._visible_themes() if not t.light and not self._theme_locked(t)]
        state = {"i": 0}
        timer = QTimer(self)
        self._party_timer = timer

        def tick() -> None:
            themes.set_current(names[state["i"] % len(names)])
            state["i"] += 1
            self._restyle_chrome()
            if state["i"] > len(names) * 2:
                timer.stop()
                timer.deleteLater()
                self._party_timer = None
                themes.set_current(original)
                self._set_theme(original)

        timer.timeout.connect(tick)
        timer.start(380)
        self.statusBar().showMessage("Party mode", 3000)

    def _show_stats(self) -> None:
        games = self.database.list_games()
        total = sum(game.total_play_seconds for game in games)
        lines = [
            f"{len(games)} items in your library",
            f"{sum(1 for g in games if g.favorite)} favorites",
            f"{play_time(total)} played in total",
        ]
        played = [game for game in games if game.total_play_seconds]
        if played:
            top = max(played, key=lambda game: game.total_play_seconds)
            lines.append(f"Most played: {top.title} ({play_time(top.total_play_seconds)})")
        pops = int(self.preferences.value("appearance/pops", 0))
        if pops:
            lines.append(f"{pops} bubbles popped")
        QMessageBox.information(self, "Your library in numbers", "\n".join(lines))

    def _show_credits(self) -> None:
        QMessageBox.information(
            self,
            "Credits",
            "LNKR-SHOCK ULTIMA\n\n"
            "Placeify is based on Placeify by oofdec (MIT license).\n"
            "Built with PySide6 (Qt), pygame, psutil and Supabase.\n"
            "Chudbait is a love letter to the Frutiger Aero era.",
        )

    def _bubble_popped(self) -> None:
        total = int(self.preferences.value("appearance/pops", 0)) + 1
        self.preferences.setValue("appearance/pops", total)
        messages = {10: "10 bubbles popped", 25: "Bubble master: 25 popped", 100: "Bubble legend: 100 popped"}
        if total in messages:
            self.statusBar().showMessage(messages[total], 4000)

    # -- window size: keep tiles and the top bar inside the window -------------------------

    def _grid_columns(self) -> int:
        side = self.side_nav.width() + 20 if self.side_nav.isVisible() else 0
        view = str(self.preferences.value("library/view", "grid"))
        return max(1, (self.width() - 100 - side) // (_card_width(view) + 10))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if not hasattr(self, "_built_columns"):
            return  # still being built
        width = self.width()
        for widget, minimum in ((self.clock_label, 1000),):
            widget.setVisible(width >= minimum)
        self._resize_timer.start(250)

    def _check_columns(self) -> None:
        if (
            self.section == "Library"
            and not getattr(self, "is_detail_page", False)
            and QApplication.activeModalWidget() is None
            and self._built_columns
            and str(self.preferences.value("library/view", "grid")) not in ("list", "hub")
            and self._grid_columns() != self._built_columns
        ):
            self._rebuild_view()

    def _big_picture_text(self) -> str:
        return "Turn Big Picture off" if self.big_picture else "Turn Big Picture on"

    def _update_big_picture_controls(self) -> None:
        self.big_picture_button.setText("Exit Big Picture" if self.big_picture else "Big Picture")
        if self.bp_toggle is not None:
            try:
                self.bp_toggle.setText(self._big_picture_text())
            except RuntimeError:
                self.bp_toggle = None

    def _update_clock(self) -> None:
        use_24h = self.preferences.value("general/clock_24h", False, type=bool)
        self.clock_label.setText(time.strftime("%a  %H:%M" if use_24h else "%a  %I:%M %p"))
        self._auto_theme_tick()

    def _restyle_chrome(self) -> None:
        self.setStyleSheet(self._window_style())
        if self.logo_label.pixmap() is None or self.logo_label.pixmap().isNull():
            set_style(self.logo_label, self.LOGO_STYLE)
        set_style(self.resume_button, self.RESUME_STYLE)
        self.ambient.set_aero(themes.current().aero)
        self.centralWidget().update()  # the glowing background repaints in the new colours

    def _set_theme(self, name: str) -> None:
        chosen = next((t for t in themes.THEMES if t.name == name), None)
        if chosen is not None and self._theme_locked(chosen):
            self.statusBar().showMessage(f"{name} unlocks with the {chosen.unlock} achievement", 4000)
            return
        themes.set_current(name)
        self.preferences.setValue("general/theme", name)
        self._restyle_chrome()
        # rebuild what is on screen so every colour changes, then put focus back on the swatch
        if self.is_placeify_page:
            self.open_placeify()
        elif getattr(self, "is_detail_page", False) and getattr(self, "_detail_game_id", None) is not None:
            self.open_game(self._detail_game_id)
        else:
            self.show_section(self.section)
        QTimer.singleShot(80, self._focus_theme_button)
        self.statusBar().showMessage(f"Theme: {name}", 2500)

    def _focus_theme_button(self) -> None:
        button = self._theme_buttons.get(themes.current().name)
        if button is None:
            return
        try:
            self._focus_widget(button)
        except RuntimeError:
            self._theme_buttons = {}

    # -- full screen for games ------------------------------------------------------------

    def _start_window_fit(self, launch) -> None:
        choice = ""
        try:
            choice = self.database.get_game_options(launch.game_id).get("fullscreen", "")
        except sqlite3.Error:
            pass
        if choice == "off":
            return
        if choice != "on" and not self.preferences.value("general/fullscreen_games", True, type=bool):
            return
        self._fit = {
            "launch": launch,
            "deadline": time.monotonic() + 30,
            "attempts": {},
            "done": set(),
            "raised": False,
        }
        self._fit_timer.start(500)

    def _fit_tick(self) -> None:
        state = self._fit
        if state is None:
            self._fit_timer.stop()
            return
        launch = state["launch"]
        if launch.process.poll() is not None or time.monotonic() > state["deadline"]:
            self._fit = None
            self._fit_timer.stop()
            return
        if launch.paused:
            return
        try:
            pids = {process.pid for process in process_tree(launch.process.pid)}
        except Exception:  # the game is gone or psutil is missing: nothing to fit
            self._fit = None
            self._fit_timer.stop()
            return
        changed = fit_windows(pids, state["attempts"], state["done"])
        if changed and not state["raised"]:
            state["raised"] = True
            bring_to_front(changed[0])  # the game window, now full screen, takes focus

    def _set_clock_24h(self, on: bool) -> None:
        self.preferences.setValue("general/clock_24h", on)
        self._update_clock()

    # -- several controllers ------------------------------------------------------------

    def _apply_player_settings(self) -> None:
        order = str(self.preferences.value("controller/order", "")).split("\n")
        menu = int(self.preferences.value("controller/menu_player", 0))
        self.controller.set_players([key for key in order if key], menu or None)

    def _save_player_order(self, keys: list[str]) -> None:
        self.preferences.setValue("controller/order", "\n".join(keys))
        self._apply_player_settings()

    def _move_player(self, key: str, step: int) -> None:
        keys = self.controller.player_keys()
        if key not in keys:
            return
        index = keys.index(key)
        target = index + step
        if 0 <= target < len(keys):
            keys[index], keys[target] = keys[target], keys[index]
            self._save_player_order(keys)
            self._rebuild_pad_list(refocus=key)

    def _set_menu_player(self, player: int) -> None:
        self.preferences.setValue("controller/menu_player", player)
        self._apply_player_settings()

    def _set_auto_players(self, on: bool) -> None:
        self.preferences.setValue("controller/auto_players", on)
        self.launch_manager.auto_pads = on

    def _pad_signature(self) -> tuple:
        return tuple((pad["key"], pad["name"]) for pad in self.controller.pad_info())

    def _rebuild_pad_list(self, refocus: str | None = None) -> None:
        rows = self._pad_rows
        if rows is None:
            return
        if self._order_active and refocus is None:
            self._end_pad_order()  # controllers changed while choosing the order
        try:
            focus = QApplication.focusWidget()
            had_focus = focus is None or self._pad_host.isAncestorOf(focus)
            while rows.count():
                item = rows.takeAt(0)
                if item.widget() is not None:
                    item.widget().setParent(None)
                    item.widget().deleteLater()
            self._pad_shown = self._pad_signature()
            info = self.controller.pad_info()
            slots = max(4, len(info))
            target = None
            for index in range(slots):
                card = PadCard(index + 1, info[index] if index < len(info) else None, self.controller)
                if card.key is not None:
                    card.clicked.connect(lambda checked=False, k=card.key: self._identify_pad(k))
                    if target is None or refocus == card.key:
                        target = card
                card.refresh()
                rows.addWidget(card, index // 2, index % 2, Qt.AlignmentFlag.AlignLeft)
            rows.setColumnStretch(2, 1)
            if had_focus and target is not None:
                QTimer.singleShot(0, lambda: self._focus_pad_button(target))
        except RuntimeError:  # the page was closed
            self._pad_rows = None

    def _tick_pads(self) -> None:
        rows = self._pad_rows
        if rows is None:
            return
        try:
            for index in range(rows.count()):
                widget = rows.itemAt(index).widget()
                if isinstance(widget, PadCard):
                    widget.refresh()
        except RuntimeError:
            self._pad_rows = None

    def _rescan_pads(self) -> None:
        self.controller.rescan()
        self.statusBar().showMessage("Looking for controllers…", 2000)
        QTimer.singleShot(400, self._rebuild_pad_list)

    def _toggle_pad_order(self) -> None:
        if self._order_active:
            self._end_pad_order()
            return
        keys = self.controller.player_keys()
        if len(keys) < 2:
            self.statusBar().showMessage("Connect at least two controllers to change their order.", 3500)
            return
        self._order_active = True
        self._order_picked = []
        self._order_token += 1
        token = self._order_token
        self.controller.capture = self._pad_order_capture
        self._show_order_state()
        QTimer.singleShot(30000, lambda: self._order_timeout(token))

    def _order_timeout(self, token: int) -> None:
        if self._order_active and token == self._order_token:
            self._end_pad_order()
            self.statusBar().showMessage("Change order timed out.", 3000)

    def _show_order_state(self) -> None:
        total = len(self.controller.player_keys())
        number = len(self._order_picked) + 1
        try:
            if self._order_button is not None:
                self._order_button.setText("Cancel" if self._order_active else "Change order")
            if self._order_label is not None:
                if self._order_active:
                    self._order_label.setText(
                        f"Press any button on the controller that should be Player {number} "
                        f"({number} of {total}). Cancels by itself after 30 seconds."
                    )
                self._order_label.setVisible(self._order_active)
            rows = self._pad_rows
            if rows is not None:
                for index in range(rows.count()):
                    card = rows.itemAt(index).widget()
                    if isinstance(card, PadCard) and card.key is not None:
                        picked = (
                            self._order_picked.index(card.key) + 1
                            if card.key in self._order_picked
                            else None
                        )
                        card.set_order_state(self._order_active and picked is None, picked)
        except RuntimeError:
            self._order_button = self._order_label = None

    def _pad_order_capture(self, key: str, button: str) -> None:
        del button
        if not self._order_active or key in self._order_picked:
            return
        if key not in self.controller.player_keys():
            return
        self._order_picked.append(key)
        self.controller.identify(key)
        keys = self.controller.player_keys()
        if len(self._order_picked) >= len(keys):
            order = list(self._order_picked)
            self._end_pad_order()
            self._save_player_order(order)
            self._rebuild_pad_list(refocus=order[0])
            self.statusBar().showMessage("Player order saved.", 3000)
        else:
            self._show_order_state()

    def _end_pad_order(self) -> None:
        was_active = getattr(self, "_order_active", False)
        self._order_active = False
        self._order_picked = []
        controller = getattr(self, "controller", None)
        if controller is not None:
            controller.capture = None
        if was_active:
            self._show_order_state()

    def _identify_pad(self, key: str) -> None:
        if not self.controller.identify(key):
            self.statusBar().showMessage("This controller can't vibrate.", 2500)

    def _focus_pad_button(self, button: QPushButton) -> None:
        try:
            self._focus_widget(button)
        except RuntimeError:
            pass

    def _set_fullscreen_setting(self, on: bool) -> None:
        self.preferences.setValue("general/fullscreen", on)
        self._fullscreen_pref = on
        if on and not self.isFullScreen():
            self.showFullScreen()
        elif not on and self.isFullScreen():
            self.showNormal()

    def _set_big_picture_button_setting(self, on: bool) -> None:
        self.preferences.setValue("general/show_big_picture_button", on)
        self.big_picture_button.setVisible(on)

    # Wi-Fi: every call blocks for a while, so it runs on a worker thread.

    def _wifi_ready(self) -> bool:
        if self._wifi_status is None or self._wifi_rows is None:
            return False
        try:
            self._wifi_status.objectName()
            self._wifi_rows.count()
        except RuntimeError:  # the page was closed
            self._wifi_status = self._wifi_rows = None
            return False
        return True

    def _wifi_say(self, text: str, *, error: bool = False) -> None:
        if self._wifi_ready():
            set_style(self._wifi_status, "color: #ff7a7a;" if error else "")
            self._wifi_status.setText(text)

    def _wifi_refresh(self) -> None:
        if not self._wifi_ready():
            return
        if not self._wifi_pending:
            self._wifi_say("Looking for networks…")
        self._wifi_run("scan", wifi.scan)

    def _wifi_run(self, tag: str, func) -> None:
        if self._wifi_busy:
            self.statusBar().showMessage("Wi-Fi is busy. One moment…", 2000)
            return
        self._wifi_busy = True
        task = AuthTask(func, self, tag=tag)
        self._wifi_task = task
        task.done.connect(self._wifi_done)
        task.start()

    def _wifi_done(self, tag, result, error) -> None:
        self._wifi_busy = False
        task, self._wifi_task = self._wifi_task, None
        if task is not None:
            task.deleteLater()
        if tag != "scan":
            self._wifi_pending = str(error) if error is not None else ""
            self._wifi_refresh()
            return
        if not self._wifi_ready():
            return
        if error is not None:
            self._wifi_clear_rows()
            self._wifi_say(str(error), error=True)
            self._wifi_set_disconnect(False)
            self._wifi_pending = ""
            return
        connected, networks = result
        self._wifi_render(connected, networks)
        if self._wifi_pending:
            self._wifi_say(self._wifi_pending, error=True)
            self._wifi_pending = ""
        else:
            self._wifi_say(
                f"Connected to {connected}." if connected else "Not connected to a network."
            )

    def _wifi_set_disconnect(self, enabled: bool) -> None:
        button = self._wifi_disconnect_button
        if button is None:
            return
        try:
            button.setEnabled(enabled)
        except RuntimeError:
            self._wifi_disconnect_button = None

    def _wifi_clear_rows(self) -> None:
        while self._wifi_rows.count():
            item = self._wifi_rows.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _wifi_render(self, connected, networks) -> None:
        focus = QApplication.focusWidget()
        had_focus = focus is None or self._wifi_host.isAncestorOf(focus)
        self._wifi_clear_rows()
        self._wifi_set_disconnect(bool(connected))
        first_button: QPushButton | None = None
        if not networks:
            self._wifi_rows.addWidget(muted_label("No networks found nearby."))
        for network in networks[:30]:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            name = QLabel(f"{network.bars}   {network.ssid}" + ("   secured" if network.secured else ""))
            set_style(name, 
                f"font-size: 15px; font-weight: 700;{' color: ' + ACCENT_HEX + ';' if network.connected else ''}"
            )
            row_layout.addWidget(name, 1)
            if network.connected:
                row_layout.addWidget(muted_label("Connected"))
            elif network.known:
                row_layout.addWidget(muted_label("Saved"))
            if network.connected:
                action = QPushButton("Disconnect")
                action.clicked.connect(lambda checked=False: self._wifi_run("disconnect", wifi.disconnect))
            else:
                action = QPushButton("Connect")
                action.clicked.connect(lambda checked=False, net=network: self._wifi_connect(net))
            row_layout.addWidget(action)
            if network.known:
                forget = QPushButton("Forget")
                forget.clicked.connect(lambda checked=False, net=network: self._wifi_forget(net))
                row_layout.addWidget(forget)
            if first_button is None:
                first_button = action
            self._wifi_rows.addWidget(row)
        if had_focus:  # the focused button was just replaced: keep the controller on the page
            target = first_button or self._wifi_refresh_button
            QTimer.singleShot(
                0, lambda: self._focus_widget(target) if self._wifi_ready() and target is not None else None
            )

    def _wifi_connect(self, network) -> None:
        password = ""
        if network.secured and not network.known:
            password, accepted = QInputDialog.getText(
                self,
                "Wi-Fi password",
                f"Password for {network.ssid}",
                QLineEdit.EchoMode.Password,
            )
            if not accepted:
                return
        self._wifi_say(f"Connecting to {network.ssid}…")
        ssid, security, known = network.ssid, network.security, network.known
        self._wifi_run("connect", lambda: wifi.connect(ssid, password, security, known))

    def _wifi_forget(self, network) -> None:
        answer = QMessageBox.question(
            self,
            "Forget network",
            f"Forget “{network.ssid}”? Its saved password is removed from this computer.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            ssid = network.ssid
            self._wifi_run("forget", lambda: wifi.forget(ssid))

    def toggle_big_picture(self) -> None:
        # Big Picture is only the larger look. It never touches full screen, so the window
        # can stay windowed or be minimized. It always starts off.
        self.big_picture = not self.big_picture
        self.setStyleSheet(self._window_style())
        self._update_big_picture_controls()

    @staticmethod
    def _controller_focus(active: QWidget | None, popup: QWidget | None) -> QWidget | None:
        """The widget the controller should act on.

        When a dialog is open but Qt hasn't handed it keyboard focus yet (common for
        frameless dialogs), fall back to the dialog's own first control instead of
        doing nothing.
        """
        focus = QApplication.focusWidget()
        if active is None or popup is not None:
            return focus
        if focus is not None and focus.window() is active:
            return focus
        target = active.focusWidget()
        if target is None or not target.isVisible() or not target.isEnabled():
            target = next(
                (
                    widget
                    for widget in active.findChildren(QWidget)
                    if widget.isVisible()
                    and widget.isEnabled()
                    and widget.focusPolicy() != Qt.FocusPolicy.NoFocus
                ),
                None,
            )
        if target is not None:
            active.activateWindow()
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        return target

    def _queue_controller_action(self, action: str) -> None:
        """Run a controller action on the next event-loop pass, not inside the poll timer.

        Actions often open a dialog (exec() runs a nested event loop). Qt does not fire a
        timer again while its own callback is still running, so a dialog opened straight
        from the poll callback froze the controller until the mouse was used.
        """
        splash = getattr(self, "_splash", None)
        if splash is not None:
            try:
                if splash.isVisible():
                    splash.activate()  # any button leaves the start screen; nothing else reacts
                    return
            except RuntimeError:
                self._splash = None
        self._hide_cursor()  # using the controller hides the mouse pointer
        QTimer.singleShot(0, lambda: self._controller_action(action))

    def _controller_action(self, action: str) -> None:
        # Home does exactly one thing: pause the game being played (and show the menu again),
        # or resume it if it is already paused. It never closes dialogs, changes pages or
        # does anything else.
        if action == "home":
            if self.launch_manager.paused_launch() is not None:
                self._resume_game()
            else:
                self._pause_running_game()
            return
        popup = QApplication.activePopupWidget()
        modal = QApplication.activeModalWidget()
        active = popup or (modal if modal is not self else None)

        token = {"up": "up", "down": "down", "left": "left", "right": "right", "back": "b", "select": "a"}.get(action)
        if token is None:
            self._konami_pos = 0
        elif QApplication.activeWindow() is not None and self._konami(token):
            return  # the last B and A of the code don't also act as Back / Select

        # The launcher isn't the focused window (a game is): ignore everything, so game
        # button presses can't steer the menu behind it.
        if QApplication.activeWindow() is None and popup is None and active is None:
            return

        if self.is_placeify_page and active is None and self._placeify_engine is not None:
            engine = self._placeify_engine
            if action == "play":
                engine.toggle()
                return
            if action == "previous-page":
                engine.previous()
                return
            if action == "next-page":
                engine.next()
                return
            if action == "favorite":
                engine.set_shuffle(not engine.shuffle)
                return

        if action in {"favorite", "play"}:
            if active is not None:
                return
            game_id = self._focused_game_id()
            if game_id is not None and game_id <= PLACEIFY_ID:
                if action == "play":
                    self._open_tile(game_id)
                else:
                    self.statusBar().showMessage("Placeify and playlists are built in.", 2500)
                return
            game = self.database.get_game(game_id) if game_id is not None else None
            if game is None:
                self.statusBar().showMessage("Select a game first.", 2500)
            elif action == "play":
                self._launch_game(game)
            else:
                try:
                    self.database.set_favorite(game.id, not game.favorite)
                except (ValueError, sqlite3.Error) as error:
                    QMessageBox.warning(self, "Could not update favorite", str(error))
                    return
                self.statusBar().showMessage(
                    f"{game.title} {'removed from' if game.favorite else 'added to'} favorites.",
                    2500,
                )
                self._refresh_game_views(game.id)
            return

        if action == "more":
            if isinstance(active, GameMenuDialog):
                active.reject()
            elif active is None:
                game_id = self._focused_game_id()
                if game_id is not None and game_id <= PLACEIFY_ID:
                    self.statusBar().showMessage(
                        "Placeify and playlists are built in and can't be removed here.", 2500
                    )
                elif game_id is None:
                    self.statusBar().showMessage(
                        "Select a game, then press X for more options.", 2500
                    )
                else:
                    self._open_game_menu(game_id)
            return

        if action == "back":
            if popup is not None:
                popup.close()
                return
            if self._controller_adjust_widget is not None:
                self._controller_adjust_widget = None
                self.statusBar().showMessage("Controller adjustment finished.", 1800)
                return
            if active is not None:
                controller_back = getattr(active, "controller_back", None)
                if controller_back is not None:
                    controller_back()
                elif isinstance(active, QDialog):
                    active.reject()
                else:
                    active.close()
                return
            if getattr(self, "is_detail_page", False):
                self.is_detail_page = False
                self.show_section(getattr(self, "detail_return_section", self.section))
            elif self.section != "Home":
                self.show_section("Home")
            return
        if action == "previous-page":
            if active is not None:
                return
            self._cycle_section(-1)
            return
        if action == "next-page":
            if active is not None:
                return
            self._cycle_section(1)
            return
        if action in {"up", "left", "down", "right"}:
            current = self._controller_focus(active, popup)
            root = active or self
            if current is None and popup is None and active is None and action in ("up", "down"):
                self._scroll_page(action)  # nothing is focused: still let the page scroll
                return
            if current is None or (popup is None and current.window() is not root):
                return
            if (
                isinstance(current, QAbstractItemView)
                or popup is not None
            ):
                key = {
                    "up": Qt.Key.Key_Up,
                    "down": Qt.Key.Key_Down,
                    "left": Qt.Key.Key_Left,
                    "right": Qt.Key.Key_Right,
                }[action]
                QApplication.sendEvent(
                    current,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        key,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                return
            if self._controller_adjust_widget is not None:
                key = {
                    "up": Qt.Key.Key_Up,
                    "down": Qt.Key.Key_Down,
                    "left": Qt.Key.Key_Left,
                    "right": Qt.Key.Key_Right,
                }[action]
                QApplication.sendEvent(
                    self._controller_adjust_widget,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        key,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
                return
            self._move_focus(root, current, action, self._page_scroll_area() if root is self else None)
            return
        if action == "select":
            focused = self._controller_focus(active, popup)
            if focused is None:
                return
            if isinstance(active, FileExplorerDialog) and focused is active.tree:
                active.controller_activate()
            elif popup is not None and isinstance(focused, QAbstractItemView):
                QApplication.sendEvent(
                    focused,
                    QKeyEvent(
                        QEvent.Type.KeyPress,
                        Qt.Key.Key_Return,
                        Qt.KeyboardModifier.NoModifier,
                    ),
                )
            elif isinstance(focused, QComboBox):
                focused.showPopup()
            elif (spinbox := self._spinbox_ancestor(focused)) is not None:
                if self._controller_adjust_widget is spinbox:
                    self._controller_adjust_widget = None
                    self.statusBar().showMessage("Controller adjustment finished.", 1800)
                else:
                    self._controller_adjust_widget = spinbox
                    self.statusBar().showMessage(
                        "Use the D-pad to change this value. Press Back when finished."
                    )
            elif isinstance(focused, QLineEdit):
                if not focused.isReadOnly():
                    ControllerKeyboardDialog(focused, active or self).exec()
            elif isinstance(focused, QCheckBox):
                focused.toggle()
            elif isinstance(focused, QAbstractButton):
                focused.click()

    @staticmethod
    def _spinbox_ancestor(widget: QWidget) -> QAbstractSpinBox | QAbstractSlider | None:
        current: QWidget | None = widget
        while current is not None:
            if isinstance(current, (QAbstractSpinBox, QAbstractSlider)):
                return current
            current = current.parentWidget()
        return None

    @staticmethod
    def _move_focus(root: QWidget, current: QWidget, direction: str, fallback=None) -> None:
        current_center = current.mapToGlobal(current.rect().center())
        candidates: list[tuple[float, QWidget]] = []
        for candidate in root.findChildren(QWidget):
            if (
                candidate is current
                or not candidate.isVisible()
                or not candidate.isEnabled()
                or candidate.focusPolicy() == Qt.FocusPolicy.NoFocus
            ):
                continue
            point = candidate.mapToGlobal(candidate.rect().center())
            delta_x = point.x() - current_center.x()
            delta_y = point.y() - current_center.y()
            if direction == "right" and delta_x > 6:
                score = delta_x + abs(delta_y) * 1.7
            elif direction == "left" and delta_x < -6:
                score = -delta_x + abs(delta_y) * 1.7
            elif direction == "down" and delta_y > 6:
                score = delta_y + abs(delta_x) * 1.7
            elif direction == "up" and delta_y < -6:
                score = -delta_y + abs(delta_x) * 1.7
            else:
                continue
            candidates.append((score, candidate))
        target = min(candidates, key=lambda item: item[0])[1] if candidates else None
        if direction in ("up", "down"):
            # Pages with long stretches of plain text (achievements, history) have little to
            # focus on, so up/down scrolls the page until the next control comes into view.
            scroll = None
            ancestor = current.parentWidget()
            while ancestor is not None and scroll is None:
                if isinstance(ancestor, QScrollArea):
                    scroll = ancestor
                ancestor = ancestor.parentWidget()
            if scroll is None:
                scroll = fallback  # focus is outside the page (the menu bar): scroll the page
            if scroll is not None:
                bar = scroll.verticalScrollBar()
                view = scroll.viewport()
                top = view.mapToGlobal(view.rect().topLeft()).y()
                bottom = view.mapToGlobal(view.rect().bottomLeft()).y()
                visible = False
                if target is not None:
                    y = target.mapToGlobal(target.rect().center()).y()
                    visible = top + 20 <= y <= bottom - 20
                if not visible:
                    step = max(120, view.height() // 2)
                    before = bar.value()
                    bar.setValue(before + (step if direction == "down" else -step))
                    if bar.value() != before:
                        return
        if target is not None:
            MainWindow._focus_widget(target)

    def _page_scroll_area(self) -> QScrollArea | None:
        """The scroll area that holds the visible page's content (the one with the most to scroll)."""
        page = self.stack.currentWidget()
        if page is None:
            return None
        areas = [page] if isinstance(page, QScrollArea) else []
        areas += page.findChildren(QScrollArea)
        areas = [a for a in areas if a.isVisible() and a.verticalScrollBar().maximum() > 0]
        return max(areas, key=lambda a: a.verticalScrollBar().maximum()) if areas else None

    def _scroll_page(self, direction: str) -> None:
        area = self._page_scroll_area()
        if area is None:
            self._focus_first_control()
            return
        bar = area.verticalScrollBar()
        step = max(120, area.viewport().height() // 2)
        bar.setValue(bar.value() + (step if direction == "down" else -step))

    def _cycle_section(self, direction: int) -> None:
        index = SECTIONS.index(self.section)
        self.show_section(SECTIONS[(index + direction) % len(SECTIONS)])

    def closeEvent(self, event) -> None:
        QApplication.instance().removeEventFilter(self)
        self.controller_timer.stop()
        self.controller_status_timer.stop()
        self.launch_timer.stop()
        self._steam_timer.stop()
        self._cursor_timer.stop()
        self._fit_timer.stop()
        self._show_cursor()
        if self._placeify_engine is not None:
            self._placeify_engine.stop()
        self.controller.close()
        self.launch_manager.finish_all()
        self.database.close()
        super().closeEvent(event)

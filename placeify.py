"""Placeify's music logic, ported to run inside the launcher.

Based on Placeify by oofdec (MIT License, see PLACEIFY_LICENSE.txt). The original is a
separate Tk app; this keeps its ideas (a library of songs and folders, ID3 tags and
embedded cover art, importing from YouTube links and Spotify playlists through yt-dlp)
but has no window code of its own. The launcher draws the interface.

Optional packages: ``mutagen`` (song titles, artists, covers, lengths), ``yt-dlp`` and
``requests`` (importing). Importing also needs ffmpeg (and deno, for YouTube) which are
looked for in the Placeify tools folder or on PATH.
"""

import json
import os
import re
import shutil
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

try:
    import mutagen
    from mutagen.id3 import ID3
except ImportError:  # titles fall back to file names, no covers or lengths
    mutagen = None
    ID3 = None

AUDIO_EXTENSIONS = (".mp3", ".ogg", ".wav")

_INVALID_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


class ImportCancelled(Exception):
    pass


# -- names ---------------------------------------------------------------------


def safe_name(name: str) -> str:
    """Make ``name`` usable as a single file or folder name on any platform."""
    cleaned = _INVALID_NAME.sub("", name).strip().rstrip(". ")
    if not cleaned:
        raise ValueError("Enter a name.")
    if cleaned.split(".")[0].lower() in _RESERVED:
        cleaned = f"_{cleaned}"
    return cleaned[:120].rstrip(". ")


def is_audio(path: Path) -> bool:
    return path.suffix.lower() in AUDIO_EXTENSIONS


def format_duration(seconds: float) -> str:
    total = max(0, int(seconds))
    return f"{total // 60}:{total % 60:02d}"


# -- tags ----------------------------------------------------------------------


@dataclass(frozen=True)
class TrackInfo:
    title: str
    artist: str
    duration: float  # seconds, 0 when unknown


@lru_cache(maxsize=4096)
def _read_tags(path: str, mtime_ns: int) -> TrackInfo:
    del mtime_ns  # only part of the cache key, so edited files are re-read
    title = Path(path).stem
    artist = ""
    duration = 0.0
    if mutagen is not None:
        try:
            audio = mutagen.File(path)
            if audio is not None:
                duration = float(getattr(audio.info, "length", 0) or 0)
                tags = audio.tags
                if tags is not None and hasattr(tags, "getall"):  # ID3 (mp3, wav)
                    frame = tags.get("TIT2")
                    if frame is not None and frame.text:
                        title = str(frame.text[0]).strip() or title
                    frame = tags.get("TPE1")
                    if frame is not None and frame.text:
                        artist = str(frame.text[0]).strip()
                elif tags is not None:  # Vorbis comments (ogg)
                    title = (tags.get("title") or [title])[0].strip() or title
                    artist = (tags.get("artist") or [""])[0].strip()
        except Exception:
            pass  # an unreadable tag must never stop a song from playing
    return TrackInfo(title, artist, duration)


def read_tags(path: Path) -> TrackInfo:
    try:
        mtime = path.stat().st_mtime_ns
    except OSError:
        mtime = 0
    return _read_tags(str(path), mtime)


def read_cover(path: Path) -> bytes | None:
    """The cover picture embedded in an mp3, if there is one."""
    if ID3 is None or path.suffix.lower() != ".mp3":
        return None
    try:
        for frame in ID3(str(path)).getall("APIC"):
            if frame.data:
                return bytes(frame.data)
    except Exception:
        pass
    return None


# -- the library on disk -------------------------------------------------------


class Library:
    """Songs live in real folders under one root; sub-folders are playlists."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._root_resolved = self.root.resolve()

    def contains(self, path: Path, *, strictly_inside: bool = False) -> bool:
        try:
            relative = Path(path).resolve().relative_to(self._root_resolved)
        except (ValueError, OSError):
            return False
        return not (strictly_inside and relative == Path("."))

    def listing(self, folder: Path) -> tuple[list[Path], list[Path]]:
        """(folders, songs) directly inside ``folder``, each sorted by name."""
        if not self.contains(folder):
            raise ValueError("That folder is outside the Placeify library.")
        folders: list[Path] = []
        songs: list[Path] = []
        for entry in folder.iterdir():
            if entry.name.startswith("."):
                continue
            if entry.is_dir():
                folders.append(entry)
            elif entry.is_file() and is_audio(entry):
                songs.append(entry)
        key = lambda item: item.name.lower()
        return sorted(folders, key=key), sorted(songs, key=key)

    def breadcrumb(self, folder: Path) -> list[tuple[str, Path]]:
        crumbs = [("Music", self.root)]
        try:
            relative = Path(folder).resolve().relative_to(self._root_resolved)
        except (ValueError, OSError):
            return crumbs
        current = self.root
        for part in relative.parts:
            current = current / part
            crumbs.append((part, current))
        return crumbs

    def create_folder(self, parent: Path, name: str) -> Path:
        if not self.contains(parent):
            raise ValueError("That folder is outside the Placeify library.")
        target = Path(parent) / safe_name(name)
        if target.exists():
            raise FileExistsError(f"“{target.name}” already exists here.")
        target.mkdir()
        return target

    def rename(self, path: Path, new_name: str) -> Path:
        if not self.contains(path, strictly_inside=True):
            raise ValueError("That item is outside the Placeify library.")
        stem = safe_name(new_name)
        if path.is_file():
            if stem.lower().endswith(path.suffix.lower()):
                stem = safe_name(stem[: -len(path.suffix)])
            stem += path.suffix.lower()
        target = path.with_name(stem)
        if target == path:
            return path
        if target.exists() and target.name.lower() != path.name.lower():
            raise FileExistsError(f"“{target.name}” already exists here.")
        path.rename(target)
        return target

    def delete(self, path: Path) -> None:
        """Delete a song, or a folder and everything in it. Never leaves the library."""
        if not self.contains(path, strictly_inside=True):
            raise ValueError("That item is outside the Placeify library.")
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()

    def add_files(self, sources: list[str], destination: Path) -> list[Path]:
        """Copy audio files from anywhere on the computer into ``destination``."""
        if not self.contains(destination):
            raise ValueError("That folder is outside the Placeify library.")
        added: list[Path] = []
        for source in sources:
            source_path = Path(source)
            if not (source_path.is_file() and is_audio(source_path)):
                continue
            target = Path(destination) / (safe_name(source_path.stem) + source_path.suffix.lower())
            counter = 2
            while target.exists():
                target = Path(destination) / (
                    f"{safe_name(source_path.stem)} ({counter}){source_path.suffix.lower()}"
                )
                counter += 1
            shutil.copy2(source_path, target)
            added.append(target)
        return added


# -- importing -----------------------------------------------------------------


def find_tool(tools_dir: Path, name: str) -> str | None:
    """Locate ffmpeg / deno: the Placeify tools folder first, then PATH."""
    exe = f"{name}.exe" if sys.platform == "win32" else name
    candidate = Path(tools_dir) / exe
    if candidate.is_file():
        return str(candidate)
    return shutil.which(name)


def _require_import_tools(tools_dir: Path) -> tuple[str, str | None]:
    ffmpeg = find_tool(tools_dir, "ffmpeg")
    if ffmpeg is None:
        raise RuntimeError(
            "ffmpeg wasn't found. Put ffmpeg.exe in the Placeify tools folder:\n"
            f"{tools_dir}"
        )
    return ffmpeg, find_tool(tools_dir, "deno")


def valid_youtube_url(url: str) -> bool:
    return bool(re.match(r"^https://([\w-]+\.)?(youtube\.com|youtu\.be)/\S+$", url.strip(), re.I))


def _base_options(ffmpeg: str, deno: str | None) -> dict:
    options: dict = {
        "format": "bestaudio/best",
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3"},
            {"key": "FFmpegThumbnailsConvertor", "format": "jpg"},
            {"key": "EmbedThumbnail"},
            {"key": "FFmpegMetadata"},
        ],
        "writethumbnail": True,
        "ffmpeg_location": ffmpeg,
        "quiet": True,
        "no_warnings": True,
    }
    if deno:  # YouTube needs a JavaScript runtime to solve its player challenges
        options["js_runtimes"] = {"deno": {"path": deno}}
        options["remote_components"] = ["ejs:github"]
    return options


def _template(destination: Path, name: str = "%(title)s") -> str:
    return str(Path(destination)).replace("%", "%%").replace("\\", "/") + f"/{name}.%(ext)s"


def _final_path(ydl, info: dict) -> Path | None:
    downloads = info.get("requested_downloads") or []
    for item in downloads:
        path = item.get("filepath")
        if path and Path(path).is_file():
            return Path(path)
    guess = Path(ydl.prepare_filename(info)).with_suffix(".mp3")
    return guess if guess.is_file() else None


def download_youtube(
    url: str, destination: Path, tools_dir: Path, *, playlist: bool, log, cancelled
) -> list[Path]:
    """Download a YouTube video (or playlist) as mp3 files into ``destination``."""
    if not valid_youtube_url(url):
        raise ValueError("That doesn't look like a YouTube link.")
    ffmpeg, deno = _require_import_tools(tools_dir)
    import yt_dlp  # imported late so the launcher starts without it

    def hook(data: dict) -> None:
        if cancelled():
            raise yt_dlp.utils.DownloadCancelled()
        if data.get("status") == "downloading" and data.get("_percent_str"):
            log(f"Downloading… {data['_percent_str'].strip()}")
        elif data.get("status") == "finished":
            log("Download finished, converting…")

    options = _base_options(ffmpeg, deno)
    options.update(
        {
            "outtmpl": _template(destination),
            "progress_hooks": [hook],
            "noplaylist": not playlist,
        }
    )
    results: list[Path] = []
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=True)
            entries = info.get("entries") if playlist else None
            for entry in entries if entries else [info]:
                if entry:
                    path = _final_path(ydl, entry)
                    if path is not None:
                        results.append(path)
    except yt_dlp.utils.DownloadCancelled as error:
        raise ImportCancelled() from error
    except yt_dlp.utils.DownloadError as error:
        raise RuntimeError(f"YouTube couldn't be imported: {error}") from error
    return results


def spotify_playlist_id(url: str) -> str:
    match = re.search(r"open\.spotify\.com/(?:intl-[a-z-]+/)?playlist/([A-Za-z0-9]+)", url)
    if not match:
        raise ValueError(
            "Paste a public Spotify playlist link. Albums and single tracks aren't supported."
        )
    return match.group(1)


def parse_spotify_embed(html: str) -> list[dict]:
    match = re.search(
        r'<script id="__NEXT_DATA__" type="application/json">(.+?)</script>', html, re.S
    )
    if not match:
        raise RuntimeError("Spotify's page had no track list.")
    entity = json.loads(match.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    tracks = [
        {"title": str(item["title"]), "artist": str(item.get("subtitle", ""))}
        for item in entity["trackList"]
        if item.get("title")
    ]
    if not tracks:
        raise RuntimeError("That playlist is empty.")
    return tracks


def fetch_spotify_tracks(url: str) -> list[dict]:
    playlist_id = spotify_playlist_id(url)
    import requests

    try:
        response = requests.get(
            f"https://open.spotify.com/embed/playlist/{playlist_id}",
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=10,
        )
        response.raise_for_status()
        return parse_spotify_embed(response.text)
    except (requests.RequestException, ValueError, KeyError, TypeError) as error:
        raise RuntimeError(
            "Couldn't read that playlist. Make sure the link is a public playlist."
        ) from error


def download_track_from_search(
    title: str, artist: str, destination: Path, tools_dir: Path, cancelled
) -> Path:
    """Find a song on YouTube by title and artist and save it as a tagged mp3."""
    ffmpeg, deno = _require_import_tools(tools_dir)
    import yt_dlp

    name = safe_name(yt_dlp.utils.sanitize_filename(title))
    final_path = Path(destination) / f"{name}.mp3"
    artist = " ".join(artist.split())
    first_artist = artist.split(",")[0].strip()

    def hook(_data: dict) -> None:
        if cancelled():
            raise yt_dlp.utils.DownloadCancelled()

    options = _base_options(ffmpeg, deno)
    options.update(
        {"outtmpl": _template(destination, name.replace("%", "%%")),
         "progress_hooks": [hook], "noplaylist": True}
    )
    queries = [
        f"ytsearch1:{artist} - {title} audio",
        f"ytsearch1:{first_artist} - {title}",
        f"ytsearch1:{first_artist} {title} official",
        f"ytsearch1:{title} {first_artist}",
    ]
    found = False
    try:
        with yt_dlp.YoutubeDL(options) as ydl:
            for query in queries:
                if ydl.extract_info(query, download=False).get("entries"):
                    ydl.extract_info(query, download=True)
                    found = True
                    break
    except yt_dlp.utils.DownloadCancelled as error:
        raise ImportCancelled() from error
    if not found or not final_path.is_file():
        raise RuntimeError(f"No match found for “{artist} - {title}”.")
    try:  # same as Placeify: store the Spotify title and artist in the file
        from mutagen.easyid3 import EasyID3

        tags = EasyID3(str(final_path))
        tags["title"] = title
        tags["artist"] = artist
        tags.save()
    except Exception:
        pass
    return final_path


def import_spotify_playlist(
    url: str, destination: Path, tools_dir: Path, *, log, progress, cancelled
) -> tuple[list[Path], list[str]]:
    """Import every track of a public Spotify playlist. Returns (added, failed titles)."""
    tracks = fetch_spotify_tracks(url)
    added: list[Path] = []
    failed: list[str] = []
    for index, track in enumerate(tracks, 1):
        if cancelled():
            raise ImportCancelled()
        progress(index - 1, len(tracks))
        log(f"({index}/{len(tracks)}) {track['title']}")
        target = Path(destination) / f"{safe_name(track['title'])}.mp3"
        if target.exists():
            log("   already in this folder")
            continue
        try:
            added.append(
                download_track_from_search(
                    track["title"], track["artist"], destination, tools_dir, cancelled
                )
            )
        except ImportCancelled:
            raise
        except Exception as error:
            failed.append(track["title"])
            log(f"   failed: {error}")
    progress(len(tracks), len(tracks))
    return added, failed

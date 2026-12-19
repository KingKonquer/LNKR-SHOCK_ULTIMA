"""Find cover art and background art online.

ROMs: the same free thumbnail server RetroArch uses (thumbnails.libretro.com). Box art becomes
the cover; an in-game snapshot (or the title screen) becomes the background.
PC games and apps: the Steam store (no account or key needed). The portrait library capsule
becomes the cover and the wide hero image the background.

Everything here blocks on the network, so the launcher runs it on a background thread.
Only the Python standard library is used.
"""

import difflib
import html
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

USER_AGENT = "LNKR-SHOCK-ULTIMA/1.0 (artwork finder)"
LIBRETRO_URL = "https://thumbnails.libretro.com"
STEAM_SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
STEAM_IMAGE_URL = "https://cdn.akamai.steamstatic.com/steam/apps/{id}/{name}"
INDEX_MAX_AGE = 7 * 24 * 3600  # re-download a system's file list once a week
MAX_IMAGE_BYTES = 15 * 1024 * 1024


class ArtworkError(Exception):
    pass


@dataclass
class ArtResult:
    cover: Path | None = None
    background: Path | None = None
    source: str = ""
    notes: list[str] = field(default_factory=list)


# -- systems ---------------------------------------------------------------------------------

# libretro's folder name for each system, and the words people use for it
SYSTEMS: dict[str, tuple[str, ...]] = {
    "Nintendo - Nintendo Entertainment System": ("nes", "famicom", "nintendoentertainmentsystem"),
    "Nintendo - Super Nintendo Entertainment System": (
        "snes", "superfamicom", "sfc", "supernintendo", "supernes", "supernintendoentertainmentsystem",
    ),
    "Nintendo - Game Boy": ("gb", "gameboy"),
    "Nintendo - Game Boy Color": ("gbc", "gameboycolor"),
    "Nintendo - Game Boy Advance": ("gba", "gameboyadvance"),
    "Nintendo - Nintendo 64": ("n64", "nintendo64"),
    "Nintendo - Nintendo DS": ("nds", "ds", "nintendods"),
    "Nintendo - Nintendo 3DS": ("3ds", "nintendo3ds"),
    "Nintendo - GameCube": ("gc", "gcn", "gamecube", "nintendogamecube"),
    "Nintendo - Wii": ("wii", "nintendowii"),
    "Nintendo - Virtual Boy": ("vb", "virtualboy"),
    "Nintendo - Famicom Disk System": ("fds", "famicomdisksystem"),
    "Sega - Master System - Mark III": ("sms", "mastersystem", "segamastersystem"),
    "Sega - Mega Drive - Genesis": ("genesis", "megadrive", "segagenesis", "segamegadrive", "md"),
    "Sega - Game Gear": ("gamegear", "gg", "segagamegear"),
    "Sega - Mega-CD - Sega CD": ("segacd", "megacd"),
    "Sega - 32X": ("32x", "sega32x"),
    "Sega - Saturn": ("saturn", "segasaturn"),
    "Sega - Dreamcast": ("dreamcast", "segadreamcast", "dc"),
    "Sega - SG-1000": ("sg1000",),
    "Sony - PlayStation": ("psx", "ps1", "psone", "playstation", "playstation1", "sonyplaystation"),
    "Sony - PlayStation 2": ("ps2", "playstation2"),
    "Sony - PlayStation Portable": ("psp", "playstationportable"),
    "Atari - 2600": ("atari2600", "a2600", "2600"),
    "Atari - 5200": ("atari5200", "5200"),
    "Atari - 7800": ("atari7800", "7800"),
    "Atari - Jaguar": ("jaguar", "atarijaguar"),
    "Atari - Lynx": ("lynx", "atarilynx"),
    "NEC - PC Engine - TurboGrafx 16": ("pcengine", "turbografx16", "turbografx", "tg16", "pce"),
    "NEC - PC Engine CD - TurboGrafx-CD": ("pcenginecd", "turbografxcd", "tgcd"),
    "SNK - Neo Geo Pocket": ("ngp", "neogeopocket"),
    "SNK - Neo Geo Pocket Color": ("ngpc", "neogeopocketcolor"),
    "Bandai - WonderSwan": ("wonderswan", "ws"),
    "Bandai - WonderSwan Color": ("wonderswancolor", "wsc"),
    "Commodore - 64": ("c64", "commodore64"),
    "Coleco - ColecoVision": ("colecovision",),
}


def _squash(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def system_for(platform: str) -> str | None:
    """libretro's folder name for a platform label like "SNES" or "Sega Genesis"."""
    key = _squash(platform)
    if not key:
        return None
    for system, aliases in SYSTEMS.items():
        if key == _squash(system) or key in aliases:
            return system
    # longer labels such as "Nintendo Game Boy Advance (GBA)": contain a long alias
    best: tuple[int, str] | None = None
    for system, aliases in SYSTEMS.items():
        for alias in (*aliases, _squash(system)):
            if len(alias) >= 5 and alias in key and (best is None or len(alias) > best[0]):
                best = (len(alias), system)
    return best[1] if best else None


# -- title matching ----------------------------------------------------------------------------


def normalize(title: str) -> str:
    text = html.unescape(title).lower()
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text)
    text = re.sub(r"[&_]|\band\b", " ", text)  # the server writes "&" as "_"
    text = re.sub(r",\s*the\s*$", "", text.strip())
    text = re.sub(r"^the\s+", "", text.strip())
    return re.sub(r"[^a-z0-9]", "", text)


def _rank(name: str) -> int:
    """Lower is better: prefer final US/World releases over betas, hacks and other regions."""
    score = 4
    for position, tag in enumerate(("(USA", "(World", "(Europe", "(Japan")):
        if tag in name:
            score = position
            break
    if any(tag in name for tag in ("(Beta", "(Proto", "(Demo", "(Sample", "(Unl", "(Hack", "(Pirate", "(Alt")):
        score += 10
    return score


def libretro_file_name(title: str) -> str:
    """The thumbnail file name RetroArch uses for a title."""
    return re.sub(r'[&*/:`<>?\\|"]', "_", title)


def match_name(title: str, names: list[str]) -> str | None:
    """The best matching thumbnail name for a game title, or None."""
    exact = libretro_file_name(title)
    if exact in names:
        return exact
    groups: dict[str, list[str]] = {}
    for name in names:
        groups.setdefault(normalize(name), []).append(name)
    key = normalize(title)
    if not key:
        return None
    if key not in groups:
        close = difflib.get_close_matches(key, list(groups), n=1, cutoff=0.9)
        if not close:
            return None
        key = close[0]
    return min(groups[key], key=lambda name: (_rank(name), len(name)))


# -- network -----------------------------------------------------------------------------------


def _get(url: str, *, timeout: float = 20, limit: int = 40 * 1024 * 1024) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(limit + 1)
    except urllib.error.HTTPError as error:
        raise ArtworkError(f"{error.code} for {url}") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ArtworkError(f"Couldn't reach the artwork server ({error}).") from error
    if len(data) > limit:
        raise ArtworkError("The server sent more data than expected.")
    return data


def _image_extension(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    return None


def _download_image(url: str, folder: Path, stem: str) -> Path | None:
    """Download an image; None when it doesn't exist (404) or isn't a PNG/JPEG."""
    try:
        data = _get(url, timeout=25, limit=MAX_IMAGE_BYTES)
    except ArtworkError as error:
        if str(error).startswith("404"):
            return None
        raise
    extension = _image_extension(data)
    if extension is None:
        return None
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{stem}{extension}"
    path.write_bytes(data)
    return path


# -- libretro thumbnails -------------------------------------------------------------------------


def parse_index(page: str) -> list[str]:
    """Image names (without .png) from the server's folder listing page."""
    names = []
    for href in re.findall(r'href="([^"]+?)\.png"', page):
        name = urllib.parse.unquote(html.unescape(href))
        if "/" not in name:
            names.append(name)
    return names


def _libretro_index(system: str, kind: str, cache_dir: Path) -> list[str]:
    cache = cache_dir / f"index_{_squash(system)}_{kind}.json"
    try:
        if cache.is_file() and time.time() - cache.stat().st_mtime < INDEX_MAX_AGE:
            return json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    url = f"{LIBRETRO_URL}/{urllib.parse.quote(system)}/{kind}/"
    page = _get(url, timeout=40).decode("utf-8", errors="replace")
    names = parse_index(page)
    if not names:
        raise ArtworkError(f"The artwork server has no {kind} list for {system}.")
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(names), encoding="utf-8")
    except OSError:
        pass
    return names


def _libretro_image(title: str, system: str, kinds: tuple[str, ...], cache_dir: Path, folder: Path, stem: str) -> Path | None:
    for kind in kinds:
        try:
            names = _libretro_index(system, kind, cache_dir)
        except ArtworkError as error:
            if str(error).startswith("404"):
                continue
            raise
        name = match_name(title, names)
        if name is None:
            continue
        url = f"{LIBRETRO_URL}/{urllib.parse.quote(system)}/{kind}/{urllib.parse.quote(name)}.png"
        path = _download_image(url, folder, stem)
        if path is not None:
            return path
    return None


# -- steam ---------------------------------------------------------------------------------------


def clean_title(title: str) -> str:
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", title)
    text = re.sub(r"\s*-\s*shortcut$", "", text.strip(), flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def pick_steam_app(title: str, items: list[dict]) -> int | None:
    key = normalize(title)
    if not key:
        return None
    best: tuple[float, int] | None = None
    for item in items:
        app_id, name = item.get("id"), str(item.get("name", ""))
        if not isinstance(app_id, int):
            continue
        ratio = 1.0 if normalize(name) == key else difflib.SequenceMatcher(None, key, normalize(name)).ratio()
        if ratio >= 0.85 and (best is None or ratio > best[0]):
            best = (ratio, app_id)
    return best[1] if best else None


def _steam_app(title: str) -> int | None:
    query = urllib.parse.urlencode({"term": clean_title(title), "l": "english", "cc": "US"})
    data = json.loads(_get(f"{STEAM_SEARCH_URL}?{query}", timeout=20).decode("utf-8", errors="replace"))
    return pick_steam_app(clean_title(title), data.get("items", []))


def _steam_image(app_id: int, names: tuple[str, ...], folder: Path, stem: str) -> Path | None:
    for name in names:
        path = _download_image(STEAM_IMAGE_URL.format(id=app_id, name=name), folder, stem)
        if path is not None:
            return path
    return None


# -- the one call the launcher makes --------------------------------------------------------------


def find_artwork(
    title: str,
    platform: str,
    kind: str,
    folder: Path,
    stem: str,
    cache_dir: Path,
    *,
    want_cover: bool = True,
    want_background: bool = True,
    system: str | None = None,
) -> ArtResult:
    """Download what can be found into ``folder`` as ``<stem>_cover.*`` / ``<stem>_background.*``."""
    result = ArtResult()
    system = system or system_for(platform)
    if system:
        try:
            if want_cover:
                result.cover = _libretro_image(title, system, ("Named_Boxarts",), cache_dir, folder, f"{stem}_cover")
            if want_background:
                result.background = _libretro_image(
                    title, system, ("Named_Snaps", "Named_Titles"), cache_dir, folder, f"{stem}_background"
                )
            if result.cover or result.background:
                result.source = "RetroArch thumbnails"
        except ArtworkError as error:
            result.notes.append(str(error))
    elif kind == "rom":
        result.notes.append(f"Don't know which system “{platform or 'unknown'}” is.")
    needs_steam = kind != "rom" and ((want_cover and not result.cover) or (want_background and not result.background))
    if needs_steam:
        try:
            app_id = _steam_app(title)
            if app_id is None:
                result.notes.append("Not found on Steam.")
            else:
                if want_cover and not result.cover:
                    result.cover = _steam_image(
                        app_id, ("library_600x900_2x.jpg", "library_600x900.jpg", "header.jpg"), folder, f"{stem}_cover"
                    )
                if want_background and not result.background:
                    result.background = _steam_image(
                        app_id, ("library_hero.jpg", "capsule_616x353.jpg", "header.jpg"), folder, f"{stem}_background"
                    )
                if result.cover or result.background:
                    result.source = "Steam"
        except (ArtworkError, ValueError) as error:
            result.notes.append(str(error))
    return result

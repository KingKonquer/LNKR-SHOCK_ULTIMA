"""Find box art for ROMs on the libretro thumbnail server.

Files live at  <base>/<System folder>/Named_Boxarts/<Game name>.png
where the name is the No-Intro style title (with region tags).  An exact name is
tried first, then the closest match from that system's file listing.
"""
from __future__ import annotations

import html
import re
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

BASE = "https://thumbnails.libretro.com"
TIMEOUT = 15
USER_AGENT = "LNKR-SHOCK-ULTIMA/1.0"

# (words that appear in the platform name, libretro folder)
SYSTEMS = (
    ("game boy advance", "Nintendo - Game Boy Advance"),
    ("gba", "Nintendo - Game Boy Advance"),
    ("game boy color", "Nintendo - Game Boy Color"),
    ("game boy", "Nintendo - Game Boy"),
    ("super nintendo", "Nintendo - Super Nintendo Entertainment System"),
    ("snes", "Nintendo - Super Nintendo Entertainment System"),
    ("nintendo 64", "Nintendo - Nintendo 64"),
    ("n64", "Nintendo - Nintendo 64"),
    ("nes", "Nintendo - Nintendo Entertainment System"),
    ("nintendo ds", "Nintendo - Nintendo DS"),
    ("3ds", "Nintendo - Nintendo 3DS"),
    ("gamecube", "Nintendo - GameCube"),
    ("wii u", "Nintendo - Wii U"),
    ("wii", "Nintendo - Wii"),
    ("switch", "Nintendo - Switch"),
    ("playstation 2", "Sony - PlayStation 2"),
    ("ps2", "Sony - PlayStation 2"),
    ("playstation 3", "Sony - PlayStation 3"),
    ("ps3", "Sony - PlayStation 3"),
    ("psp", "Sony - PlayStation Portable"),
    ("playstation", "Sony - PlayStation"),
    ("dreamcast", "Sega - Dreamcast"),
    ("saturn", "Sega - Saturn"),
    ("genesis", "Sega - Mega Drive - Genesis"),
    ("mega drive", "Sega - Mega Drive - Genesis"),
    ("master system", "Sega - Master System - Mark III"),
    ("game gear", "Sega - Game Gear"),
    ("atari 2600", "Atari - 2600"),
    ("arcade", "MAME"),
)


def system_folder(platform: str) -> str | None:
    text = (platform or "").lower()
    for word, folder in SYSTEMS:
        if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", text):
            return folder
    return None


def _clean(name: str) -> str:
    # the server stores names with these characters replaced by "_"
    return re.sub(r'[&*/:`<>?\\|"]', "_", name)


def _get(url: str) -> bytes | None:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read()
    except (urllib.error.URLError, OSError, ValueError):
        return None


def _normal(name: str) -> str:
    name = re.sub(r"[\(\[].*?[\)\]]", " ", name)  # drop (USA) [!] tags
    name = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return " ".join(name.split())


def _listing(folder: str) -> list[str]:
    url = f"{BASE}/{urllib.parse.quote(folder)}/Named_Boxarts/"
    data = _get(url)
    if not data:
        return []
    names = re.findall(r'href="([^"]+?\.png)"', data.decode("utf-8", "ignore"))
    return [html.unescape(urllib.parse.unquote(n)) for n in names]


def find_cover(title: str, platform: str, rom_path: str = "") -> bytes | None:
    """PNG bytes for the best match, or None."""
    folder = system_folder(platform)
    if folder is None:
        return None
    candidates = [title]
    if rom_path:
        candidates.insert(0, Path(rom_path).stem)
    for name in candidates:
        url = f"{BASE}/{urllib.parse.quote(folder)}/Named_Boxarts/{urllib.parse.quote(_clean(name))}.png"
        data = _get(url)
        if data:
            return data
    wanted = _normal(candidates[0])
    if not wanted:
        return None
    best, best_score = None, 0.0
    for entry in _listing(folder):
        score = SequenceMatcher(None, wanted, _normal(entry[:-4])).ratio()
        if score > best_score:
            best, best_score = entry, score
    if best is None or best_score < 0.82:
        return None
    return _get(f"{BASE}/{urllib.parse.quote(folder)}/Named_Boxarts/{urllib.parse.quote(best)}")

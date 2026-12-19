"""Colour themes for the launcher.

The interface is written in one original palette (green accent on blue-grey glass).
A theme re-colours that palette on the way to Qt: every stylesheet goes through
``set_style`` and every painted colour through ``map_hex`` / ``accent_color`` /
``glow_color``, so switching theme needs no restart.
"""

import colorsys
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Theme:
    name: str
    accent: str  # the main highlight colour
    glow: tuple[int, int, int]  # the second ambient glow in the background
    bg_hue: float | None = None  # degrees; None keeps the original blue-grey
    bg_sat: float = 1.0
    bg_light: float = 1.0
    light: bool = False  # a light look: dark surfaces become pale, light text becomes dark
    aero: bool = False  # paints the glossy sky-and-bubbles scene (the secret Chudbait look)
    secret: bool = False  # hidden from the theme list until unlocked


THEMES = (
    Theme("Emerald", "#5ee23f", (48, 112, 255)),
    Theme("Ocean", "#3fa9f5", (20, 184, 166)),
    Theme("Violet", "#a56bff", (255, 80, 200), bg_hue=262, bg_sat=1.0),
    Theme("Sunset", "#ff8a3d", (255, 70, 110), bg_hue=18, bg_sat=0.75),
    Theme("Rose", "#ff5c93", (170, 90, 255), bg_hue=335, bg_sat=0.75),
    Theme("Gold", "#ffc83d", (255, 120, 40), bg_hue=38, bg_sat=0.6),
    Theme("Crimson", "#ff4d4d", (255, 140, 60), bg_hue=0, bg_sat=0.7),
    Theme("Arctic", "#7fe0ff", (130, 150, 255), bg_hue=200, bg_sat=1.1),
    Theme("Mint", "#4fe3b0", (60, 160, 255), bg_hue=165, bg_sat=0.8),
    Theme("Mono", "#e8e8e8", (150, 150, 150), bg_sat=0.0, bg_light=0.8),
    Theme("AMOLED", "#2ee6d0", (46, 120, 230), bg_sat=0.0, bg_light=0.4),
    Theme("Chudbait", "#12b0f0", (126, 211, 33), bg_hue=200, bg_sat=0.8,
          light=True, aero=True, secret=True),
    Theme("Terminal", "#39ff6a", (0, 255, 120), bg_hue=140, bg_sat=0.5, bg_light=0.35, secret=True),
    Theme("Vaporwave", "#ff71ce", (1, 205, 254), bg_hue=285, bg_sat=1.0, bg_light=0.95, secret=True),
)

_BASE_ACCENT = "#5ee23f"
_ACCENT_FAMILY = {
    "#5ee23f", "#7fe56a", "#9bf06d", "#a4ff84", "#7df05f", "#86f361", "#8df074",
    "#52dc3a", "#3dc228", "#2f8f26", "#2b7a25", "#04130a",
}
_SURFACES = {
    "#090c11", "#0e1319", "#080b10", "#121820", "#0f151c", "#121a23", "#131b24",
    "#151c26", "#161d27", "#1b2330", "#243041", "#2a3647", "#2c3a4d", "#3a485c",
    "#2a3a52", "#16202e",
}
# text colours of the original palette -> their dark versions on a light theme
_TEXT_MAP = {
    "#f4f7fb": "#0b3a5b", "#ffffff": "#06324f", "#e8eef8": "#0d4468", "#dfe6f2": "#0e4a73",
    "#c9d2e0": "#14597f", "#b7c2d3": "#1f648b", "#9aa6ba": "#3b79a0", "#94a0b3": "#3b79a0",
    "#8f9bb0": "#3f7ca3", "#8e99ab": "#3f7ca3",
}
_BASE_GLOW = "48, 112, 255"
_BASE_ACCENT_RGB = "94, 226, 63"

_current = THEMES[0]
_cache: dict[str, str] = {}
_look = {"radius": 1.0, "font": 1.0}  # corner roundness and text size multipliers


def set_look(radius: float = 1.0, font: float = 1.0) -> None:
    _look["radius"] = max(0.0, float(radius))
    _look["font"] = min(2.0, max(0.6, float(font)))


def _plain() -> bool:
    return _current is THEMES[0] and _look["radius"] == 1.0 and _look["font"] == 1.0


def names() -> list[str]:
    return [theme.name for theme in THEMES]


def current() -> Theme:
    return _current


def set_current(name: str) -> Theme:
    global _current
    _current = next((theme for theme in THEMES if theme.name == name), THEMES[0])
    _cache.clear()
    return _current


def _to_hls(value: str) -> tuple[float, float, float]:
    red, green, blue = (int(value[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(red, green, blue)


def _to_hex(hue: float, light: float, sat: float) -> str:
    red, green, blue = colorsys.hls_to_rgb(hue % 1.0, min(1.0, max(0.0, light)), min(1.0, max(0.0, sat)))
    return "#{:02x}{:02x}{:02x}".format(round(red * 255), round(green * 255), round(blue * 255))


def map_hex(value: str) -> str:
    """The current theme's version of one colour from the original palette."""
    key = value.lower()
    theme = _current
    if theme.light and key in _TEXT_MAP:
        return _TEXT_MAP[key]
    if theme is THEMES[0] or (key not in _ACCENT_FAMILY and key not in _SURFACES):
        return value
    if key in _cache:
        return _cache[key]
    if key in _ACCENT_FAMILY:
        if key == _BASE_ACCENT:
            result = theme.accent
        else:
            hue, light, sat = _to_hls(key)
            result = _to_hex(_to_hls(theme.accent)[0], light, sat)
    else:
        hue, light, sat = _to_hls(key)
        if theme.bg_hue is not None:
            hue = theme.bg_hue / 360
        if theme.light:  # dark surface -> pale one, with a little more colour
            result = _to_hex(hue, 1 - light * 0.85, min(1.0, sat * theme.bg_sat * 2.0))
        else:
            result = _to_hex(hue, light * theme.bg_light, sat * theme.bg_sat)
    _cache[key] = result
    return result


def accent_rgb() -> tuple[int, int, int]:
    value = _current.accent
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))  # type: ignore[return-value]


def glow_rgb() -> tuple[int, int, int]:
    return _current.glow


def _scale(match: "re.Match[str]", factor: float) -> str:
    return f"{match.group(1)}{max(0, round(int(match.group(2)) * factor))}px"


def apply(sheet: str) -> str:
    """Re-colour and re-shape a stylesheet written in the original palette."""
    if _plain():
        return sheet
    if _current is not THEMES[0]:
        sheet = re.sub(r"#[0-9a-fA-F]{6}\b", lambda match: map_hex(match.group(0)), sheet)
        accent = ", ".join(str(part) for part in accent_rgb())
        glow = ", ".join(str(part) for part in glow_rgb())
        sheet = sheet.replace(_BASE_ACCENT_RGB, accent).replace(_BASE_GLOW, glow)
    if _current.light:  # translucent white glass reads as frosted glass on a pale look
        sheet = re.sub(
            r"rgba\(\s*255,\s*255,\s*255,\s*([0-9.]+)\)",
            lambda match: f"rgba(255, 255, 255, {min(0.92, 0.38 + float(match.group(1)) * 3.6):.2f})",
            sheet,
        )
    if _look["radius"] != 1.0:
        sheet = re.sub(r"(border-radius:\s*)(\d+)px", lambda m: _scale(m, _look["radius"]), sheet)
    if _look["font"] != 1.0:
        sheet = re.sub(r"(font-size:\s*)(\d+)px", lambda m: _scale(m, _look["font"]), sheet)
    return sheet


AERO_EXTRA = """
QWidget { font-family: "Segoe UI", "Frutiger", "Trebuchet MS", sans-serif; }
QLabel[eyebrow="true"] { color: #0a86c4; }
QPushButton {
    color: #0b3a5b;
    border: 1px solid rgba(40, 150, 205, 0.85);
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,0.98), stop:0.48 rgba(222,244,255,0.92),
        stop:0.5 rgba(176,228,250,0.92), stop:1 rgba(226,247,255,0.98));
}
QPushButton:hover {
    border: 1px solid rgba(18, 176, 240, 1);
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,1), stop:0.48 rgba(238,251,255,1),
        stop:0.5 rgba(196,237,253,1), stop:1 rgba(242,252,255,1));
}
QPushButton:focus { border: 2px solid #12b0f0; }
QPushButton:pressed { background: rgba(150, 215, 245, 0.95); }
QPushButton[primary="true"] {
    color: rgba(255,255,255,1);
    border: 1px solid #0a7db8;
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #9af0ff, stop:0.5 #2fc0f2, stop:0.5 #0b95d9, stop:1 #4fd0ff);
}
QPushButton[primary="true"]:hover, QPushButton[primary="true"]:focus {
    border: 2px solid rgba(255,255,255,1);
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #c4f7ff, stop:0.5 #57d0f8, stop:0.5 #20a8e8, stop:1 #7ee0ff);
}
QFrame[panel="true"] {
    border: 1px solid rgba(255,255,255,0.95);
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 rgba(255,255,255,0.82), stop:1 rgba(214,240,255,0.55));
}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background: rgba(18, 130, 190, 0.45); }
"""


def extra_style() -> str:
    """Added after the main stylesheet, never re-coloured (the Chudbait look)."""
    return AERO_EXTRA if _current.aero else ""


def set_style(widget, sheet: str) -> None:
    widget.setStyleSheet(apply(sheet))

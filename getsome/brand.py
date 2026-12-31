"""The look: themes (owner, 31 Dec: "a theme menu ... 4 or 5 themes").

All the drawing code is written in one palette, Neon Cable 42's synthwave colours. A theme changes the look
without touching that code: every colour the drawing code makes goes through `QColor` below, which maps the
neon palette onto the theme's palette by hue, and stylesheets go through `restyle()`. A theme also brings its
own two fonts ("numbers": big numbers and headings, "text") and a backdrop motif for the guide and the setup
window.

Neon roles and what a theme does with them (the map functions below):

    magenta / pink  -> the theme's main accent      cyan / teal     -> its second accent
    violet / navy   -> its darks (backgrounds)       yellow / orange -> its warm colour
    greens, reds, greys and whites: each theme has its own rule

Themes (THEMES; the pick is settings "theme", changed in Settings → Main → Look or with MENU on the guide):
Neon Cable (the default, identity), Code Rain (green phosphor on black), Deep Space (navy, ice blue, nebula
violet), Blood Moon (black and red), ArloTV (orange, teal and cream on dark brown), Gold Club (XCable's black,
gold and oxblood) and Toxic (slime green and purple). The theme is read once when the program starts (module
constants all over the drawing code hold mapped colours), so a new pick takes effect on a restart: TV mode
restarts itself on the guide, the setup window offers to restart.

XCable (paths.XCABLE) always uses Gold Club, its own look, and shows no theme pick ("XCable isn't changed
unless the owner asks"). Fonts are all SIL OFL, bundled in assets/fonts with their licences.

Modules import `QColor` from here instead of PySide6 (it *is* a QColor, so it goes anywhere one does).
"""

from __future__ import annotations

import colorsys
import contextlib
import os
import re
from dataclasses import dataclass, field
from typing import Callable

from PySide6 import QtGui

from . import paths

XCABLE = paths.XCABLE

RGB = tuple[int, int, int]


# --------------------------------------------------------------------------- the map functions

def _role(r: int, g: int, b: int) -> tuple[str, float, float, float]:
    """Which part of the neon palette a colour belongs to, and its hue (degrees), saturation and value."""
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    deg = h * 360
    if s < 0.16:
        role = "grey"
    elif deg >= 285 or deg < 5 and s > 0.6 and g < 90 and b > 120:
        role = "pink"
    elif 160 <= deg < 215:
        role = "cyan"
    elif 215 <= deg < 285:
        role = "violet"
    elif 70 <= deg < 160:
        role = "green"
    elif 18 <= deg < 70:
        role = "yellow"
    else:
        role = "red"
    return role, deg, s, v


def _rgb(hdeg: float, s: float, v: float) -> RGB:
    rr, gg, bb = colorsys.hsv_to_rgb((hdeg / 360) % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
    return round(rr * 255), round(gg * 255), round(bb * 255)


def _identity(r: int, g: int, b: int) -> RGB:
    return r, g, b


def _gold(r: int, g: int, b: int) -> RGB:
    """XCable's club palette, exactly as it has always been: black, gold, champagne and oxblood."""
    h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    deg = h * 360
    if s < 0.16:                                   # greys, black, white: warm them slightly
        h2, s2, v2 = 42 / 360, min(0.14, s + 0.06) if v > 0.55 else s, v
    elif deg >= 285 or deg < 5 and s > 0.6 and g < 90 and b > 120:   # magenta / pink -> gold
        h2, s2, v2 = 43 / 360, min(1.0, 0.55 + s * 0.35), max(v, 0.55)
    elif 160 <= deg < 215:                         # cyan / teal -> champagne
        h2, s2, v2 = 38 / 360, s * 0.32, min(1.0, v * 0.97)
    elif 215 <= deg < 285:                         # blue / violet / navy -> oxblood, darker
        h2 = 4 / 360
        s2 = s * 0.75
        v2 = v * (0.42 if v < 0.5 else 0.55)
    elif 70 <= deg < 160:                          # greens (grids, a few ads) -> olive gold
        h2, s2, v2 = 46 / 360, s * 0.55, v * 0.85
    elif 18 <= deg < 70:                           # yellow / orange -> amber gold (pulled towards 40°)
        h2, s2, v2 = (40 + (deg - 40) * 0.3) / 360, s, v
    else:                                          # reds stay deep red
        h2, s2, v2 = h, s, v * 0.85
    rr, gg, bb = colorsys.hsv_to_rgb(h2 % 1.0, max(0.0, min(1.0, s2)), max(0.0, min(1.0, v2)))
    return round(rr * 255), round(gg * 255), round(bb * 255)


def _darks(v: float, dark: float, light: float) -> float:
    """Violet / navy: backgrounds (dark) get darker by `dark`, light lavender text keeps `light` of its value."""
    return v * (dark if v < 0.5 else light)


def _code_rain(r: int, g: int, b: int) -> RGB:
    """Green phosphor on black, a terminal from a hacker film. Reds stay red."""
    role, deg, s, v = _role(r, g, b)
    if role == "grey":
        return _rgb(125, min(0.22, s + 0.12) if v > 0.55 else s * 0.6, v)
    if role == "pink":
        return _rgb(133, min(1.0, 0.7 + s * 0.3), max(v, 0.75))
    if role == "cyan":
        return _rgb(105, s * 0.42, v)
    if role == "violet":
        return _rgb(140, s * 0.8, _darks(v, 0.3, 0.78))
    if role == "yellow":
        return _rgb(78, s * 0.85, v)
    if role == "green":
        return _rgb(125, s, v)
    return _rgb(deg, s, v * 0.9)


def _deep_space(r: int, g: int, b: int) -> RGB:
    """Navy-black sky, starlight, ice blue and a violet nebula; the warm colour is a far-off orange star."""
    role, deg, s, v = _role(r, g, b)
    if role == "grey":
        return _rgb(215, min(0.12, s + 0.05) if v > 0.55 else s, v)
    if role == "pink":
        return _rgb(262, min(1.0, 0.42 + s * 0.38), max(v, 0.8))
    if role == "cyan":
        return _rgb(198, s * 0.72, v)
    if role == "violet":
        return _rgb(226, s * 0.85, _darks(v, 0.6, 0.9))
    if role == "yellow":
        return _rgb(26 + (deg - 40) * 0.2, s * 0.95, v)
    if role == "green":
        return _rgb(176, s * 0.6, v)
    return _rgb(10, s * 0.85, v * 0.9)


def _blood_moon(r: int, g: int, b: int) -> RGB:
    """Black and red, a metal album sleeve: crimson, bone white, embers."""
    role, deg, s, v = _role(r, g, b)
    if role == "grey":
        return _rgb(0, min(0.07, s + 0.03) if v > 0.55 else s * 0.3, v)
    if role == "pink":
        return _rgb(357, min(1.0, 0.78 + s * 0.22), max(v, 0.72))
    if role == "cyan":
        return _rgb(0, s * 0.14, v)
    if role == "violet":
        return _rgb(356, s * 0.65, _darks(v, 0.42, 0.72))
    if role == "yellow":
        return _rgb(16 + (deg - 40) * 0.15, s, v)
    if role == "green":
        return _rgb(6, s * 0.7, v * 0.8)
    return _rgb(deg, s, v * 0.95)


def _arlotv(r: int, g: int, b: int) -> RGB:
    """A late-night local station: hot orange, teal and cream on dark brown, marquee-sign letters."""
    role, deg, s, v = _role(r, g, b)
    if role == "grey":
        return _rgb(36, min(0.2, s + 0.12) if v > 0.55 else s * 0.6, v)
    if role == "pink":
        return _rgb(24, min(1.0, 0.72 + s * 0.28), max(v, 0.8))
    if role == "cyan":
        return _rgb(176, s * 0.85, v * 0.95)
    if role == "violet":
        return _rgb(22, s * 0.6, _darks(v, 0.5, 0.82))
    if role == "yellow":
        return _rgb(44 + (deg - 40) * 0.2, s, v)
    if role == "green":
        return _rgb(160, s * 0.7, v)
    return _rgb(4, s, v * 0.9)


def _toxic(r: int, g: int, b: int) -> RGB:
    """90s kids' cable: radioactive slime green and purple, with orange for warnings."""
    role, deg, s, v = _role(r, g, b)
    if role == "grey":
        return _rgb(280, min(0.1, s + 0.04) if v > 0.55 else s, v)
    if role == "pink":
        return _rgb(86, min(1.0, 0.78 + s * 0.22), max(v, 0.85))
    if role == "cyan":
        return _rgb(282, s * 0.5, v)
    if role == "violet":
        return _rgb(276, s * 0.9, _darks(v, 0.6, 0.85))
    if role == "yellow":
        return _rgb(30 + (deg - 40) * 0.2, s, v)
    if role == "green":
        return _rgb(92, s, v)
    return _rgb(deg, s, v)


# --------------------------------------------------------------------------- the themes

@dataclass(frozen=True)
class Theme:
    id: str
    name: str
    blurb: str
    fonts: dict = field(default_factory=dict)   # "numbers" and "text": file names in assets/fonts
    map: Callable[[int, int, int], RGB] = _identity
    motif: str = "grid"         # backdrop of the guide and the setup window: grid (sun + neon grid), rain, stars
    station: str = ""           # the on-screen station name ("" = the theme's name + " 42"; Neon Cable: the app's)
    short: str = ""             # the short one, for the teletext page ("" = "NC42")
    lining: bool = False        # the text font defaults to old-style numbers: ask for lining ones
    poster_w: float = 0.47      # average letter width of the text font (On Demand's made-up posters)
    upper: bool = True          # On Demand's made-up posters set the title in capitals
    text_scale: float = 1.0     # the text font drawn this much smaller or larger (tall fonts like Oswald)

    @property
    def identity(self) -> bool:
        return self.map is _identity


THEMES: dict[str, Theme] = {t.id: t for t in (
    Theme("neon", "Neon Cable", "The original: synthwave magenta and cyan, chrome and a neon grid",
          {"numbers": "Monoton-Regular.ttf", "text": "TiltNeon.ttf"}),
    Theme("coderain", "Code Rain", "Green phosphor on black, with falling code behind the guide",
          {"numbers": "VT323-Regular.ttf", "text": "VT323-Regular.ttf"}, _code_rain, motif="rain",
          short="CR42", poster_w=0.44),
    Theme("space", "Deep Space", "Navy-black sky, stars, ice blue and a violet nebula",
          {"numbers": "Orbitron.ttf", "text": "Exo2.ttf"}, _deep_space, motif="stars", short="DS42",
          poster_w=0.55),
    Theme("bloodmoon", "Blood Moon", "Black and red: crimson, bone white and embers",
          {"numbers": "MetalMania-Regular.ttf", "text": "Oswald.ttf"}, _blood_moon, short="BM42", poster_w=0.42,
          text_scale=0.92),
    Theme("arlotv", "ArloTV", "Your own station: hot orange, teal and cream, marquee letters",
          {"numbers": "Bungee-Regular.ttf", "text": "Righteous-Regular.ttf"}, _arlotv, station="ArloTV",
          short="ATV", poster_w=0.52),
    Theme("gold", "Gold Club", "XCable's look: black, gold and oxblood, Art Deco letters",
          {"numbers": "Limelight-Regular.ttf", "text": "PlayfairDisplay.ttf"}, _gold, lining=True,
          short="GC42", poster_w=0.50, upper=False),
    Theme("toxic", "Toxic", "90s kids' cable: slime green and purple, comic-book letters",
          {"numbers": "Bangers-Regular.ttf", "text": "Oswald.ttf"}, _toxic, short="TX42", poster_w=0.42,
          text_scale=0.92),
)}
ORDER = list(THEMES)                 # the order the menus show them in
DEFAULT = "gold" if XCABLE else "neon"


def chosen() -> str:
    """The theme this program starts with: XCable always has its own; Neon Cable 42 the pick in settings
    (GETSOME_THEME overrides it, for screenshots and tests)."""
    if XCABLE:
        return "gold"
    tid = os.environ.get("GETSOME_THEME", "").strip()
    if not tid:
        try:
            from . import settings

            tid = str(settings.load().get("theme") or DEFAULT)
        except Exception:
            tid = DEFAULT
    return tid if tid in THEMES else DEFAULT


def pickable() -> bool:
    """Whether a theme pick is offered (not in XCable)."""
    return not XCABLE


ACTIVE: Theme = THEMES[chosen()]
FONTS = ACTIVE.fonts
MAPPED = not ACTIVE.identity         # colours are being mapped (anything but Neon Cable)


def station_name() -> str:
    """The name TV mode shows on screen (station idents, "You're watching", the guide header, promos): the
    theme's, so Code Rain says "Code Rain 42" where Neon Cable says "Neon Cable 42" (owner, 31 Dec: "instead of
    neon cable it should say code rain"). The program itself keeps its name (paths.APP_NAME: window titles, the
    app menu, Settings, the AppImage). XCable is always XCable."""
    if XCABLE or ACTIVE.id == "neon":
        return paths.APP_NAME
    return ACTIVE.station or f"{ACTIVE.name} 42"


def station_short() -> str:
    """The short station name (the teletext page's "NC42 TEXT")."""
    if XCABLE:
        return "XC"
    return ACTIVE.short or "NC42"


def map_rgb(r: int, g: int, b: int) -> RGB:
    """Neon palette -> this theme's palette (identity for Neon Cable)."""
    return ACTIVE.map(r, g, b)


def map_rgb_for(theme_id: str, r: int, g: int, b: int) -> RGB:
    """Neon palette -> any theme's palette (for previews of a theme that isn't on)."""
    return THEMES.get(theme_id, THEMES[DEFAULT]).map(r, g, b)


def swatch(theme_id: str) -> list[RGB]:
    """A theme's colours for a small preview: background, main accent, second accent, warm, text."""
    return [map_rgb_for(theme_id, *c) for c in ((22, 8, 56), (255, 43, 214), (0, 240, 255), (255, 176, 0),
                                                (233, 228, 255))]


@contextlib.contextmanager
def edition_look():
    """Draw in the edition's own look whatever the theme (the app icon and Steam art stay recognisable)."""
    global ACTIVE, MAPPED
    old = ACTIVE, MAPPED
    ACTIVE = THEMES[DEFAULT]
    MAPPED = not ACTIVE.identity
    try:
        yield
    finally:
        ACTIVE, MAPPED = old


class QColor(QtGui.QColor):
    """A QColor whose colour is mapped to this theme's palette when it is created from a value
    (copies of an already mapped colour are not mapped again)."""

    def __init__(self, *args):
        if len(args) == 1 and isinstance(args[0], QtGui.QColor):
            src = args[0]                     # copy by value (PySide can't copy a Python subclass directly)
            super().__init__(src.red(), src.green(), src.blue(), src.alpha())
        else:
            super().__init__(*args)
        if MAPPED and args and not isinstance(args[0], QColor) and self.isValid():
            a = self.alpha()
            r, g, b = map_rgb(self.red(), self.green(), self.blue())
            self.setRgb(r, g, b, a)


_HEX = re.compile(r"#([0-9a-fA-F]{6})\b")
_RGBA = re.compile(r"rgba\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*,")


def hexcolor(h: str) -> str:
    """Map one '#rrggbb' string."""
    r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % map_rgb(r, g, b)


def restyle(css: str) -> str:
    """Map every colour in a Qt stylesheet."""
    if not MAPPED:
        return css
    css = _HEX.sub(lambda m: hexcolor("#" + m.group(1)), css)
    return _RGBA.sub(lambda m: "rgba(%d, %d, %d," % map_rgb(*(int(m.group(i)) for i in (1, 2, 3))), css)

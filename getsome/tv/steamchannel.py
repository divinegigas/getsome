"""Channel 97 in TV mode: Steam in Big Picture (getsome/steamapp.py). Tune in, press OK, play; quit Steam
(Big Picture's Power → Exit Steam) or hold Select + Start, and you're back on the cable.

Built on channel 98's screens (tv/retrochannel.py: the card, install with its download counter, the TV to 1080p
60 Hz while it's open, TV mode hidden meanwhile). What differs: no drive to pick, and Steam keeps running after Big
Picture is left, so "closed" means no Steam process is left (steamapp.is_open), checked once a second, not our own
process ending (`steam -gamepadui` hands over to a Steam that's already running and exits at once).

States: "intro" (OK plays), "missing" → "install", "offline" / "error", "starting" / "running".

Installing (owner, 12 Dec) is Fedora's own Steam package, not the Flatpak: steamapp.install runs steam_helper.py as
root through pkexec, so a password box comes up; TV mode hides while it's up (on Wayland a fullscreen window can sit
over it) and comes back once the password is in, or the box is cancelled.
"""

from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QRadialGradient

from .. import steamapp as sa
from ..brand import QColor
from ..vacuumtube import VTError
from .retrochannel import RetroChannel, _log
from .vacuumchannel import _wrap

GRACE = 20.0          # seconds after starting before "no Steam process" counts as closed (its first start updates)
QUICK_FAIL = 10.0


class SteamChannel(RetroChannel):
    WORDS = ("STEAM", "GAMES")
    SCREEN_KEY = "steam_game_screen"
    INSTALL_FIRST = "Checking the internet…"

    def __init__(self, tv):
        super().__init__(tv)
        self._ready = tv.steam_ready
        self._returned = tv.steam_returned
        self._checked = 0.0
        self._gone_since: float | None = None

    def start(self, again: bool = False) -> None:
        if self._busy and self.mode == "install":
            return
        if self.installing:
            self._set("install", "INSTALLING", [self.status], "▲▼  keep surfing (it carries on)")
            self._install_lines()
            return
        if not sa.installed():
            self._set("missing", "NOT INSTALLED",
                      ["Steam isn't on this computer yet.", "OK installs Fedora's Steam (it asks for your password)."],
                      "OK  Install Steam  (a big download, once)      ▲▼  keep surfing")
            return
        self._set("intro", "READY" if again else "PRESS START",
                  ["Your Steam library, in Big Picture.", "Power → Exit Steam brings you back here."],
                  "OK  ▶  Play      ▲▼  keep surfing")

    def key(self, action: str | None) -> bool:
        if action != "enter":
            return False
        if self.mode == "intro":
            self.open()
        elif self.mode in ("missing", "offline") or (self.mode == "error" and not sa.installed()):
            self._install()
        elif self.mode == "error":
            self.start()
        return True

    def _do_install(self, step) -> None:
        sa.install(step, lambda up: self._ready.emit(("password", up)))

    def got(self, result: tuple) -> None:
        kind, res = result
        if kind != "password":
            super().got(result)
            return
        if res:                                     # the password box is coming: get out of its way
            self.tv.hiss.stop()
            self.tv.hide()
        else:
            self._returned()                        # back in front (a re-shown window gets the focus)
            if self.active:
                self._install_lines()
                self.tv.video.update()

    def open(self, first_run: bool = False) -> None:
        self._screen_for_games()                    # before Big Picture starts, so it opens at the games size
        try:
            self.proc = sa.launch()
        except VTError as e:
            self._screen_back()
            self._set("error", "GAME OVER", _wrap(str(e)), "OK  Try again      ▲▼  keep surfing")
            return
        self.started = time.monotonic()
        self._gone_since = None
        self.tv.hiss.stop()
        self.tv.video.stop()
        self.tv.hide()                              # as on 98: hidden, not minimised (Wayland can't un-minimise)
        self._set("starting", "LOADING", ["Opening Steam…"], "Its picture takes over in a moment")

    def tick(self) -> None:
        if self.mode == "install" and time.monotonic() - self._shown >= 1:
            self._install_lines()
            self.tv.video.update()
        if not self.running:
            return
        now = time.monotonic()
        if self.mode == "starting" and now - self.started > 5:
            self.mode = "running"
        if now - self._checked < 1.0:               # looking through /proc: once a second is plenty
            return
        self._checked = now
        ours = self.proc is not None and self.proc.poll() is None
        if ours or sa.is_open():
            self._gone_since = None
            return
        if self._gone_since is None:
            self._gone_since = now
        ran = now - self.started
        if ran < QUICK_FAIL and self.proc is not None and (self.proc.returncode or 0) != 0:
            self._ended(self.proc.returncode)
        elif ran > GRACE and now - self._gone_since >= 3:
            self._ended(0)

    def _ended(self, rc: int) -> None:
        ran = time.monotonic() - self.started
        self.proc = None
        self._screen_back()
        _log.info("Steam closed (exit %s after %.0f s)", rc, ran)
        if rc != 0 and ran < QUICK_FAIL:
            _log.warning("Steam didn't start:\n%s", sa.log_tail())
            self._returned()
            self._set("error", "GAME OVER", ["Steam closed as it started.",
                                             f"Details: {sa.log_path().name} in the logs folder."],
                      "OK  Try again      ▲▼  keep surfing")
            return
        self.mode = None
        self._returned(back_to_cable=True)

    def close_game(self) -> None:
        """Hold Select + Start: quit Steam (it asks a running game to close first); back to the cable once it's
        gone (tick)."""
        sa.shutdown()

    def leave(self) -> None:
        """Off the channel (or TV mode closing): Steam is left running (it may be downloading); the screen comes
        back."""
        self.proc = None
        self._screen_back()
        self.mode = None

    def _art(self, p: QPainter, cx: float, cy: float, size: float, t: float, glow: float) -> None:
        _gamepad(p, cx, cy, size, t, glow)


def _gamepad(p: QPainter, cx: float, cy: float, s: float, t: float, glow: float) -> None:
    """A neon game controller (original drawing): body, d-pad, four face buttons that light in turn."""
    p.save()
    halo = QRadialGradient(QPointF(cx, cy), s * 0.62)
    halo.setColorAt(0, QColor(0, 240, 255, int(80 * glow)))
    halo.setColorAt(1, QColor(0, 240, 255, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(cx, cy), s * 0.62, s * 0.62)
    bob = math.sin(t * 1.4) * s * 0.012
    body = QPainterPath()
    w, h = s * 0.80, s * 0.34
    body.addRoundedRect(QRectF(cx - w / 2, cy - h / 2 + bob, w, h), h * 0.45, h * 0.45)
    for side in (-1, 1):                                  # the grips, joined to the body
        grip = QPainterPath()
        grip.addEllipse(QPointF(cx + side * w * 0.33, cy + h * 0.42 + bob), s * 0.10, s * 0.12)
        body = body.united(grip)
    p.setBrush(QColor(20, 6, 46))
    p.setPen(QPen(QColor(255, 43, 214, int(255 * glow)), s * 0.012))
    p.drawPath(body)
    dx, dy = cx - w * 0.27, cy - h * 0.02 + bob           # d-pad
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(200, 210, 255, int(120 + 135 * glow)))
    arm, thick = s * 0.055, s * 0.022
    p.drawRoundedRect(QRectF(dx - arm, dy - thick, 2 * arm, 2 * thick), thick * 0.4, thick * 0.4)
    p.drawRoundedRect(QRectF(dx - thick, dy - arm, 2 * thick, 2 * arm), thick * 0.4, thick * 0.4)
    bx, by = cx + w * 0.27, cy - h * 0.02 + bob           # face buttons
    lit = int(t * 2) % 4
    cols = (QColor(0, 240, 255), QColor(255, 43, 214), QColor(255, 230, 0), QColor(120, 255, 140))
    for k, (ox, oy) in enumerate(((0, -1), (1, 0), (0, 1), (-1, 0))):
        c = cols[k]
        a = int((230 if k == lit else 110) * glow + 25)
        p.setBrush(QColor(c.red(), c.green(), c.blue(), a))
        p.drawEllipse(QPointF(bx + ox * s * 0.055, by + oy * s * 0.055), s * 0.026, s * 0.026)
    p.restore()

"""Channel 1 in TV mode: tune in and VacuumTube opens (getsome/vacuumtube.py); close it and you're back on the cable.

States (self.mode):
  "intro"     a neon card with a glowing valve and an "Open VacuumTube" button, like the On Demand channels:
              OK opens it, changing channel just carries on surfing (owner's choice, 1 Dec: no countdown)
  "missing"   not on this computer: OK downloads it (the AppImage from VacuumTube's GitHub Releases)
  "download"  download progress;  "flatpak": installing the Flatpak from Flathub (the fallback)
  "offline"   NO NETWORK: this channel needs the internet (everything else works without it); OK tries again
  "error"     it wouldn't start or download: why, and what OK does (try again / try the Flatpak)
  "starting"  VacuumTube has been started; its window comes up over ours
  "running"   VacuumTube is open. Its own exit (BACK on its home screen), or Select / View on a game
              controller, closes it and tunes back to the channel you came from.

Only the card is drawn here; the TV window (tv/app.py) does the tuning, the keys and the process watching.
"""

from __future__ import annotations

import logging
import math
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .. import vacuumtube as vt
from ..brand import QColor
from .ondemand import _pill
from .overlays import draw_neon, font

_log = logging.getLogger("getsome.tv.vacuumtube")

QUICK_FAIL = 10.0        # exiting this soon with an error = it couldn't start

PINK = QColor(255, 43, 214)
CYAN = QColor(0, 240, 255)
AMBER = QColor(255, 150, 40)


class VacuumChannel:
    def __init__(self, tv):
        self.tv = tv
        self.mode: str | None = None
        self.since = time.monotonic()
        self.title = ""
        self.lines: list[str] = []
        self.hint = ""
        self.button = ""                        # the OK button's label ("" = none)
        self.progress: float | None = None      # 0..1, or None
        self.inst: vt.Install | None = None
        self.proc = None
        self.started = 0.0
        self.extracted = False                  # second try: the AppImage unpacked instead of mounted
        self.retry = "find"                     # what OK does on the error card: find | flatpak
        self._busy = False                      # a download / install thread is running

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> bool:
        return self.mode is not None

    @property
    def running(self) -> bool:
        return self.mode in ("starting", "running")

    def animating(self) -> bool:
        return self.active

    def _set(self, mode: str, title: str = "", lines: list[str] | None = None, hint: str = "") -> None:
        """hint "OK  Open it      ▲▼  keep surfing": the OK part becomes the button, the rest stays as a hint."""
        self.mode, self.since = mode, time.monotonic()
        self.title, self.lines = title, lines or []
        self.button = ""
        if hint.startswith("OK  "):
            self.button, _, hint = hint[4:].partition("      ")
        self.hint = hint.strip()
        self.tv.video.update()

    def start(self, again: bool = False) -> None:
        """Tuned to the channel (again: VacuumTube just closed and there's no other channel to go back to)."""
        self.extracted = False
        if self._busy:
            return                              # a download carries on; its card comes back
        self.inst = vt.find()
        if self.inst is not None:
            self._set("intro", "READY" if again else "ON AIR", ["YouTube on the big screen, made for the remote."],
                      f"OK  ▶  Open {vt.NAME}      ▲▼  keep surfing")
        else:
            self._set("missing", "NOT INSTALLED",
                      [f"{vt.NAME} isn't on this computer yet.", "It's a free app for YouTube on the TV."],
                      "OK  Download it  (about 120 MB, once)      ▲▼  keep surfing")

    def leave(self) -> None:
        if self.proc is not None:
            vt.stop(self.proc)
            self.proc = None
        self.mode = None
        self.progress = None if not self._busy else self.progress

    def tick(self) -> None:
        """Called by the TV window's animation timer (every frame while this channel is on)."""
        if self.running and self.proc is not None:
            if self.mode == "starting" and time.monotonic() - self.started > 4:
                self._set("running", f"{vt.NAME.upper()} IS ON",
                          [f"Close {vt.NAME} to come back to the cable.",
                           "Game controller: Select / View comes back at once."],
                          f"OK  Bring {vt.NAME} to the front      ▲▼  back to the cable")
            rc = self.proc.poll()
            if rc is not None:
                self._ended(rc)

    def key(self, action: str | None) -> bool:
        """OK on the card. Everything else is the TV window's (channel changes leave the channel)."""
        if action != "enter":
            return False
        if self.mode == "intro":
            self.open()
        elif self.mode in ("missing", "offline") or (self.mode == "error" and self.retry == "find"):
            if vt.find() is None:
                self.get()
            else:
                self.start()
                self.open()
        elif self.mode == "error" and self.retry == "flatpak":
            self.get(flatpak=True)
        elif self.mode == "running":
            self.tv.showMinimized()            # it opened behind us: step out of its way
        return True

    # ------------------------------------------------------------------ starting it
    def open(self) -> None:
        self.inst = self.inst or vt.find()
        if self.inst is None:
            self.start()
            return
        self.extracted = self.extracted or vt.needs_extract(self.inst)
        try:
            self.proc = vt.launch(self.inst, extract=self.extracted)
        except vt.VTError as e:
            self._error(str(e))
            return
        self.started = time.monotonic()
        self.tv.hiss.stop()
        self.tv.video.stop()                    # nothing of ours decodes while it's open
        self._set("starting", "STARTING", [f"Opening {vt.NAME}…"], "Its picture takes over in a moment")

    def close_app(self) -> None:
        """Select / View on a game controller while VacuumTube is open."""
        if self.proc is not None:
            _log.info("closing %s (controller)", vt.NAME)
            vt.stop(self.proc)

    def _ended(self, rc: int) -> None:
        ran = time.monotonic() - self.started
        self.proc = None
        _log.info("%s closed (exit %s after %.0f s)", vt.NAME, rc, ran)
        if rc != 0 and ran < QUICK_FAIL and rc not in (-15, 143):
            tail = vt.log_tail()
            _log.warning("%s didn't start:\n%s", vt.NAME, tail)
            if self.inst is not None and self.inst.kind == "appimage" and not self.extracted:
                self.extracted = True           # no FUSE or a broken mount: let it unpack itself instead
                self.open()
                return
            self.tv.vtube_returned()
            if self.inst is not None and self.inst.kind == "appimage" and vt.flatpak_bin():
                self.retry = "flatpak"
                self._set("error", "NO PICTURE", [f"The {vt.NAME} AppImage wouldn't start on this computer.",
                                                  "The Flatpak version usually does."],
                          "OK  Install the Flatpak instead      ▲▼  keep surfing")
            else:
                self._error(f"{vt.NAME} closed as it started. Details: {vt.log_path().name} in the logs folder.")
            return
        self.mode = None
        self.tv.vtube_returned(back_to_cable=True)

    def _error(self, why: str) -> None:
        self.retry = "find"
        self._set("error", "NO PICTURE", _wrap(why), "OK  Try again      ▲▼  keep surfing")

    # ------------------------------------------------------------------ getting it
    def get(self, flatpak: bool = False) -> None:
        if self._busy:
            return
        self._busy = True
        self.progress = 0.0 if not flatpak else None
        if flatpak:
            self._set("flatpak", "INSTALLING", ["Connecting to Flathub…"], "This can take a few minutes")
        else:
            self._set("download", "DOWNLOADING", [f"Getting {vt.NAME} from its GitHub page…"],
                      "▲▼  keep surfing (it carries on)")

        def progress(done: int, total: int) -> None:
            self.progress = done / total if total else None
            if self.mode == "download":
                mb = f"{done / 1e6:.0f} of {total / 1e6:.0f} MB" if total else f"{done / 1e6:.0f} MB"
                self.lines = [f"Getting {vt.NAME}…  {mb}"]

        def step(what: str) -> None:
            if self.mode == "flatpak":
                self.lines = [what + "…"]

        def work() -> None:
            result: tuple = ("ok",)
            try:
                if flatpak:
                    vt.remove_ours()
                    self.inst = vt.install_flatpak(step)
                else:
                    vt.download(progress)
                    self.inst = vt.find()
            except vt.Offline as e:
                result = ("offline", str(e))
            except vt.VTError as e:
                result = ("error", str(e))
            except Exception as e:              # never take TV mode down
                _log.exception("getting %s failed", vt.NAME)
                result = ("error", str(e))
            self._busy = False
            self.tv.vtube_ready.emit(result)

        threading.Thread(target=work, name="vacuumtube-get", daemon=True).start()

    def got(self, result: tuple) -> None:
        """Back on the GUI thread once a download / install finished (even if we tuned away meanwhile)."""
        self.progress = None
        if result[0] == "offline":
            _log.info("no network for %s: %s", vt.NAME, result[1])
        elif result[0] == "error":
            _log.warning("getting %s failed: %s", vt.NAME, result[1])
        if not self.active:
            return
        if result[0] == "offline":
            self._set("offline", "NO NETWORK", ["This channel needs the internet.",
                                                "Every other channel works without it."],
                      "OK  Try again      ▲▼  keep surfing")
        elif result[0] == "error":
            self._error(result[1])
        else:
            self.start()

    # ------------------------------------------------------------------ drawing
    def paint(self, p: QPainter, w: int, h: int) -> None:
        if self.mode is None:
            return
        u = h / 1080.0
        t = time.monotonic()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        _backdrop(p, w, h, t)
        # the valve, left of centre
        glow = 1.0 if self.mode in ("starting", "running", "intro", "download", "flatpak") else 0.35
        if self.mode in ("offline", "error"):
            glow = 0.25 + 0.2 * (math.sin(t * 9) > 0.6)          # a failing filament, sputtering
        _valve(p, w * 0.27, h * 0.50, h * 0.56, t, glow)
        # the name, in neon
        x = w * 0.43
        top = h * 0.12
        draw_neon(p, "VACUUM", "numbers", int(118 * u), PINK, x, top, "tl", flicker=True)
        draw_neon(p, "TUBE", "numbers", int(118 * u), CYAN, x + 8 * u, top + 128 * u, "tl")
        # the state
        y = top + 290 * u
        draw_neon(p, self._title(t), "text", int(54 * u), AMBER if self.mode in ("offline", "error") else PINK,
                  x, y, "tl")
        p.setFont(font("text", int(34 * u)))
        y += 140 * u
        for line in self.lines[:3]:
            p.setPen(QColor(220, 235, 255))
            p.drawText(QPointF(x + 6 * u, y), line)
            y += 48 * u
        if self.mode in ("download", "flatpak"):
            _progress(p, QRectF(x + 6 * u, y + 4 * u, w * 0.44, 22 * u), self.progress, t)
            y += 60 * u
        if self.button:
            # the same pill as On Demand's buttons, selected, with a slow glow so it reads as "press me"
            label = f"OK   {self.button}"
            p.setFont(font("text", int(68 * u * 0.46)))
            bw = max(360 * u, p.fontMetrics().horizontalAdvance(label) + 120 * u)
            r = QRectF(x + 6 * u, max(y + 16 * u, h * 0.66), bw, 68 * u)
            pulse = 0.5 + 0.5 * math.sin(t * 2.4)
            halo = r.adjusted(-10 * u, -10 * u, 10 * u, 10 * u)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 43, 214, int(30 + 50 * pulse)))
            p.drawRoundedRect(halo, halo.height() / 2, halo.height() / 2)
            _pill(p, r, label, True, u)
        if self.hint:
            p.setFont(font("text", int(28 * u)))
            p.setPen(QColor(0, 240, 255, 200))
            p.drawText(QPointF(x + 6 * u, h * 0.86), self.hint)
        p.restore()

    def _title(self, t: float) -> str:
        if self.mode == "intro" and self.tv.channels:
            return f"CHANNEL {self.tv.channels[self.tv.index].number}  ·  {self.title}"
        if self.mode == "starting":
            return self.title + "." * (1 + int(t * 2.5) % 3)
        return self.title


def _wrap(text: str, width: int = 54) -> list[str]:
    out, line = [], ""
    for word in text.split():
        if len(line) + len(word) + 1 > width and line:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out[:3]


def _backdrop(p: QPainter, w: int, h: int, t: float) -> None:
    """Night sky to violet horizon, a striped sun, and a magenta grid rolling towards you."""
    sky = QLinearGradient(0, 0, 0, h)
    sky.setColorAt(0.0, QColor(6, 2, 22))
    sky.setColorAt(0.58, QColor(48, 8, 72))
    sky.setColorAt(0.62, QColor(14, 2, 30))
    sky.setColorAt(1.0, QColor(4, 0, 12))
    p.fillRect(QRectF(0, 0, w, h), sky)
    hz = h * 0.62
    # the sun, behind the valve's shoulder
    r = h * 0.2
    cx, cy = w * 0.86, hz - r * 0.3
    sun = QLinearGradient(0, cy - r, 0, cy + r)
    sun.setColorAt(0.0, QColor(255, 220, 90))
    sun.setColorAt(0.55, QColor(255, 70, 160))
    sun.setColorAt(1.0, QColor(150, 20, 190))
    path = QPainterPath()
    path.addEllipse(QPointF(cx, cy), r, r)
    cut = QPainterPath()
    for k in range(7):                     # the slats get thicker towards the horizon
        yy = cy + r * (0.05 + k * 0.14)
        cut.addRect(QRectF(cx - r, yy, 2 * r, r * 0.018 * (k + 1)))
    clip = QPainterPath()
    clip.addRect(QRectF(0, 0, w, hz))
    p.setOpacity(0.4)
    p.fillPath(path.subtracted(cut).intersected(clip), sun)
    p.setOpacity(1.0)
    # grid floor
    pen = QPen(QColor(255, 43, 214, 150), max(1.0, h / 700))
    p.setPen(pen)
    p.drawLine(QPointF(0, hz), QPointF(w, hz))
    vx = w / 2
    for k in range(-14, 15):
        p.drawLine(QPointF(vx + k * w * 0.012, hz), QPointF(vx + k * w * 0.16, h))
    phase = (t * 0.35) % 1.0
    for k in range(12):
        f = ((k + phase) / 12) ** 2.2
        yy = hz + (h - hz) * f
        c = QColor(255, 43, 214, int(40 + 140 * f))
        p.setPen(QPen(c, max(1.0, h / 900 * (1 + 2 * f))))
        p.drawLine(QPointF(0, yy), QPointF(w, yy))
    # scanlines
    p.setPen(QPen(QColor(0, 0, 0, 50), 1))
    for yy in range(0, h, 4):
        p.drawLine(0, yy, w, yy)


def _valve(p: QPainter, cx: float, cy: float, size: float, t: float, glow: float) -> None:
    """A thermionic valve: glass envelope, anode plates, a filament glowing amber and a cyan glint."""
    hw, hh = size * 0.21, size * 0.5
    top, bottom = cy - hh, cy + hh * 0.78
    flick = glow * (0.88 + 0.12 * math.sin(t * 23) * math.sin(t * 7.3))
    # warm halo
    halo = QRadialGradient(QPointF(cx, cy + hh * 0.1), size * 0.62)
    halo.setColorAt(0.0, QColor(255, 140, 40, int(150 * flick)))
    halo.setColorAt(0.45, QColor(255, 43, 214, int(55 * flick)))
    halo.setColorAt(1.0, QColor(0, 0, 0, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(cx, cy + hh * 0.1), size * 0.62, size * 0.62)
    # glass: a dome on a straight body
    glass = QPainterPath()
    glass.moveTo(cx - hw, bottom)
    glass.lineTo(cx - hw, top + hw)
    glass.arcTo(QRectF(cx - hw, top, 2 * hw, 2 * hw), 180, -180)
    glass.lineTo(cx + hw, bottom)
    glass.closeSubpath()
    tip = QPainterPath()                                    # the little seal on top
    tip.addRoundedRect(QRectF(cx - hw * 0.12, top - hw * 0.22, hw * 0.24, hw * 0.3), hw * 0.1, hw * 0.1)
    fill = QLinearGradient(cx - hw, 0, cx + hw, 0)
    fill.setColorAt(0.0, QColor(120, 200, 255, 50))
    fill.setColorAt(0.5, QColor(20, 30, 60, 40))
    fill.setColorAt(1.0, QColor(120, 200, 255, 30))
    p.setBrush(fill)
    p.drawPath(glass)
    # anode plates and grid wires
    plate = QColor(70, 70, 95)
    p.setBrush(plate)
    pw, ph, py = hw * 0.34, hh * 0.78, cy - hh * 0.30
    p.drawRect(QRectF(cx - hw * 0.72, py, pw, ph))
    p.drawRect(QRectF(cx + hw * 0.72 - pw, py, pw, ph))
    p.setPen(QPen(QColor(160, 160, 190, 160), max(1.0, size / 300)))
    for k in range(9):
        yy = py + ph * (0.06 + k * 0.11)
        p.drawLine(QPointF(cx - hw * 0.3, yy), QPointF(cx + hw * 0.3, yy))
    # the filament, glowing
    fil = QPainterPath()
    fil.moveTo(cx - hw * 0.12, py + ph * 1.02)
    fil.lineTo(cx - hw * 0.12, py + ph * 0.1)
    fil.lineTo(cx + hw * 0.12, py + ph * 0.1)
    fil.lineTo(cx + hw * 0.12, py + ph * 1.02)
    for width, alpha in ((size / 22, 40), (size / 45, 90), (size / 110, 220)):
        c = QColor(255, 170, 60, int(alpha * flick)) if alpha < 200 else QColor(255, 235, 190, int(255 * flick))
        p.setPen(QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(fil)
    # neon outline of the glass, cyan, and a glint
    for width, alpha in ((size / 40, 40), (size / 90, 110), (size / 260, 255)):
        p.setPen(QPen(QColor(0, 240, 255, alpha), width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(glass)
        p.drawPath(tip)
    glint = QPainterPath()
    glint.moveTo(cx - hw * 0.70, bottom - hh * 0.25)
    glint.lineTo(cx - hw * 0.70, top + hw * 0.9)
    p.setPen(QPen(QColor(255, 255, 255, 120), size / 90, Qt.SolidLine, Qt.RoundCap))
    p.drawPath(glint)
    # base and pins
    base = QRectF(cx - hw * 1.12, bottom, hw * 2.24, hh * 0.22)
    bg = QLinearGradient(0, base.top(), 0, base.bottom())
    bg.setColorAt(0.0, QColor(220, 225, 240))
    bg.setColorAt(0.5, QColor(90, 95, 120))
    bg.setColorAt(1.0, QColor(30, 30, 45))
    p.setPen(QPen(QColor(255, 43, 214, 180), size / 260))
    p.setBrush(bg)
    p.drawRoundedRect(base, hw * 0.12, hw * 0.12)
    p.setPen(QPen(QColor(200, 200, 215), size / 120, Qt.SolidLine, Qt.RoundCap))
    for k in range(-3, 4, 2):
        x = cx + k * hw * 0.22
        p.drawLine(QPointF(x, base.bottom()), QPointF(x, base.bottom() + hh * 0.12))


def _progress(p: QPainter, r: QRectF, frac: float | None, t: float) -> None:
    p.setPen(QPen(QColor(0, 240, 255, 200), max(1.0, r.height() / 8)))
    p.setBrush(QColor(0, 0, 0, 120))
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    inner = r.adjusted(3, 3, -3, -3)
    g = QLinearGradient(inner.left(), 0, inner.right(), 0)
    g.setColorAt(0.0, QColor(255, 43, 214))
    g.setColorAt(1.0, QColor(0, 240, 255))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    if frac is None:                      # unknown length: a pulse running along
        seg = inner.width() * 0.25
        x = inner.left() + (inner.width() - seg) * (0.5 + 0.5 * math.sin(t * 2.2))
        p.drawRoundedRect(QRectF(x, inner.top(), seg, inner.height()), inner.height() / 2, inner.height() / 2)
    elif frac > 0:
        p.drawRoundedRect(QRectF(inner.left(), inner.top(), inner.width() * min(1.0, frac), inner.height()),
                          inner.height() / 2, inner.height() / 2)

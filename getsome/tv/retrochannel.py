"""Channel 98 in TV mode: RetroDECK (getsome/retrodeck.py). Tune in, press OK, play; quit RetroDECK and you're
back on the cable. Built like channel 1 (tv/vacuumchannel.py), with a drive picker the remote can work.

States (self.mode):
  "intro"     ready: OK plays (shows which drive the games are on)
  "missing"   RetroDECK isn't installed: OK installs it from Flathub;  "install": its progress
  "drives"    first time: pick the drive for the games (▲▼ and OK; BACK goes back). A drive that already has
              a "retrodeck" folder (games and saves from another computer) says so
  "busy"      a moment's work (mounting the drive, reading it)
  "setup"     what to choose in RetroDECK's own one-time setup pop-ups, then OK starts it
  "nodrive"   the drive with the games isn't connected: OK tries again
  "offline" / "error"
  "starting" / "running"   RetroDECK is open; quitting it (its own menu) comes back to the cable

Keys: only OK is ours, except on the drive list, which also takes ▲▼ and BACK (TVWindow._handle asks
`captures()` first). Game controllers are left alone while RetroDECK runs: Select is a game button there.
"""

from __future__ import annotations

import logging
import math
import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPen, QRadialGradient

from .. import drives
from .. import retrodeck as rd
from ..brand import QColor
from ..vacuumtube import Offline, VTError
from .ondemand import _pill
from .overlays import draw_neon, font
from .vacuumchannel import _backdrop, _progress, _wrap

_log = logging.getLogger("getsome.tv.retrodeck")
QUICK_FAIL = 10.0
PINK = QColor(255, 43, 214)
CYAN = QColor(0, 240, 255)
AMBER = QColor(255, 150, 40)
HOME = "__home__"                  # the drive list's "this computer's own drive" row


class RetroChannel:
    WORDS = ("RETRO", "DECK")              # the neon name on the card (tv/steamchannel.py has its own)
    SCREEN_KEY = "retrodeck_game_screen"   # the setting for 1080p 60 Hz while it's open (getsome/display.py)
    def __init__(self, tv):
        self.tv = tv
        self.mode: str | None = None
        self.since = time.monotonic()
        self.title = ""
        self.lines: list[str] = []
        self.hint = ""
        self.button = ""
        self.progress: float | None = None
        self.proc = None
        self.started = 0.0
        self.first_run = False
        self._busy = False
        self.rows: list[dict] = []           # the drive list
        self.sel = 0
        self.chosen: dict = {}
        self._ready = tv.retro_ready         # results from the worker threads (a Qt signal: back on the GUI thread)
        self._returned = tv.retro_returned   # the app closed: TV mode to the front

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> bool:
        return self.mode is not None

    @property
    def running(self) -> bool:
        return self.mode in ("starting", "running")

    def animating(self) -> bool:
        # not while RetroDECK is open: our window is minimised then, and redrawing it 60 times a second
        # takes the graphics card away from the games
        return self.active and not self.running

    def captures(self) -> bool:
        """The drive list takes ▲▼ and BACK too (everywhere else they change channel / open the BACK menu)."""
        return self.mode == "drives"

    def _set(self, mode: str, title: str = "", lines: list[str] | None = None, hint: str = "") -> None:
        self.mode, self.since = mode, time.monotonic()
        self.title, self.lines = title, lines or []
        self.button = ""
        if hint.startswith("OK  "):
            self.button, _, hint = hint[4:].partition("      ")
        self.hint = hint.strip()
        self.tv.video.update()

    def _work(self, kind: str, fn) -> None:
        """Run fn in a thread; its result comes back to got() on the GUI thread as (kind, result | Exception)."""
        if self._busy:
            return
        self._busy = True

        def run():
            try:
                res = fn()
            except Exception as e:           # never take TV mode down
                if not isinstance(e, (VTError, Offline)):
                    _log.exception("%s: %s", kind, e)
                res = e
            self._busy = False
            self._ready.emit((kind, res))
        threading.Thread(target=run, name=f"retrodeck-{kind}", daemon=True).start()

    def start(self, again: bool = False) -> None:
        """Tuned to the channel (again: RetroDECK just closed and there's no other channel to go back to)."""
        if self._busy and self.mode in ("install", "busy"):
            return
        if self.installing:                  # still going from before you surfed away
            self._set("install", "INSTALLING", [self.status], "▲▼  keep surfing (it carries on)")
            self._install_lines()
            return
        if not rd.installed():
            self._set("missing", "NOT INSTALLED",
                      [f"{rd.NAME} isn't on this computer yet.", "It's a free app that plays your retro games."],
                      "OK  Install it  (a big download, once)      ▲▼  keep surfing")
        elif not rd.set_up():
            self._set("intro", "FIRST TIME", ["Pick the drive for your games, then", f"{rd.NAME} sets itself up."],
                      "OK  Choose the drive      ▲▼  keep surfing")
        else:
            status, where = rd.drive_status()
            if status == "missing":
                self._work("mount", rd.ready_drive)
                self._set("busy", "ONE MOMENT", [f"Getting the {where} drive ready…"], "▲▼  keep surfing")
                return
            self._intro(again)

    def _intro(self, again: bool = False) -> None:
        home = rd.home_path()
        n = rd.count_systems(home) if home else 0
        where = ("this computer" if home.startswith(str(Path.home())) else f"the {Path(home).parent.name} drive")
        lines = [f"Your games: {where}" + (f"  ·  {n} systems" if n else "")]
        self._set("intro", "READY" if again else "PRESS START", lines, "OK  ▶  Play      ▲▼  keep surfing")

    def leave(self) -> None:
        if self.proc is not None:
            rd.stop(self.proc)
            self.proc = None
        self._screen_back()
        self.mode = None

    switched = False

    def _screen_for_games(self) -> None:
        """The TV to 1080p 60 Hz, unscaled, while RetroDECK is open (getsome/display.py), if Settings says so."""
        from .. import display, settings

        if not settings.load().get(self.SCREEN_KEY, True):
            return
        try:
            self.switched = display.for_games()
        except Exception as e:                  # a screen we can't change: play anyway
            _log.warning("screen for games: %s", e)

    def _screen_back(self) -> None:
        if not self.switched:
            return
        self.switched = False
        from .. import display

        try:
            display.restore()
        except Exception as e:
            _log.warning("putting the screen back: %s", e)

    def tick(self) -> None:
        if self.mode == "install" and time.monotonic() - self._shown >= 1:
            self._install_lines()
            self.tv.video.update()
        if self.running and self.proc is not None:
            if self.mode == "starting" and time.monotonic() - self.started > 5:
                self._set("running", f"{rd.NAME.upper()} IS ON",
                          [f"Quit {rd.NAME} (from its own menu) to come back to the cable."],
                          f"OK  Bring {rd.NAME} to the front      ▲▼  back to the cable")
            rc = self.proc.poll()
            if rc is not None:
                self._ended(rc)

    def key(self, action: str | None) -> bool:
        if self.mode == "drives":
            if action in ("channel_up", "channel_down", "left", "right"):
                step = -1 if action in ("channel_up", "left") else 1
                self.sel = max(0, min(len(self.rows) - 1, self.sel + step))
                self.tv.video.update()
            elif action == "enter" and self.rows:
                self._choose(self.rows[self.sel])
            elif action in ("back", "quit"):
                self.start()
            return True
        if action != "enter":
            return False
        if self.mode == "intro" and not rd.set_up():
            self._drive_list()
        elif self.mode == "intro":
            self._wants_play = True
            self._work("mount", rd.ready_drive)
            self._set("busy", "ONE MOMENT", ["Getting the games drive ready…"], "")
        elif self.mode in ("missing", "offline") or (self.mode == "error" and not rd.installed()):
            self._install()
        elif self.mode == "error" or self.mode == "nodrive":
            self.start()
        elif self.mode == "setup":
            self.open(first_run=True)
        elif self.mode == "running":
            self.tv.hide()
        return True

    # ------------------------------------------------------------------ first time: the drive
    def _drive_list(self) -> None:
        self._set("busy", "ONE MOMENT", ["Looking at your drives…"], "")

        def look():
            rows = []
            for d in drives.list_drives():
                existing = rd.find_existing(d["mountpoint"]) if d["mountpoint"] else ""
                rows.append({**d, "existing": existing,
                             "systems": rd.count_systems(existing) if existing else 0})
            rows.sort(key=lambda r: (not r["existing"], -r["size"]))     # a drive with your games first
            return rows
        self._work("drives", look)

    def _choose(self, row: dict) -> None:
        self.chosen = row
        if row.get("uuid") == HOME:
            self._setup_card()
            return
        self._set("busy", "ONE MOMENT", [f"Getting {drives.name(row)} ready…"], "")

        def prepare():
            where = drives.mount(row["uuid"])
            if not where:
                return {"error": f"{drives.name(row)} couldn't be opened. Is it switched on?"}
            existing = rd.find_existing(where)
            return {"mountpoint": where, "existing": existing,
                    "systems": rd.count_systems(existing) if existing else 0}
        self._work("prepare", prepare)

    def _setup_card(self) -> None:
        row = self.chosen
        if row.get("uuid") == HOME:
            lines = [f"{rd.NAME} asks a few questions next (only this once).",
                     "Choose  “Internal Storage”.", "Then follow its steps (Enter / A to confirm)."]
        else:
            name = drives.name(row)
            mp = row.get("mountpoint", "")
            existing = row.get("existing", "")
            parent = str(Path(existing).parent) if existing else mp
            if parent == mp and mp.startswith("/run/media/"):
                pick = f"Choose  “SD Card”,  then  “{os.path.basename(mp)}”."
            else:
                pick = f"Choose  “Custom Location”  and open  {parent}"
            first = (f"Found your games on {name}" + (f" ({row['systems']} systems)." if row.get("systems") else ".")
                     if existing else f"Your games go on {name}.")
            lines = [first, pick, "Your games and saves stay; it adds what's missing." if existing
                     else "It makes a “retrodeck” folder there for your games."]
            if existing and not rd.writable(existing):
                lines.append("⚠ This PC can't save to that folder yet (made on another PC): see Settings.")
            from .. import settings

            s = settings.load()
            s["retrodeck_drive"] = {"uuid": row["uuid"], "label": name}
            settings.save(s)
            drives.remember(row["uuid"])              # mounted at every start from now on
        self._set("setup", "SET-UP", lines, f"OK  Start {rd.NAME}'s set-up      ▲▼  keep surfing")

    # ------------------------------------------------------------------ installing
    installing = False
    status = ""
    _install_t0 = 0.0
    _rx0 = 0
    _shown = 0.0
    INSTALL_FIRST = "Connecting to Flathub…"

    def _install(self) -> None:
        self.progress = None
        self.installing, self.status = True, self.INSTALL_FIRST
        self._install_t0, self._rx0 = time.monotonic(), _received()
        self._set("install", "INSTALLING", [self.status], "▲▼  keep surfing (it carries on)")

        def step(what: str) -> None:
            self.status = what + ("…" if "%" not in what else "")
            if "%" in what:
                try:
                    self.progress = int(what.rsplit(" ", 1)[-1].rstrip("%")) / 100
                except ValueError:
                    pass
        self._work("install", lambda: self._do_install(step))

    def _do_install(self, step) -> None:
        rd.install(step)

    def _install_lines(self) -> None:
        """Proof that it's working: what this computer has downloaded since the install started, and for how
        long (Flatpak itself says little while it downloads when it isn't in a terminal)."""
        self._shown = time.monotonic()
        secs = int(self._shown - self._install_t0)
        got = max(0, _received() - self._rx0)
        size = f"{got / 1e9:.2f} GB" if got >= 1e9 else f"{got / 1e6:.0f} MB"
        self.lines = [self.status, f"Downloaded {size}   ·   {secs // 60}:{secs % 60:02d}",
                      "A big download: it can take a while."]

    # ------------------------------------------------------------------ results from the threads
    def got(self, result: tuple) -> None:
        kind, res = result
        self.progress = None
        if kind == "install":
            self.installing = False          # even if you've surfed away: next time the channel is ready
        if isinstance(res, Exception):
            _log.warning("%s: %s", kind, res)
        if not self.active:
            return
        if isinstance(res, Offline):
            self._set("offline", "NO NETWORK", ["Installing needs the internet (playing doesn't)."],
                      "OK  Try again      ▲▼  keep surfing")
        elif isinstance(res, Exception):
            self._set("error", "GAME OVER", _wrap(str(res)), "OK  Try again      ▲▼  keep surfing")
        elif kind == "install":
            self.start()
        elif kind == "drives":
            self.rows = res + [{"uuid": HOME, "label": "This computer's own drive", "size_text": "in your home folder",
                                "free_text": "", "existing": "", "systems": 0}]
            self.sel = 0
            self._set("drives", "WHERE DO THE GAMES GO?", [], "▲▼  choose      OK  pick      BACK  cancel")
        elif kind == "prepare":
            if res.get("error"):
                self._set("error", "NO DRIVE", _wrap(res["error"]), "OK  Try again      ▲▼  keep surfing")
            else:
                self.chosen.update(res)
                self._setup_card()
        elif kind == "mount":
            ok, name = res
            if ok and self.mode == "busy" and time.monotonic() - self.since < 30 and self._wants_play:
                self._wants_play = False
                self.open()
            elif ok:
                self._intro()
            else:
                self._set("nodrive", "NO DRIVE", [f"The {name} drive with your games isn't connected.",
                                                  "Plug it in / switch it on, then press OK."],
                          "OK  Try again      ▲▼  keep surfing")

    _wants_play = False

    # ------------------------------------------------------------------ playing
    def open(self, first_run: bool = False) -> None:
        self.first_run = first_run
        self._screen_for_games()                    # before it starts, so it opens at the games size
        try:
            self.proc = rd.launch()
        except VTError as e:
            self._screen_back()
            self._set("error", "GAME OVER", _wrap(str(e)), "OK  Try again      ▲▼  keep surfing")
            return
        self.started = time.monotonic()
        self.tv.hiss.stop()
        self.tv.video.stop()
        # out of the way (first run: its set-up pop-ups mustn't open behind our full screen; always: a full-screen
        # window left behind it costs the graphics card, and games then run slowly). Hidden, not minimised: on
        # Wayland a program can't un-minimise its own window, so it stayed in the taskbar after RetroDECK closed
        # (owner, 9 Dec: "leaves you on the desktop with audio from the cable playing"). A hidden window comes
        # back with show(), as a new window. TV mode carries on underneath (timers keep running).
        self.tv.hide()
        self._set("starting", "LOADING", [f"Opening {rd.NAME}…"], "Its picture takes over in a moment")

    def close_game(self) -> None:
        """Hold Select + Start (TVWindow._hold_to_quit): the game closes (back to RetroDECK's menu), or in the menu
        RetroDECK closes (back to the cable, through _ended)."""
        if self.proc is None:
            return
        try:
            what = rd.close_game(self.proc)
            _log.info("hold Select + Start: closed the %s", what)
        except Exception as e:
            _log.warning("closing the game: %s", e)

    def _ended(self, rc: int) -> None:
        ran = time.monotonic() - self.started
        self.proc = None
        self._screen_back()                         # your desktop's own size and scaling again
        _log.info("%s closed (exit %s after %.0f s)", rd.NAME, rc, ran)
        if self.first_run:
            self.first_run = False
            try:
                rd.remember_drive_of_home()           # keep its drive mounted from now on
            except Exception as e:
                _log.warning("remembering the games drive: %s", e)
        if rc != 0 and ran < QUICK_FAIL and rc not in (-15, 143, 2):
            _log.warning("%s didn't start:\n%s", rd.NAME, rd.log_tail())
            self._returned()
            self._set("error", "GAME OVER", [f"{rd.NAME} closed as it started.",
                                             f"Details: {rd.log_path().name} in the logs folder."],
                      "OK  Try again      ▲▼  keep surfing")
            return
        self.mode = None
        self._returned(back_to_cable=True)

    # ------------------------------------------------------------------ drawing
    def paint(self, p: QPainter, w: int, h: int) -> None:
        if self.mode is None:
            return
        u = h / 1080.0
        t = time.monotonic()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        _backdrop(p, w, h, t)
        if self.mode == "drives":
            self._paint_drives(p, w, h, u, t)
            p.restore()
            return
        glow = 0.3 if self.mode in ("offline", "error", "nodrive") else 1.0
        self._art(p, w * 0.25, h * 0.52, h * 0.5, t, glow)
        x, top = w * 0.43, h * 0.12
        draw_neon(p, self.WORDS[0], "numbers", int(118 * u), PINK, x, top, "tl", flicker=True)
        draw_neon(p, self.WORDS[1], "numbers", int(118 * u), CYAN, x + 8 * u, top + 128 * u, "tl")
        y = top + 290 * u
        bad = self.mode in ("offline", "error", "nodrive")
        title = self.title
        if self.mode == "intro" and self.tv.channels:
            title = f"CHANNEL {self.tv.channels[self.tv.index].number}  ·  {self.title}"
        elif self.mode in ("starting", "busy"):
            title += "." * (1 + int(t * 2.5) % 3)
        draw_neon(p, title, "text", int(54 * u), AMBER if bad else PINK, x, y, "tl")
        p.setFont(font("text", int(34 * u)))
        y += 140 * u
        for line in self.lines[:4]:
            p.setPen(QColor(220, 235, 255))
            p.drawText(QPointF(x + 6 * u, y), line)
            y += 48 * u
        if self.mode == "install":
            _progress(p, QRectF(x + 6 * u, y + 4 * u, w * 0.44, 22 * u), self.progress, t)
            y += 60 * u
        if self.button:
            label = f"OK   {self.button}"
            p.setFont(font("text", int(68 * u * 0.46)))
            bw = max(360 * u, p.fontMetrics().horizontalAdvance(label) + 120 * u)
            r = QRectF(x + 6 * u, max(y + 16 * u, h * 0.68), bw, 68 * u)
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

    def _art(self, p: QPainter, cx: float, cy: float, size: float, t: float, glow: float) -> None:
        _joystick(p, cx, cy, size, t, glow)

    def _paint_drives(self, p: QPainter, w: int, h: int, u: float, t: float) -> None:
        x = w * 0.12
        draw_neon(p, self.title, "text", int(58 * u), PINK, x, h * 0.10, "tl", flicker=True)
        f_big, f_small = font("text", int(38 * u)), font("text", int(27 * u))
        fm_b = QFontMetricsF(f_big)
        row_h = 136 * u
        y = h * 0.24
        width = w * 0.76
        first = max(0, min(self.sel - 2, len(self.rows) - 5))
        for i, row in enumerate(self.rows[first:first + 5], start=first):
            sel = i == self.sel
            r = QRectF(x, y, width, row_h - 14 * u)
            path = QPainterPath()
            path.addRoundedRect(r, 16 * u, 16 * u)
            p.fillPath(path, QColor(255, 43, 214, 70) if sel else QColor(10, 4, 30, 170))
            p.setPen(QPen(QColor(PINK) if sel else QColor(0, 240, 255, 90), (3 if sel else 1.5) * u))
            p.drawPath(path)
            name = drives.name(row) if row.get("uuid") != HOME else row["label"]
            p.setFont(f_big)
            p.setPen(QColor("#ffffff"))
            p.drawText(QPointF(r.left() + 30 * u, r.top() + 14 * u + fm_b.ascent()), name)
            bits = [b for b in (row.get("size_text", ""), row.get("free_text", ""),
                                "USB" if row.get("usb") else "", "not open yet" if row.get("uuid") != HOME
                                and not row.get("mountpoint") else "") if b]
            if row.get("existing"):
                bits.insert(0, "★ has your RetroDECK games" + (f" ({row['systems']} systems)" if row["systems"] else ""))
            p.setFont(f_small)
            p.setPen(QColor(255, 230, 0) if row.get("existing") else QColor(190, 180, 235))
            p.drawText(QPointF(r.left() + 30 * u, r.bottom() - 22 * u), "   ·   ".join(bits))
            y += row_h
        p.setFont(font("text", int(28 * u)))
        p.setPen(QColor(0, 240, 255, 200))
        p.drawText(QPointF(x, h * 0.90), self.hint)


def _received() -> int:
    """Bytes this computer has received over the network so far (all interfaces but loopback)."""
    total = 0
    try:
        for line in Path("/proc/net/dev").read_text().splitlines()[2:]:
            name, _, data = line.partition(":")
            if name.strip() != "lo" and data.split():
                total += int(data.split()[0])
    except (OSError, ValueError):
        pass
    return total


def _joystick(p: QPainter, cx: float, cy: float, size: float, t: float, glow: float) -> None:
    """An arcade joystick in neon: a base, a stick that rocks a little, a ball top, two buttons."""
    s = size
    p.save()
    halo = QRadialGradient(QPointF(cx, cy), s * 0.6)
    halo.setColorAt(0, QColor(255, 43, 214, int(90 * glow)))
    halo.setColorAt(1, QColor(255, 43, 214, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(cx, cy), s * 0.6, s * 0.6)
    base = QRectF(cx - s * 0.36, cy + s * 0.12, s * 0.72, s * 0.2)
    p.setBrush(QColor(20, 6, 46))
    p.setPen(QPen(QColor(0, 240, 255, int(255 * glow)), s * 0.012))
    p.drawRoundedRect(base, s * 0.05, s * 0.05)
    tilt = math.sin(t * 1.3) * 0.18
    top = QPointF(cx + math.sin(tilt) * s * 0.32, cy + s * 0.14 - math.cos(tilt) * s * 0.32)
    p.setPen(QPen(QColor(200, 210, 255, int(230 * glow + 25)), s * 0.035, Qt.SolidLine, Qt.RoundCap))
    p.drawLine(QPointF(cx, cy + s * 0.14), top)
    ball = QRadialGradient(top - QPointF(s * 0.025, s * 0.03), s * 0.09)
    ball.setColorAt(0, QColor(255, 180, 240))
    ball.setColorAt(1, QColor(255, 43, 214, int(120 + 135 * glow)))
    p.setPen(Qt.NoPen)
    p.setBrush(ball)
    p.drawEllipse(top, s * 0.075, s * 0.075)
    for k, col in enumerate((QColor(0, 240, 255), QColor(255, 230, 0))):
        bx = cx + s * (0.15 + k * 0.12)
        p.setBrush(QColor(col.red(), col.green(), col.blue(), int(80 + 175 * glow)))
        p.drawEllipse(QPointF(bx, cy + s * 0.22), s * 0.035, s * 0.022)
    p.restore()

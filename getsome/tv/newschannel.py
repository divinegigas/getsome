"""The news channels in TV mode (74–76 by default): live news inside our own window, so you never leave the app.

TV mode never goes online itself. Tuning in starts the newsfeed helper (getsome/newsfeed.py) as a separate process
and plays the pipe it writes into; a second pipe brings its status lines back here. Changing channel stops it.

States (self.mode):
  "tuning"   static and hiss while the helper finds the stream (a caption says what it's doing); after a while
             the static gives way to a "tuning in" card
  "playing"  the picture (a news channel), or for the radio (BBC World Service) a drawn card: a transmitter mast
             sending out rings, the station's name in neon, a glowing LIVE light and the time in London.
             A small LIVE bug glows top left for a few seconds after tuning in.
  "setup"    the helper is fetching its tools (yt-dlp, once; deno only if needed): progress on a card
  "error"    no network, not live, not available here, or the stream won't come: a card saying so in plain words.
             It tries again by itself every so often while you stay on the channel; OK tries straight away.
"""

from __future__ import annotations

import datetime as dt
import fcntl
import json
import logging
import math
import os
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPen, QRadialGradient

from .. import newsfeed
from ..brand import QColor
from .ondemand import _pill
from .overlays import draw_neon, font
from .vacuumchannel import _backdrop, _progress, _wrap

_log = logging.getLogger("getsome.tv.news")

PINK = QColor(255, 43, 214)
CYAN = QColor(0, 240, 255)
AMBER = QColor(255, 150, 40)
RED = QColor(255, 40, 70)

STATIC_FOR = 12.0         # seconds of static before a slow tune-in shows the "tuning in" card instead
GIVE_UP = 150.0           # seconds: the helper still hasn't started a picture
BUG_FOR = 8.0             # seconds the LIVE bug shows after tuning in
F_SETPIPE_SZ = 1031

# kind -> (title, second line, seconds before trying again by itself)
ERRORS = {
    "offline": ("NO NETWORK", "Every other channel works without the internet.", 30),
    "geo": ("NOT AVAILABLE HERE", "Settings → News channels can switch this channel off.", 900),
    "notlive": ("OFF THE AIR", "It comes back by itself when it's live again.", 180),
    "blocked": ("CAN'T TUNE IN", "This usually clears up by itself.", 300),
    "tools": ("TUNER PROBLEM", "Details are in newsfeed.log in the logs folder.", 300),
    "failed": ("CAN'T TUNE IN", "", 90),
    "dropping": ("SIGNAL KEEPS DROPPING", "Trying again in a minute.", 60),
    "slow": ("NO SIGNAL", "The stream took too long to start.", 60),
    "nolink": ("NO LINK YET", "Paste a stream link for this channel in setup: its row in the channel list.", 900),
}


NEWS_TYPE = "getsome_news"
PREFETCH_FIRST = 20       # seconds after TV mode opens: the first look-up
PREFETCH_EVERY = 30 * 60  # then every 30 minutes (owner, 2 Dec)
NEAR_AGAIN = 10 * 60      # landing next to a news channel looks it up again after this long


class Prefetcher:
    """Finds the news channels' live streams ahead of time, so tuning in skips the slow part (owner, 2 Dec: "every
    30 min or when next to it"). The look-up runs in the helper (`newsfeed --prefetch`, a separate process), never in
    TV mode, and only fetches stream addresses (a few hundred KB), no video. Nothing runs if no news channel is on."""

    def __init__(self, tv):
        self.tv = tv
        self.proc = None
        self.last: dict[str, float] = {}
        self.next_all = time.monotonic() + PREFETCH_FIRST

    def _keys(self) -> list[str]:
        return [f.key for f in getattr(self.tv, "news_feeds", {}).values()]

    def tick(self) -> None:
        keys = self._keys()
        if keys and time.monotonic() >= self.next_all:
            if self._run(keys):
                self.next_all = time.monotonic() + PREFETCH_EVERY

    def near(self, index: int) -> None:
        """Tuned to channel `index`: look up any news channel right next to it."""
        chans = self.tv.channels
        if len(chans) < 2:
            return
        feeds = getattr(self.tv, "news_feeds", {})
        now = time.monotonic()
        keys = []
        for i in (index - 1, index + 1):
            c = chans[i % len(chans)]
            f = feeds.get(c.number) if c.network_type == NEWS_TYPE else None
            if f and now - self.last.get(f.key, -1e9) > NEAR_AGAIN:
                keys.append(f.key)
        if keys:
            self._run(keys)

    def _run(self, keys: list[str]) -> bool:
        if self.proc is not None and self.proc.poll() is None:
            return False                                # one look-up at a time
        try:
            self.proc = newsfeed.start_prefetch(keys)
        except OSError as e:
            _log.warning("news look-up wouldn't start: %s", e)
            return False
        now = time.monotonic()
        for k in keys:
            self.last[k] = now
        _log.info("looking up news streams ahead of time: %s", ", ".join(keys))
        return True

    def stop(self) -> None:
        newsfeed.stop(self.proc)
        self.proc = None


class NewsChannel:
    def __init__(self, tv):
        self.tv = tv
        self.feed: newsfeed.Feed | None = None
        self.number = 0
        self.mode: str | None = None
        self.since = time.monotonic()
        self.playing_since = 0.0
        self.proc = None
        self.gen = 0                    # status lines from an older helper are ignored
        self.step = ""                  # what the helper is doing ("Finding the live stream")
        self.label = ""                 # which source is on ("Global News")
        self.err_kind = ""
        self.err_msg = ""
        self.retry_at = 0.0
        self.quiet = False              # trying again behind the error card
        self._lost = False
        self._losses: list[float] = []
        self._loss_feed = ""
        self.sound_only = False         # playing, and the stream has no picture (radio card)

    # ------------------------------------------------------------------ state
    @property
    def active(self) -> bool:
        return self.mode is not None

    def animating(self) -> bool:
        if self.mode == "playing":
            return self.feed is not None and (self.radio or time.monotonic() - self.playing_since < BUG_FOR + 1)
        return self.active

    @property
    def radio(self) -> bool:
        """Sound only: the BBC World Service, or one of the owner's own links that turned out to have no picture."""
        return self.feed is not None and (self.feed.radio or self.sound_only)

    def _has_picture(self) -> bool:
        try:
            tracks = self.tv.video.player.track_list or []
        except Exception:
            return True
        return any(t.get("type") == "video" and not t.get("albumart") for t in tracks)

    def start(self, feed: newsfeed.Feed, number: int) -> None:
        """Tuned to a news channel (from tv.tune -> _load_now: static and hiss are already on)."""
        self.leave()
        if self._loss_feed != feed.key:
            self._losses, self._loss_feed = [], feed.key
        self.feed, self.number = feed, number
        self.label = ""
        self._launch(quiet=False)

    def leave(self) -> None:
        self.gen += 1
        if self.proc is not None:
            newsfeed.stop(self.proc)
            self.proc = None
        self.mode = None
        self.quiet = False

    def _launch(self, quiet: bool) -> None:
        self.gen += 1
        gen = self.gen
        self.quiet = quiet
        self._lost = False
        if not quiet:
            self.err_kind = self.err_msg = ""
            self.mode, self.since = "tuning", time.monotonic()
            self.step = "Finding the live stream"
        r, w = os.pipe()
        sr, sw = os.pipe()
        try:
            fcntl.fcntl(w, F_SETPIPE_SZ, 1 << 20)       # room for a whole stream segment at once
        except OSError:
            pass
        try:
            self.proc = newsfeed.start_helper(self.feed, w, sw)
        except OSError as e:
            for fd in (r, sr):
                os.close(fd)
            _log.warning("news helper wouldn't start: %s", e)
            self._error("tools", f"The news tuner wouldn't start ({e})")
            return
        finally:
            os.close(w)
            os.close(sw)
        _log.info("news %s: helper %s started", self.feed.key, self.proc.pid)
        self.tv.video.load_stream(f"fdclose://{r}")
        threading.Thread(target=self._read, args=(sr, gen, self.proc), name="news-status", daemon=True).start()

    def _read(self, fd: int, gen: int, proc) -> None:
        """Helper's status lines -> the GUI thread (tv.news_status)."""
        try:
            with os.fdopen(fd, "r", errors="replace") as f:
                for line in f:
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    self.tv.news_status.emit((gen, msg))
        except OSError:
            pass
        try:
            rc = proc.wait()
        except Exception:
            rc = -1
        self.tv.news_status.emit((gen, {"state": "exit", "rc": rc}))

    # ------------------------------------------------------------------ helper events (GUI thread)
    def status(self, item: tuple) -> None:
        gen, msg = item
        if gen != self.gen or not self.active:
            return
        st = msg.get("state")
        if msg.get("source"):
            self.label = msg["source"]
        if st == "setup":
            self.step = msg.get("step", "")
            if not self.quiet and self.mode != "setup":
                self.mode, self.since = "setup", time.monotonic()
                self._end_static()
        elif st in ("resolving", "connecting"):
            self.step = msg.get("step", "")
            if self.mode == "setup" and not self.quiet:
                self.mode = "tuning"
        elif st == "lost":
            self._lost = True
        elif st == "error":
            self.err_kind, self.err_msg = msg.get("kind", "failed"), msg.get("message", "")
        elif st == "exit":
            self.proc = None
            if self.mode == "playing" or self._lost:
                self._dropped()
            elif self.err_kind and (not self.quiet or self.mode == "error"):
                self._error(self.err_kind, self.err_msg)
            elif self.quiet:
                self._error(self.err_kind or "failed", self.err_msg or "The stream wouldn't start")
            else:
                self._error("failed", self.err_msg or "The news tuner stopped. Details: newsfeed.log in the logs "
                                                      "folder.")
        self.tv.video.update()

    def on_restart(self) -> None:
        """mpv started playing the pipe: the picture (or sound) is on."""
        if self.mode == "playing":
            return
        self.mode, self.playing_since = "playing", time.monotonic()
        self.sound_only = not self.feed.radio and not self._has_picture() if self.feed else False
        self.quiet = False
        self.err_kind = ""
        _log.info("news %s: on the air (%s)", self.feed.key if self.feed else "?", self.label)
        if self.tv.tuning:
            self.tv._finish_tuning(self.tv.token)
        else:
            self.tv.video.set_muted(False)
        self.banner()

    def _end_static(self) -> None:
        if self.tv.tuning:
            self.tv._finish_tuning(self.tv.token)

    def _error(self, kind: str, message: str) -> None:
        if self.proc is not None:
            newsfeed.stop(self.proc)
            self.proc = None
        self.mode, self.since = "error", time.monotonic()
        self.quiet = False
        self.err_kind, self.err_msg = kind, message
        self.retry_at = time.monotonic() + ERRORS.get(kind, ERRORS["failed"])[2]
        _log.info("news %s: %s (%s)", self.feed.key if self.feed else "?", kind, message)
        self.tv.video.stop()
        self._end_static()

    def _dropped(self) -> None:
        """It was on and the stream stopped: tune in again (static, like a real channel), unless it keeps on."""
        now = time.monotonic()
        self._losses = [t for t in self._losses if now - t < 300] + [now]
        if len(self._losses) >= 4:
            self._losses = []
            self._error("dropping", "The stream keeps cutting out.")
            return
        _log.info("news %s: stream dropped, tuning in again", self.feed.key if self.feed else "?")
        self.tv.tune(self.tv.index)

    def tick(self) -> None:
        now = time.monotonic()
        if self.mode == "tuning" and self.tv.tuning and now - self.since > STATIC_FOR:
            self._end_static()                          # still going: a card instead of endless static
        if self.mode == "tuning" and now - self.since > GIVE_UP:
            self._error("slow", "")
        if self.mode == "error" and not self.quiet and now >= self.retry_at:
            _log.info("news %s: trying again", self.feed.key if self.feed else "?")
            self.retry_at = now + ERRORS.get(self.err_kind, ERRORS["failed"])[2]
            self._launch(quiet=True)

    def key(self, action: str | None) -> bool:
        if action == "info" and self.mode == "playing":
            self.banner()
            return True
        if action != "enter":
            return False
        if self.mode == "error":
            self.tv.tune(self.tv.index)                 # try again now, with static
            return True
        if self.mode == "playing":
            self.banner()
            return True
        return self.mode in ("tuning", "setup")

    def banner(self) -> None:
        if self.feed is None:
            return
        s = self.tv.state
        s.banner_lines = []
        s.banner_info = {"header": f"{self.number}  {self.feed.short}",
                         "title": f"●  LIVE  ·  {self.label or self.feed.name}",
                         "episode": self.feed.blurb,
                         "next": "Live from the internet" + ("  ·  radio" if self.radio else "")}
        s.banner_fade.show(6.0)

    # ------------------------------------------------------------------ drawing
    def paint(self, p: QPainter, w: int, h: int) -> None:
        if self.mode is None or self.feed is None:
            return
        u = h / 1080.0
        t = time.monotonic()
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        if self.mode == "tuning" and self.tv.tuning:
            self._caption(p, w, h, u, t)
        elif self.mode == "playing" and self.radio:
            self._radio(p, w, h, u, t)
        elif self.mode == "playing":
            if t - self.playing_since < BUG_FOR:
                op = min(1.0, (BUG_FOR - (t - self.playing_since)) / 1.5)
                _live_pill(p, QRectF(48 * u, 44 * u, 150 * u, 52 * u), t, u, op)
        else:
            self._card(p, w, h, u, t)
        p.restore()

    def _caption(self, p, w, h, u, t) -> None:
        """Over the static while tuning in."""
        text = f"TUNING IN TO {self.feed.short}" + "." * (1 + int(t * 2.5) % 3)
        r = QRectF(0, h * 0.80, w, 120 * u)
        p.fillRect(r, QColor(5, 0, 18, 150))
        draw_neon(p, text, "text", int(46 * u), CYAN, w / 2, r.top() + 46 * u, "cm")
        if self.step:
            p.setFont(font("text", int(28 * u)))
            p.setPen(QColor(220, 235, 255, 220))
            p.drawText(QRectF(0, r.top() + 72 * u, w, 40 * u), Qt.AlignHCenter | Qt.AlignTop, self.step)

    def _card(self, p, w, h, u, t) -> None:
        _backdrop(p, w, h, t)
        bad = self.mode == "error"
        _mast(p, w * 0.25, h * 0.52, h * 0.58, t, 0.3 if bad else 1.0, sputter=bad and not self.quiet)
        x, top = w * 0.43, h * 0.12
        _name(p, self.feed.short, x, top, u, w)
        y = top + 300 * u
        if self.mode == "error":
            title, second, _ = ERRORS.get(self.err_kind, ERRORS["failed"])
            lines = (_wrap(self.err_msg) if self.err_msg and self.err_kind not in ("offline", "slow") else [])
            if self.err_kind == "offline":
                lines = ["This channel needs the internet."]
            if second:
                lines.append(second)
            button = "Try again now"
            hint = ("Trying again" + "." * (1 + int(t * 2.5) % 3)) if self.quiet else "▲▼  keep surfing"
        elif self.mode == "setup":
            title = "SETTING UP"
            lines = ["Getting the news tuner ready (once).", self.step]
            button, hint = "", "▲▼  keep surfing (it carries on next time)"
        else:
            title = "TUNING IN" + "." * (1 + int(t * 2.5) % 3)
            lines = [self.step or "Finding the live stream", "Live channels take a few seconds to start."]
            button, hint = "", "▲▼  keep surfing"
        draw_neon(p, title, "text", int(54 * u), AMBER if self.mode == "error" else PINK, x, y, "tl")
        p.setFont(font("text", int(34 * u)))
        y += 140 * u
        for line in [ln for ln in lines if ln][:4]:
            p.setPen(QColor(220, 235, 255))
            p.drawText(QPointF(x + 6 * u, y), line)
            y += 48 * u
        if self.mode in ("setup", "tuning"):
            _progress(p, QRectF(x + 6 * u, y + 4 * u, w * 0.44, 22 * u), None, t)
            y += 60 * u
        if button:
            label = f"OK   {button}"
            p.setFont(font("text", int(68 * u * 0.46)))
            bw = max(360 * u, p.fontMetrics().horizontalAdvance(label) + 120 * u)
            r = QRectF(x + 6 * u, max(y + 16 * u, h * 0.68), bw, 68 * u)
            _pill(p, r, label, True, u)
        p.setFont(font("text", int(28 * u)))
        p.setPen(QColor(0, 240, 255, 200))
        p.drawText(QPointF(x + 6 * u, h * 0.86), hint)

    def _radio(self, p, w, h, u, t) -> None:
        """BBC World Service: sound only, so a card of our own (no logos: the name in our neon, a drawn mast)."""
        _backdrop(p, w, h, t)
        _mast(p, w * 0.25, h * 0.52, h * 0.58, t, 1.0)
        x, top = w * 0.43, h * 0.11
        p.setFont(font("text", int(32 * u)))
        p.setPen(QColor(CYAN))
        p.drawText(QPointF(x + 6 * u, top), f"CHANNEL {self.number}  ·  " +
                   ("ON THE RADIO" if self.feed.radio else "LIVE SOUND"))
        _name(p, self.feed.short, x, top + 30 * u, u, w)
        y = top + 330 * u
        _live_pill(p, QRectF(x + 6 * u, y, 190 * u, 66 * u), t, u, 1.0)
        now = dt.datetime.now().astimezone()
        clock = f"HERE {now.strftime('%-I:%M %p')}"
        if self.feed.key == "bbc":
            try:
                from zoneinfo import ZoneInfo

                london = dt.datetime.now(ZoneInfo("Europe/London"))
                lz = london.strftime("%Z")
            except Exception:
                london, lz = dt.datetime.now(dt.timezone.utc), "GMT"
            clock = f"LONDON {london.strftime('%H:%M')} {lz}   ·   {clock}"
        p.setFont(font("text", int(40 * u)))
        p.setPen(QColor(255, 230, 0))
        p.drawText(QPointF(x + 230 * u, y + 48 * u), clock)
        p.setFont(font("text", int(34 * u)))
        p.setPen(QColor(220, 235, 255))
        yy = y + 140 * u
        for line in _wrap(self.feed.blurb, 48):
            p.drawText(QPointF(x + 6 * u, yy), line)
            yy += 48 * u
        p.setFont(font("text", int(28 * u)))
        p.setPen(QColor(0, 240, 255, 200))
        p.drawText(QPointF(x + 6 * u, h * 0.86), "OK  what's on      ▲▼  change channel")


def _name(p: QPainter, short: str, x: float, top: float, u: float, w: int) -> None:
    """The channel's name in neon: the first word pink, the rest cyan underneath (shrunk to fit)."""
    first, _, rest = short.partition(" ")
    avail = w - x - 40 * u
    for text, color, dy in ((first, PINK, 0), (rest, CYAN, 128 * u)):
        if not text:
            continue
        px = int(118 * u)
        while px > 40 and _advance("numbers", px, text) > avail:
            px = int(px * 0.9)
        draw_neon(p, text, "numbers", px, color, x + (8 * u if dy else 0), top + dy, "tl", flicker=not dy)


def _advance(kind: str, px: int, text: str) -> float:
    from PySide6.QtGui import QFontMetricsF

    return QFontMetricsF(font(kind, px)).horizontalAdvance(text)


def _live_pill(p: QPainter, r: QRectF, t: float, u: float, op: float) -> None:
    """A glowing red ON AIR light: ●  LIVE."""
    pulse = 0.5 + 0.5 * math.sin(t * 3.2)
    p.save()
    p.setOpacity(op)
    halo = r.adjusted(-10 * u, -10 * u, 10 * u, 10 * u)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 40, 70, int(40 + 70 * pulse)))
    p.drawRoundedRect(halo, halo.height() / 2, halo.height() / 2)
    p.setBrush(QColor(25, 0, 12, 220))
    p.setPen(QPen(QColor(255, 80, 110), 2.5 * u))
    p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
    dot = QPointF(r.left() + r.height() * 0.55, r.center().y())
    g = QRadialGradient(dot, r.height() * 0.45)
    g.setColorAt(0.0, QColor(255, 230, 230))
    g.setColorAt(0.35, QColor(255, 40, 70, int(160 + 95 * pulse)))
    g.setColorAt(1.0, QColor(255, 40, 70, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawEllipse(dot, r.height() * 0.45, r.height() * 0.45)
    p.setFont(font("text", int(r.height() * 0.5)))
    p.setPen(QColor("#ffffff"))
    p.drawText(QRectF(r.left() + r.height() * 0.95, r.top(), r.width() - r.height(), r.height()),
               Qt.AlignVCenter | Qt.AlignLeft, "LIVE")
    p.restore()


def _mast(p: QPainter, cx: float, cy: float, size: float, t: float, glow: float, sputter: bool = False) -> None:
    """A lattice transmitter mast on the horizon, a blinking beacon on top, rings of signal rolling out."""
    top = QPointF(cx, cy - size * 0.5)
    base_y = cy + size * 0.42
    half = size * 0.17
    if sputter:
        glow *= 0.4 + 0.6 * (math.sin(t * 9) > 0.5)
    # signal rings
    period = 2.6
    for k in range(4):
        f = ((t / period) + k / 4) % 1.0
        rad = size * (0.06 + 0.62 * f)
        a = int(200 * (1 - f) * glow)
        if a <= 0:
            continue
        col = QColor(255, 43, 214, a) if k % 2 == 0 else QColor(0, 240, 255, a)
        p.setPen(QPen(col, max(1.5, size / 160) * (1.6 - f), Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        rr = QRectF(top.x() - rad, top.y() - rad, 2 * rad, 2 * rad)
        p.drawArc(rr, 20 * 16, 140 * 16)          # upper arcs, either side of the mast
    # the mast: two legs and cross-bracing, chrome-cyan neon
    path = QPainterPath()
    path.moveTo(cx - half, base_y)
    path.lineTo(top)
    path.lineTo(cx + half, base_y)
    n = 9
    for i in range(n):
        f0, f1 = i / n, (i + 1) / n
        y0 = base_y - (base_y - top.y()) * f0
        y1 = base_y - (base_y - top.y()) * f1
        w0, w1 = half * (1 - f0), half * (1 - f1)
        path.moveTo(cx - w0, y0)
        path.lineTo(cx + w1, y1)
        path.moveTo(cx + w0, y0)
        path.lineTo(cx - w1, y1)
        path.moveTo(cx - w1, y1)
        path.lineTo(cx + w1, y1)
    for width, alpha in ((size / 45, 40), (size / 110, 110), (size / 320, 255)):
        p.setPen(QPen(QColor(0, 240, 255, int(alpha * (0.4 + 0.6 * glow))), width, Qt.SolidLine, Qt.RoundCap,
                      Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
    # beacon
    on = (int(t * 1.25) % 2 == 0) and glow > 0.2
    halo = QRadialGradient(top, size * 0.08)
    halo.setColorAt(0.0, QColor(255, 220, 220, 255 if on else 90))
    halo.setColorAt(0.3, QColor(255, 40, 70, 220 if on else 60))
    halo.setColorAt(1.0, QColor(255, 40, 70, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(top, size * 0.08, size * 0.08)

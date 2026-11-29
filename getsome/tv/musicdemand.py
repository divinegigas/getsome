"""Music On Demand in TV mode: browse the music library and play it with visualizers.

Modes (MusicDemand.mode)
  None      cable TV as usual
  "promo"   the Music channel (settings.music_channel, default 3): the library on shuffle, tuned in
            mid-song like the radio, with a visualizer; OK opens Music On Demand and the song carries on
  "home"    rows: Continue listening, Mixes, Recently played, Favourites, Recently added, Albums,
            Artists, then genres. Up twice on the top row opens "search". Resting on an album plays a
            bit of it (the visualizer shows in the big box at the top)
  "search"  an on-screen keyboard (a keyboard on the remote types straight in); artists, albums, songs
  "album"   one album: Play / Shuffle / ♥ / the artist, and its tracks (OK plays from that track)
  "artist"  one artist: Play all / Shuffle / ♥, and their albums
  "play"    Now Playing: the visualizer full screen with the song's details (they fade away after a
            few seconds). OK pause, ◀▶ previous / next song, ▲▼ another visualizer, INFO details,
            MENU options (visualizer, shuffle, repeat, ♥, the album, back to cable)
  mini      BACK while playing keeps the music going while you browse; the visualizer plays in the big
            box at the top of the page; MENU goes back to Now Playing; BACK on the home screen stops it

Reached from the BACK menu ("Switch to Music") or OK on the Music channel. Typing a channel number,
GUIDE, or L (last channel) goes back to cable. Data and history: getsome/musiclib.py.
"""

from __future__ import annotations

import collections
import logging
import math
import os
import queue
import random
import re
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QPainter, QPainterPath, QPen
from ..brand import QColor

from .. import musiclib
from . import visualizers as viz
from .ads_paint import _fit, _wrap
from .ondemand import (BG, DIM, Images, _Bridge, _Ease, _bar, _cover, _gradient, _hms, _pill, _sort_key, _txt)
from .overlays import CYAN, PINK, YELLOW, _chrome_text, draw_neon, font

_log = logging.getLogger("getsome.music")

OSD_S = 6.0                 # Now Playing details stay this long after a button or a new song
SAVE_EVERY = 10
HOVER_S = 3.0               # resting on an album this long plays a bit of it (Settings → On Demand)
PREVIEW_S = 30.0            # how much of it
PREVIEW_LEVEL = 0.7
HERO_LEFT, HERO_H = 0.40, 0.58
PROMO_VOLUME = 0.9
COUNT_AFTER = 240           # a song counts as played after half of it, or this many seconds


def _len(sec: float) -> str:
    m = int(sec // 60)
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min"


def _initials(name: str) -> str:
    words = [w for w in re.split(r"\W+", re.sub(r"^(the|a|an)\s+", "", name or "", flags=re.I)) if w]
    return "".join(w[0] for w in words[:2]).upper() or "♪"


def _hue_of(text: str) -> float:
    return (sum(map(ord, text or "x")) * 0.618) % 1.0


class _Analyzer:
    """Visualizer data, made one track at a time in a background thread (the playing one first)."""

    def __init__(self, done):
        self.done = done              # done(path) on the worker thread
        self.q: queue.Queue = queue.Queue()
        self.want: list[str] = []
        self.lock = threading.Lock()
        self.busy = False
        threading.Thread(target=self._work, name="music-analysis", daemon=True).start()

    def ask(self, path: str, first: bool = False) -> None:
        with self.lock:
            if path in self.want:
                self.want.remove(path)
            if first:
                self.want.insert(0, path)
            else:
                self.want.append(path)
            self.want = self.want[:6]
        self.q.put(1)

    def _work(self) -> None:
        from .. import cablebox

        while True:
            self.q.get()
            while True:
                with self.lock:
                    if not self.want:
                        break
                    path = self.want.pop(0)
                try:
                    if not musiclib.analysis_cached(path):
                        src = cablebox.media(path) if cablebox.active() else path
                        musiclib.analyze(path, source=src)
                    self.done(path)
                except Exception as e:
                    _log.warning("music analysis: %s", e)


class MusicDemand:
    KEYS = list("ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890") + ["SPACE", "DELETE", "CLEAR"]
    KEY_COLS = 6

    lib = musiclib                        # the data module (Audiobooks' screens use booklib)
    TITLE = "MUSIC"
    TITLE_COLOR = CYAN
    PANEL_TITLE = "MUSIC OPTIONS"

    def __init__(self, win):
        self.win = win
        self.mode: str | None = None
        self.bridge = _Bridge()
        self.bridge.call.connect(lambda fn: fn())
        self.images = Images(self._mark_dirty)
        self.history = self.lib.History()
        self.cat: dict | None = None
        self.tracks: dict[str, dict] = {}
        self.albums: dict[str, dict] = {}
        self.artists: dict[str, dict] = {}
        self.note = ""
        self._loading = False
        self._scanning = False
        self.rows: list[dict] = []
        self.row = 0
        self.cols: dict[str, int] = {}
        self.row_y = _Ease()
        self.col_x: dict[str, _Ease] = {}
        self.page: dict | None = None        # the album or artist page
        self.q: dict | None = None           # the queue: {ids, i, title, kind, src, shuffle, orig}
        self.p: dict | None = None           # the song playing
        self.pv: dict | None = None          # a preview on the home screen
        self.panel: dict | None = None       # MENU's options while playing
        self.search = {"q": "", "focus": "keys", "k": 0, "r": 0, "results": [], "y": _Ease()}
        self._up_armed = 0.0
        self._dirty = True
        self._last_paint = time.monotonic()
        self._last_input = 0.0
        self.feed = viz.Feed()
        self.viz = viz.Player(str(win.settings.get("music_visualizer") or "random"))
        self._viz_minute = time.monotonic()
        self._analysis: dict[str, object] = {}
        self.analyzer = _Analyzer(lambda path: self.bridge.call.emit(lambda: self._analysis_ready(path)))
        self._audio_display = None
        self.tick_timer = QTimer(win, interval=250, timeout=self._tick)

    # -------------------------------------------------------------- state
    @property
    def active(self) -> bool:
        return self.mode in ("home", "search", "album", "artist", "play")

    @property
    def playing(self) -> bool:
        return self.mode == "play" and self.p is not None

    def _mark_dirty(self) -> None:
        self._dirty = True

    def animating(self) -> bool:
        if self.mode is None:
            return False
        if self.mode in ("promo", "play") or self.p or self.pv:
            return True
        busy = self._dirty or time.monotonic() - self._last_input < 1.2 or self.cat is None or self._scanning
        self._dirty = False
        return busy or int(time.monotonic() * 4) % 4 == 0

    def _run_bg(self, fn, done) -> None:
        def work():
            try:
                res = fn()
            except Exception as e:
                _log.warning("music: %s", e)
                res = None
            self.bridge.call.emit(lambda: done(res))
        threading.Thread(target=work, name="music-bg", daemon=True).start()

    def _pref(self, name: str, default):
        try:
            return float(self.win.settings.get(name, default))
        except (TypeError, ValueError):
            return float(default)

    # -------------------------------------------------------------- the catalog
    def load_catalog(self, then=None) -> None:
        if self._loading:
            return
        self._loading = True

        def done(cat):
            self._loading = False
            had = bool(self.tracks)
            self._set_catalog(cat or {"tracks": [], "albums": [], "artists": [], "note": "Couldn't read the music library."})
            if then:
                then()
            elif self.mode == "promo" and not had and self.tracks and not self.p:
                self.start_promo()            # the library just arrived: start the channel
            self._maybe_scan()
        self._run_bg(self.lib.catalog, done)

    def _set_catalog(self, cat: dict) -> None:
        self.cat = cat
        self._cat_at = time.monotonic()
        self.tracks = {t["id"]: t for t in cat.get("tracks") or []}
        self.albums = {a["id"]: a for a in cat.get("albums") or []}
        self.artists = {a["id"]: a for a in cat.get("artists") or []}
        self.note = cat.get("note") or ""
        self._build_rows()
        self._dirty = True

    def _maybe_scan(self) -> None:
        """Read the music folders in the background when they were never read, or not for a while."""
        from .. import cablebox

        if self._scanning or cablebox.active():
            return
        if not (self.lib.needs_scan() or (self.cat is not None and not self.cat.get("scanned_at") and self.lib.folders())):
            return
        self._scanning = True
        self.scan_note = "Reading your music folders…"

        def progress(n, total, where):
            self.scan_note = f"Reading your music folders…  {n}" + (f" of {total}" if total else "") + " files"
            self._dirty = True

        def done(_res):
            self._scanning = False
            self.load_catalog()
        self._run_bg(lambda: self.lib.scan(progress), done)

    def _album_tracks(self, album: dict) -> list[dict]:
        return [self.tracks[t] for t in album.get("tracks") or [] if t in self.tracks]

    def _artist_albums(self, artist: dict) -> list[dict]:
        out = [self.albums[a] for a in artist.get("albums") or [] if a in self.albums]
        return sorted(out, key=lambda a: (a.get("year") or 9999, _sort_key(a["title"])))

    def _mixes(self) -> list[dict]:
        tracks = list(self.tracks.values())
        if not tracks:
            return []
        mixes = [{"key": "all", "title": "Shuffle everything", "sub": f"{len(tracks)} songs", "ids": None}]
        favs = [t for t in self.lib.favourites() if t.startswith("t:") and t in self.tracks]
        fav_albums = [a for a in self.lib.favourites() if a.startswith("a:") and a in self.albums]
        fav_ids = favs + [t for a in fav_albums for t in self.albums[a]["tracks"] if t not in favs]
        if fav_ids:
            mixes.append({"key": "fav", "title": "Favourites mix", "sub": f"{len(fav_ids)} songs", "ids": fav_ids})
        most = [t for t in self.history.most_played(60) if t in self.tracks]
        if len(most) >= 8:
            mixes.append({"key": "most", "title": "Most played", "sub": f"{len(most)} songs", "ids": most, "order": True})
        genres = collections.Counter(g for t in tracks for g in t.get("genres") or [])
        for g, n in genres.most_common(8):
            if n < 8:
                break
            mixes.append({"key": "g:" + g, "title": f"{g} mix", "sub": f"{n} songs",
                          "ids": [t["id"] for t in tracks if g in (t.get("genres") or [])]})
        decades = collections.Counter((t["year"] // 10) * 10 for t in tracks if t.get("year"))
        for d, n in sorted(decades.items()):
            if n >= 8:
                mixes.append({"key": f"d:{d}", "title": f"{str(d)[2:]}s mix" if 1900 < d < 2000 else f"{d}s mix",
                              "sub": f"{n} songs", "ids": [t["id"] for t in tracks if (t.get("year") or 0) // 10 * 10 == d]})
        return mixes

    def _build_rows(self) -> None:
        keep = {r["title"]: self.cols.get(r["title"], 0) for r in self.rows}
        cur_title = self.rows[self.row]["title"] if self.rows and self.row < len(self.rows) else None
        rows = self._rows()
        self.rows = rows
        for r in rows:
            n = len(r["entries"])
            self.cols[r["title"]] = min(keep.get(r["title"], 0), n - 1) if n else 0
            self.col_x.setdefault(r["title"], _Ease(self.cols[r["title"]]))
        titles = [r["title"] for r in rows]
        old = self.row
        self.row = titles.index(cur_title) if cur_title in titles else min(self.row, max(0, len(rows) - 1))
        if self.row != old or cur_title not in titles:
            self.row_y.v = self.row_y.target = self.row

    def _rows(self) -> list[dict]:
        """The home screen's rows: [{title, kind (album / artist / mix / cont), entries}]."""
        rows: list[dict] = []
        s = self.history.session
        if s and s.get("queue") and any(t in self.tracks for t in s["queue"]) and not self.p:
            rows.append({"title": "Continue listening", "kind": "cont", "entries": [{"cont": s}]})
        mixes = self._mixes()
        if mixes:
            rows.append({"title": "Mixes", "kind": "mix", "entries": [{"mix": m} for m in mixes]})
        recent = [self.albums[a] for a in self.history.recent_albums() if a in self.albums][:24]
        if recent:
            rows.append({"title": "Recently played", "kind": "album", "entries": [{"album": a} for a in recent]})
        favs = []
        for f in self.lib.favourites():
            if f in self.albums:
                favs.append({"album": self.albums[f]})
            elif f in self.artists:
                favs.append({"artist": self.artists[f]})
        if favs:
            rows.append({"title": "Favourites", "kind": "album", "entries": favs})
        albums = list(self.albums.values())
        new = sorted((a for a in albums if a.get("added")), key=lambda a: -a["added"])[:24]
        if new and len(albums) > 6:
            rows.append({"title": "Recently added", "kind": "album", "entries": [{"album": a} for a in new]})
        if albums:
            rows.append({"title": "Albums", "kind": "album", "entries": [{"album": a} for a in albums]})
        artists = [a for a in self.artists.values()]
        if artists:
            rows.append({"title": "Artists", "kind": "artist", "entries": [{"artist": a} for a in artists]})
        counts = collections.Counter(g for a in albums for g in (a.get("genres") or [])[:2])
        for g, n in counts.most_common(12):
            if n < 4:
                break
            sel = sorted((a for a in albums if g in (a.get("genres") or [])[:2]), key=lambda a: _sort_key(a["title"]))
            rows.append({"title": g, "kind": "album", "entries": [{"album": a} for a in sel]})
        return rows

    def _entry(self) -> dict | None:
        if not self.rows:
            return None
        r = self.rows[self.row]
        return r["entries"][self.cols.get(r["title"], 0)] if r["entries"] else None

    # -------------------------------------------------------------- entering and leaving
    def _audio_only(self, on: bool) -> None:
        """While music plays, mpv shouldn't decode the cover pictures inside files as video."""
        pl = self.win.video.player
        try:
            if on and self._audio_display is None:
                self._audio_display = pl["audio-display"]
                pl["audio-display"] = "no"
            elif not on and self._audio_display is not None:
                pl["audio-display"] = self._audio_display
                self._audio_display = None
        except Exception as e:
            _log.debug("audio-display: %s", e)

    def _enter(self, quiet: bool = True) -> None:
        """Take over from cable or On Demand (quiet: stop the channel; not when tuning to the Music
        channel, which the window is already tuning)."""
        w = self.win
        if w.vod.mode:
            w.vod.leave()
        for other in getattr(w, "audio", ()):
            if other is not self and other.mode:
                other.leave()
        if quiet:
            w.vod._quiet_channel()
        w.state.black = False
        self._audio_only(True)
        self.tick_timer.start()

    def open_home(self, from_promo: bool = False) -> None:
        """Music On Demand's home screen. from_promo: OK on the Music channel; the song carries on."""
        keep = None
        if from_promo and self.mode == "promo" and self.p and self.p.get("loaded"):
            keep = self.p
        elif self.mode == "play" and self.p:
            keep = self.p
        self._save_session()
        self._enter()
        self.pv = None
        self.panel = None
        if keep is not None:
            keep["mini"] = True
            self.p = keep
        else:
            self._stop_audio()
        self.mode = "home"
        self.history = self.lib.History()
        self._flash()
        self._last_input = time.monotonic()
        if self.cat is None:
            self.load_catalog()
        else:
            self._build_rows()
            self.load_catalog()

    def leave(self) -> None:
        if self.mode is None:
            return
        self._save_session()
        self.history.save()
        self.tick_timer.stop()
        self.mode = None
        self.p = None
        self.pv = None
        self.q = None
        self.panel = None
        self.page = None
        try:
            self.win.video.stop()
        except Exception:
            pass
        self._audio_only(False)
        self.win.state.black = False

    def shutdown(self) -> None:
        self._save_session()
        self.history.save()
        self.tick_timer.stop()
        self.mode = None

    def _flash(self, ms: int = 380) -> None:
        w = self.win
        w.state.static_level = 1.0
        w.hiss.start()

        def clear():
            w.state.static_level = 0.0
            w.hiss.stop()
        QTimer.singleShot(ms, clear)

    def volume_factor(self) -> float:
        if self.mode == "promo":
            return PROMO_VOLUME
        if self.pv and not self.p:
            return self._pref("ondemand_preview_volume", PREVIEW_LEVEL * 100) / 100
        return 1.0

    # -------------------------------------------------------------- the Music channel
    def start_promo(self) -> None:
        """Tuned to the Music channel: the library on shuffle, joined mid-song."""
        self._enter(quiet=False)
        self.mode = "promo"
        self.p = None
        self.pv = None
        self.page = None

        def go():
            if self.mode != "promo":
                return
            ids = list(self.tracks)
            if not ids:
                self.win.video.stop()
                return
            random.shuffle(ids)
            self.q = {"ids": ids, "i": 0, "title": "Music channel", "kind": "radio", "src": "", "shuffle": True,
                      "orig": list(ids)}
            self._start_track(start=f"{random.randint(15, 55)}%", radio=True)
        if self.cat is None:
            self.load_catalog(then=go)
        else:
            go()

    # -------------------------------------------------------------- playing
    def play_queue(self, ids: list[str], i: int = 0, title: str = "", kind: str = "", src: str = "",
                   shuffle: bool | None = None, start: float = 0.0, full: bool = True) -> None:
        ids = [t for t in ids if t in self.tracks]
        if not ids:
            self._toast("Nothing to play here")
            return
        shuffle = bool(self.win.settings.get("music_shuffle")) if shuffle is None else shuffle
        orig = list(ids)
        if shuffle:
            first = ids[i]
            rest = ids[:i] + ids[i + 1:]
            random.shuffle(rest)
            ids, i = [first] + rest, 0
        self.pv = None
        self.q = {"ids": ids, "i": i, "title": title, "kind": kind, "src": src, "shuffle": shuffle, "orig": orig}
        if full:
            self.mode = "play"
        self._start_track(start=start)
        if full:
            self.p["osd_until"] = time.monotonic() + OSD_S

    def _start_track(self, start: float | str = 0.0, radio: bool = False) -> None:
        q = self.q
        tid = q["ids"][q["i"]]
        t = self.tracks.get(tid)
        if t is None:
            return
        was_mini = bool(self.p and self.p.get("mini"))
        self.p = {"track": t, "loaded": False, "paused": False, "pos": 0.0, "dur": t.get("dur") or 0.0,
                  "counted": False, "mini": was_mini and self.mode != "play", "started": time.monotonic(),
                  "osd_until": time.monotonic() + OSD_S, "radio": radio, "error": "", "_saved": time.monotonic(),
                  "pos_at": time.monotonic()}
        self.win.video.set_muted(False)
        self.win._apply_volume()
        st = start if isinstance(start, str) else (start if start > 1 else None)
        self.win.video.load(t["path"], start=st)
        self.feed.set_data(self._analysis.get(t["path"]))
        self.analyzer.ask(t["path"], first=True)
        nxt = self._peek_next()
        if nxt:
            self.analyzer.ask(nxt["path"])
        if self.mode in ("play", "promo"):
            if self.win.settings.get("music_viz_change", "track") == "track":
                self.viz.shuffle()
        _log.info("music: playing %s", os.path.basename(t["path"]))
        self._dirty = True

    def _analysis_ready(self, path: str) -> None:
        data = musiclib.load_analysis(path)
        if data is None:
            return
        self._analysis[path] = data
        if len(self._analysis) > 8:
            self._analysis.pop(next(iter(self._analysis)))
        if self.p and self.p["track"]["path"] == path:
            self.feed.set_data(data)

    def _peek_next(self) -> dict | None:
        q = self.q
        if not q:
            return None
        rep = self.win.settings.get("music_repeat", "all")
        if rep == "one" and not (self.p or {}).get("radio"):
            return self.tracks.get(q["ids"][q["i"]])
        j = q["i"] + 1
        if j >= len(q["ids"]):
            if rep == "off" and q["kind"] != "radio":
                return None
            j = 0
        return self.tracks.get(q["ids"][j])

    def _advance(self, d: int, by_user: bool = False) -> None:
        q = self.q
        if not q:
            return
        self._count_play()
        rep = self.win.settings.get("music_repeat", "all")
        if d > 0 and not by_user and rep == "one" and q["kind"] != "radio":
            self._start_track()
            return
        if d < 0 and self.p and (self.p.get("pos") or 0) > 4:
            self.win.video.seek_abs(0)                   # ◀ goes to the start of the song first
            self.p["osd_until"] = time.monotonic() + OSD_S
            return
        j = q["i"] + d
        if j >= len(q["ids"]):
            if rep == "off" and not by_user and q["kind"] != "radio":
                self._ended_queue()
                return
            if q["kind"] == "radio":
                random.shuffle(q["ids"])
            j = 0
        q["i"] = j % len(q["ids"])
        self._start_track(radio=q["kind"] == "radio")
        self.p["osd_until"] = time.monotonic() + OSD_S

    def _ended_queue(self) -> None:
        self._save_session()
        self.history.session = {}
        self.history.save()
        self.p = None
        self.q = None
        self.win.video.stop()
        if self.mode == "play":
            self.mode = "home"
            self._build_rows()
        self._dirty = True

    def _count_play(self) -> None:
        p = self.p
        if not p or p["counted"]:
            return
        dur, pos = p.get("dur") or 0, p.get("pos") or 0
        if dur and pos >= min(dur * 0.5, COUNT_AFTER):
            p["counted"] = True
            self.history.played(p["track"])

    def _save_session(self) -> None:
        q, p = self.q, self.p
        if not q or not p or q["kind"] == "radio":
            return
        self.history.remember(q["title"], q["kind"], q["src"], q["ids"], q["i"], p.get("pos") or 0, q["shuffle"])
        self.history.save()

    def _stop_audio(self) -> None:
        self._count_play()
        self._save_session()
        self.p = None
        self.q = None
        try:
            self.win.video.stop()
        except Exception:
            pass

    def _toast(self, text: str) -> None:
        self.win.state.banner_info = {"header": text}
        self.win.state.banner_fade.show(2.0)

    def on_restart(self) -> None:
        """mpv: the song is playing (after a load or a seek)."""
        if self.pv and not self.p:
            self.pv["loaded"] = True
        if self.p:
            self.p["loaded"] = True
            try:
                self.win.video.player.pause = self.p["paused"]
            except Exception:
                pass
        self._dirty = True

    def on_ended(self, reason: str) -> None:
        if reason != "error":
            return
        if self.pv and not self.p:
            self.pv = None
            return
        if self.p and not self.p["error"]:
            _log.warning("music: couldn't play %s", self.p["track"]["path"])
            self.p["error"] = "Couldn't play this song"
            QTimer.singleShot(1500, lambda: self.p and self.p["error"] and self._advance(1))

    def _play_tick(self) -> None:
        p = self.p
        try:
            pl = self.win.video.player
            pos, dur, eof = pl.time_pos, pl.duration, bool(pl.eof_reached)
        except Exception:
            return
        if pos is not None:
            p["pos"], p["pos_at"] = pos, time.monotonic()
        if dur:
            p["dur"] = dur
        if not p["loaded"]:
            return
        self._count_play()
        if time.monotonic() - p["_saved"] > SAVE_EVERY:
            p["_saved"] = time.monotonic()
            self._save_session()
        if eof or (dur and pos is not None and pos >= dur - 0.25 and not p["paused"]):
            self._advance(1)

    def _tick(self) -> None:
        if self.p:
            self._play_tick()
        now = time.monotonic()
        if (self.cat is not None and not self.tracks and not self._scanning and not self._loading
                and now - getattr(self, "_cat_at", 0) > 15):
            self.load_catalog()               # empty (a cable box's head-end still reading its music): ask again
            if self.mode == "promo":
                self._cat_at = now
        if (self.mode in ("play", "promo") and self.win.settings.get("music_viz_change") == "minute"
                and now - self._viz_minute > 60):
            self._viz_minute = now
            self.viz.shuffle()
        if self.pv and not self.p:
            if self.pv.get("loaded") and now - self.pv["at"] > PREVIEW_S + 1.5:
                self._pv_stop()
        elif self.mode == "home":
            self._hover_tick()

    def _pos(self) -> float | None:
        """The playing position, smooth between the 4-a-second polls."""
        p = self.p
        if not p or not p["loaded"]:
            return None
        if p["paused"]:
            return p.get("pos")
        return (p.get("pos") or 0) + min(0.5, time.monotonic() - p.get("pos_at", time.monotonic()))

    def _frame(self) -> viz.Frame:
        if self.p:
            return self.feed.frame(self._pos(), self.p["loaded"] and not self.p["paused"])
        if self.pv and self.pv.get("loaded"):
            pos = self.pv["start"] + time.monotonic() - self.pv["at"]
            return self.feed.frame(pos, True)
        return self.feed.frame(None, False)

    # -------------------------------------------------------------- previews on the home screen
    def _hover_tick(self) -> None:
        w = self.win
        after = self._pref("ondemand_preview_after", HOVER_S)
        if (after <= 0 or self.mode != "home" or self.pv or self.p or w.exit_menu.open
                or time.monotonic() - self._last_input < after):
            return
        e = self._entry()
        if not e:
            return
        album = e.get("album")
        if album is None and e.get("artist"):
            al = self._artist_albums(e["artist"])
            album = al[0] if al else None
        if album is None:
            return
        tracks = self._album_tracks(album)
        if not tracks:
            return
        best = max(tracks, key=lambda t: (self.history.count(t["id"]), -abs(t.get("n", 1) - 2)))
        start = (best.get("dur") or 0) * 0.33
        self.pv = {"album": album, "track": best, "start": start, "at": time.monotonic(), "loaded": False}
        self.feed.set_data(self._analysis.get(best["path"]))
        self.analyzer.ask(best["path"], first=True)
        self.win._apply_volume()
        self.win.video.load(best["path"], start=start if start > 1 else None)

    def _pv_stop(self) -> None:
        if not self.pv:
            return
        self.pv = None
        if not self.p:
            self.win.video.stop()
        self._dirty = True

    # -------------------------------------------------------------- pages
    def open_album(self, album: dict, back: str = "home", track: str = "") -> None:
        self._pv_stop()
        tracks = self._album_tracks(album)
        i = next((k for k, t in enumerate(tracks) if t["id"] == track), 0)
        self.page = {"kind": "album", "album": album, "tracks": tracks, "focus": "tracks" if track else "buttons",
                     "btn": 0, "tr": i, "tr_y": _Ease(max(0, i - 3)), "back": back, "prev": self.page}
        self.mode = "album"
        self._page_buttons()

    def open_artist(self, artist: dict, back: str = "home") -> None:
        self._pv_stop()
        albums = self._artist_albums(artist)
        self.page = {"kind": "artist", "artist": artist, "albums": albums, "focus": "buttons", "btn": 0, "al": 0,
                     "al_x": _Ease(), "back": back, "prev": self.page}
        self.mode = "artist"
        self._page_buttons()

    def _page_buttons(self) -> None:
        pg = self.page
        if pg["kind"] == "album":
            fid = pg["album"]["id"]
            btns = [("play", "▶  Play"), ("shuffle", "⤮  Shuffle")]
            ar = self.artists.get(pg["album"].get("artist_id"))
            if ar and pg["back"] != "artist":
                btns.append(("artist", "♪  " + (ar["name"] if len(ar["name"]) < 22 else "The artist")))
        else:
            fid = pg["artist"]["id"]
            btns = [("play", "▶  Play all"), ("shuffle", "⤮  Shuffle")]
        btns.append(("fav", "♥  In favourites" if self.lib.is_favourite(fid) else "♡  Add to favourites"))
        pg["buttons"] = btns
        pg["btn"] = min(pg["btn"], len(btns) - 1)

    def _page_ok(self) -> None:
        pg = self.page
        if pg["focus"] == "buttons":
            key = pg["buttons"][pg["btn"]][0]
            if pg["kind"] == "album":
                al = pg["album"]
                ids = [t["id"] for t in pg["tracks"]]
                title, src, fid = al["title"], al["id"], al["id"]
            else:
                ar = pg["artist"]
                ids = [t for a in pg["albums"] for t in a["tracks"]]
                title, src, fid = ar["name"], ar["id"], ar["id"]
            if key == "play":
                self.play_queue(ids, 0, title, pg["kind"], src, shuffle=False)
            elif key == "shuffle":
                self.play_queue(ids, random.randrange(len(ids)) if ids else 0, title, pg["kind"], src, shuffle=True)
            elif key == "fav":
                self.lib.set_favourite(fid, not self.lib.is_favourite(fid))
                self._page_buttons()
                self._build_rows()
            elif key == "artist":
                ar = self.artists.get(pg["album"].get("artist_id"))
                if ar:
                    self.open_artist(ar, back="album")
        elif pg["kind"] == "album" and pg["tracks"]:
            ids = [t["id"] for t in pg["tracks"]]
            self.play_queue(ids, pg["tr"], pg["album"]["title"], "album", pg["album"]["id"], shuffle=False)
        elif pg["kind"] == "artist" and pg["albums"]:
            self.open_album(pg["albums"][pg["al"]], back="artist")

    def _page_key(self, action: str) -> bool:
        pg = self.page
        if pg is None:
            self.mode = "home"
            return True
        has_list = bool(pg.get("tracks") or pg.get("albums"))
        if pg["kind"] == "album":
            if action in ("channel_up", "channel_down"):
                d = 1 if action == "channel_down" else -1
                if pg["focus"] == "buttons":
                    if d > 0 and has_list:
                        pg["focus"] = "tracks"
                else:
                    nt = pg["tr"] + d
                    if nt < 0:
                        pg["focus"] = "buttons"
                    else:
                        pg["tr"] = min(len(pg["tracks"]) - 1, nt)
            elif action in ("left", "right"):
                if pg["focus"] == "buttons":
                    pg["btn"] = max(0, min(len(pg["buttons"]) - 1, pg["btn"] + (1 if action == "right" else -1)))
                else:
                    pg["tr"] = max(0, min(len(pg["tracks"]) - 1, pg["tr"] + (8 if action == "right" else -8)))
            elif action == "enter":
                self._page_ok()
            elif action == "menu" and pg["focus"] == "tracks" and pg["tracks"]:
                t = pg["tracks"][pg["tr"]]
                on = not self.lib.is_favourite(t["id"])
                self.lib.set_favourite(t["id"], on)
                self._toast(("♥ ADDED TO FAVOURITES" if on else "REMOVED FROM FAVOURITES") + f"  ·  {t['title']}")
            elif action in ("info", "menu"):
                pass
            else:
                return False
            return True
        # artist page
        if action in ("channel_up", "channel_down"):
            if action == "channel_down" and has_list:
                pg["focus"] = "albums"
            elif action == "channel_up":
                pg["focus"] = "buttons"
        elif action in ("left", "right"):
            d = 1 if action == "right" else -1
            if pg["focus"] == "buttons":
                pg["btn"] = max(0, min(len(pg["buttons"]) - 1, pg["btn"] + d))
            else:
                pg["al"] = max(0, min(len(pg["albums"]) - 1, pg["al"] + d))
        elif action == "enter":
            self._page_ok()
        elif action in ("info", "menu"):
            pass
        else:
            return False
        return True

    # -------------------------------------------------------------- input
    def back(self) -> bool:
        self._last_input = time.monotonic()
        self._dirty = True
        if self.panel:
            self.panel = None
            return True
        if self.mode == "play":
            self._to_mini()
            return True
        if self.mode == "home" and self.pv:
            self._pv_stop()
            return True
        if self.mode == "home" and self.p:
            self._stop_audio()                       # BACK on the home screen stops the music
            self._build_rows()
            return True
        if self.mode in ("album", "artist"):
            pg = self.page
            if pg and pg["focus"] != "buttons":
                pg["focus"] = "buttons"
                return True
            back = (pg or {}).get("back", "home")
            prev = (pg or {}).get("prev")
            if back in ("album", "artist") and prev:
                self.page, self.mode = prev, back
                self._page_buttons()
            else:
                self.page = None
                self.mode = back if back in ("home", "search") else "home"
                self._build_rows()
                if self.mode == "search":
                    self._run_search()
            return True
        if self.mode == "search":
            if self.search["focus"] == "results":
                self.search["focus"] = "keys"
            else:
                self.mode = "home"
            return True
        return False

    def _to_mini(self) -> None:
        p = self.p
        self._save_session()
        if p:
            p["mini"] = True
        self.panel = None
        self.mode = self.page["kind"] if self.page else "home"
        if self.mode == "home":
            self._build_rows()
        else:
            self._page_buttons()
        self._last_input = time.monotonic()

    def _unmini(self) -> None:
        if not self.p:
            return
        self.p["mini"] = False
        self.p["osd_until"] = time.monotonic() + OSD_S
        self.mode = "play"

    def key(self, action: str | None, digit: str | None) -> bool:
        self._last_input = time.monotonic()
        self._dirty = True
        if self.mode == "search" and digit is not None:
            self._type(digit)
            return True
        if digit is not None or action is None:
            return False
        if action in ("volume_up", "volume_down", "mute", "fullscreen"):
            return False
        if self.panel:
            return self._panel_key(action)
        if self.mode == "play":
            return self._play_key(action)
        if self.p and self.p.get("mini") and action == "menu":
            self._unmini()
            return True
        if self.mode in ("album", "artist"):
            return self._page_key(action)
        if self.mode == "search":
            return self._search_key(action)
        if self.pv:
            self._pv_stop()
        return self._home_key(action)

    def _play_key(self, action: str) -> bool:
        p = self.p
        now = time.monotonic()
        if p is None:
            self.mode = "home"
            return True
        if action == "enter":
            p["paused"] = not p["paused"]
            try:
                self.win.video.player.pause = p["paused"]
            except Exception:
                pass
            p["osd_until"] = now + (1e9 if p["paused"] else OSD_S)
            if p["paused"]:
                self._save_session()
        elif action in ("left", "right"):
            self._advance(1 if action == "right" else -1, by_user=True)
        elif action in ("channel_up", "channel_down"):
            choice = self.viz.step(-1 if action == "channel_up" else 1)
            s = self.win.settings
            s["music_visualizer"] = choice
            self._save_setting("music_visualizer", choice)
        elif action == "info":
            p["osd_until"] = 0 if p["osd_until"] > now else now + 1e9
        elif action == "menu":
            self._open_panel()
        else:
            return False
        return True

    def _save_setting(self, key: str, value) -> None:
        from .. import settings

        try:
            s = settings.load()
            s[key] = value
            settings.save(s)
        except OSError:
            pass

    def _home_key(self, action: str) -> bool:
        if not self.rows:
            if action == "enter" and not self._scanning and not self.tracks:
                self._maybe_scan()
            return action in ("channel_up", "channel_down", "left", "right", "enter", "menu", "info")
        r = self.rows[self.row]
        t = r["title"]
        if action == "channel_up" and self.row == 0:
            now = time.monotonic()
            if now - self._up_armed < 4.0:
                self._up_armed = 0.0
                self.open_search()
            else:
                self._up_armed = now
            return True
        if action != "channel_up":
            self._up_armed = 0.0
        if action == "channel_up":
            self.row = max(0, self.row - 1)
        elif action == "channel_down":
            self.row = min(len(self.rows) - 1, self.row + 1)
        elif action in ("left", "right"):
            n = len(r["entries"])
            self.cols[t] = max(0, min(n - 1, self.cols.get(t, 0) + (1 if action == "right" else -1)))
        elif action in ("enter", "info"):
            e = self._entry()
            if e is None:
                return True
            self._open_entry(e, play=action == "enter")
        elif action == "menu":
            e = self._entry()
            if e and e.get("cont"):
                self._forget_cont(e)
                self._build_rows()
            elif e and (e.get("album") or e.get("artist")):
                x = e.get("album") or e.get("artist")
                on = not self.lib.is_favourite(x["id"])
                self.lib.set_favourite(x["id"], on)
                self._toast(("♥ ADDED TO FAVOURITES" if on else "REMOVED FROM FAVOURITES"))
                self._build_rows()
        else:
            return False
        self.row_y.target = self.row
        return True

    def _forget_cont(self, e: dict) -> None:
        """MENU on a "Continue listening" tile."""
        self.history.forget_session()

    def _open_entry(self, e: dict, play: bool = True, back: str = "home") -> None:
        if e.get("cont"):
            s = e["cont"]
            ids = [t for t in s["queue"] if t in self.tracks]
            i = min(max(0, int(s.get("i") or 0)), len(ids) - 1)
            cur = s["queue"][int(s.get("i") or 0)] if int(s.get("i") or 0) < len(s["queue"]) else ""
            if cur in ids:
                i = ids.index(cur)
            self.q = None
            self.play_queue(ids, i, s.get("title", ""), s.get("kind", ""), s.get("src", ""), shuffle=False,
                            start=float(s.get("pos") or 0))
            if self.q:
                self.q["shuffle"] = bool(s.get("shuffle"))
        elif e.get("mix"):
            m = e["mix"]
            ids = m["ids"] if m["ids"] is not None else list(self.tracks)
            ordered = bool(m.get("order"))
            self.play_queue(ids, 0 if ordered else random.randrange(len(ids)), m["title"], "mix", m["key"],
                            shuffle=not ordered)
        elif e.get("album"):
            self.open_album(e["album"], back=back)
        elif e.get("artist"):
            self.open_artist(e["artist"], back=back)
        elif e.get("track"):
            t = e["track"]
            al = self.albums.get(t["album"])
            if al:
                self.open_album(al, back=back, track=t["id"])

    # -------------------------------------------------------------- MENU while playing
    PANEL_ROWS = ("viz", "change", "shuffle", "repeat", "fav", "album", "cable", "close")

    def _open_panel(self) -> None:
        self.panel = {"row": 0}

    def _panel_rows(self) -> list[tuple[str, str, str]]:
        s = self.win.settings
        p = self.p
        t = p["track"] if p else None
        rows = [("viz", "Visualizer", viz.name_of(self.viz.choice) if self.viz.choice != "random" else "Random"),
                ("change", "Random changes", {"track": "Every song", "minute": "Every minute", "never": "Never"}
                 .get(s.get("music_viz_change", "track"), "Every song")),
                ("shuffle", "Shuffle", "On" if self.q and self.q["shuffle"] else "Off"),
                ("repeat", "Repeat", {"all": "All", "one": "This song", "off": "Off"}.get(s.get("music_repeat", "all"), "All"))]
        if t:
            rows.append(("fav", "Favourite song", "♥ Yes" if self.lib.is_favourite(t["id"]) else "♡ No"))
            if t["album"] in self.albums:
                rows.append(("album", "Go to the album", self.albums[t["album"]]["title"]))
        if self.win.channels:
            ch = self.win.channels[self.win._cable_index()]
            rows.append(("cable", "Return to cable", f"Channel {ch.number}  {ch.name}"))
        rows.append(("close", "Close", ""))
        return rows

    def _panel_key(self, action: str) -> bool:
        rows = self._panel_rows()
        pn = self.panel
        pn["row"] = min(pn["row"], len(rows) - 1)
        key = rows[pn["row"]][0]
        s = self.win.settings
        if action in ("channel_up", "channel_down"):
            pn["row"] = (pn["row"] + (1 if action == "channel_down" else -1)) % len(rows)
        elif action in ("left", "right", "enter"):
            d = -1 if action == "left" else 1
            if key == "viz":
                choice = self.viz.step(d)
                s["music_visualizer"] = choice
                self._save_setting("music_visualizer", choice)
            elif key == "change":
                opts = ["track", "minute", "never"]
                cur = s.get("music_viz_change", "track")
                v = opts[(opts.index(cur) + d) % 3 if cur in opts else 0]
                s["music_viz_change"] = v
                self._save_setting("music_viz_change", v)
            elif key == "shuffle" and self.q:
                self._set_shuffle(not self.q["shuffle"])
            elif key == "repeat":
                opts = ["all", "one", "off"]
                cur = s.get("music_repeat", "all")
                v = opts[(opts.index(cur) + d) % 3 if cur in opts else 0]
                s["music_repeat"] = v
                self._save_setting("music_repeat", v)
            elif key == "fav" and self.p:
                tid = self.p["track"]["id"]
                self.lib.set_favourite(tid, not self.lib.is_favourite(tid))
            elif key == "album" and action == "enter" and self.p:
                al = self.albums.get(self.p["track"]["album"])
                self.panel = None
                if al:
                    self.p["mini"] = True
                    self.open_album(al, back="home", track=self.p["track"]["id"])
            elif key == "cable" and action == "enter":
                self.panel = None
                self.win._back_to_cable()
            elif key == "close" and action == "enter":
                self.panel = None
        elif action in ("menu", "info"):
            self.panel = None
        else:
            return False
        return True

    def _set_shuffle(self, on: bool) -> None:
        q = self.q
        cur = q["ids"][q["i"]]
        if on:
            rest = [t for t in q["orig"] if t != cur]
            random.shuffle(rest)
            q["ids"], q["i"] = [cur] + rest, 0
        else:
            q["ids"] = list(q["orig"])
            q["i"] = q["ids"].index(cur) if cur in q["ids"] else 0
        q["shuffle"] = on
        self.win.settings["music_shuffle"] = on
        self._save_setting("music_shuffle", on)
        nxt = self._peek_next()
        if nxt:
            self.analyzer.ask(nxt["path"])

    # -------------------------------------------------------------- search
    def open_search(self) -> None:
        self._pv_stop()
        self.mode = "search"
        self.search["focus"] = "keys" if not self.search["results"] else self.search["focus"]
        self._run_search()

    @staticmethod
    def _norm(text: str) -> str:
        import unicodedata

        t = unicodedata.normalize("NFKD", text or "")
        t = "".join(c for c in t if not unicodedata.combining(c)).lower()
        return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())

    def _run_search(self) -> None:
        """Artists, then albums, then songs; names starting with what you typed first."""
        sr = self.search
        q = self._norm(sr["q"])
        words = q.split()
        out = []

        def score(name: str, extra: str = "") -> int | None:
            n = self._norm(name)
            ex = self._norm(extra)
            if not all(wd in n or wd in ex for wd in words):
                return None
            if n.startswith(q):
                return 0
            if any(x.startswith(words[0]) for x in n.split()):
                return 1
            return 2 if all(wd in n for wd in words) else 3
        if words:
            for a in self.artists.values():
                s = score(a["name"], " ".join(a.get("genres") or []))
                if s is not None:
                    out.append((s, 0, _sort_key(a["name"]), {"artist": a}))
            for a in self.albums.values():
                s = score(a["title"], f"{a['artist']} {' '.join(a.get('genres') or [])} {a.get('year') or ''}")
                if s is not None:
                    out.append((s, 1, _sort_key(a["title"]), {"album": a}))
            for t in self.tracks.values():
                s = score(t["title"], t.get("artist", ""))
                if s is not None and s < 3:
                    out.append((s, 2, _sort_key(t["title"]), {"track": t}))
        out.sort(key=lambda x: (x[0], x[1], x[2]))
        sr["results"] = [x[3] for x in out[:150]]
        sr["r"] = min(sr["r"], max(0, len(sr["results"]) - 1))
        if not sr["results"]:
            sr["focus"] = "keys"
        self._dirty = True

    def _type(self, ch: str) -> None:
        sr = self.search
        if ch == "DELETE":
            sr["q"] = sr["q"][:-1]
        elif ch == "CLEAR":
            sr["q"] = ""
        elif ch == "SPACE":
            if sr["q"] and not sr["q"].endswith(" "):
                sr["q"] += " "
        elif len(sr["q"]) < 40:
            sr["q"] += ch.lower() if len(ch) == 1 else ch
        sr["r"] = 0
        self._run_search()

    def type_text(self, key: int, text: str) -> bool:
        if self.mode != "search":
            return False
        if key == Qt.Key_Backspace and self.search["q"]:
            self._type("DELETE")
            self._last_input = time.monotonic()
            return True
        if len(text) == 1 and (text.isalnum() or text in " '&-.!?:,"):
            self._type("SPACE" if text == " " else text)
            self._last_input = time.monotonic()
            return True
        return False

    def _search_key(self, action: str) -> bool:
        sr = self.search
        cols = self.KEY_COLS
        n = len(self.KEYS)
        letters = 36
        if sr["focus"] == "keys":
            k = sr["k"]
            if action in ("left", "right"):
                d = 1 if action == "right" else -1
                if k >= letters:
                    nk = k + d
                    if letters <= nk < n:
                        sr["k"] = nk
                    elif d > 0 and sr["results"]:
                        sr["focus"] = "results"
                else:
                    c = k % cols + d
                    if 0 <= c < cols:
                        sr["k"] = k + d
                    elif d > 0 and sr["results"]:
                        sr["focus"] = "results"
            elif action == "channel_down":
                if k < letters - cols:
                    sr["k"] = k + cols
                elif k < letters:
                    sr["k"] = letters + min(2, (k % cols) // 2)
            elif action == "channel_up":
                if k >= letters:
                    sr["k"] = letters - cols + min(cols - 1, (k - letters) * 2)
                elif k >= cols:
                    sr["k"] = k - cols
            elif action == "enter":
                self._type(self.KEYS[k])
            elif action in ("info", "menu"):
                pass
            else:
                return False
            return True
        r, total = sr["r"], len(sr["results"])
        rc = sr.get("cols", 5)
        if action == "left":
            if r % rc == 0:
                sr["focus"] = "keys"
            else:
                sr["r"] = r - 1
        elif action == "right":
            sr["r"] = min(total - 1, r + 1)
        elif action == "channel_down":
            if r + rc < total:
                sr["r"] = r + rc
            elif r // rc < (total - 1) // rc:
                sr["r"] = total - 1
        elif action == "channel_up":
            if r >= rc:
                sr["r"] = r - rc
        elif action in ("enter", "info"):
            if total:
                e = sr["results"][r]
                if e.get("track") and action == "enter":
                    t = e["track"]
                    al = self.albums.get(t["album"])
                    ids = al["tracks"] if al else [t["id"]]
                    self.page = None
                    self.play_queue(ids, ids.index(t["id"]) if t["id"] in ids else 0,
                                    al["title"] if al else t["title"], "album", t["album"], shuffle=False)
                else:
                    self._open_entry(e, back="search")
        else:
            return False
        return True

    # -------------------------------------------------------------- painting
    def paint(self, p: QPainter, w: int, h: int) -> None:
        now = time.monotonic()
        dt, self._last_paint = min(0.1, now - self._last_paint), now
        if self.mode == "promo":
            self._paint_promo(p, w, h)
        elif self.mode == "home":
            self._paint_home(p, w, h, dt)
        elif self.mode == "search":
            self._paint_search(p, w, h, dt)
        elif self.mode in ("album", "artist"):
            self._paint_page(p, w, h, dt)
        elif self.mode == "play":
            self._paint_play(p, w, h)
        if self.panel and self.mode == "play":
            self._paint_panel(p, w, h)

    def _img(self, path: str, width: int):
        return self.images.get(path, width) if path else None

    def _header(self, p: QPainter, w: int, h: int, unit: float) -> None:
        draw_neon(p, self.TITLE, "numbers", int(58 * unit), self.TITLE_COLOR, 56 * unit, 26 * unit)
        clock = time.strftime("%-I:%M %p")
        p.setFont(font("text", int(36 * unit)))
        cw = QFontMetricsF(p.font()).horizontalAdvance(clock)
        _txt(p, clock, int(36 * unit), w - 60 * unit - cw, 74 * unit, YELLOW)

    def _hints(self, p: QPainter, w: int, h: int, unit: float, text: str) -> None:
        _gradient(p, QRectF(0, h - 92 * unit, w, 92 * unit), False,
                  ((0, QColor(7, 0, 22, 0)), (0.45, QColor(7, 0, 22, 235)), (1, BG)))
        _txt(p, text, int(25 * unit), 60 * unit, h - 26 * unit, DIM)

    def _made_cover(self, p: QPainter, r: QRectF, title: str, sub: str = "", round_: bool = False) -> None:
        """A neon cover for albums without a picture (and for mixes): the same one every time."""
        hu = _hue_of(title + sub)
        p.save()
        if round_:
            path = QPainterPath()
            path.addEllipse(r)
            p.setClipPath(path)
        _gradient(p, r, False, ((0, viz.hue(hu, 0.75, 0.55)), (1, viz.hue((hu + 0.18) % 1, 0.9, 0.18))))
        unit = r.height() / 230
        p.setPen(QPen(viz.hue((hu + 0.5) % 1, 0.7, 1.0, 120), 2 * unit))
        for i in range(6):                         # a little sunset of lines
            y = r.top() + r.height() * (0.55 + i * i * 0.012)
            p.drawLine(QPointF(r.left(), y), QPointF(r.right(), y))
        rad = r.width() * 0.22
        p.setBrush(viz.hue((hu + 0.08) % 1, 0.6, 1.0, 200))
        p.setPen(Qt.NoPen)
        p.drawEllipse(QPointF(r.center().x(), r.top() + r.height() * 0.45), rad, rad)
        if round_:
            px = int(r.height() * 0.32)
            p.setFont(font("numbers", px))
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignCenter, _initials(title))
        else:
            p.setFont(font("text", max(8, int(26 * unit))))
            p.setPen(QColor("#ffffff"))
            p.drawText(r.adjusted(10 * unit, 10 * unit, -10 * unit, -r.height() * 0.42), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, title)
            if sub:
                p.setFont(font("text", max(8, int(19 * unit))))
                p.setPen(QColor(255, 255, 255, 210))
                p.drawText(r.adjusted(10 * unit, r.height() * 0.72, -10 * unit, -6 * unit), Qt.AlignHCenter | Qt.TextWordWrap, sub)
        p.restore()

    def _album_art(self, p: QPainter, r: QRectF, album: dict, width: int) -> None:
        img = self._img(album.get("art") or "", width)
        if img is not None:
            _cover(p, img, r)
        else:
            self._made_cover(p, r, album["title"], album.get("artist", ""))

    def _artist_art(self, p: QPainter, r: QRectF, artist: dict, width: int) -> None:
        path = artist.get("image") or ""
        if not path:
            al = next((self.albums[a] for a in artist.get("albums") or [] if a in self.albums and self.albums[a].get("art")), None)
            path = (al or {}).get("art", "")
        img = self._img(path, width)
        if img is None:
            self._made_cover(p, r, artist["name"], round_=True)
            return
        p.save()
        clip = QPainterPath()
        clip.addEllipse(r)
        p.setClipPath(clip)
        _cover(p, img, r)
        p.restore()

    def _select_frame(self, p: QPainter, r: QRectF, unit: float, round_: bool = False) -> None:
        p.setPen(QPen(QColor(PINK), 4 * unit))
        p.setBrush(Qt.NoBrush)
        glow = QColor(PINK)
        glow.setAlpha(70)
        if round_:
            p.drawEllipse(r)
            p.setPen(QPen(glow, 12 * unit))
            p.drawEllipse(r.adjusted(-5 * unit, -5 * unit, 5 * unit, 5 * unit))
        else:
            p.drawRect(r)
            p.setPen(QPen(glow, 12 * unit))
            p.drawRect(r.adjusted(-5 * unit, -5 * unit, 5 * unit, 5 * unit))

    def _tile(self, p: QPainter, r: QRectF, e: dict, sel: bool, unit: float) -> None:
        if sel:
            r = QRectF(r.center().x() - r.width() * 0.54, r.center().y() - r.height() * 0.54,
                       r.width() * 1.08, r.height() * 1.08)
        round_ = bool(e.get("artist"))
        if not round_:
            p.fillRect(r.adjusted(6 * unit, 8 * unit, 6 * unit, 8 * unit), QColor(0, 0, 0, 120))
        if e.get("album"):
            self._album_art(p, r, e["album"], 400 if unit > 1.2 else 300)
            if self.lib.is_new(e["album"]) and len(self.albums) > 6:
                b = QRectF(r.left(), r.top() + 10 * unit, 58 * unit, 26 * unit)
                p.fillRect(b, QColor(YELLOW))
                p.setFont(font("text", int(18 * unit)))
                p.setPen(QColor(20, 0, 30))
                p.drawText(b, Qt.AlignCenter, "NEW")
        elif e.get("artist"):
            self._artist_art(p, r, e["artist"], 400 if unit > 1.2 else 300)
        elif e.get("mix"):
            m = e["mix"]
            self._made_cover(p, r, m["title"], m.get("sub", ""))
            self._play_badge(p, r, unit)
        elif e.get("track"):
            t = e["track"]
            al = self.albums.get(t["album"])
            if al:
                self._album_art(p, r, al, 300)
            else:
                self._made_cover(p, r, t["title"])
            self._play_badge(p, r, unit)
        elif e.get("cont"):
            self._cont_tile(p, r, e["cont"], unit)
        if sel:
            self._select_frame(p, r, unit, round_)

    def _play_badge(self, p: QPainter, r: QRectF, unit: float) -> None:
        c = QPointF(r.right() - 30 * unit, r.bottom() - 30 * unit)
        p.setBrush(QColor(7, 0, 22, 200))
        p.setPen(QPen(QColor(CYAN), 2 * unit))
        p.drawEllipse(c, 20 * unit, 20 * unit)
        tri = QPainterPath()
        tri.moveTo(c.x() - 6 * unit, c.y() - 10 * unit)
        tri.lineTo(c.x() + 11 * unit, c.y())
        tri.lineTo(c.x() - 6 * unit, c.y() + 10 * unit)
        tri.closeSubpath()
        p.fillPath(tri, QColor("#ffffff"))

    def _cont_tile(self, p: QPainter, r: QRectF, s: dict, unit: float) -> None:
        ids = [t for t in s.get("queue") or [] if t in self.tracks]
        i = int(s.get("i") or 0)
        cur = self.tracks.get(s["queue"][i]) if i < len(s["queue"]) else None
        _gradient(p, r, True, ((0, QColor(40, 6, 80)), (1, QColor(10, 2, 30))))
        sq = QRectF(r.left(), r.top(), r.height(), r.height())
        al = self.albums.get((cur or {}).get("album", ""))
        if al:
            self._album_art(p, sq, al, 300)
        x = sq.right() + 18 * unit
        _txt(p, "▶  PICK UP WHERE YOU LEFT OFF", int(20 * unit), x, r.top() + 36 * unit, YELLOW, max_w=r.right() - x - 10 * unit)
        _txt(p, s.get("title", ""), int(30 * unit), x, r.top() + 80 * unit, QColor("#ffffff"), max_w=r.right() - x - 10 * unit)
        if cur:
            _txt(p, f"{cur['title']}  ·  {cur.get('artist', '')}", int(22 * unit), x, r.top() + 116 * unit, CYAN,
                 max_w=r.right() - x - 10 * unit)
        _txt(p, f"{len(ids)} songs" + ("  ·  shuffled" if s.get("shuffle") else ""), int(20 * unit), x,
             r.bottom() - 18 * unit, DIM, max_w=r.right() - x - 10 * unit)

    # -- the big box at the top: what's playing (or the preview), else the selection's picture
    def _hero_rect(self, w: int, h: int) -> QRectF:
        top_h = h * HERO_H
        bw = min(w * (1 - HERO_LEFT), top_h * 16 / 9)
        return QRectF(w - bw, 0, bw, top_h)

    def _live_art(self, p: QPainter, r: QRectF) -> None:
        """What's playing, drawn in a box on the browsing pages (Music: the visualizer)."""
        self.viz.paint(p, r, self._frame())

    def _live(self) -> bool:
        return bool(self.p and self.p.get("mini")) or bool(self.pv and self.pv.get("loaded"))

    def _paint_hero(self, p: QPainter, w: int, h: int, unit: float, art: str = "") -> None:
        r = self._hero_rect(w, h)
        if self._live():
            self._live_art(p, r)
            _gradient(p, QRectF(r.left() - 1, 0, r.width() * 0.3, r.height()), True,
                      ((0, BG), (1, QColor(7, 0, 22, 0))))
            _gradient(p, QRectF(r.left(), r.bottom() - r.height() * 0.3, r.width(), r.height() * 0.3 + 1), False,
                      ((0, QColor(7, 0, 22, 0)), (1, BG)))
            self._now_label(p, r, unit)
            return
        img = self._img(art, 1280) if art else None
        if img is None:
            return
        p.save()
        p.setOpacity(0.55)
        _cover(p, img, r)
        p.restore()
        _gradient(p, QRectF(r.left() - 1, 0, r.width() * 0.6, r.height()), True,
                  ((0, BG), (0.4, QColor(7, 0, 22, 200)), (1, QColor(7, 0, 22, 0))))
        _gradient(p, QRectF(r.left(), r.height() * 0.5, r.width(), r.height() * 0.5 + 1), False,
                  ((0, QColor(7, 0, 22, 0)), (1, BG)))

    def _now_label(self, p: QPainter, rect: QRectF, unit: float) -> None:
        if self.p:
            t = self.p["track"]
            msg = ("❚❚ " if self.p["paused"] else "♪ ") + f"{t['title']}  ·  {t.get('artist', '')}"
            hint = "MENU  Now Playing  ·  BACK on home  stop"
            frac = (self._pos() or 0) / self.p["dur"] if self.p.get("dur") else 0
        else:
            t = self.pv["track"]
            msg = f"♪ {t['title']}  ·  {t.get('artist', '')}"
            hint = "A taste of it  ·  OK  the album"
            frac = 0
        px = int(24 * unit)
        p.setFont(font("text", px))
        fm = QFontMetricsF(p.font())
        bw = min(rect.width() - 20 * unit, max(fm.horizontalAdvance(msg), fm.horizontalAdvance(hint)) + 40 * unit)
        box = QRectF(rect.right() - bw - 24 * unit, rect.bottom() - 110 * unit, bw, 72 * unit)
        p.fillRect(box, QColor(7, 0, 22, 205))
        p.fillRect(QRectF(box.left(), box.top(), 5 * unit, box.height()), QColor(CYAN))
        _txt(p, msg, px, box.left() + 18 * unit, box.top() + 30 * unit, QColor("#ffffff"), max_w=bw - 30 * unit)
        _txt(p, hint, int(20 * unit), box.left() + 18 * unit, box.top() + 60 * unit, YELLOW, max_w=bw - 30 * unit)
        if frac:
            _bar(p, QRectF(box.left(), box.bottom(), box.width(), 4 * unit), frac, unit)

    def _paint_home(self, p: QPainter, w: int, h: int, dt: float) -> None:
        unit = h / 1080
        p.fillRect(QRectF(0, 0, w, h), BG)
        e = self._entry()
        art = ""
        if e and e.get("album"):
            art = e["album"].get("art", "")
        elif e and e.get("artist"):
            art = e["artist"].get("image", "")
        self._paint_hero(p, w, h, unit, art)
        self._header(p, w, h, unit)
        if self.cat is None:
            draw_neon(p, "Loading the music library…", "text", int(52 * unit), CYAN, w / 2, h * 0.5, "cm")
            self._dirty = True
            return
        if not self.rows:
            busy = self._scanning
            draw_neon(p, "READING YOUR MUSIC…" if busy else "NO MUSIC YET", "text", int(60 * unit), PINK, w / 2,
                      h * 0.42, "cm")
            msg = getattr(self, "scan_note", "") if busy else (self.note or "No music files were found.")
            px = int(34 * unit)
            p.setFont(font("text", px))
            y = h * 0.52
            for line in _wrap(msg, px, w * 0.7, 3):
                p.setPen(QColor(230, 225, 255))
                tw = QFontMetricsF(p.font()).horizontalAdvance(line)
                p.drawText(QPointF((w - tw) / 2, y), line)
                y += px * 1.4
            self._dirty = True
            self._hints(p, w, h, unit, "BACK  menu (switch to cable or On Demand)")
            return
        self._hero_text(p, w, h, unit, e)
        moving = self.row_y.step(dt)
        y0 = h * 0.575
        size = {"album": (215 * unit, 215 * unit), "artist": (190 * unit, 190 * unit), "mix": (215 * unit, 215 * unit),
                "cont": (620 * unit, 215 * unit)}
        heights = [size[r["kind"]][1] + 115 * unit for r in self.rows]
        gap = 26 * unit
        p.save()
        p.setClipRect(QRectF(0, y0 - 14 * unit, w, h))
        f = self.row_y.v
        i0 = int(f)
        offset = sum(heights[:i0]) + (heights[i0] * (f - i0) if i0 < len(heights) else 0)
        y = y0 - offset
        for ri, r in enumerate(self.rows):
            rh = heights[ri]
            if y > h:
                break
            if y + rh < y0 - 20 * unit:
                y += rh
                continue
            t = r["title"]
            sel_row = ri == self.row
            _txt(p, t.upper() if sel_row else t, int((32 if sel_row else 28) * unit), 80 * unit, y + 30 * unit,
                 QColor("#ffffff") if sel_row else DIM)
            tw, th = size[r["kind"]]
            pitch = tw + gap
            col = self.cols.get(t, 0)
            ex = self.col_x.setdefault(t, _Ease(col))
            visible = max(1, int((w - 160 * unit) / pitch))
            if col - ex.target > visible - 2:
                ex.target = col - (visible - 2)
            elif col - ex.target < 1:
                ex.target = max(0, col - 1)
            moving = ex.step(dt) or moving
            x0 = 80 * unit - ex.v * pitch
            ty = y + 52 * unit
            first = max(0, int(ex.v) - 1)
            for ci in range(first, min(len(r["entries"]), first + visible + 3)):
                x = x0 + ci * pitch
                if x > w or x + tw < 0:
                    continue
                ent = r["entries"][ci]
                if not (sel_row and ci == col):
                    self._tile(p, QRectF(x, ty, tw, th), ent, False, unit)
                label = self._label(ent)
                if label and r["kind"] != "cont":
                    _txt(p, label, int(21 * unit), x, ty + th + (34 if sel_row and ci == col else 28) * unit,
                         QColor("#ffffff") if sel_row and ci == col else DIM, max_w=tw)
            if sel_row and r["entries"]:
                self._tile(p, QRectF(x0 + col * pitch, ty, tw, th), r["entries"][col], True, unit)
            y += rh
        p.restore()
        if moving:
            self._dirty = True
        if self.row == 0 or time.monotonic() - self._up_armed < 4.0:
            armed = time.monotonic() - self._up_armed < 4.0
            label = "▲ AGAIN TO SEARCH" if armed else "▲▲  SEARCH"
            p.setFont(font("text", int(26 * unit)))
            lw = QFontMetricsF(p.font()).horizontalAdvance(label) + 40 * unit
            box = QRectF(w - lw - 220 * unit, 40 * unit, lw, 46 * unit)
            path = QPainterPath()
            path.addRoundedRect(box, 23 * unit, 23 * unit)
            p.fillPath(path, QColor(PINK) if armed else QColor(20, 4, 46, 200))
            p.setPen(QPen(QColor(0, 240, 255, 160), 1.5 * unit))
            p.drawPath(path)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignCenter, label)
        hint = "▲▼◀▶ browse    OK "
        if e and e.get("cont"):
            hint += "play    MENU remove"
        elif e and e.get("mix"):
            hint += "play"
        else:
            hint += "open    MENU ♥ favourite"
        hint += "    MENU Now Playing    BACK stop the music" if self.p else "    BACK menu (switch to cable)"
        if self.p:
            hint = hint.replace("    MENU ♥ favourite", "")
        self._hints(p, w, h, unit, hint)

    def _label(self, e: dict) -> str:
        if e.get("album"):
            return e["album"]["title"]
        if e.get("artist"):
            return e["artist"]["name"]
        if e.get("mix"):
            return e["mix"]["title"]
        if e.get("track"):
            return e["track"]["title"]
        return ""

    def _hero_info(self, e: dict) -> tuple[str, str, str] | None:
        """(title, details line, text) for the selected tile."""
        if e.get("album"):
            a = e["album"]
            return a["title"], self.lib.album_line(a), a.get("review", "")
        if e.get("artist"):
            a = e["artist"]
            return a["name"], self._artist_line(a), a.get("bio", "")
        if e.get("mix"):
            m = e["mix"]
            return m["title"], m.get("sub", ""), "A mix from your library, shuffled. OK starts it."
        if e.get("cont"):
            s = e["cont"]
            i = int(s.get("i") or 0)
            cur = self.tracks.get(s["queue"][i]) if i < len(s["queue"]) else None
            return (s.get("title") or "Continue listening",
                    f"Song {i + 1} of {len(s['queue'])}" + (f"  ·  {cur['title']}" if cur else ""),
                    "OK carries on from where you stopped.")
        return None

    def _hero_text(self, p: QPainter, w: int, h: int, unit: float, e: dict | None) -> None:
        x, y, max_w = 80 * unit, 170 * unit, w * 0.5
        info = self._hero_info(e) if e else None
        if info is None:
            return
        title, line, text = info
        px = _fit(title, "text", int(78 * unit), max_w)
        _chrome_text(p, title, px, x, y + px * 0.95)
        y += px * 1.25
        _txt(p, line, int(32 * unit), x, y + 26 * unit, CYAN, max_w=max_w)
        y += 60 * unit
        px = int(28 * unit)
        p.setFont(font("text", px))
        for ln in _wrap(text or "", px, max_w, 3):
            p.setPen(QColor(235, 230, 255))
            p.drawText(QPointF(x, y + px), ln)
            y += px * 1.35

    def _paint_page(self, p: QPainter, w: int, h: int, dt: float) -> None:
        unit = h / 1080
        pg = self.page
        p.fillRect(QRectF(0, 0, w, h), BG)
        if pg is None:
            return
        album = pg.get("album")
        artist = pg.get("artist")
        bg_art = (album or {}).get("art") or (artist or {}).get("image") or ""
        box = self._page_box(w, h, unit) if self._live() else None
        if bg_art:
            img = self._img(bg_art, 640)
            if img is not None:
                p.save()
                p.setOpacity(0.18)
                _cover(p, img, QRectF(0, 0, w, h))
                p.restore()
                _gradient(p, QRectF(0, 0, w, h), True, ((0, BG), (0.6, QColor(7, 0, 22, 210)), (1, QColor(7, 0, 22, 120))))
        self._header(p, w, h, unit)
        cs = 430 * unit
        cr = QRectF(80 * unit, 150 * unit, cs, cs)
        p.fillRect(cr.adjusted(10 * unit, 12 * unit, 10 * unit, 12 * unit), QColor(0, 0, 0, 140))
        if album:
            self._album_art(p, cr, album, 640)
        else:
            self._artist_art(p, cr, artist, 640)
        x = cr.right() + 60 * unit
        max_w = w - x - 80 * unit
        title = album["title"] if album else artist["name"]
        px = _fit(title, "text", int(76 * unit), max(200 * unit, max_w))
        _chrome_text(p, title, px, x, 150 * unit + px * 0.9)
        y = 150 * unit + px * 1.2
        if album:
            line = self.lib.album_line(album)
            text = album.get("review", "")
        else:
            line = self._artist_line(artist)
            text = artist.get("bio", "")
        _txt(p, line, int(30 * unit), x, y + 26 * unit, CYAN, max_w=max(200 * unit, max_w))
        y += 56 * unit
        tpx = int(26 * unit)
        p.setFont(font("text", tpx))
        for ln in _wrap(text or "", tpx, max(200 * unit, max_w), 2):
            p.setPen(QColor(235, 230, 255))
            p.drawText(QPointF(x, y + tpx), ln)
            y += tpx * 1.35
        # buttons
        by = max(y + 20 * unit, cr.top() + 250 * unit)
        bx = x
        p.setFont(font("text", int(30 * unit)))
        fm = QFontMetricsF(p.font())
        widths = [fm.horizontalAdvance(label) + 70 * unit for _k, label in pg["buttons"]]
        total = sum(widths) + 20 * unit * (len(widths) - 1)
        k = max(0.62, min(1.0, (w - x - 60 * unit) / total)) if total else 1.0     # shrink to fit the row
        for i, (_k, label) in enumerate(pg["buttons"]):
            bw = widths[i] * k
            _pill(p, QRectF(bx, by, bw, 64 * unit * max(0.8, k)), label, pg["focus"] == "buttons" and pg["btn"] == i,
                  unit)
            bx += bw + 20 * unit * k
        right = box.left() - 40 * unit if box is not None else w - 80 * unit
        if album:
            self._paint_tracks(p, w, h, unit, dt, cr.bottom() + 50 * unit, right)
        else:
            self._paint_artist_albums(p, w, h, unit, dt, cr.bottom() + 40 * unit, right)
        if box is not None:                     # the music playing, in a box beside the list
            self._live_art(p, box)
            p.setPen(QPen(QColor(0, 240, 255, 160), 2 * unit))
            p.setBrush(Qt.NoBrush)
            p.drawRect(box)
            _txt(p, self._box_label(), int(22 * unit), box.left(), box.top() - 14 * unit, QColor("#ffffff"),
                 max_w=box.width())
            if self.p and self.p.get("dur"):
                _bar(p, QRectF(box.left(), box.bottom() - 5 * unit, box.width(), 5 * unit), self._progress(), unit)
        self._hints(p, w, h, unit, self._page_hint(pg))

    def _box_label(self) -> str:
        t = self.p["track"] if self.p else self.pv["track"]
        return ("❚❚ " if self.p and self.p["paused"] else "♪ ") + f"{t['title']}  ·  {t.get('artist', '')}"

    def _progress(self) -> float:
        return (self._pos() or 0) / self.p["dur"] if self.p and self.p.get("dur") else 0.0

    def _artist_line(self, artist: dict) -> str:
        n = len(artist.get("albums") or [])
        return "  ·  ".join(b for b in (f"{n} album" + ("s" if n != 1 else ""), f"{artist.get('tracks', 0)} songs",
                                        *artist.get("genres", [])[:2]) if b)

    def _page_hint(self, pg: dict) -> str:
        if pg["kind"] == "album":
            hint = ("▲▼ songs    OK play from here" + ("" if self.p else "    MENU ♥ song") if pg["focus"] == "tracks"
                    else "◀▶ choose    OK    ▼ the songs")
        else:
            hint = "◀▶ choose    OK open    ▲ buttons" if pg["focus"] == "albums" else "◀▶ choose    OK    ▼ albums"
        hint += "    MENU Now Playing" if self.p else ""
        hint += "    BACK " + ("buttons" if pg["focus"] != "buttons" else "back")
        return hint

    def _page_box(self, w: int, h: int, unit: float) -> QRectF:
        bw = w * 0.30
        bh = bw * 9 / 16
        return QRectF(w - bw - 70 * unit, h - bh - 120 * unit, bw, bh)

    def _paint_tracks(self, p: QPainter, w: int, h: int, unit: float, dt: float, top: float, right: float) -> None:
        pg = self.page
        tracks = pg["tracks"]
        row_h = 56 * unit
        bottom = h - 100 * unit
        n_vis = max(1, int((bottom - top) / row_h))
        sel = pg["tr"]
        if pg["focus"] == "tracks":
            if sel - pg["tr_y"].target > n_vis - 2:
                pg["tr_y"].target = sel - (n_vis - 2)
            elif sel - pg["tr_y"].target < 1:
                pg["tr_y"].target = max(0, sel - 1)
        if pg["tr_y"].step(dt):
            self._dirty = True
        multi_disc = (pg["album"].get("discs") or 1) > 1
        playing = self.p["track"]["id"] if self.p else ""
        p.save()
        p.setClipRect(QRectF(0, top - 6 * unit, w, bottom - top + 6 * unit))
        x0, x1 = 80 * unit, right
        for i, t in enumerate(tracks):
            y = top + (i - pg["tr_y"].v) * row_h
            if y + row_h < top - 10 * unit or y > bottom:
                continue
            r = QRectF(x0, y, x1 - x0, row_h - 6 * unit)
            is_sel = pg["focus"] == "tracks" and i == sel
            if is_sel:
                p.fillRect(r, QColor(255, 43, 214, 70))
                p.fillRect(QRectF(r.left(), r.top(), 6 * unit, r.height()), QColor(PINK))
            elif i % 2:
                p.fillRect(r, QColor(255, 255, 255, 10))
            num = (f"{t['disc']}-{t['n']:02d}" if multi_disc and t.get("disc") else f"{t['n']:02d}") if t.get("n") else f"{i + 1:02d}"
            col = QColor("#ffffff") if is_sel else QColor(225, 220, 255)
            base = r.center().y() + 10 * unit
            if t["id"] == playing:
                _txt(p, "♪", int(28 * unit), r.left() + 20 * unit, base, CYAN)
            else:
                _txt(p, num, int(24 * unit), r.left() + 20 * unit, base, DIM)
            title = t["title"]
            if t.get("artist") and t["artist"] != pg["album"].get("artist"):
                title += f"  ·  {t['artist']}"
            _txt(p, title, int(28 * unit), r.left() + 110 * unit, base, col, max_w=r.width() - 360 * unit)
            if self.lib.is_favourite(t["id"]):
                _txt(p, "♥", int(26 * unit), r.right() - 210 * unit, base, PINK)
            plays = self.history.count(t["id"])
            if plays:
                _txt(p, f"{plays}×", int(20 * unit), r.right() - 170 * unit, base, DIM)
            if t.get("dur"):
                ln = _hms(t["dur"])
                p.setFont(font("text", int(26 * unit)))
                lw = QFontMetricsF(p.font()).horizontalAdvance(ln)
                _txt(p, ln, int(26 * unit), r.right() - 20 * unit - lw, base, DIM)
        p.restore()

    def _paint_artist_albums(self, p: QPainter, w: int, h: int, unit: float, dt: float, top: float,
                             right: float) -> None:
        pg = self.page
        _txt(p, "ALBUMS" if pg["focus"] == "albums" else "Albums", int(30 * unit), 80 * unit, top + 30 * unit,
             QColor("#ffffff") if pg["focus"] == "albums" else DIM)
        ts = 230 * unit
        pitch = ts + 30 * unit
        visible = max(1, int((right - 80 * unit) / pitch))
        ex = pg["al_x"]
        col = pg["al"]
        if col - ex.target > visible - 2:
            ex.target = col - (visible - 2)
        elif col - ex.target < 1:
            ex.target = max(0, col - 1)
        if ex.step(dt):
            self._dirty = True
        ty = top + 56 * unit
        x0 = 80 * unit - ex.v * pitch
        p.save()
        p.setClipRect(QRectF(0, top, right + 20 * unit, h - top))
        for i, a in enumerate(pg["albums"]):
            x = x0 + i * pitch
            if x > right or x + ts < 0:
                continue
            sel = pg["focus"] == "albums" and i == col
            if not sel:
                self._tile(p, QRectF(x, ty, ts, ts), {"album": a}, False, unit)
            _txt(p, a["title"], int(22 * unit), x, ty + ts + 34 * unit, QColor("#ffffff") if sel else DIM, max_w=ts)
            if a.get("year"):
                _txt(p, str(a["year"]), int(20 * unit), x, ty + ts + 62 * unit, DIM)
        if pg["albums"] and pg["focus"] == "albums":
            self._tile(p, QRectF(x0 + col * pitch, ty, ts, ts), {"album": pg["albums"][col]}, True, unit)
        p.restore()

    def _paint_search(self, p: QPainter, w: int, h: int, dt: float) -> None:
        unit = h / 1080
        sr = self.search
        p.fillRect(QRectF(0, 0, w, h), BG)
        _gradient(p, QRectF(0, 0, w, h * 0.35), False, ((0, QColor(0, 40, 80, 160)), (1, QColor(7, 0, 22, 0))))
        self._header(p, w, h, unit)
        field = QRectF(80 * unit, 130 * unit, w - 160 * unit, 78 * unit)
        path = QPainterPath()
        path.addRoundedRect(field, 39 * unit, 39 * unit)
        p.fillPath(path, QColor(20, 4, 46, 230))
        p.setPen(QPen(QColor(PINK) if sr["focus"] == "keys" else QColor(0, 240, 255, 150), 3 * unit))
        p.drawPath(path)
        cx, cy = field.left() + 46 * unit, field.center().y()
        p.setPen(QPen(QColor(CYAN), 4 * unit))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(cx - 4 * unit, cy - 4 * unit), 13 * unit, 13 * unit)
        p.drawLine(QPointF(cx + 5 * unit, cy + 5 * unit), QPointF(cx + 15 * unit, cy + 15 * unit))
        q = sr["q"]
        px = int(40 * unit)
        if q:
            tw = _txt(p, q.upper(), px, field.left() + 86 * unit, cy + px * 0.36, QColor("#ffffff"),
                      max_w=field.width() - 300 * unit)
        else:
            tw = 0
            _txt(p, "Search artists, albums and songs", px, field.left() + 86 * unit, cy + px * 0.36, DIM)
        if int(time.monotonic() * 2) % 2 == 0:
            p.fillRect(QRectF(field.left() + 92 * unit + tw, cy - 22 * unit, 4 * unit, 44 * unit), QColor(PINK))
        if q:
            count = f"{len(sr['results'])} found"
            p.setFont(font("text", int(28 * unit)))
            cw = QFontMetricsF(p.font()).horizontalAdvance(count)
            _txt(p, count, int(28 * unit), field.right() - 40 * unit - cw, cy + 10 * unit, CYAN)
        kx, ky = 80 * unit, 250 * unit
        ks, gap = 66 * unit, 10 * unit
        cols = self.KEY_COLS
        for i, label in enumerate(self.KEYS):
            if i < 36:
                r = QRectF(kx + (i % cols) * (ks + gap), ky + (i // cols) * (ks + gap), ks, ks)
            else:
                j = i - 36
                wide = (cols * (ks + gap) - gap - 2 * gap) / 3
                r = QRectF(kx + j * (wide + gap), ky + 6 * (ks + gap) + 6 * unit, wide, ks * 0.8)
            sel = sr["focus"] == "keys" and sr["k"] == i
            path = QPainterPath()
            path.addRoundedRect(r, 10 * unit, 10 * unit)
            p.fillPath(path, QColor(PINK) if sel else QColor(26, 8, 58, 220))
            p.setPen(QPen(QColor(255, 255, 255, 200) if sel else QColor(0, 240, 255, 90), (2.5 if sel else 1.2) * unit))
            p.drawPath(path)
            p.setFont(font("text", int((34 if i < 36 else 22) * unit)))
            p.setPen(QColor("#ffffff") if sel else QColor(220, 215, 255))
            p.drawText(r, Qt.AlignCenter, {"DELETE": "⌫ DELETE"}.get(label, label))
        if self._live():                       # the visualizer under the keyboard
            vr = QRectF(kx, ky + 7 * (ks + gap) + 20 * unit, cols * (ks + gap) - gap, 0)
            vr.setHeight(max(60 * unit, h - 110 * unit - vr.top()))
            self._live_art(p, vr)
            p.setPen(QPen(QColor(0, 240, 255, 160), 2 * unit))
            p.setBrush(Qt.NoBrush)
            p.drawRect(vr)
        rx = kx + cols * (ks + gap) + 50 * unit
        ts = 170 * unit
        pitch_x, pitch_y = ts + 26 * unit, ts + 96 * unit
        rc = max(1, int((w - 60 * unit - rx + 26 * unit) / pitch_x))
        sr["cols"] = rc
        res = sr["results"]
        if not q:
            _txt(p, "Type with the keyboard here, or the keyboard on your remote.", int(30 * unit), rx,
                 ky + 40 * unit, DIM, max_w=w - rx - 60 * unit)
        elif not res:
            _txt(p, "Nothing matches that yet.", int(32 * unit), rx, ky + 40 * unit, YELLOW)
        sel_row = sr["r"] // rc if res else 0
        visible_rows = max(1, int((h - ky - 120 * unit) / pitch_y))
        top = max(0, sel_row - visible_rows + 1) if sr["focus"] == "results" else 0
        sr["y"].target = top
        if sr["y"].step(dt):
            self._dirty = True
        p.save()
        p.setClipRect(QRectF(rx - 20 * unit, ky - 20 * unit, w, h - ky - 70 * unit))
        for i, e in enumerate(res):
            row, col = divmod(i, rc)
            y = ky + (row - sr["y"].v) * pitch_y
            if y > h or y + pitch_y < ky - 40 * unit:
                continue
            r = QRectF(rx + col * pitch_x, y, ts, ts)
            sel = sr["focus"] == "results" and i == sr["r"]
            self._tile(p, r, e, sel, unit)
            kind = "ARTIST" if e.get("artist") else ("ALBUM" if e.get("album") else "SONG")
            _txt(p, self._label(e), int(22 * unit), r.left(), r.bottom() + (34 if sel else 28) * unit,
                 QColor("#ffffff") if sel else DIM, max_w=ts + 10 * unit)
            _txt(p, kind, int(17 * unit), r.left(), r.bottom() + (58 if sel else 52) * unit,
                 CYAN if sel else QColor(120, 110, 180), max_w=ts)
        p.restore()
        if res and sr["focus"] == "results":
            e = res[sr["r"]]
            if e.get("album"):
                info = f"{e['album']['title']}   ·   {self.lib.album_line(e['album'])}"
            elif e.get("artist"):
                info = f"{e['artist']['name']}   ·   {len(e['artist'].get('albums') or [])} albums"
            else:
                t = e["track"]
                al = self.albums.get(t["album"], {})
                info = f"{t['title']}   ·   {t.get('artist', '')}   ·   {al.get('title', '')}   ·   OK plays it"
            _txt(p, info, int(28 * unit), rx, h - 74 * unit, CYAN, max_w=w - rx - 60 * unit)
        self._hints(p, w, h, unit, "▲▼◀▶ choose    OK type / open    ▶ from the keyboard to the results    "
                                   "BACK " + ("keyboard" if sr["focus"] == "results" else "close search"))

    # -- Now Playing
    def _paint_play(self, p: QPainter, w: int, h: int) -> None:
        unit = h / 1080
        full = QRectF(0, 0, w, h)
        self.viz.paint(p, full, self._frame())
        pl = self.p
        if pl is None:
            return
        now = time.monotonic()
        show = 1.0 if pl["osd_until"] > now else max(0.0, 1 - (now - pl["osd_until"]) / 0.8)
        if now - self.viz.label_at < 3.0:
            a = min(1.0, (3.0 - (now - self.viz.label_at)) / 0.6)
            p.setOpacity(a)
            name = self.viz.name()
            p.setFont(font("text", int(34 * unit)))
            tw = QFontMetricsF(p.font()).horizontalAdvance(name)
            box = QRectF(w - tw - 120 * unit, 50 * unit, tw + 60 * unit, 64 * unit)
            p.fillRect(box, QColor(7, 0, 22, 190))
            p.fillRect(QRectF(box.left(), box.top(), 5 * unit, box.height()), QColor(CYAN))
            _txt(p, name, int(34 * unit), box.left() + 30 * unit, box.top() + 44 * unit, QColor("#ffffff"))
            p.setOpacity(1)
            self._dirty = True
        if show <= 0:
            if pl.get("error"):
                draw_neon(p, pl["error"], "text", int(44 * unit), PINK, w / 2, h / 2, "cm")
            return
        p.setOpacity(show)
        t = pl["track"]
        al = self.albums.get(t["album"])
        _gradient(p, QRectF(0, h * 0.55, w, h * 0.45), False, ((0, QColor(0, 0, 0, 0)), (1, QColor(4, 0, 14, 235))))
        _gradient(p, QRectF(0, 0, w, 150 * unit), False, ((0, QColor(4, 0, 14, 200)), (1, QColor(0, 0, 0, 0))))
        draw_neon(p, "MUSIC", "numbers", int(48 * unit), CYAN, 56 * unit, 30 * unit)
        q = self.q or {}
        if q.get("title"):
            _txt(p, f"{q['title']}  ·  {q['i'] + 1} of {len(q['ids'])}", int(26 * unit), 60 * unit, 132 * unit, DIM)
        cs = 250 * unit
        cr = QRectF(80 * unit, h - cs - 120 * unit, cs, cs)
        p.fillRect(cr.adjusted(8 * unit, 10 * unit, 8 * unit, 10 * unit), QColor(0, 0, 0, 150))
        if al:
            self._album_art(p, cr, al, 400)
        else:
            self._made_cover(p, cr, t["title"])
        x = cr.right() + 50 * unit
        max_w = w - x - 100 * unit
        px = _fit(t["title"], "text", int(70 * unit), max_w)
        _chrome_text(p, t["title"], px, x, cr.top() + px * 0.95)
        line = "  ·  ".join(b for b in (t.get("artist", ""), (al or {}).get("title", ""),
                                        str(t["year"]) if t.get("year") else "") if b)
        _txt(p, line, int(34 * unit), x, cr.top() + px * 1.25 + 34 * unit, CYAN, max_w=max_w)
        badges = []
        if q.get("shuffle"):
            badges.append("⤮ SHUFFLE")
        rep = self.win.settings.get("music_repeat", "all")
        if q.get("kind") != "radio":
            badges.append({"all": "↻ REPEAT", "one": "↻ REPEAT 1", "off": ""}.get(rep, ""))
        if self.lib.is_favourite(t["id"]):
            badges.append("♥")
        if pl["paused"]:
            badges.insert(0, "❚❚ PAUSED")
        bx = x
        for b in [b for b in badges if b]:
            p.setFont(font("text", int(22 * unit)))
            bw = QFontMetricsF(p.font()).horizontalAdvance(b) + 30 * unit
            r = QRectF(bx, cr.top() + px * 1.25 + 62 * unit, bw, 38 * unit)
            p.fillRect(r, QColor(PINK) if b.startswith("❚❚") else QColor(20, 4, 46, 200))
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignCenter, b)
            bx += bw + 12 * unit
        pos = self._pos() or 0
        dur = pl.get("dur") or 0
        by = cr.bottom() - 40 * unit
        _bar(p, QRectF(x, by, max_w, 8 * unit), pos / dur if dur else 0, unit)
        _txt(p, _hms(pos), int(24 * unit), x, by + 40 * unit, DIM)
        if dur:
            rem = _hms(dur)
            p.setFont(font("text", int(24 * unit)))
            rw = QFontMetricsF(p.font()).horizontalAdvance(rem)
            _txt(p, rem, int(24 * unit), x + max_w - rw, by + 40 * unit, DIM)
        nxt = self._peek_next()
        if nxt and nxt is not t:
            msg = f"NEXT  {nxt['title']}  ·  {nxt.get('artist', '')}"
            p.setFont(font("text", int(24 * unit)))
            nw = min(QFontMetricsF(p.font()).horizontalAdvance(msg), max_w - 260 * unit)
            _txt(p, msg, int(24 * unit), x + (max_w - nw) / 2, by + 40 * unit, YELLOW, max_w=nw)
        p.setOpacity(show * 0.9)
        _txt(p, "OK pause    ◀▶ songs    ▲▼ visualizer    INFO hide    MENU options    BACK browse",
             int(24 * unit), 80 * unit, h - 40 * unit, DIM)
        p.setOpacity(1)

    def _paint_panel(self, p: QPainter, w: int, h: int) -> None:
        unit = h / 1080
        rows = self._panel_rows()
        sel = min(self.panel["row"], len(rows) - 1)
        pw, rh = 860 * unit, 70 * unit
        ph = rh * len(rows) + 130 * unit
        x0, y0 = w - pw - 60 * unit, (h - ph) / 2
        panel = QRectF(x0, y0, pw, ph)
        p.fillRect(panel, QColor(10, 2, 30, 235))
        p.setPen(QPen(QColor(PINK), 2 * unit))
        p.setBrush(Qt.NoBrush)
        p.drawRect(panel)
        _chrome_text(p, self.PANEL_TITLE, int(44 * unit), x0 + 40 * unit, y0 + 70 * unit)
        y = y0 + 100 * unit
        for i, (key, label, value) in enumerate(rows):
            r = QRectF(x0 + 24 * unit, y, pw - 48 * unit, rh - 8 * unit)
            if i == sel:
                p.fillRect(r, QColor(255, 43, 214, 70))
                p.fillRect(QRectF(r.left(), r.top(), 6 * unit, r.height()), QColor(PINK))
            _txt(p, label, int(30 * unit), r.left() + 26 * unit, r.center().y() + 11 * unit,
                 QColor("#ffffff") if i == sel else QColor(200, 195, 240))
            if value:
                v = (f"◀  {value}  ▶" if key in ("viz", "change", "shuffle", "repeat") and i == sel else value)
                p.setFont(font("text", int(28 * unit)))
                vw = min(QFontMetricsF(p.font()).horizontalAdvance(v), pw * 0.5)
                _txt(p, v, int(28 * unit), r.right() - 26 * unit - vw, r.center().y() + 10 * unit,
                     CYAN if i == sel else DIM, max_w=pw * 0.5)
            y += rh

    # -- the Music channel
    def _paint_promo(self, p: QPainter, w: int, h: int) -> None:
        unit = h / 1080
        full = QRectF(0, 0, w, h)
        self.viz.paint(p, full, self._frame())
        pl = self.p
        if self.cat is not None and not self.tracks:
            p.fillRect(full, QColor(4, 0, 14, 200))
            draw_neon(p, "MUSIC", "numbers", int(120 * unit), CYAN, w / 2, h * 0.36, "cm")
            msg = self.note or "No music yet."
            if self._scanning:
                msg = getattr(self, "scan_note", "Reading your music folders…")
            draw_neon(p, msg, "text", int(36 * unit), PINK, w / 2, h * 0.55, "cm")
            self._dirty = True
            return
        # lower third: what's on
        bh = 170 * unit
        band = QRectF(0, h - bh - 60 * unit, w, bh)
        _gradient(p, QRectF(0, band.top() - 60 * unit, w, h - band.top() + 60 * unit), False,
                  ((0, QColor(0, 0, 0, 0)), (0.4, QColor(4, 0, 14, 200)), (1, QColor(4, 0, 14, 240))))
        draw_neon(p, "MUSIC", "numbers", int(54 * unit), CYAN, 56 * unit, 30 * unit)
        if pl:
            t = pl["track"]
            al = self.albums.get(t["album"])
            cs = bh - 20 * unit
            cr = QRectF(80 * unit, band.top() + 10 * unit, cs, cs)
            if al:
                self._album_art(p, cr, al, 300)
            x = cr.right() + 36 * unit
            _txt(p, "NOW PLAYING", int(24 * unit), x, band.top() + 40 * unit, YELLOW)
            _txt(p, t["title"], int(46 * unit), x, band.top() + 94 * unit, QColor("#ffffff"), max_w=w * 0.55)
            _txt(p, "  ·  ".join(b for b in (t.get("artist", ""), (al or {}).get("title", "")) if b), int(30 * unit),
                 x, band.top() + 138 * unit, CYAN, max_w=w * 0.55)
        msg = "OK  open Music On Demand"
        p.setFont(font("text", int(32 * unit)))
        mw = QFontMetricsF(p.font()).horizontalAdvance(msg) + 60 * unit
        box = QRectF(w - mw - 80 * unit, band.top() + 50 * unit, mw, 70 * unit)
        path = QPainterPath()
        path.addRoundedRect(box, 35 * unit, 35 * unit)
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 3)
        p.fillPath(path, QColor(255, 43, 214, int(150 + 80 * pulse)))
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, msg)

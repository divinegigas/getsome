"""Audiobooks in TV mode: browse the audiobook library and listen, with your place kept in every book.

Built on Music On Demand's screens (tv/musicdemand.py): the same rows, pages, search and mini mode, with
books in place of albums and authors in place of artists. What's different:

  "promo"   the Audiobooks channel (settings.book_channel, default 2): a launch page, "Open Audiobooks On
            Demand?" with your last 6 books; OK opens it, or ◀▶ picks a book and OK carries on with it
  "home"    Continue listening (books part-way through: OK carries straight on), Recently added,
            Favourites, Books, Authors, genres, Finished
  "album"   one book: Resume / Play, Start over, Mark finished, the author, ♥, and its chapters (OK plays
            from that chapter)
  "artist"  one author and their books
  "play"    Now Listening: the cover art, big, over a soft blurred copy of it (no visualizer, by the
            owner's choice). OK pause, ◀ back 15 s / ▶ forward 30 s (press again quickly to go further),
            ▲▼ previous / next chapter, MENU speed, sleep timer, mark finished, back to cable
  mini      BACK keeps the book playing while you browse (the cover in the box)

Your place is saved every few seconds, on pause, and when you leave (booklib.History). The playback
speed (Settings, or MENU while listening) only applies to audiobooks: the player goes back to normal
speed for everything else.
"""

from __future__ import annotations

import logging
import math
import time

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QFontMetricsF, QImage, QPainter, QPainterPath, QPen
from ..brand import QColor

from .. import booklib
from .ads_paint import _fit, _wrap
from .musicdemand import MusicDemand, OSD_S
from .ondemand import BG, DIM, _Ease, _bar, _cover, _gradient, _hms, _txt
from .overlays import CYAN, PINK, YELLOW, _chrome_text, draw_neon, font

_log = logging.getLogger("getsome.books")

SPEEDS = (0.8, 0.9, 1.0, 1.1, 1.2, 1.25, 1.3, 1.4, 1.5, 1.75, 2.0)
SLEEPS = (0, 15, 30, 45, 60, 90, -1)          # minutes; -1 = at the end of this chapter
SAVE_EVERY = 5
BACK_S, AHEAD_S = 15, 30
FADE_S = 12                                    # the sleep timer fades the sound out over this long


def _sleep_label(v: int) -> str:
    return "Off" if v == 0 else ("End of chapter" if v < 0 else f"{v} min")


class BookDemand(MusicDemand):
    lib = booklib
    TITLE = "AUDIOBOOKS"
    TITLE_COLOR = YELLOW
    PANEL_TITLE = "LISTENING OPTIONS"

    def __init__(self, win):
        super().__init__(win)
        self.sleep: dict | None = None          # {"minutes", "until" (monotonic) or "chapter" (index)}
        self.promo: dict | None = None
        self._blurs: dict[str, QImage] = {}
        self.seek_timer = QTimer(win, singleShot=True, timeout=self._commit_seek)

    # -------------------------------------------------------------- speed and volume
    def _speed_pref(self) -> float:
        try:
            v = float(self.win.settings.get("book_speed", 1.0) or 1.0)
        except (TypeError, ValueError):
            v = 1.0
        return max(0.5, min(3.0, v))

    def _set_speed(self, v: float) -> None:
        try:
            self.win.video.player.speed = v
        except Exception as e:
            _log.debug("speed: %s", e)

    def volume_factor(self) -> float:
        if self.mode == "promo":
            return self._pref("ondemand_music_volume", 14) / 100       # quiet music under the launch page
        if self.pv and not self.p:
            return self._pref("ondemand_preview_volume", 70) / 100
        s = self.sleep
        if s and s.get("until") and self.p and not self.p["paused"]:
            return max(0.0, min(1.0, (s["until"] - time.monotonic()) / FADE_S))
        return 1.0

    # -------------------------------------------------------------- rows
    def _rows(self) -> list[dict]:
        rows: list[dict] = []
        books = list(self.albums.values())
        cont = [self.albums[b] for b in self.history.in_progress() if b in self.albums]
        if cont and not (self.p and len(cont) == 1 and self.p["book"]["id"] == cont[0]["id"]):
            rows.append({"title": "Continue listening", "kind": "album",
                         "entries": [{"album": b, "cont": True} for b in cont]})
        new = sorted((b for b in books if b.get("added")), key=lambda b: -b["added"])[:24]
        if new and len(books) > 6:
            rows.append({"title": "Recently added", "kind": "album", "entries": [{"album": b} for b in new]})
        favs = []
        for f in self.lib.favourites():
            if f in self.albums:
                favs.append({"album": self.albums[f]})
            elif f in self.artists:
                favs.append({"artist": self.artists[f]})
        if favs:
            rows.append({"title": "Favourites", "kind": "album", "entries": favs})
        if books:
            rows.append({"title": "Books", "kind": "album", "entries": [{"album": b} for b in books]})
        if self.artists:
            rows.append({"title": "Authors", "kind": "artist", "entries": [{"artist": a} for a in self.artists.values()]})
        series: dict[str, list] = {}
        for b in books:
            if b.get("series"):
                series.setdefault(b["series"], []).append(b)
        for name, bs in sorted(series.items()):
            if len(bs) >= 2:
                bs.sort(key=lambda b: (float(b.get("series_n") or 0) if str(b.get("series_n") or "").replace(".", "", 1).isdigit() else 0, b["title"]))
                rows.append({"title": name, "kind": "album", "entries": [{"album": b} for b in bs]})
        import collections

        counts = collections.Counter(g for b in books for g in (b.get("genres") or [])[:2])
        for g, n in counts.most_common(10):
            if n < 4:
                break
            rows.append({"title": g, "kind": "album",
                         "entries": [{"album": b} for b in books if g in (b.get("genres") or [])[:2]]})
        done = [self.albums[b] for b in self.history.finished() if b in self.albums]
        if done:
            rows.append({"title": "Finished", "kind": "album", "entries": [{"album": b} for b in done]})
        return rows

    def _forget_cont(self, e: dict) -> None:
        self.history.hide(e["album"]["id"])

    def _left(self, book: dict) -> str:
        at = self.history.at(book["id"])
        dur = book.get("dur") or 0
        return f"{booklib.length(dur - at)} left" if dur and at else ""

    def _hero_info(self, e: dict):
        if e.get("album"):
            b = e["album"]
            line = self.lib.album_line(b)
            if self.history.started(b["id"]):
                line = f"{self._left(b)}  ·  " + line
            elif self.history.done(b["id"]):
                line = "✓ Finished  ·  " + line
            return b["title"], line, b.get("description") or b.get("review", "")
        if e.get("artist"):
            a = e["artist"]
            return a["name"], self._artist_line(a), a.get("bio", "")
        return None

    def _artist_line(self, artist: dict) -> str:
        n = len(artist.get("albums") or [])
        return f"{n} book" + ("s" if n != 1 else "")

    def _tile(self, p: QPainter, r: QRectF, e: dict, sel: bool, unit: float) -> None:
        super()._tile(p, r, e, sel, unit)
        b = e.get("album")
        if not b:
            return
        if sel:
            r = QRectF(r.center().x() - r.width() * 0.54, r.center().y() - r.height() * 0.54,
                       r.width() * 1.08, r.height() * 1.08)
        if self.history.started(b["id"]) and b.get("dur"):
            _bar(p, QRectF(r.left(), r.bottom() - 6 * unit, r.width(), 6 * unit),
                 self.history.at(b["id"]) / b["dur"], unit)
        elif self.history.done(b["id"]):
            c = QRectF(r.right() - 40 * unit, r.top() + 8 * unit, 32 * unit, 32 * unit)
            p.setBrush(QColor(7, 0, 22, 210))
            p.setPen(QPen(QColor(CYAN), 2 * unit))
            p.drawEllipse(c)
            p.setPen(QColor(CYAN))
            p.setFont(font("text", int(20 * unit)))
            p.drawText(c, Qt.AlignCenter, "✓")

    def _run_search(self) -> None:
        super()._run_search()             # authors and books (not the chapter files)
        sr = self.search
        sr["results"] = [e for e in sr["results"] if not e.get("track")]
        sr["r"] = min(sr["r"], max(0, len(sr["results"]) - 1))

    def _open_entry(self, e: dict, play: bool = True, back: str = "home") -> None:
        if e.get("album") and e.get("cont") and play:
            self.play_book(e["album"])         # Continue listening: straight back into it
        elif e.get("album"):
            self.open_album(e["album"], back=back)
        elif e.get("artist"):
            self.open_artist(e["artist"], back=back)

    # -------------------------------------------------------------- a book's page
    def open_album(self, album: dict, back: str = "home", track: str = "") -> None:
        self._pv_stop()
        chapters = [dict(c) for c in album.get("chapters") or []]
        for i, c in enumerate(chapters):
            nxt = chapters[i + 1]["start"] if i + 1 < len(chapters) else (album.get("dur") or c["start"])
            c["dur"] = max(0.0, nxt - c["start"])
        cur = self._chapter_at(album, self.history.at(album["id"])) if self.history.started(album["id"]) else 0
        self.page = {"kind": "album", "album": album, "tracks": chapters, "focus": "buttons", "btn": 0, "tr": cur,
                     "tr_y": _Ease(max(0, cur - 3)), "back": back, "prev": self.page}
        self.mode = "album"
        self._page_buttons()

    def _page_buttons(self) -> None:
        pg = self.page
        if pg["kind"] == "album":
            b = pg["album"]
            fid = b["id"]
            if self.history.started(fid):
                btns = [("play", f"▶  Resume  ·  {self._left(b)}"), ("restart", "↺  Start over")]
            else:
                btns = [("play", "▶  Play")]
            btns.append(("done", "Mark unfinished" if self.history.done(fid) else "✓  Mark finished"))
            ar = self.artists.get(b.get("artist_id"))
            if ar and pg["back"] != "artist":
                btns.append(("artist", "✎  " + (ar["name"] if len(ar["name"]) < 22 else "The author")))
        else:
            fid = pg["artist"]["id"]
            btns = []
        btns.append(("fav", "♥  In favourites" if self.lib.is_favourite(fid) else "♡  Add to favourites"))
        pg["buttons"] = btns
        pg["btn"] = min(pg["btn"], len(btns) - 1)

    def _page_ok(self) -> None:
        pg = self.page
        if pg["focus"] == "buttons":
            key = pg["buttons"][pg["btn"]][0]
            fid = pg["album"]["id"] if pg["kind"] == "album" else pg["artist"]["id"]
            if key == "fav":
                self.lib.set_favourite(fid, not self.lib.is_favourite(fid))
                self._page_buttons()
                self._build_rows()
            elif key == "play":
                self.play_book(pg["album"])
            elif key == "restart":
                self.play_book(pg["album"], 0, 0.0)
            elif key == "done":
                b = pg["album"]
                self.history.set_done(b["id"], not self.history.done(b["id"]), b.get("dur") or 0)
                self._page_buttons()
                self._build_rows()
            elif key == "artist":
                ar = self.artists.get(pg["album"].get("artist_id"))
                if ar:
                    self.open_artist(ar, back="album")
        elif pg["kind"] == "album" and pg["tracks"]:
            c = pg["tracks"][pg["tr"]]
            self.play_book(pg["album"], c["file"], c["at"])
        elif pg["kind"] == "artist" and pg["albums"]:
            self.open_album(pg["albums"][pg["al"]], back="artist")

    def _page_key(self, action: str) -> bool:
        pg = self.page
        if pg is not None and pg["kind"] == "album" and action == "menu":
            return True                        # (MENU ♥ is for songs in Music)
        return super()._page_key(action)

    def _page_hint(self, pg: dict) -> str:
        if pg["kind"] == "album":
            hint = "▲▼ chapters    OK play from this chapter" if pg["focus"] == "tracks" else "◀▶ choose    OK    ▼ chapters"
        else:
            hint = "◀▶ choose    OK open    ▲ buttons" if pg["focus"] == "albums" else "◀▶ choose    OK    ▼ books"
        hint += "    MENU Now Listening" if self.p else ""
        return hint + "    BACK " + ("buttons" if pg["focus"] != "buttons" else "back")

    def _paint_tracks(self, p: QPainter, w: int, h: int, unit: float, dt: float, top: float, right: float) -> None:
        """The chapters, with where you are."""
        pg = self.page
        chs = pg["tracks"]
        b = pg["album"]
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
        playing = self.p and self.p["book"]["id"] == b["id"]
        at = self._book_pos() if playing else self.history.at(b["id"])
        cur = self._chapter_at(b, at) if (playing or self.history.started(b["id"])) else -1
        p.save()
        p.setClipRect(QRectF(0, top - 6 * unit, w, bottom - top + 6 * unit))
        x0, x1 = 80 * unit, right
        for i, c in enumerate(chs):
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
            base = r.center().y() + 10 * unit
            if i == cur:
                _txt(p, "▶", int(24 * unit), r.left() + 22 * unit, base, CYAN)
                if c.get("dur"):
                    _bar(p, QRectF(r.left() + 110 * unit, r.bottom() - 4 * unit, r.width() - 130 * unit, 3 * unit),
                         (at - c["start"]) / c["dur"], unit)
            else:
                _txt(p, f"{i + 1:02d}", int(24 * unit), r.left() + 20 * unit, base, DIM if i > cur else QColor(110, 100, 160))
            col = QColor("#ffffff") if is_sel else (QColor(225, 220, 255) if i >= cur else QColor(160, 150, 200))
            _txt(p, c["title"], int(28 * unit), r.left() + 110 * unit, base, col, max_w=r.width() - 400 * unit)
            _txt(p, _hms(c["start"]), int(22 * unit), r.right() - 250 * unit, base, DIM)
            if c.get("dur"):
                ln = _hms(c["dur"])
                p.setFont(font("text", int(26 * unit)))
                lw = QFontMetricsF(p.font()).horizontalAdvance(ln)
                _txt(p, ln, int(26 * unit), r.right() - 20 * unit - lw, base, DIM)
        p.restore()

    # -------------------------------------------------------------- the cover, instead of a visualizer
    def _blurred(self, path: str) -> QImage | None:
        if not path:
            return None
        b = self._blurs.get(path)
        if b is None:
            img = self._img(path, 300)
            if img is None:
                return None
            b = img.scaled(28, 28, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            b = b.scaled(120, 120, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            self._blurs[path] = b
            if len(self._blurs) > 30:
                self._blurs.pop(next(iter(self._blurs)))
        return b

    def _cover_scene(self, p: QPainter, r: QRectF, book: dict | None, dim: int = 150) -> QRectF:
        """A soft blurred copy of the cover filling r (drifting slowly), the cover itself in the middle.
        Returns where the cover went."""
        p.save()
        p.setClipRect(r)
        p.fillRect(r, BG)
        art = (book or {}).get("art", "")
        blur = self._blurred(art)
        t = time.monotonic()
        if blur is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            grow = 1.18 + 0.05 * (1 + math.sin(t * 0.05))
            dx = r.width() * 0.04 * math.sin(t * 0.031)
            dy = r.height() * 0.04 * math.cos(t * 0.027)
            big = QRectF(r.center().x() - r.width() * grow / 2 + dx, r.center().y() - r.height() * grow / 2 + dy,
                         r.width() * grow, r.height() * grow)
            _cover(p, blur, big)
        else:
            _gradient(p, r, False, ((0, QColor(40, 10, 70)), (1, QColor(8, 0, 24))))
        p.fillRect(r, QColor(4, 0, 14, dim))
        side = r.height() * 0.78
        cr = QRectF(r.center().x() - side / 2, r.center().y() - side / 2, side, side)
        if book:
            p.fillRect(cr.adjusted(side * 0.02, side * 0.03, side * 0.02, side * 0.03), QColor(0, 0, 0, 150))
            self._album_art(p, cr, book, 640 if side > 400 else 400)
        p.restore()
        return cr

    def _live_art(self, p: QPainter, r: QRectF) -> None:
        book = self.p["book"] if self.p else (self.pv or {}).get("album")
        self._cover_scene(p, r, book)

    def _box_label(self) -> str:
        if self.p:
            c = self._chapter(self.p["book"])
            return ("❚❚ " if self.p["paused"] else "▶ ") + self.p["book"]["title"] + (f"  ·  {c['title']}" if c else "")
        return "▶ " + self.pv["album"]["title"]

    def _progress(self) -> float:
        if not self.p:
            return 0.0
        d = self.p["book"].get("dur") or 0
        return self._book_pos() / d if d else 0.0

    def _now_label(self, p: QPainter, rect: QRectF, unit: float) -> None:
        msg = self._box_label()
        hint = "MENU  Now Listening  ·  BACK on home  stop" if self.p else "A taste of it  ·  OK  the book"
        px = int(24 * unit)
        p.setFont(font("text", px))
        fm = QFontMetricsF(p.font())
        bw = min(rect.width() - 20 * unit, max(fm.horizontalAdvance(msg), fm.horizontalAdvance(hint)) + 40 * unit)
        box = QRectF(rect.right() - bw - 24 * unit, rect.bottom() - 110 * unit, bw, 72 * unit)
        p.fillRect(box, QColor(7, 0, 22, 205))
        p.fillRect(QRectF(box.left(), box.top(), 5 * unit, box.height()), QColor(YELLOW))
        _txt(p, msg, px, box.left() + 18 * unit, box.top() + 30 * unit, QColor("#ffffff"), max_w=bw - 30 * unit)
        _txt(p, hint, int(20 * unit), box.left() + 18 * unit, box.top() + 60 * unit, YELLOW, max_w=bw - 30 * unit)
        if self.p:
            _bar(p, QRectF(box.left(), box.bottom(), box.width(), 4 * unit), self._progress(), unit)

    # -------------------------------------------------------------- where we are
    def _book_pos(self) -> float:
        p = self.p
        if not p:
            return 0.0
        offs = p["book"].get("offsets") or [0.0]
        return (offs[p["file"]] if p["file"] < len(offs) else 0.0) + (self._pos() or p.get("start") or 0.0)

    @staticmethod
    def _chapter_at(book: dict, at: float) -> int:
        chs = book.get("chapters") or []
        i = 0
        for k, c in enumerate(chs):
            if c["start"] <= at + 0.5:
                i = k
            else:
                break
        return i

    def _chapter(self, book: dict) -> dict | None:
        chs = book.get("chapters") or []
        return chs[self._chapter_at(book, self._book_pos())] if chs else None

    # -------------------------------------------------------------- listening
    def play_book(self, book: dict, file: int | None = None, pos: float | None = None, full: bool = True) -> None:
        if file is None:
            file, pos = self.history.place(book["id"])
            pos = max(0.0, (pos or 0) - 3)          # a few seconds back, to catch the thread again
        self.pv = None
        self.q = None
        self.promo = None
        if full:
            self.mode = "play"
        self._start_file(book, file, pos or 0.0)

    def _start_file(self, book: dict, i: int, pos: float = 0.0) -> None:
        tracks = self._album_tracks(book)
        if not tracks:
            self._toast("Couldn't find this book's files")
            return
        i = max(0, min(i, len(tracks) - 1))
        t = tracks[i]
        was_mini = bool(self.p and self.p.get("mini"))
        paused = False
        self.p = {"book": book, "track": t, "file": i, "loaded": False, "paused": paused, "pos": pos, "start": pos,
                  "dur": t.get("dur") or 0.0, "mini": was_mini and self.mode != "play", "error": "",
                  "osd_until": time.monotonic() + OSD_S, "_saved": time.monotonic(), "pos_at": time.monotonic(),
                  "seek": None, "seek_n": 0, "seek_last": 0.0, "counted": True, "radio": False}
        self.win.video.set_muted(False)
        self.win._apply_volume()
        self.win.video.load(t["path"], start=pos if pos > 1 else None)
        _log.info("audiobook: %s, file %d from %.0fs", book["title"], i + 1, pos)
        self._dirty = True

    def on_restart(self) -> None:
        super().on_restart()
        self._set_speed(self._speed_pref() if self.p else 1.0)

    def _save_session(self) -> None:
        """Remember where we are in the book (called often, and on pause and when leaving)."""
        p = self.p
        if not p or not p["loaded"]:
            return
        b = p["book"]
        pos = self._pos()
        if pos is None:
            return
        self.history.update(b["id"], p["file"], pos, self._book_pos(), b.get("dur") or 0)
        self.history.save()

    def _stop_audio(self) -> None:
        self._save_session()
        self.p = None
        self.q = None
        self.seek_timer.stop()
        self._set_speed(1.0)
        try:
            self.win.video.stop()
        except Exception:
            pass

    def leave(self) -> None:
        if self.mode is None:
            return
        self._save_session()
        self.seek_timer.stop()
        self.promo = None
        self.sleep = None
        self._set_speed(1.0)
        super().leave()

    def shutdown(self) -> None:
        self._save_session()
        self._set_speed(1.0)
        super().shutdown()

    def on_ended(self, reason: str) -> None:
        if reason != "error":
            return
        if self.mode == "promo":
            return
        if self.pv and not self.p:
            self.pv = None
            return
        if self.p and not self.p["error"]:
            _log.warning("audiobook: couldn't play %s", self.p["track"]["path"])
            self.p["error"] = "Couldn't play this part of the book"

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
        if time.monotonic() - p["_saved"] > SAVE_EVERY and not p["paused"]:
            p["_saved"] = time.monotonic()
            self._save_session()
        if eof or (dur and pos is not None and pos >= dur - 0.25 and not p["paused"]):
            self._next_file()

    def _next_file(self) -> None:
        p = self.p
        b = p["book"]
        n = len(b.get("tracks") or [])
        if p["file"] + 1 < n:
            self._start_file(b, p["file"] + 1, 0.0)
            return
        self.history.set_done(b["id"], True, b.get("dur") or 0)      # the end of the book
        self._toast(f"THE END  ·  {b['title']}")
        self.p = None
        self._set_speed(1.0)
        self.win.video.stop()
        self.sleep = None
        if self.mode == "play":
            self.page = None
            self.open_album(b)
        self._build_rows()

    def _seek_to(self, at: float) -> None:
        """Go to a place in the whole book (another file if need be)."""
        p = self.p
        b = p["book"]
        at = max(0.0, min(at, (b.get("dur") or at) - 1))
        offs = b.get("offsets") or [0.0]
        i = 0
        for k, o in enumerate(offs):
            if o <= at:
                i = k
        if i == p["file"]:
            self.win.video.seek_abs(at - offs[i])
            p["pos"], p["pos_at"] = at - offs[i], time.monotonic()
        else:
            self._start_file(b, i, at - offs[i])
        self.p["osd_until"] = time.monotonic() + OSD_S

    def _seek_press(self, d: int) -> None:
        """◀ back 15 s / ▶ ahead 30 s; pressed again quickly, further each time (one jump at the end)."""
        p = self.p
        now = time.monotonic()
        p["seek_n"] = p["seek_n"] + 1 if now - p["seek_last"] < 0.8 else 1
        p["seek_last"] = now
        n = p["seek_n"]
        step = (BACK_S if d < 0 else AHEAD_S) * (1 if n < 4 else (2 if n < 8 else 4))
        base = p["seek"] if p["seek"] is not None else self._book_pos()
        p["seek"] = max(0.0, base + (step if d > 0 else -step))
        self.seek_timer.start(600)

    def _commit_seek(self) -> None:
        p = self.p
        if not p or p["seek"] is None:
            return
        target, p["seek"] = p["seek"], None
        self._seek_to(target)
        self._save_session()

    def _chapter_jump(self, d: int) -> None:
        p = self.p
        b = p["book"]
        chs = b.get("chapters") or []
        if not chs:
            return
        at = self._book_pos()
        i = self._chapter_at(b, at)
        if d < 0 and at - chs[i]["start"] > 5:
            target = chs[i]["start"]            # ▲ first goes back to the start of this chapter
        else:
            target = chs[max(0, min(len(chs) - 1, i + d))]["start"]
        self._seek_to(target)
        self._save_session()

    def _play_key(self, action: str) -> bool:
        p = self.p
        if p is None:
            self.mode = "home"
            return True
        if action == "enter":
            p["paused"] = not p["paused"]
            try:
                self.win.video.player.pause = p["paused"]
            except Exception:
                pass
            if p["paused"]:
                self._save_session()
            elif self.sleep and self.sleep.get("until") and self.sleep["until"] < time.monotonic() + FADE_S:
                self.sleep = None               # the sleep timer had paused it: carry on, timer off
                self.win._apply_volume()
        elif action in ("left", "right"):
            self._seek_press(-1 if action == "left" else 1)
        elif action in ("channel_up", "channel_down"):
            self._chapter_jump(-1 if action == "channel_up" else 1)
        elif action == "info":
            pass
        elif action == "menu":
            self._open_panel()
        else:
            return False
        p["osd_until"] = time.monotonic() + OSD_S
        return True

    # -------------------------------------------------------------- the sleep timer, the clock
    def _set_sleep(self, minutes: int) -> None:
        if minutes == 0:
            self.sleep = None
        elif minutes < 0:
            self.sleep = {"minutes": -1, "chapter": self._chapter_at(self.p["book"], self._book_pos()) if self.p else 0}
        else:
            self.sleep = {"minutes": minutes, "until": time.monotonic() + minutes * 60}
        self.win._apply_volume()

    def _sleep_left(self) -> str:
        s = self.sleep
        if not s:
            return ""
        if s.get("until"):
            return f"{max(1, int((s['until'] - time.monotonic()) / 60 + 0.99))} min"
        return "end of chapter"

    def _sleep_now(self) -> None:
        p = self.p
        self.sleep = None
        if p and not p["paused"]:
            p["paused"] = True
            try:
                self.win.video.player.pause = True
            except Exception:
                pass
            self._save_session()
        self.win._apply_volume()
        _log.info("audiobook: sleep timer paused it")

    def _tick(self) -> None:
        now = time.monotonic()
        if self.p:
            self._play_tick()
        s = self.sleep
        if s and self.p and not self.p["paused"]:
            if s.get("until"):
                if now >= s["until"]:
                    self._sleep_now()
                elif s["until"] - now < FADE_S:
                    self.win._apply_volume()
            elif self._chapter_at(self.p["book"], self._book_pos()) != s.get("chapter"):
                self._sleep_now()
        if (self.cat is not None and not self.tracks and not self._scanning and not self._loading
                and now - getattr(self, "_cat_at", 0) > 15):
            self.load_catalog()
            if self.mode == "promo":
                self._cat_at = now
        if self.pv and not self.p:
            if self.pv.get("loaded") and now - self.pv["at"] > 30:
                self._pv_stop()
        elif self.mode == "home":
            self._hover_tick()

    def _hover_tick(self) -> None:
        w = self.win
        after = self._pref("ondemand_preview_after", 3)
        if (after <= 0 or self.mode != "home" or self.pv or self.p or w.exit_menu.open
                or time.monotonic() - self._last_input < after):
            return
        e = self._entry()
        book = (e or {}).get("album")
        if book is None:
            return
        tracks = self._album_tracks(book)
        if not tracks:
            return
        if self.history.started(book["id"]):
            i, pos = self.history.place(book["id"])
            pos = max(0.0, pos - 20)
        else:
            i, pos = 0, min(240.0, (tracks[0].get("dur") or 0) * 0.15)   # past the opening credits
        i = min(i, len(tracks) - 1)
        self.pv = {"album": book, "track": tracks[i], "start": pos, "at": time.monotonic(), "loaded": False}
        self._set_speed(1.0)
        self.win._apply_volume()
        self.win.video.load(tracks[i]["path"], start=pos if pos > 1 else None)

    # -------------------------------------------------------------- MENU while listening
    def _panel_rows(self) -> list[tuple[str, str, str]]:
        sp = self._speed_pref()
        rows = [("speed", "Speed", f"{sp:g}×"),
                ("sleep", "Sleep timer", self._sleep_left() or "Off")]
        if self.p:
            b = self.p["book"]
            rows.append(("chapters", "Chapters", f"{self._chapter_at(b, self._book_pos()) + 1} of {len(b.get('chapters') or [])}"))
            rows.append(("done", "Mark finished", b["title"]))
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
        if action in ("channel_up", "channel_down"):
            pn["row"] = (pn["row"] + (1 if action == "channel_down" else -1)) % len(rows)
        elif action in ("left", "right", "enter"):
            d = -1 if action == "left" else 1
            if key == "speed":
                sp = self._speed_pref()
                i = min(range(len(SPEEDS)), key=lambda k: abs(SPEEDS[k] - sp))
                v = SPEEDS[max(0, min(len(SPEEDS) - 1, i + d))]
                self.win.settings["book_speed"] = v
                self._save_setting("book_speed", v)
                if self.p:
                    self._set_speed(v)
            elif key == "sleep":
                cur = (self.sleep or {}).get("minutes", 0)
                i = SLEEPS.index(cur) if cur in SLEEPS else 0
                self._set_sleep(SLEEPS[(i + d) % len(SLEEPS)])
            elif key == "chapters" and action == "enter" and self.p:
                b = self.p["book"]
                self.panel = None
                self.p["mini"] = True
                self.page = None
                self.open_album(b)
                self.page["focus"] = "tracks"
            elif key == "done" and action == "enter" and self.p:
                b = self.p["book"]
                self.panel = None
                self.history.set_done(b["id"], True, b.get("dur") or 0)
                self._stop_audio()
                self.page = None
                self.mode = "home"
                self._build_rows()
                self._toast(f"✓ FINISHED  ·  {b['title']}")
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

    # -------------------------------------------------------------- Now Listening
    def _paint_play(self, p: QPainter, w: int, h: int) -> None:
        unit = h / 1080
        pl = self.p
        full = QRectF(0, 0, w, h)
        if pl is None:
            p.fillRect(full, BG)
            return
        b = pl["book"]
        # the blurred cover fills the screen; the cover itself sits on the left
        p.save()
        blur = self._blurred(b.get("art", ""))
        t = time.monotonic()
        if blur is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            g = 1.15 + 0.04 * (1 + math.sin(t * 0.04))
            big = QRectF(w / 2 - w * g / 2 + w * 0.03 * math.sin(t * 0.023), h / 2 - h * g / 2 + h * 0.03 * math.cos(t * 0.019),
                         w * g, h * g)
            _cover(p, blur, big)
        else:
            _gradient(p, full, False, ((0, QColor(40, 10, 70)), (1, QColor(8, 0, 24))))
        p.restore()
        p.fillRect(full, QColor(4, 0, 14, 160))
        _gradient(p, QRectF(0, 0, w * 0.6, h), True, ((0, QColor(4, 0, 14, 90)), (1, QColor(4, 0, 14, 0))))
        side = h * 0.62
        cr = QRectF(w * 0.07, (h - side) / 2 - 20 * unit, side, side)
        p.fillRect(cr.adjusted(14 * unit, 18 * unit, 14 * unit, 18 * unit), QColor(0, 0, 0, 160))
        self._album_art(p, cr, b, 800 if h > 900 else 640)
        draw_neon(p, self.TITLE, "numbers", int(46 * unit), self.TITLE_COLOR, 56 * unit, 30 * unit)
        clock = time.strftime("%-I:%M %p")
        p.setFont(font("text", int(34 * unit)))
        cw = QFontMetricsF(p.font()).horizontalAdvance(clock)
        _txt(p, clock, int(34 * unit), w - 60 * unit - cw, 74 * unit, YELLOW)
        x = cr.right() + 70 * unit
        max_w = w - x - 90 * unit
        y = cr.top() + 10 * unit
        px = _fit(b["title"], "text", int(72 * unit), max_w)
        lines = _wrap(b["title"], px, max_w, 2)
        for ln in lines:
            _chrome_text(p, ln, px, x, y + px * 0.95)
            y += px * 1.15
        y += 10 * unit
        _txt(p, b.get("artist", ""), int(38 * unit), x, y + 34 * unit, CYAN, max_w=max_w)
        y += 56 * unit
        if b.get("narrator"):
            _txt(p, f"Read by {b['narrator']}", int(28 * unit), x, y + 28 * unit, DIM, max_w=max_w)
            y += 46 * unit
        # chapter
        chs = b.get("chapters") or []
        at = pl["seek"] if pl.get("seek") is not None else self._book_pos()
        ci = self._chapter_at(b, at)
        c = chs[ci] if chs else None
        y = max(y + 40 * unit, cr.top() + side * 0.5)
        if c:
            nxt = chs[ci + 1]["start"] if ci + 1 < len(chs) else (b.get("dur") or c["start"])
            cdur = max(1.0, nxt - c["start"])
            _txt(p, f"CHAPTER {ci + 1} OF {len(chs)}", int(24 * unit), x, y, YELLOW)
            _txt(p, c["title"], int(36 * unit), x, y + 46 * unit, QColor("#ffffff"), max_w=max_w)
            by = y + 80 * unit
            _bar(p, QRectF(x, by, max_w, 8 * unit), (at - c["start"]) / cdur, unit)
            _txt(p, _hms(at - c["start"]), int(24 * unit), x, by + 38 * unit, DIM)
            rem = "-" + _hms(cdur - (at - c["start"]))
            p.setFont(font("text", int(24 * unit)))
            rw = QFontMetricsF(p.font()).horizontalAdvance(rem)
            _txt(p, rem, int(24 * unit), x + max_w - rw, by + 38 * unit, DIM)
            y = by + 70 * unit
        dur = b.get("dur") or 0
        if dur:
            sp = self._speed_pref()
            left = (dur - at) / sp
            _txt(p, f"{booklib.length(left)} left in the book" + (f" at {sp:g}×" if sp != 1 else "")
                 + f"  ·  {int(100 * at / dur)}%", int(28 * unit), x, y + 20 * unit, CYAN, max_w=max_w)
            _bar(p, QRectF(x, y + 40 * unit, max_w, 4 * unit), at / dur, unit)
            y += 70 * unit
        badges = []
        if pl["paused"]:
            badges.append("❚❚ PAUSED")
        if pl.get("seek") is not None:
            badges.append(f"→ {_hms(pl['seek'])}")
        sp = self._speed_pref()
        if sp != 1:
            badges.append(f"{sp:g}×")
        if self.sleep:
            badges.append(f"☾ SLEEP  {self._sleep_left()}")
        bx = x
        for bd in badges:
            p.setFont(font("text", int(24 * unit)))
            bw = QFontMetricsF(p.font()).horizontalAdvance(bd) + 34 * unit
            r = QRectF(bx, y + 10 * unit, bw, 42 * unit)
            p.fillRect(r, QColor(PINK) if bd.startswith("❚❚") else QColor(20, 4, 46, 210))
            p.setPen(QColor("#ffffff"))
            p.drawText(r, Qt.AlignCenter, bd)
            bx += bw + 12 * unit
        if pl.get("error"):
            draw_neon(p, pl["error"], "text", int(36 * unit), PINK, w / 2, h - 140 * unit, "cm")
        _txt(p, f"OK pause    ◀ back {BACK_S} s    ▶ ahead {AHEAD_S} s    ▲▼ chapters    MENU speed, sleep timer    "
                "BACK browse", int(24 * unit), 80 * unit, h - 40 * unit, DIM)
        self._dirty = True

    # -------------------------------------------------------------- the Audiobooks channel
    # A launch page (owner's design, 29 Nov): "Open Audiobooks On Demand?" and the last 6 books listened to.
    # OK opens Audiobooks On Demand; ◀▶ picks one of the books, and OK then carries straight on with it.
    def start_promo(self) -> None:
        self._enter(quiet=False)
        self.mode = "promo"
        self.p = None
        self.pv = None
        self.page = None
        self._set_speed(1.0)
        self.promo = {"books": [], "sel": -1, "label": "", "t0": time.monotonic()}

        def go():
            if self.mode != "promo":
                return
            self.history = self.lib.History()
            recent = [self.albums[b] for b in self.history.recent() if b in self.albums][:6]
            if recent:
                self.promo.update(books=recent, label="YOUR LAST BOOKS")
            else:
                new = sorted(self.albums.values(), key=lambda b: -(b.get("added") or 0))[:6]
                self.promo.update(books=new, label="NEWEST BOOKS")
            self._launch_music()
        if self.cat is None:
            self.load_catalog(then=go)
        else:
            go()

    def _launch_music(self) -> None:
        """The quiet browsing music from On Demand (Settings → On Demand → Browsing music), under the page."""
        from .. import assets_gen

        playlist = [str(x) for x in assets_gen.guide_playlist()] if self._pref("ondemand_music_volume", 14) > 0 else []
        if not playlist:
            self.win.video.stop()
            return
        self.win._apply_volume()
        self.win.video.load_playlist(playlist, shuffle=True)
        self.win.video.set_muted(False)

    def promo_move(self, d: int) -> None:
        """◀▶ on the channel: the "open" button (-1) or one of the books."""
        pr = self.promo
        if not pr:
            return
        pr["sel"] = max(-1, min(len(pr["books"]) - 1, pr["sel"] + d))
        self._dirty = True

    def promo_selected(self) -> dict | None:
        pr = self.promo
        if not pr or pr["sel"] < 0 or pr["sel"] >= len(pr["books"]):
            return None
        return pr["books"][pr["sel"]]

    def open_from_promo(self) -> None:
        """OK on the Audiobooks channel: Audiobooks On Demand (or straight back into the book picked)."""
        b = self.promo_selected()
        self.promo = None
        self.open_home()
        if b is not None:
            self.play_book(self.albums.get(b["id"], b))

    def _paint_promo(self, p: QPainter, w: int, h: int) -> None:
        unit = h / 1080
        full = QRectF(0, 0, w, h)
        pr = self.promo or {"books": [], "sel": -1, "label": ""}
        books = pr["books"]
        sel = pr["sel"]
        focus = books[sel] if 0 <= sel < len(books) else (books[0] if books else None)
        blur = self._blurred((focus or {}).get("art", ""))
        if blur is not None:
            p.save()
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            t = time.monotonic()
            g = 1.2 + 0.05 * math.sin(t * 0.05)
            _cover(p, blur, QRectF(w / 2 - w * g / 2 + w * 0.03 * math.sin(t * 0.021),
                                   h / 2 - h * g / 2 + h * 0.03 * math.cos(t * 0.017), w * g, h * g))
            p.restore()
        else:
            _gradient(p, full, False, ((0, QColor(40, 10, 70)), (1, QColor(8, 0, 24))))
        p.fillRect(full, QColor(4, 0, 14, 185))
        draw_neon(p, self.TITLE, "numbers", int(54 * unit), self.TITLE_COLOR, 56 * unit, 30 * unit)
        clock = time.strftime("%-I:%M %p")
        p.setFont(font("text", int(36 * unit)))
        cw = QFontMetricsF(p.font()).horizontalAdvance(clock)
        _txt(p, clock, int(36 * unit), w - 60 * unit - cw, 74 * unit, YELLOW)
        if self.cat is not None and not self.albums:
            msg = self.note or "No audiobooks yet."
            if self._scanning:
                msg = getattr(self, "scan_note", "Reading your audiobook folders…")
            draw_neon(p, msg, "text", int(36 * unit), PINK, w / 2, h * 0.5, "cm")
            self._dirty = True
            return
        # the question
        q = "Open Audiobooks On Demand?"
        px = _fit(q, "text", int(80 * unit), w * 0.8)
        p.setFont(font("text", px))
        qw = QFontMetricsF(p.font()).horizontalAdvance(q)
        _chrome_text(p, q, px, (w - qw) / 2, 230 * unit)
        msg = "OK  Open Audiobooks"
        p.setFont(font("text", int(36 * unit)))
        mw = QFontMetricsF(p.font()).horizontalAdvance(msg) + 80 * unit
        box = QRectF((w - mw) / 2, 290 * unit, mw, 78 * unit)
        path = QPainterPath()
        path.addRoundedRect(box, 39 * unit, 39 * unit)
        on = sel < 0
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 3) if on else 0
        p.fillPath(path, QColor(255, 43, 214, int(150 + 80 * pulse)) if on else QColor(20, 4, 46, 200))
        p.setPen(QPen(QColor(255, 255, 255, 220) if on else QColor(0, 240, 255, 150), (3 if on else 1.5) * unit))
        p.drawPath(path)
        p.setPen(QColor("#ffffff"))
        p.drawText(box, Qt.AlignCenter, msg)
        # the last six books
        if books:
            n = len(books)
            ts = min(250 * unit, (w - 160 * unit - 40 * unit * (n - 1)) / max(n, 6))
            gap = 40 * unit
            total = n * ts + (n - 1) * gap
            x0 = (w - total) / 2
            y0 = 470 * unit
            p.setFont(font("text", int(30 * unit)))
            lw = QFontMetricsF(p.font()).horizontalAdvance(pr["label"])
            _txt(p, pr["label"], int(30 * unit), (w - lw) / 2, y0 - 26 * unit, DIM)
            for i, b in enumerate(books):
                r = QRectF(x0 + i * (ts + gap), y0, ts, ts)
                if i != sel:
                    self._tile(p, r, {"album": b}, False, unit)
                _txt(p, b["title"], int(22 * unit), r.left(), r.bottom() + (36 if i == sel else 30) * unit,
                     QColor("#ffffff") if i == sel else DIM, max_w=ts)
                left = self._left(b) if self.history.started(b["id"]) else ("✓ Finished" if self.history.done(b["id"]) else "")
                if left:
                    _txt(p, left, int(19 * unit), r.left(), r.bottom() + (62 if i == sel else 56) * unit,
                         CYAN if i == sel else QColor(120, 110, 180), max_w=ts)
            if 0 <= sel < n:
                r = QRectF(x0 + sel * (ts + gap), y0, ts, ts)
                self._tile(p, r, {"album": books[sel]}, True, unit)
        if 0 <= sel < len(books):
            b = books[sel]
            verb = "carry on with" if self.history.started(b["id"]) else "listen to"
            hint = f"OK  {verb} “{b['title']}”    ◀▶ choose    ▲▼ channels"
        else:
            hint = "OK  open Audiobooks On Demand    ◀▶ pick one of your books    ▲▼ channels"
        p.setFont(font("text", int(28 * unit)))
        hw = QFontMetricsF(p.font()).horizontalAdvance(hint)
        _txt(p, hint, int(28 * unit), max(60 * unit, (w - hw) / 2), h - 50 * unit, YELLOW, max_w=w - 120 * unit)
        self._dirty = True

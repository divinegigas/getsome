"""Side panels over live cable channels (owner's idea, 8 Dec): Left opens what's on now (episode,
synopsis, this episode's cast, the file's picture and sound: 480i, 720p...), Right opens the channel's
schedule for the next 24 hours. The opposite arrow (or BACK) goes back to plain TV.

Both are see-through panels down one side, so the programme keeps playing beside them. Data is read
in a background thread (on a cable box it comes from the head-end) and the panel says "Looking…" until
then. Painted by OverlayRenderer; keys come from TVWindow._handle.
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QFontMetricsF, QLinearGradient, QPainter, QPainterPath, QPen

from ..brand import QColor
from .overlays import CYAN, PINK, YELLOW, _chrome_text, font

_log = logging.getLogger("getsome.sidepanel")
HOURS = 24


def _wrap(fm: QFontMetricsF, text: str, width: float, max_lines: int) -> list[str]:
    """Word-wrap into at most max_lines lines; the last one ends in "…" when text is left over."""
    words, lines, cur = text.split(), [], ""
    for i, wd in enumerate(words):
        test = f"{cur} {wd}".strip()
        if fm.horizontalAdvance(test) <= width or not cur:
            cur = test
            continue
        lines.append(cur)
        cur = wd
        if len(lines) == max_lines:
            last = lines[-1]
            lines[-1] = fm.elidedText(last + " " + " ".join(words[i:]), Qt.ElideRight, width)
            return lines
    if cur:
        lines.append(cur)
    return lines


def _date_text(iso: str) -> str:
    try:
        d = dt.date.fromisoformat(iso[:10])
        return d.strftime("%-d %B %Y")
    except ValueError:
        return iso


class SidePanel:
    def __init__(self, request_update=None):
        self.mode: str | None = None          # None, "info" or "schedule"
        self.channel = None                   # fs42.Channel the panel is about
        self.locked = False                   # restricted channel: say nothing about what's on
        self.prog = None                      # the programme on now
        self.details: dict | None = None      # programme_info.details(), None while looking
        self.rows: list | None = None         # schedule: [(Programme, (code, title))], None while looking
        self.scroll = 0
        self._token = 0
        self._opened = 0.0
        self.request_update = request_update or (lambda: None)

    # ---------------------------------------------------------------- state
    def open(self, mode: str, channel, locked: bool = False) -> None:
        self.mode, self.channel, self.locked = mode, channel, locked
        self.prog, self.details, self.rows, self.scroll = None, None, None, 0
        self._token += 1
        self._opened = time.monotonic()
        token = self._token
        threading.Thread(target=self._load, args=(token, mode, channel.name), name="sidepanel", daemon=True).start()

    def close(self) -> None:
        self.mode = None
        self._token += 1

    def animating(self) -> bool:
        return self.mode is not None

    def _load(self, token: int, mode: str, name: str) -> None:
        from .. import fs42, programme_info

        now = dt.datetime.now()
        try:
            if mode == "info":
                cur, _ = fs42.now_and_next(name, now)
                details = {}
                if cur and cur.path and not cur.off_air:
                    details = programme_info.details(cur.path) or {}
                if token == self._token:
                    self.prog, self.details = cur, details
            else:
                rows = []
                for p in fs42.programmes(name, now, now + dt.timedelta(hours=HOURS), 150):
                    ep = p.episode() if p.path and not p.off_air else ("", "")
                    if rows and p.off_air and rows[-1][0].off_air:
                        continue                  # one "Off Air" line for a whole night of filler
                    rows.append((p, ep))
                if token == self._token:
                    self.rows = rows
        except Exception as e:                    # never take TV mode down over a panel
            _log.warning("side panel: %s", e)
            if token == self._token:
                self.details = self.details if self.details is not None else {}
                self.rows = self.rows if self.rows is not None else []
        self.request_update()

    def key(self, action: str | None) -> str | None:
        """A key while open. Returns "close", "tune+" / "tune-" (change channel, keep the panel), or None."""
        if action == "back" or action == "quit":
            return "close"
        if action == "left":
            return "close" if self.mode == "schedule" else None
        if action == "right":
            return "close" if self.mode == "info" else None
        if action in ("channel_up", "channel_down"):
            if self.mode == "schedule" and self.rows:
                self.scroll = max(0, min(len(self.rows) - 1, self.scroll + (1 if action == "channel_down" else -1)))
                return None
            return "tune+" if action == "channel_up" else "tune-"
        if action == "enter":
            return "close"
        return None

    # ---------------------------------------------------------------- drawing
    def paint(self, p: QPainter, w: int, h: int) -> None:
        if self.mode is None or self.channel is None:
            return
        unit = h / 1080.0
        k = min(1.0, (time.monotonic() - self._opened) / 0.18)         # quick slide in
        k = 1 - (1 - k) ** 3
        pw = min(w * 0.46, 860 * unit)
        left = self.mode == "info"
        x0 = (-pw * (1 - k)) if left else (w - pw * k)
        p.save()
        # the panel: see-through, fading out towards the picture
        g = QLinearGradient(x0, 0, x0 + pw, 0)
        dark, clear = QColor(10, 2, 30, 205), QColor(14, 4, 40, 130)
        g.setColorAt(0.0, dark if left else clear)
        g.setColorAt(1.0, clear if left else dark)
        p.fillRect(QRectF(x0, 0, pw, h), g)
        edge = x0 + pw if left else x0
        p.fillRect(QRectF(edge - (3 * unit if left else 0), 0, 3 * unit, h), QColor(CYAN))
        p.fillRect(QRectF(edge - (9 * unit if left else -3 * unit), h * 0.08, 6 * unit, h * 0.22), QColor(PINK))
        pad = 56 * unit
        x, right = x0 + pad, x0 + pw - pad
        y = 64 * unit
        # header: channel and clock
        f_small = font("text", int(30 * unit))
        fm_s = QFontMetricsF(f_small)
        p.setFont(f_small)
        p.setPen(QColor(CYAN))
        p.drawText(QPointF(x, y + fm_s.ascent()), f"▶ {self.channel.number}  {self.channel.name}".upper())
        clock = time.strftime("%-I:%M %p")
        p.setPen(QColor(YELLOW))
        p.drawText(QPointF(right - fm_s.horizontalAdvance(clock), y + fm_s.ascent()), clock)
        y += fm_s.height() + 26 * unit
        if left:
            self._paint_info(p, x, right, y, h, unit)
        else:
            self._paint_schedule(p, x, right, y, h, unit)
        # footer hint
        hint = "◀  BACK TO TV" if not left else "BACK TO TV  ▶"
        if not left and self.rows:
            hint = "▲ ▼ SCROLL     " + hint
        p.setFont(font("text", int(26 * unit)))
        p.setPen(QColor(150, 140, 210))
        fm = QFontMetricsF(p.font())
        hx = x if not left else right - fm.horizontalAdvance(hint)
        p.drawText(QPointF(hx, h - 40 * unit), hint)
        p.restore()

    def _paint_info(self, p: QPainter, x: float, right: float, y: float, h: int, unit: float) -> None:
        width = right - x
        bottom = h - 90 * unit
        f_body = font("text", int(30 * unit))
        fm_b = QFontMetricsF(f_body)
        if self.locked:
            _chrome_text(p, "Restricted channel", int(58 * unit), x, y + 58 * unit)
            p.setFont(f_body)
            p.setPen(QColor(255, 255, 255, 220))
            p.drawText(QPointF(x, y + 120 * unit), "Enter the PIN to see what's on.")
            return
        if self.details is None:
            p.setFont(f_body)
            p.setPen(QColor(255, 255, 255, 200))
            p.drawText(QPointF(x, y + fm_b.ascent()), "Looking…")
            return
        d, prog = self.details, self.prog
        if prog is None or prog.off_air:
            _chrome_text(p, "Off Air", int(64 * unit), x, y + 64 * unit)
            return
        show = d.get("show") or prog.title
        title_px = 60 if QFontMetricsF(font("text", int(60 * unit))).horizontalAdvance(show) <= width else 46
        fm_t = QFontMetricsF(font("text", int(title_px * unit)))
        show = fm_t.elidedText(show, Qt.ElideRight, width)
        _chrome_text(p, show, int(title_px * unit), x, y + fm_t.ascent())
        y += fm_t.height() + 8 * unit
        # episode line
        if d.get("kind") != "movie":
            ep = "  ·  ".join(v for v in (d.get("code", ""), d.get("title", "") if d.get("title") != show else "") if v)
        else:
            ep = d.get("tagline", "")
        if ep:
            f_ep = font("text", int(38 * unit))
            fm_e = QFontMetricsF(f_ep)
            p.setFont(f_ep)
            p.setPen(QColor(255, 255, 255, 240))
            for line in _wrap(fm_e, ep, width, 2):
                p.drawText(QPointF(x, y + fm_e.ascent()), line)
                y += fm_e.height()
            y += 6 * unit
        # facts line
        facts = []
        if d.get("aired"):
            facts.append("Aired " + _date_text(d["aired"]))
        elif d.get("year"):
            facts.append(str(d["year"]))
        if d.get("runtime"):
            hh, mm = divmod(int(d["runtime"]), 60)
            facts.append(f"{hh}h {mm:02d}m" if hh else f"{mm} min")
        if d.get("rating"):
            facts.append(str(d["rating"]))
        if d.get("genres"):
            facts.append(" / ".join(d["genres"][:2]))
        p.setFont(f_body)
        if facts:
            p.setPen(QColor(YELLOW))
            p.drawText(QPointF(x, y + fm_b.ascent()), fm_b.elidedText("  ·  ".join(facts), Qt.ElideRight, width))
            y += fm_b.height() + 10 * unit
        # time bar: how far into the programme we are
        now = dt.datetime.now()
        span = max(1.0, (prog.end - prog.start).total_seconds())
        frac = min(1.0, max(0.0, (now - prog.start).total_seconds() / span))
        times = f"{prog.start.strftime('%-I:%M')} – {prog.end.strftime('%-I:%M %p')}"
        tw = fm_b.horizontalAdvance(times)
        bar = QRectF(x, y + fm_b.ascent() / 2 - 4 * unit, width - tw - 24 * unit, 8 * unit)
        p.fillRect(bar, QColor(255, 255, 255, 50))
        p.fillRect(QRectF(bar.left(), bar.top(), bar.width() * frac, bar.height()), QColor(PINK))
        p.setPen(QColor(200, 190, 240))
        p.drawText(QPointF(right - tw, y + fm_b.ascent()), times)
        y += fm_b.height() + 22 * unit
        # the file's picture and sound go at the bottom; work out how much room they need first
        tech = d.get("tech") or {}
        tech_h = (150 if tech else 0) * unit
        # synopsis
        plot = d.get("plot") or d.get("show_plot", "")
        if plot:
            room = int((bottom - tech_h - y - 200 * unit) / fm_b.height())
            p.setPen(QColor(255, 255, 255, 225))
            for line in _wrap(fm_b, plot, width, max(2, min(9, room))):
                p.drawText(QPointF(x, y + fm_b.ascent()), line)
                y += fm_b.height()
            y += 18 * unit
        # people
        f_lab = font("text", int(24 * unit))
        fm_l = QFontMetricsF(f_lab)
        for label, value in (("DIRECTED BY", d.get("director", "")), ("WRITTEN BY", d.get("writers", ""))):
            if value and y < bottom - tech_h - 60 * unit:
                p.setFont(f_lab)
                p.setPen(QColor(CYAN))
                p.drawText(QPointF(x, y + fm_b.ascent()), label)
                p.setFont(f_body)
                p.setPen(QColor(255, 255, 255, 220))
                lx = x + fm_l.horizontalAdvance("DIRECTED BY") + 22 * unit
                p.drawText(QPointF(lx, y + fm_b.ascent()), fm_b.elidedText(value, Qt.ElideRight, right - lx))
                y += fm_b.height() + 4 * unit
        cast = d.get("cast") or []
        if cast and y < bottom - tech_h - 90 * unit:
            y += 10 * unit
            p.setFont(f_lab)
            p.setPen(QColor(CYAN))
            p.drawText(QPointF(x, y + fm_l.ascent()), d.get("cast_label", "CAST"))
            y += fm_l.height() + 6 * unit
            col_w = (width - 24 * unit) / 2
            rows = int((bottom - tech_h - 20 * unit - y) / fm_b.height())
            shown = cast[:max(0, rows) * 2]
            f_role = font("text", int(24 * unit))
            fm_r = QFontMetricsF(f_role)
            for i, c in enumerate(shown):
                cx = x + (i % 2) * (col_w + 24 * unit)
                cy = y + (i // 2) * fm_b.height()
                name = fm_b.elidedText(c.get("name", ""), Qt.ElideRight, col_w)
                p.setFont(f_body)
                p.setPen(QColor(255, 255, 255, 235))
                p.drawText(QPointF(cx, cy + fm_b.ascent()), name)
                role = c.get("role", "")
                nw = fm_b.horizontalAdvance(name)
                if role and nw + 40 * unit < col_w:
                    p.setFont(f_role)
                    p.setPen(QColor(170, 160, 220))
                    p.drawText(QPointF(cx + nw + 12 * unit, cy + fm_b.ascent()),
                               fm_r.elidedText(role, Qt.ElideRight, col_w - nw - 12 * unit))
        if tech:
            self._paint_tech(p, tech, x, right, bottom - tech_h + 20 * unit, unit)

    def _paint_tech(self, p: QPainter, t: dict, x: float, right: float, y: float, unit: float) -> None:
        width = right - x
        p.fillRect(QRectF(x, y, width, 2 * unit), QColor(0, 240, 255, 120))
        y += 20 * unit
        # the big badge: 480i / 720p / 1080p
        badge = t.get("res", "")
        bx = x
        if badge:
            f_badge = font("numbers", int(54 * unit))
            fm = QFontMetricsF(f_badge)
            bw = fm.horizontalAdvance(badge) + 36 * unit
            box = QRectF(x, y, bw, 96 * unit)
            path = QPainterPath()
            path.addRoundedRect(box, 10 * unit, 10 * unit)
            p.fillPath(path, QColor(255, 43, 214, 60))
            p.setPen(QPen(QColor(PINK), 2 * unit))
            p.drawPath(path)
            p.setFont(f_badge)
            p.setPen(QColor("#ffffff"))
            p.drawText(box, Qt.AlignCenter, badge)
            bx = x + bw + 24 * unit
        f = font("text", int(27 * unit))
        fm = QFontMetricsF(f)
        p.setFont(f)
        pic = "  ·  ".join(v for v in (t.get("quality", ""), t.get("size", ""), t.get("aspect", ""),
                                       t.get("codec", ""), f"{t['fps']} fps" if t.get("fps") else "",
                                       t.get("hdr", "")) if v)
        extra = []
        if t.get("container"):
            extra.append(t["container"])
        if t.get("mb"):
            extra.append(f"{t['mb'] / 1024:.1f} GB" if t["mb"] >= 1024 else f"{t['mb']} MB")
        if t.get("kbps"):
            extra.append(f"{t['kbps'] / 1000:.1f} Mb/s")
        if t.get("audio_tracks"):
            extra.append(f"{t['audio_tracks']} audio tracks")
        if t.get("subs"):
            extra.append(f"{t['subs']} subtitle track{'s' if t['subs'] != 1 else ''}")
        lines = [(QColor(255, 255, 255, 235), pic), (QColor(200, 190, 240), t.get("audio", "")),
                 (QColor(150, 140, 210), "  ·  ".join(extra))]
        yy = y + fm.ascent()
        for col, text in lines:
            if text:
                p.setPen(col)
                p.drawText(QPointF(bx, yy), fm.elidedText(text, Qt.ElideRight, right - bx))
                yy += fm.height()

    def _paint_schedule(self, p: QPainter, x: float, right: float, y: float, h: int, unit: float) -> None:
        width = right - x
        _chrome_text(p, f"Next {HOURS} hours", int(54 * unit), x, y + 54 * unit)
        y += 86 * unit
        f_time, f_title, f_ep = font("text", int(30 * unit)), font("text", int(34 * unit)), font("text", int(26 * unit))
        fm_t, fm_title, fm_e = QFontMetricsF(f_time), QFontMetricsF(f_title), QFontMetricsF(f_ep)
        if self.rows is None:
            p.setFont(f_title)
            p.setPen(QColor(255, 255, 255, 200))
            p.drawText(QPointF(x, y + fm_title.ascent()), "Looking…")
            return
        if self.locked or not self.rows:
            p.setFont(f_title)
            p.setPen(QColor(255, 255, 255, 200))
            p.drawText(QPointF(x, y + fm_title.ascent()),
                       "Restricted channel" if self.locked else "Nothing scheduled")
            return
        bottom = h - 90 * unit
        time_w = fm_t.horizontalAdvance("12:00 PM") + 28 * unit
        now = dt.datetime.now()
        day = now.date()
        p.save()
        p.setClipRect(QRectF(x - 20 * unit, y - 4 * unit, width + 40 * unit, bottom - y))
        for i, (prog, (code, ep_title)) in enumerate(self.rows[self.scroll:]):
            if prog.start.date() != day and prog.start > now:
                day = prog.start.date()
                label = "TOMORROW" if day == now.date() + dt.timedelta(days=1) else day.strftime("%A").upper()
                p.setFont(f_ep)
                p.setPen(QColor(PINK))
                p.drawText(QPointF(x, y + fm_e.ascent() + 6 * unit), f"— {label} —")
                y += fm_e.height() + 14 * unit
            two = bool(code or ep_title) and not prog.off_air
            row_h = fm_title.height() + (fm_e.height() if two else 0) + 18 * unit
            if y + row_h > bottom:
                break
            on_now = prog.start <= now < prog.end
            if on_now:
                p.fillRect(QRectF(x - 16 * unit, y - 4 * unit, width + 32 * unit, row_h - 6 * unit),
                           QColor(255, 43, 214, 55))
                p.fillRect(QRectF(x - 16 * unit, y - 4 * unit, 5 * unit, row_h - 6 * unit), QColor(PINK))
            p.setFont(f_time)
            p.setPen(QColor(YELLOW) if on_now else QColor(CYAN))
            label = "NOW" if on_now else prog.start.strftime("%-I:%M %p")
            p.drawText(QPointF(x, y + fm_title.ascent()), label)
            p.setFont(f_title)
            p.setPen(QColor(150, 140, 210) if prog.off_air else QColor("#ffffff"))
            title = "Off Air" if prog.off_air else prog.title
            p.drawText(QPointF(x + time_w, y + fm_title.ascent()),
                       fm_title.elidedText(title, Qt.ElideRight, width - time_w))
            if two:
                p.setFont(f_ep)
                p.setPen(QColor(200, 190, 240))
                text = "  ·  ".join(v for v in (code, ep_title) if v)
                p.drawText(QPointF(x + time_w, y + fm_title.height() + fm_e.ascent()),
                           fm_e.elidedText(text, Qt.ElideRight, width - time_w))
            y += row_h
        p.restore()

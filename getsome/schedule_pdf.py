"""A channel's schedule for a day, as a PDF to read or print (setup window → "Print schedule…").

Reads the built FS42 schedules through fs42.programmes (nothing is changed) and draws them with Qt's QPdfWriter, so
no extra library is needed. One or more channels per file, each starting on a new page.
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass
from pathlib import Path

from . import fs42, paths

_log = logging.getLogger("getsome.schedule_pdf")


@dataclass
class Row:
    start: dt.datetime
    end: dt.datetime
    title: str
    detail: str = ""            # "S02E05  ·  Episode title", or a film's year / rating / length
    off_air: bool = False


@dataclass
class Listing:
    number: int
    name: str
    rows: list[Row]
    scheduled_until: dt.datetime | None     # the schedule stops before the day ends (not built that far yet)


def day_bounds(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    t0 = dt.datetime.combine(day, dt.time(0))
    return t0, t0 + dt.timedelta(days=1)


def listing(number: int, name: str, day: dt.date) -> Listing:
    """Everything on `name` from midnight to midnight; programmes running across midnight are included."""
    t0, t1 = day_bounds(day)
    rows: list[Row] = []
    try:
        progs = fs42.programmes(name, t0, t1, limit=2000)
    except Exception as e:                       # not built, or the schedule can't be read
        _log.warning("schedule of %s: %s", name, e)
        progs = []
    for p in progs:
        if p.off_air:
            if rows and rows[-1].off_air:        # one line for a whole stretch off the air
                rows[-1].end = p.end
                continue
            rows.append(Row(p.start, p.end, "Off the air", off_air=True))
            continue
        code, ep = p.episode()
        detail = "  ·  ".join(x for x in (code, ep) if x)
        if rows and not rows[-1].off_air and rows[-1].title == p.title and rows[-1].detail == detail:
            rows[-1].end = p.end                 # a film or long episode over several slots
            continue
        rows.append(Row(p.start, p.end, p.title or "Programme", detail))
    end = None
    try:
        end = fs42.schedule_end(name)
    except Exception:
        pass
    return Listing(number, name, rows, end if end is not None and end < t1 else None)


def _clock(t: dt.datetime) -> str:
    return t.strftime("%-I:%M %p")


def default_name(day: dt.date, listings: list[Listing]) -> str:
    who = (f"Channel {listings[0].number} {listings[0].name}" if len(listings) == 1 else "All channels")
    safe = "".join(c for c in who if c.isalnum() or c in " -_").strip()
    return f"{safe} schedule {day.isoformat()}.pdf"


def write(path: Path, day: dt.date, listings: list[Listing]) -> None:
    """Draw the listings into a PDF at `path` (US Letter; one channel per page or more)."""
    from PySide6.QtCore import QMarginsF, QPointF, QRectF, Qt
    from PySide6.QtGui import QFont, QFontMetricsF, QPageLayout, QPageSize, QPainter, QPdfWriter

    from .brand import QColor
    from .tv import overlays

    overlays.load_fonts()
    w = QPdfWriter(str(path))
    w.setTitle(f"{paths.APP_NAME}: schedule for {day.strftime('%A %-d %B %Y')}")
    w.setCreator(paths.APP_NAME)
    w.setResolution(72)                          # 1 unit = 1 point
    w.setPageLayout(QPageLayout(QPageSize(QPageSize.Letter), QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    W, H = 612.0, 792.0
    M = 42.0                                     # side margins
    pink, cyan, ink, grey = QColor(255, 43, 214), QColor(0, 150, 170), QColor(25, 20, 45), QColor(110, 105, 125)
    night = QColor(18, 8, 40)

    def fnt(kind: str, pt: float, bold: bool = False) -> QFont:
        f = overlays.font(kind, 10)
        f.setPointSizeF(pt)
        f.setBold(bold)
        return f

    p = QPainter(w)
    p.setRenderHint(QPainter.Antialiasing)
    page = [0]

    def header(lst: Listing, cont: bool) -> float:
        p.fillRect(QRectF(0, 0, W, 86), night)
        p.fillRect(QRectF(0, 86, W, 3), pink)
        p.fillRect(QRectF(0, 89, W, 1.5), cyan)
        p.setFont(fnt("numbers", 30))
        p.setPen(pink)
        num = str(lst.number)
        p.drawText(QRectF(M, 10, 140, 70), Qt.AlignLeft | Qt.AlignVCenter, num)
        nx = M + QFontMetricsF(p.font()).horizontalAdvance(num) + 16
        p.setFont(fnt("text", 22, True))
        p.setPen(QColor(255, 255, 255))
        p.drawText(QPointF(nx, 44), lst.name.upper())
        p.setFont(fnt("text", 11))
        p.setPen(QColor(0, 240, 255))
        p.drawText(QPointF(nx, 66), day.strftime("%A %-d %B %Y") + ("  ·  continued" if cont else ""))
        p.setFont(fnt("text", 9))
        p.setPen(QColor(200, 190, 230))
        p.drawText(QRectF(W - M - 200, 14, 200, 20), Qt.AlignRight | Qt.AlignVCenter, paths.APP_NAME.upper())
        return 112.0

    def footer() -> None:
        page[0] += 1
        p.setFont(fnt("text", 8))
        p.setPen(grey)
        p.drawText(QRectF(M, H - 30, W - 2 * M, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   f"Printed {dt.datetime.now().strftime('%-d %b %Y, %-I:%M %p')} from {paths.APP_NAME}")
        p.drawText(QRectF(M, H - 30, W - 2 * M, 14), Qt.AlignRight | Qt.AlignVCenter, f"Page {page[0]}")

    tcol = 92.0                                  # width of the time column
    tw = W - 2 * M - tcol
    first = True
    for lst in listings:
        if not first:
            footer()
            w.newPage()
        first = False
        y = header(lst, False)
        if not lst.rows:
            p.setFont(fnt("text", 13))
            p.setPen(ink)
            p.drawText(QRectF(M, y, W - 2 * M, 60), Qt.AlignLeft | Qt.TextWordWrap,
                       "Nothing is scheduled on this day. If the channel was changed or is new, build it "
                       "(“Build all changed”) and try again.")
            continue
        title_f, det_f = fnt("text", 11.5, True), fnt("text", 10)
        fm_t, fm_d = QFontMetricsF(title_f), QFontMetricsF(det_f)
        lcol = 56.0                              # the length, at the right
        rh = fm_t.height() + 9
        for i, r in enumerate(lst.rows):
            if y + rh > H - 48:                  # next page
                footer()
                w.newPage()
                y = header(lst, True)
            if i % 2 == 0:
                p.fillRect(QRectF(M - 6, y, W - 2 * M + 12, rh), QColor(244, 240, 252))
            base = y + 4.5 + fm_t.ascent()
            p.setFont(title_f)
            p.setPen(QColor(200, 0, 160) if not r.off_air else grey)
            start = r.start if r.start >= day_bounds(day)[0] else None
            p.drawText(QPointF(M, base), _clock(start) if start else "(cont.)")
            room = tw - lcol - 8
            title = fm_t.elidedText(r.title, Qt.ElideRight, room)
            p.setPen(ink if not r.off_air else grey)
            p.drawText(QPointF(M + tcol, base), title)
            det = f"until {_clock(r.end)}" if r.off_air else r.detail
            left = room - fm_t.horizontalAdvance(title) - 12
            if det and left > 40:
                p.setFont(det_f)
                p.setPen(grey)
                p.drawText(QPointF(M + tcol + fm_t.horizontalAdvance(title) + 12, base),
                           fm_d.elidedText(det, Qt.ElideRight, left))
            mins = round((r.end - r.start).total_seconds() / 60)
            if not r.off_air and mins > 0:
                p.setFont(det_f)
                p.setPen(grey)
                h_, m_ = divmod(mins, 60)
                p.drawText(QRectF(W - M - lcol, y, lcol, rh), Qt.AlignRight | Qt.AlignVCenter,
                           f"{h_}h {m_:02d}m" if h_ else f"{m_} min")
            y += rh
        if lst.scheduled_until is not None:
            p.setFont(fnt("text", 10))
            p.setPen(grey)
            if y + 30 > H - 48:
                footer()
                w.newPage()
                y = header(lst, True)
            p.drawText(QRectF(M, y + 8, W - 2 * M, 30), Qt.AlignLeft | Qt.TextWordWrap,
                       f"Scheduled until {lst.scheduled_until.strftime('%A %-I:%M %p')} so far. The rest is added "
                       "as the day comes (TV mode and the setup window keep the schedules ahead of the clock).")
    footer()
    p.end()

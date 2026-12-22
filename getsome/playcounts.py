"""Keep FS42's play counts through a Build (owner, 22 Dec: "play counts should persist, that way new
films get the priority").

FS42 picks every shuffled film or episode "fewest plays first, ties at random" (Catalog._lowest_count),
and counts a play when it *schedules* it (LiquidSchedule._fluid -> CatalogAPI.update_play_counts).
But a catalog rescan (`station_42.py -r`, run by every Build) rewrites the channel's catalog rows with
count 0 (CatalogAPI.set_entries deletes them, then inserts fresh ones), so each Build started the
rotation over and a film that had just played was fair game again at once.

We may not change FS42, so the builder wraps each rescan:

  * before: ``save(station)`` reads every catalog row's count, keyed by (tag, real file). It takes off
    the plays the rebuild is about to throw away: FS42 rebuilds from midnight today, so the old
    schedule's blocks from then on are deleted and picked again.
  * after:  ``restore(station, saved)`` writes those counts onto the new rows (matched by tag and real
    file, so renamed links and a renamed channel still match).

A file new to a channel (or to one of its pools, e.g. a time block's films) starts at 0 and comes up
first. Each tag keeps its own count, as in FS42: a film in a channel's films and in a time block's
films is two pools. ``forget_schedule`` takes off a schedule about to be deleted and built again in
the same Build (the builder's line-up pass).
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import sqlite3
from pathlib import Path

from . import paths

_log = logging.getLogger("getsome.playcounts")

Counts = dict[tuple[str, str], int]          # (tag, real file) -> plays


def _db() -> Path:
    return paths.fs42_work_dir() / "runtime" / "fs42_fluid.db"


def _connect() -> sqlite3.Connection | None:
    db = _db()
    if not db.is_file():
        return None
    return sqlite3.connect(db, timeout=30)


def rebuild_start(now: dt.datetime | None = None) -> dt.datetime:
    """Where a fresh FS42 schedule starts: midnight today (getsome sets no schedule_offset)."""
    now = now or dt.datetime.now()
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def _real(path: str, realpath: str | None) -> str:
    if realpath:
        return realpath
    return os.path.realpath(os.path.join(paths.fs42_work_dir(), path))


def _ids(content_json: str | None) -> list[int]:
    try:
        c = json.loads(content_json) if content_json else None
    except ValueError:
        return []
    items = c if isinstance(c, list) else [c]
    return [i for i in items if isinstance(i, int)]


def _start(value) -> dt.datetime | None:
    try:
        return dt.datetime.fromisoformat(str(value))
    except ValueError:
        return None


def _read(con: sqlite3.Connection, station: str, since: dt.datetime | None) -> tuple[dict[int, list], Counts]:
    rows = {}   # id -> [tag, real, count]
    for rid, tag, path, real, count in con.execute(
            "SELECT id, tag, path, realpath, count FROM catalog_entries WHERE station = ?", (station,)):
        rows[rid] = [tag, _real(path, real), int(count or 0)]
    has_blocks = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'liquid_blocks'").fetchone()
    if since is not None and has_blocks:
        # plays FS42 counted for the part of the schedule that is about to be built again
        for start, content in con.execute(
                "SELECT start_time, content_json FROM liquid_blocks WHERE station = ?", (station,)):
            when = _start(start)
            if when is None or when < since:
                continue
            for i in _ids(content):
                if i in rows and rows[i][2] > 0:
                    rows[i][2] -= 1
    counts: Counts = {}
    for tag, real, count in rows.values():
        key = (tag, real)
        counts[key] = max(counts.get(key, 0), count)
    return rows, counts


def save(station: str, since: dt.datetime | None = None) -> Counts:
    """Each file's plays on this channel, minus the old schedule from `since` (default: midnight
    today) on. {} if there is nothing yet (a first build) or the database can't be read."""
    since = since or rebuild_start()
    try:
        con = _connect()
        if con is None:
            return {}
        try:
            return _read(con, station, since)[1]
        finally:
            con.close()
    except sqlite3.Error as e:
        _log.warning("could not read play counts for %s: %s", station, e)
        return {}


def restore(station: str, counts: Counts) -> int:
    """Write saved plays onto the channel's catalog rows. Returns how many rows got a count back."""
    if not counts:
        return 0
    try:
        con = _connect()
        if con is None:
            return 0
        try:
            rows, _ = _read(con, station, None)
            updates = []
            for rid, (tag, real, count) in rows.items():
                want = counts.get((tag, real))
                if want is not None and want != count:
                    updates.append((want, rid))
            con.executemany("UPDATE catalog_entries SET count = ? WHERE id = ?", updates)
            con.commit()
            kept = sum(1 for (tag, real, _c) in rows.values() if (tag, real) in counts)
        finally:
            con.close()
    except sqlite3.Error as e:
        _log.warning("could not restore play counts for %s: %s", station, e)
        return 0
    _log.info("%s: kept the play counts of %d files", station, kept)
    return kept


def forget_schedule(station: str, since: dt.datetime | None = None) -> None:
    """Take off the plays of the schedule from `since` on, just before it is deleted and built again."""
    restore(station, save(station, since))


def stations() -> list[str]:
    """Every channel that has a catalog."""
    try:
        con = _connect()
        if con is None:
            return []
        try:
            return [r[0] for r in con.execute("SELECT DISTINCT station FROM catalog_entries")]
        finally:
            con.close()
    except sqlite3.Error:
        return []

"""Commercial fill (owner, 21 Dec): on channels with timed starts (on the hour, or on the hour and half
hour; movie channels included) that have no commercial breaks, a wait of more than a minute before the
next programme plays commercials instead of only the intermission screen. A small countdown to the next
programme sits in the bottom-left corner the whole time; the last few seconds stay today's intermission
countdown, so the programme still starts on time.

The schedule is not touched: FS42 still has one "intermission" slate for the gap. TV mode lays the
commercials over it live (tv/app.py `_fill_segment`), the same way on every TV and box: the plan for a
gap comes from the gap's start time and the channel's pool, so tuning away and back lands in the same
commercial at the same moment.

Pool: the channel gets the commercial pool channels with breaks use (ads.link_pool: show promos, trivia,
lineup and on-this-day cards, a few product ads, channel IDs, plus the owner's own commercial folders),
built with the channel. `fill.json` in the pool folder lists its clips with their lengths. A channel
built before this update (no fill.json) uses the product ads and channel IDs from runtime/ads until it
is rebuilt (the update marks those channels "needs build").
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import random
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger("getsome.fill")

FILL_VERSION = "1"     # part of the channel hash for fill channels (channel_writer.channel_hash)
MIN_WAIT = 65          # seconds: a shorter wait keeps the intermission screen alone (owner's number)
TAIL = 10              # seconds of the intermission countdown kept before the programme starts
MANIFEST = "fill.json"


def qualifies(ch) -> bool:
    """Timed starts and no commercial breaks of their own (movie channels never have breaks)."""
    from . import channel_writer as cw

    return cw.INCREMENT.get(ch.start_mode, 0) > 0 and not cw.has_ads(ch)


# ------------------------------------------------------------------ the pool (build side)

def _generated_seconds(target: Path) -> float | None:
    """Lengths of the generated carrier clips, from their names (ads.ensure_clips makes them exactly)."""
    from . import ads

    name = target.name
    m = re.fullmatch(r"ad_(\d+)\.mp4", name)
    if m and 0 < int(m.group(1)) <= len(ads.ADS):
        return float(ads.ADS[int(m.group(1)) - 1].seconds)
    m = re.fullmatch(r"id_(\d+)\.mp4", name)
    if m and 0 < int(m.group(1)) <= len(ads.IDS):
        return float(ads.IDS[int(m.group(1)) - 1])
    m = re.fullmatch(r"card_.+_(\d+)_\d+\.mp4", name)
    if m:
        return float(m.group(1))
    return None


def _probe(path: Path) -> float | None:
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                             capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def write_manifest(pool: Path, old: dict | None = None) -> Path:
    """List the pool's clips and their lengths in fill.json. Names only (no paths), so the Future and
    Last schedules can move the folder. The owner's own clips are probed once (cached by target + mtime)."""
    known = {c.get("key"): c.get("seconds") for c in (old or {}).get("clips", []) if c.get("key")}
    clips = []
    for f in sorted(pool.iterdir()):
        if not f.is_symlink() or f.name.startswith("."):
            continue
        try:
            target = f.resolve()
            key = f"{target}|{target.stat().st_mtime_ns}"
        except OSError:
            continue
        secs = _generated_seconds(target)
        if secs is None:
            secs = known.get(key) or _probe(target)
        if not secs or secs < 1:
            _log.info("fill: skipping %s (no length)", f.name)
            continue
        clips.append({"name": f.name, "seconds": round(float(secs), 3), "key": key})
    out = pool / MANIFEST
    out.write_text(json.dumps({"v": FILL_VERSION, "clips": clips}, indent=1))
    return out


def read_manifest(pool: Path) -> dict:
    try:
        return json.loads((pool / MANIFEST).read_text())
    except (OSError, ValueError):
        return {}


def remove_manifest(pool: Path) -> None:
    try:
        (pool / MANIFEST).unlink()
    except OSError:
        pass


def pool(name: str) -> list[list]:
    """[path, seconds] for every clip this channel's fill may play (head-end side; boxes ask for this).
    Empty for a channel that doesn't fill its waits."""
    from . import ads, channel_writer as cw

    d = ads.channel_dir(cw.slug(name))
    data = read_manifest(d)
    if data:
        return [[str(d / c["name"]), float(c["seconds"])] for c in data.get("clips", [])
                if (d / c["name"]).exists()]
    if not _is_fill_channel(name):
        return []
    # built before this update: the generated product ads and channel IDs, until a rebuild
    src = ads.ads_dir()
    out = []
    for f in sorted(src.glob("ad_*.mp4")) + sorted(src.glob("id_*.mp4")):
        secs = _generated_seconds(f)
        if secs:
            out.append([str(f), secs])
    return out


def _is_fill_channel(name: str) -> bool:
    from . import model

    try:
        return any(c.name == name and qualifies(c) for c in model.load())
    except Exception:
        return False


# ------------------------------------------------------------------ the plan (TV side)

@dataclass(frozen=True)
class Slot:
    start: dt.datetime
    end: dt.datetime
    path: str
    seconds: float


def plan(gap_start: dt.datetime, gap_end: dt.datetime, clips: list, seed: int) -> list[Slot]:
    """Commercials back to back from the start of the wait, leaving at least TAIL seconds of the
    intermission countdown before the programme. Nothing for a wait of MIN_WAIT seconds or less.
    The same gap and pool always give the same plan. Channel IDs only fill the odd short space, and a
    clip doesn't repeat until the rest of the pool has played (never twice in a row)."""
    wait = (gap_end - gap_start).total_seconds()
    clips = [(str(p), float(s)) for p, s in clips if s and float(s) >= 1]
    if wait <= MIN_WAIT or not clips:
        return []
    rng = random.Random(seed)
    ids = [c for c in clips if re.search(r"/id_\d+\.mp4$", c[0])]
    main = [c for c in clips if c not in ids] or ids
    order: list = []
    last = None
    t, end = 0.0, wait - TAIL
    out: list[Slot] = []
    while True:
        room = end - t
        if room < 1:
            break
        if not order:
            order = main[:]
            rng.shuffle(order)
            if len(order) > 1 and order[0][0] == last:
                order.append(order.pop(0))
        pick = next((c for c in order if c[1] <= room and c[0] != last), None)
        if pick is not None:
            order.remove(pick)
        else:
            fits = [c for c in ids + main if c[1] <= room and c[0] != last]
            if not fits:
                break
            pick = max(fits, key=lambda c: (c[1], rng.random()))     # the longest that still fits
        s = gap_start + dt.timedelta(seconds=t)
        out.append(Slot(s, s + dt.timedelta(seconds=pick[1]), pick[0], pick[1]))
        t += pick[1]
        last = pick[0]
    return out


def tail_start(slots: list[Slot], gap_start: dt.datetime) -> dt.datetime:
    return slots[-1].end if slots else gap_start


def at(slots: list[Slot], when: dt.datetime, lead: float = 0.3) -> tuple[Slot | None, float]:
    """The commercial on at `when` and how far into it, or (None, 0) in the intermission's tail. A clip
    with less than `lead` seconds left counts as over (the next one is loaded instead of a sliver).
    TV mode and the guide's preview window both use this, so they show the same commercial."""
    soon = when + dt.timedelta(seconds=lead)
    for s in slots:
        if s.end > soon:
            if s.start <= soon:
                return s, max(0.0, (when - s.start).total_seconds())
            break
    return None, 0.0

"""Commercial fill (owner, 21 Dec; every channel since 30 Dec): when a channel has a wait before its next
programme (the "intermission" slate on timed channels, the "we'll be right back" slate FS42 leaves after a
commercial break), TV mode plays commercials over it instead of a long countdown. A small countdown to the
next programme sits in the bottom-left corner the whole time; the last few seconds stay today's slate
(the intermission countdown), and that countdown is never longer than TAIL (10 s) (owner, 30 Dec: "our
countdowns never exceed 10 seconds. In any setup").

The schedule is not touched: FS42 still has one slate for the gap. TV mode lays the commercials over it
live (tv/app.py `_fill_segment`), the same way on every TV and box: the plan for a gap comes from the
gap's start time and the channel's pool, so tuning away and back lands in the same commercial at the
same moment.

Which channels: all of them. Timed channels without breaks (`qualifies`) get the commercial pool built
just for this; channels with commercial breaks already have it (FS42's own breaks use it) and get the
same fill.json. A channel built before this (no fill.json) uses the product ads and channel IDs from
runtime/ads until it is rebuilt.

Pool: ads.link_pool (show promos, trivia, lineup and on-this-day cards, a few product ads, channel IDs,
plus the owner's own commercial folders), built with the channel. `fill.json` in the pool folder lists
its clips with their lengths.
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
TAIL = 10              # the countdown slate before the programme: never longer than this (owner, 30 Dec)
MIN_WAIT = TAIL        # a wait this short is all countdown (was 65 s until 30 Dec)
MIN_TAIL = 2           # ...and never shorter than this when commercials fill the rest
SLATES = ("intermission.png", "brb.png")   # FS42's gap fillers (channel_writer: be_right_back_media)
MANIFEST = "fill.json"


def qualifies(ch) -> bool:
    """Timed starts and no commercial breaks of their own (movie channels never have breaks): these get a
    commercial pool built only for filling waits. Channels with breaks fill from their breaks' pool."""
    from . import channel_writer as cw

    return cw.INCREMENT.get(ch.start_mode, 0) > 0 and not cw.has_ads(ch)


def fills(ch) -> bool:
    """Does this channel lay commercials over its waits? Every channel with a commercial pool."""
    from . import channel_writer as cw

    return qualifies(ch) or cw.has_ads(ch)


def is_slate(path: str | None) -> bool:
    """FS42's slate for a wait (intermission on timed channels, "be right back" after a break)."""
    return bool(path) and path.endswith(SLATES)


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
        return any(c.name == name and fills(c) for c in model.load())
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
    """Commercials back to back from the start of the wait, leaving between MIN_TAIL and TAIL seconds of
    the slate's countdown before the programme (never more than TAIL). Nothing for a wait of TAIL seconds
    or less. The same gap and pool always give the same plan. Channel IDs only fill the odd short space,
    and a clip doesn't repeat until the rest of the pool has played (never twice in a row, except a channel ID
    or a one-clip pool closing the last seconds). When no clip is short enough to close the last space
    (a pool of long clips only), the last one is cut short."""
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

    def add(path: str, seconds: float) -> None:
        nonlocal t, last
        s = gap_start + dt.timedelta(seconds=t)
        out.append(Slot(s, s + dt.timedelta(seconds=seconds), path, seconds))
        t += seconds
        last = path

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
        add(*pick)

    # the space left before the countdown: close it, so the countdown is never longer than TAIL
    slack = TAIL - MIN_TAIL
    while (room := end - t) > 1e-3:
        fits = [c for c in ids + main if room < c[1] <= room + slack and c[0] != last]
        if fits:
            add(*min(fits, key=lambda c: (c[1], rng.random())))      # ends inside the countdown's seconds
            break
        # only the clip just played fits: play it again if it's a short channel ID (or all there is)
        again = [c for c in ids + main if c[1] <= room + slack and (c in ids or len(set(clips)) == 1)]
        if again:
            add(*max(again, key=lambda c: (c[1], rng.random())))
            continue
        # only long clips: the shortest one, cut off a few seconds into the countdown
        pick = min((c for c in ids + main if c[0] != last), key=lambda c: (c[1], rng.random()), default=None) \
            or min(ids + main, key=lambda c: c[1])
        add(pick[0], round(room + slack / 2, 3))
        break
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

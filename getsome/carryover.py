"""Cable box: finish the episode on screen when the head-end drops out (owner, 28 Dec).

The box streams every file from the head-end and mpv only reads about 30 s ahead, so a head-end that
reboots, rebuilds or falls off the Wi-Fi used to cut the show off half a minute later. Now, once the same
programme has been on screen for WATCH_AFTER (5 min, owner's number: channel surfing copies nothing), the box
quietly copies the rest of it to its own drive in a background thread:

1. the schedule from now to the end of that episode (each part and the commercials between, from the
   head-end's segment_at), so the box knows what to play without asking;
2. the episode's file, throttled to about SPEED (3x) its own bitrate so it doesn't flood the head-end's
   Wi-Fi (faster, up to MAX_SPEED, only when 3x wouldn't finish before the episode does), resuming with
   HTTP Range after a hiccup;
3. the commercials in that stretch (small files), after the episode.

Once the episode's file is here the copy is "ready": cablebox.media() opens the local file instead of the
stream, and cablebox's segment_at answers from the saved schedule until the episode ends, whatever the
head-end says or whether it answers at all. After the episode the box asks the head-end as before (its new
line-up if it's back, the usual no-signal screen if not). Copies live in data_dir()/cablebox_cache/carryover
(the box's drive, not memory), are deleted GRACE after their episode ends, when TV mode closes, and any
left over from a crash when TV mode starts. Nothing here touches the head-end's files.

No Qt, mpv or FS42 here: TV mode calls watch() every few seconds; tests drive it with fakes.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable

_log = logging.getLogger("getsome.carryover")

WATCH_AFTER = 300          # seconds on one programme before the box starts copying it (owner: 5 minutes)
SPEED = 3.0                # copy at about this many times the episode's bitrate
MAX_SPEED = 6.0            # ...and never faster, even when 3x wouldn't finish in time
GRACE = 120                # seconds after the episode's end before its copy is deleted
KEEP = 2                   # finished copies kept at most (one being watched, one just left)
SPARE = 1 << 30            # leave at least 1 GB free on the box's drive
EXTRA_MAX = 200 << 20      # commercials bigger than this aren't copied
CHUNK = 256 << 10
RETRY_WAIT = 10.0          # seconds between tries when the copy breaks off
PLAN_MAX = 400             # segments asked for at most when saving the episode's schedule
MIN_RATE = 64 << 10        # bytes/s: tiny files never crawl


class _Stop(Exception):
    pass


class Copy:
    """One programme being copied (or copied): its schedule and its files."""

    def __init__(self, channel: str, path: str):
        self.channel = channel
        self.path = path              # the episode's file, as the head-end names it
        self.plan: list = []          # fs42.Segment-like objects from now to the episode's end
        self.ends: dt.datetime | None = None
        self.programme = None         # fs42.Programme-like, for the banner while the head-end is away
        self.files: dict[str, Path] = {}   # head-end path -> finished local copy
        self.ready = False            # the episode's file is here
        self.done = False             # nothing more to copy
        self.rate = 0.0               # bytes/s the episode was copied at (commercials go no faster)
        self.stop = threading.Event()
        self.thread: threading.Thread | None = None


class Carryover:
    def __init__(self, folder: Path, url_for: Callable[[str], str], segment_at: Callable, programme_at: Callable,
                 is_remote: Callable[[str], bool] = lambda p: True,
                 clock: Callable[[], float] = time.monotonic, now: Callable[[], dt.datetime] = dt.datetime.now):
        self.folder = Path(folder)
        self.url_for = url_for                # head-end path -> its streaming URL (never the local copy)
        self.segment_at = segment_at          # the head-end's own answer (raises when it can't say)
        self.programme_at = programme_at
        self.is_remote = is_remote            # False for media this box makes itself (bars, bumpers...)
        self.clock = clock
        self.now = now
        self.lock = threading.Lock()
        self.copies: list[Copy] = []
        self.key: tuple[str, str] | None = None     # (channel, episode file) on screen
        self.since = 0.0

    # ------------------------------------------------------------------ folder
    def start(self) -> None:
        """TV mode is starting: anything left from an earlier run (a crash, a power cut) goes."""
        self._wipe()

    def finish(self) -> None:
        """TV mode is closing: stop copying and delete every copy."""
        with self.lock:
            copies, self.copies = self.copies, []
        for c in copies:
            c.stop.set()
        for c in copies:
            if c.thread is not None:
                c.thread.join(timeout=5)
        self._wipe()
        self.key = None

    def _wipe(self) -> None:
        if self.folder.is_dir():
            for f in self.folder.iterdir():
                try:
                    f.unlink()
                except OSError:
                    pass

    def _local_name(self, c: Copy, path: str) -> Path:
        """Each copy names its own files (two episodes can share a commercial; deleting one keeps the other's)."""
        ext = os.path.splitext(path)[1][:8]
        if not re.fullmatch(r"\.[A-Za-z0-9]*", ext or "."):
            ext = ""
        own = hashlib.sha1(f"{c.channel}\n{c.path}".encode()).hexdigest()[:10]
        return self.folder / f"{own}-{hashlib.sha1(path.encode()).hexdigest()}{ext}"


    # ------------------------------------------------------------------ what TV mode asks
    def local(self, path: str) -> str | None:
        """The finished local copy of a head-end file, if there is one."""
        with self.lock:
            for c in self.copies:
                f = c.files.get(path)
                if f is not None and f.exists():
                    return str(f)
        return None

    def any_ready(self) -> bool:
        with self.lock:
            return any(c.ready for c in self.copies)

    def segment(self, channel: str, when: dt.datetime):
        """What to play at `when` on `channel` from a saved schedule, while that episode is copied here."""
        with self.lock:
            for c in self.copies:
                if c.ready and c.channel == channel and c.plan and c.ends and when < c.ends:
                    for s in c.plan:
                        if s.starts_at <= when < s.ends_at:
                            return s
        return None

    def programme(self, channel: str, when: dt.datetime):
        """The programme of a ready copy (for the banner while the head-end can't answer)."""
        with self.lock:
            for c in self.copies:
                if c.ready and c.channel == channel and c.ends and when < c.ends:
                    return c.programme
        return None

    def watch(self, channel: str | None, seg) -> None:
        """Called every few seconds with what's on screen (None when it isn't a schedule channel: guide,
        On Demand, an app...). Starts a copy after WATCH_AFTER on one programme; tidies up old copies."""
        self._expire()
        if not channel or seg is None:
            self._leave()
            return
        if seg.content_type != "feature" or getattr(seg, "is_stream", False) or seg.media_type == "image" \
                or not self.is_remote(seg.path):
            if self.key is not None and self.key[0] != channel:
                self._leave()            # another channel's commercials or bars: not the same programme
            return                       # a commercial break inside the programme keeps the clock going
        key = (channel, seg.path)
        if key != self.key:
            self._leave()
            self.key, self.since = key, self.clock()
            return
        if self.clock() - self.since < WATCH_AFTER:
            return
        with self.lock:
            if any(c.channel == channel and c.path == seg.path for c in self.copies):
                return
            c = Copy(channel, seg.path)
            self.copies.append(c)
        c.thread = threading.Thread(target=self._run, args=(c, seg), name="carryover", daemon=True)
        c.thread.start()

    def _leave(self) -> None:
        """The viewer moved on: an unfinished copy of what they left is dropped (a finished one stays until
        its episode ends, in case they come back)."""
        self.key = None
        with self.lock:
            drop = [c for c in self.copies if not c.ready]
            self.copies = [c for c in self.copies if c.ready]
        for c in drop:
            c.stop.set()
            if c.thread is None or not c.thread.is_alive():
                self._delete(c)          # a running thread deletes its own files when it stops

    def _expire(self) -> None:
        now = self.now()
        with self.lock:
            old = [c for c in self.copies if c.ends is not None and now > c.ends + dt.timedelta(seconds=GRACE)]
            ready = [c for c in self.copies if c.ready and c not in old]
            while len(ready) > KEEP:
                old.append(ready.pop(0))
            self.copies = [c for c in self.copies if c not in old]
        for c in old:
            c.stop.set()
            self._delete(c)

    def _delete(self, c: Copy) -> None:
        names = {*c.files.values(), *(self._local_name(c, p) for p in {c.path, *(s.path for s in c.plan)})}
        for p in names:
            for f in (p, p.with_name(p.name + ".part")):
                try:
                    f.unlink()
                except OSError:
                    pass
        with self.lock:
            c.files.clear()
            c.ready = False

    # ------------------------------------------------------------------ the copy (background thread)
    def _run(self, c: Copy, seg) -> None:
        try:
            self._plan(c, seg)
            if not c.plan:
                _log.info("carry-over: no schedule for the episode on screen, not copying")
                return
            self.folder.mkdir(parents=True, exist_ok=True)
            duration = max((s.file_end for s in c.plan if s.path == c.path), default=0.0)
            if duration <= 0 and c.ends:
                duration = (c.ends - c.plan[0].starts_at).total_seconds()
            self._fetch(c, c.path, duration=max(60.0, duration))
            with self.lock:
                c.ready = True
            _log.info("carry-over: episode copied to this box; it plays on if the head-end drops out")
            for s in c.plan:
                if c.stop.is_set():
                    break
                if s.path != c.path and s.path not in c.files and self.is_remote(s.path) \
                        and not getattr(s, "is_stream", False):
                    try:
                        self._fetch(c, s.path, limit=EXTRA_MAX, tries=1, rate=c.rate)
                    except _Stop:
                        raise
                    except (OSError, ValueError) as e:
                        _log.debug("carry-over: a commercial wasn't copied: %s", e)
            c.done = True
        except _Stop:
            pass
        except Exception as e:                       # never let a copy take TV mode down
            _log.warning("carry-over stopped: %s", e)
        finally:
            if c.stop.is_set() and not c.ready:
                self._delete(c)

    def _plan(self, c: Copy, seg) -> None:
        """The schedule from now to the end of the episode's last part."""
        start = self.now()
        prog = None
        try:
            prog = self.programme_at(c.channel, start)
        except Exception as e:
            _log.debug("carry-over: programme: %s", e)
        c.programme = prog
        limit = prog.end if prog is not None and prog.end > start else start + dt.timedelta(hours=4)
        plan, t = [], start
        for _ in range(PLAN_MAX):
            if c.stop.is_set():
                raise _Stop
            try:
                s = self.segment_at(c.channel, t)
            except Exception as e:
                _log.debug("carry-over: schedule stops at %s: %s", t, e)
                break
            if s is None or s.ends_at <= t:
                break
            plan.append(s)
            if s.ends_at >= limit:
                break
            if prog is None and s.content_type == "feature" and s.path != c.path:
                break                              # the next programme has started
            t = s.ends_at + dt.timedelta(milliseconds=50)
        last = max((i for i, s in enumerate(plan) if s.path == c.path), default=-1)
        c.plan = plan[:last + 1]
        c.ends = c.plan[-1].ends_at if c.plan else None

    def _rate(self, c: Copy, size: int, have: int, duration: float) -> float:
        """Bytes per second: SPEED x the episode's bitrate, more (up to MAX_SPEED) if that's too slow to
        finish a couple of minutes before the episode does."""
        bitrate = size / max(60.0, duration)
        rate = SPEED * bitrate
        if c.ends is not None:
            left = (c.ends - self.now()).total_seconds() - 120
            if left > 0:
                rate = max(rate, (size - have) / left)
        return min(max(rate, MIN_RATE), max(MIN_RATE, MAX_SPEED * bitrate))

    def _fetch(self, c: Copy, path: str, duration: float = 0.0, limit: int | None = None, tries: int = 0,
               rate: float = 0.0) -> None:
        """Copy one head-end file into the folder (resuming after a break), throttled."""
        dest = self._local_name(c, path)
        part = dest.with_name(dest.name + ".part")
        attempt = 0
        while True:
            if c.stop.is_set():
                raise _Stop
            if c.ends is not None and self.now() >= c.ends:
                raise _Stop                          # too late to matter
            attempt += 1
            try:
                self._fetch_once(c, path, part, duration, limit, rate)
                part.replace(dest)
                with self.lock:
                    c.files[path] = dest
                return
            except _Stop:
                raise
            except (OSError, ValueError) as e:
                if tries and attempt >= tries:
                    raise
                _log.info("carry-over: copy broke off (%s), trying again", e)
                if c.stop.wait(RETRY_WAIT):
                    raise _Stop

    def _fetch_once(self, c: Copy, path: str, part: Path, duration: float, limit: int | None, rate: float) -> None:
        have = part.stat().st_size if part.exists() else 0
        req = urllib.request.Request(self.url_for(path), headers={"Range": f"bytes={have}-"} if have else {})
        with urllib.request.urlopen(req, timeout=15) as r:
            if have and r.status != 206:
                have = 0                             # the server sent it all again
            cr = r.headers.get("Content-Range", "")
            m = re.search(r"/(\d+)$", cr)
            size = int(m.group(1)) if m else have + int(r.headers.get("Content-Length") or 0)
            if size <= 0:
                raise ValueError("unknown size")
            if limit is not None and size > limit:
                raise ValueError("too big to copy")
            if have == 0 and not self._room(size):
                raise _Stop
            t0, sent = time.monotonic(), 0
            with open(part, "ab" if have else "wb") as f:
                while have < size:
                    if c.stop.is_set():
                        raise _Stop
                    chunk = r.read(CHUNK)
                    if not chunk:
                        break
                    f.write(chunk)
                    have += len(chunk)
                    sent += len(chunk)
                    if duration or rate:
                        r_now = self._rate(c, size, have, duration) if duration else rate
                        if duration:
                            c.rate = r_now
                        ahead = sent / r_now - (time.monotonic() - t0)
                        if ahead > 0 and c.stop.wait(ahead):
                            raise _Stop
        if have != size:
            raise OSError(f"got {have} of {size} bytes")

    def _room(self, size: int) -> bool:
        try:
            free = shutil.disk_usage(self.folder).free
        except OSError:
            return True
        if free - size < SPARE:
            _log.info("carry-over: not enough room on this drive to copy the episode")
            return False
        return True

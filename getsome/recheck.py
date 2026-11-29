"""Recheck files: notice episodes and films that changed after they were first read.

Replacing or remuxing a file (adding a subtitle track, a better copy, a different format)
can leave stale information behind that a normal rebuild does not refresh:

  * FS42 remembers each file's length and only re-measures when the size or date changes.
    It reads the length from the file's *first* stream, so a file whose first stream is a
    subtitle or cover picture can get a wrong length, the same wrong length every rebuild.
    A wrong length shifts the schedule: what plays doesn't match the guide, shows get cut
    off or run over, and tuning in lands at the wrong spot.
  * FS42 never re-reads chapter markers or break points once it has them, so commercial
    breaks land where the *old* file had them (or past the end of the new one).
  * A file that was renamed (e.g. .mp4 -> .mkv) leaves broken links or missing films.
  * A file ffprobe can't read is silently left out of a channel.

`verify()` measures each file properly (the container's length, as players show it), fixes
FS42's record when it's off, and drops stale markers and break positions so the next build
reads them again. It runs inside every build (only for new or changed files, remembered in
lengths.json), and in full from the "Recheck files…" button (`run()`), which then offers to
rebuild just the channels that use something that changed.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import channel_writer as cw
from . import fs42, media_index, model, paths

_log = logging.getLogger("getsome.recheck")
VERSION = 1
TOLERANCE = 1.5            # seconds a stored length may differ from the measured one
Progress = Callable[[int, int, str], None]


# --------------------------------------------------------------------------- measuring

def measure(path: str) -> float:
    """The file's playing length in seconds (0 if it can't be read): the container's
    duration, which is what players show; the longest audio/video stream if it has none."""
    exe = shutil.which("ffprobe")
    if not exe:
        return 0.0
    try:
        r = subprocess.run([exe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration",
                            "-of", "json", path], capture_output=True, text=True, timeout=60)
        data = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0.0
    try:
        d = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        d = 0.0
    if d > 0:
        return d
    best = 0.0
    for s in data.get("streams") or []:
        if s.get("codec_type") in ("video", "audio"):
            try:
                best = max(best, float(s.get("duration") or 0))
            except (TypeError, ValueError):
                pass
    return best


def _cache_file() -> Path:
    return paths.data_dir() / "lengths.json"


def _load() -> dict:
    try:
        data = json.loads(_cache_file().read_text())
        if data.get("version") == VERSION:
            return data
    except (OSError, ValueError):
        pass
    return {"version": VERSION, "files": {}}


def _save(cache: dict) -> None:
    tmp = _cache_file().with_suffix(".tmp")
    tmp.write_text(json.dumps(cache))
    tmp.replace(_cache_file())


def _key(st: os.stat_result) -> str:
    return f"{st.st_size}:{st.st_mtime_ns}"


# --------------------------------------------------------------------------- checking

@dataclass
class Result:
    fixed: list[str] = field(default_factory=list)        # wrong length corrected
    stale: list[str] = field(default_factory=list)        # chapters / breaks dropped (read again on build)
    changed: list[str] = field(default_factory=list)      # file changed since FS42 read it (re-read on build)
    unreadable: list[str] = field(default_factory=list)   # ffprobe can't read it: FS42 leaves it out
    missing: list[str] = field(default_factory=list)      # linked file no longer exists

    @property
    def needs_build(self) -> set[str]:
        return set(self.fixed) | set(self.stale) | set(self.changed) | set(self.missing)

    def merge(self, other: "Result") -> None:
        for name in ("fixed", "stale", "changed", "unreadable", "missing"):
            getattr(self, name).extend(getattr(other, name))


def verify(realpaths, force: bool = False, progress: Progress | None = None) -> Result:
    """Check each file against what FS42 remembers and correct it (see the module notes).
    Files already checked with the same size and date are skipped unless `force`."""
    from . import breaks

    cache = _load()
    files = cache["files"]
    res = Result()
    todo: list[tuple[str, os.stat_result, tuple | None]] = []
    for rp in dict.fromkeys(realpaths):
        try:
            st = os.stat(rp)
        except OSError:
            res.missing.append(rp)
            continue
        rec = fs42.file_record(rp)
        if rec is None:
            if force:
                todo.append((rp, st, None))   # only to tell whether it can be read at all
            continue                          # otherwise FS42 reads it on the next build
        if rec[1] != st.st_size or abs(rec[2] - st.st_mtime) > 0.001:
            # changed since FS42 read it: FS42 re-measures it on the next build, but would keep
            # the old chapters and breaks. Forget them; the build checks the new length.
            res.changed.append(rp)
            files.pop(rp, None)
            continue
        hit = files.get(rp)
        if not force and hit and hit.get("key") == _key(st) and abs(float(hit.get("d", -1)) - rec[0]) < 0.01:
            continue
        todo.append((rp, st, rec))

    if res.changed:
        fs42.forget_points(res.changed)
        breaks.forget(res.changed)

    def one(item):
        return item, measure(item[0])

    done = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for (rp, st, rec), real in pool.map(one, todo):
            done += 1
            if progress and (done % 10 == 1 or done == len(todo)):
                progress(done, len(todo), Path(rp).name)
            if real <= 0:
                res.unreadable.append(rp)
                continue
            if rec is None:
                res.changed.append(rp)        # readable now: the next build adds it
                continue
            if abs(rec[0] - real) > TOLERANCE:
                _log.info("length of %s was %.1f s, really %.1f s", rp, rec[0], real)
                fs42.set_file_duration(rp, real)
                res.fixed.append(rp)
                fs42.forget_points([rp])      # worked out from the wrong length
                breaks.forget([rp])
                d = real
            else:
                d = rec[0]
                if fs42.points_end(rp) > real + TOLERANCE:
                    res.stale.append(rp)      # chapters / breaks from an older version of the file
                    fs42.forget_points([rp])
                    breaks.forget([rp])
            files[rp] = {"key": _key(st), "d": d}
    if todo or res.changed:
        _save(cache)
    return res


def linked_files(ch: model.Channel, current: bool = False) -> tuple[list[str], list[str]]:
    """(real files, broken links) under a channel's catalog folder: what its last build linked,
    or (`current`, during a build) what was just linked under its current name."""
    name = ch.name if current else (ch.built_name or ch.name)
    root = paths.fs42_work_dir() / cw.content_rel(model.Channel(0, name))
    real, broken = [], []
    if root.is_dir():
        for dirpath, _dirs, names in os.walk(root):
            for f in names:
                p = os.path.join(dirpath, f)
                if os.path.islink(p):
                    rp = os.path.realpath(p)
                    (real if os.path.exists(rp) else broken).append(rp)
    return real, broken


# --------------------------------------------------------------------------- the button

@dataclass
class Report:
    result: Result
    channels: list[model.Channel]              # channels to rebuild
    moved_films: int = 0                       # film paths updated to a renamed file
    lost_films: list[str] = field(default_factory=list)   # films whose file is gone

    @property
    def anything(self) -> bool:
        r = self.result
        return bool(self.channels or r.unreadable or self.lost_films or self.moved_films)


def _renamed(path: str) -> str | None:
    """The same film under another video extension (e.g. remuxed .mp4 -> .mkv), if there's one."""
    p = Path(path)
    if not p.parent.is_dir():
        return None
    for ext in sorted(media_index.VIDEO_EXTS):
        alt = p.with_suffix(ext)
        if alt != p and alt.is_file():
            return str(alt)
    return None


class Busy(RuntimeError):
    pass


def run(channels: list[model.Channel] | None = None, progress: Progress | None = None) -> Report:
    """Recheck every file used by built channels. Fixes what it can right away; the returned
    channels need a rebuild to use the corrected information."""
    from . import upkeep

    with upkeep.schedule_lock(wait=300) as got:
        if not got:
            raise Busy("A schedule update is still running. Try again in a minute.")
        return _run(channels, progress)


def _run(channels, progress) -> Report:
    all_ch = model.load() if channels is None else channels
    built = [c for c in all_ch if c.built_hash]
    res = Result()
    per_channel: dict[str, set[str]] = {}
    everything: list[str] = []
    for c in built:
        real, broken = linked_files(c)
        per_channel[c.name] = set(real) | set(broken)
        everything += real
        res.missing += broken

    # films picked by file: follow a rename, report the ones that are gone
    moved, lost, edited = 0, [], set()
    for c in all_ch:
        for i, m in enumerate(c.movies):
            if os.path.isfile(m):
                continue
            alt = _renamed(m)
            if alt:
                c.movies[i] = alt
                moved += 1
                edited.add(c.name)
            elif os.path.isdir(os.path.dirname(m)):     # folder there (drive mounted), file gone
                lost.append(m)
    if edited:
        model.save(all_ch)

    res.merge(verify(everything, force=True, progress=progress))
    bad = res.needs_build
    rebuild = [c for c in built if c.name in edited or per_channel.get(c.name, set()) & bad]
    return Report(res, rebuild, moved, sorted(set(lost)))


def summary(rep: Report) -> str:
    r = rep.result
    lines = []

    def n(k: int, what: str) -> str:
        return f"{k} {what}{'s' if k != 1 else ''}"

    if r.fixed:
        lines.append(f"•  {n(len(r.fixed), 'file')} had the wrong length stored (fixed).")
    if r.changed:
        lines.append(f"•  {n(len(r.changed), 'file')} changed or weren't read properly before (they'll be read again).")
    if r.stale:
        lines.append(f"•  {n(len(r.stale), 'file')} had old chapter or break positions (cleared).")
    if r.missing:
        lines.append(f"•  {n(len(r.missing), 'file')} no longer exist under that name (renamed or removed).")
    if rep.moved_films:
        lines.append(f"•  {n(rep.moved_films, 'film')} had been renamed (the channels now use the new file).")
    if rep.lost_films:
        names = ", ".join(Path(p).name for p in rep.lost_films[:5]) + (" …" if len(rep.lost_films) > 5 else "")
        lines.append(f"•  {n(len(rep.lost_films), 'film')} can't be found any more: {names}. "
                     "Re-add them in the channel's movie list.")
    if r.unreadable:
        names = ", ".join(Path(p).name for p in r.unreadable[:5]) + (" …" if len(r.unreadable) > 5 else "")
        lines.append(f"•  {n(len(r.unreadable), 'file')} can't be read (damaged or unfinished?): {names}. "
                     "They're left out of channels until they play.")
    return "\n".join(lines)

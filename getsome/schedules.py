"""Current, Future and Last schedules (the setup window's three tabs; owner's request, 21 Dec).

* **Current** is what TV mode and the cable boxes play. It stays where it always was: `fs42/` and
  `channels.json` in the data folder, so older copies of the app (and the head-end service) keep working.
* **Future** is a second, complete schedule in `schedules/future/` (its own `fs42/` work dir with FS42's
  database, its own `channels.json`, and `specials.json`). Channels are made, edited and built there
  without touching what's on the air. Its builds run in a child process (`GETSOME_SCHEDULE=future`),
  because FS42 works in its process's current directory.
* **Export** puts Future on the air at once: Current's folders move to `schedules/last/`, Future's move
  into their place, and Future starts again blank. TV mode notices the swap within seconds (fs42.swapped)
  and re-tunes; the head-end service restarts itself (its signature includes the folder) and cable boxes
  pick up the new line-up on their next check.
* **Last** is the schedule the last export replaced, a restart point: Restore swaps it with Current.

FS42's confs and database hold some absolute paths into the work dir (commercial and bumper folders,
the files in them). When a schedule folder moves to where Current lives, those are rewritten
(`_relocate`), and the channels' built marks are recomputed, so nothing reads "needs build" afterwards.
Paths always point at the folder a schedule is *played* from; Last is only ever played after a restore,
which moves it back to the Current folder, so it is never rewritten.

"Specials" are the built-in channels that belong to the schedule (owner, 21 Dec): On Demand and the live /
news channels. For Current they are the normal settings; Future and Last keep their own copy in
`specials.json`, applied to settings on export / restore. VacuumTube, Steam and RetroDECK stay set on each
box, as before.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sqlite3
import subprocess
import time
from pathlib import Path

from . import paths
from .paths import CURRENT, FUTURE, LAST

_log = logging.getLogger("getsome.schedules")

ONDEMAND_KEYS = ("ondemand_channel", "ondemand_preview_after", "ondemand_preview_for", "ondemand_music_volume",
                 "ondemand_preview_volume")


class ScheduleError(Exception):
    """Plain words for the owner."""


# --------------------------------------------------------------------------- specials

def special_keys() -> list[str]:
    """Settings that belong to a schedule: On Demand and every live / news channel's on, number, link, name."""
    from . import settings

    return list(ONDEMAND_KEYS) + sorted(k for k in settings.DEFAULTS if k.startswith("news_"))


def _specials_file(which: str) -> Path:
    return paths.schedule_root(which) / "specials.json"


def specials(which: str) -> dict:
    """The special channels' settings of a schedule (Current: the settings themselves)."""
    from . import settings

    s = settings.load()
    out = {k: s.get(k) for k in special_keys()}
    if which != CURRENT:
        try:
            saved = json.loads(_specials_file(which).read_text())
            out.update({k: v for k, v in saved.items() if k in out})
        except (OSError, ValueError):
            pass
    return out


def save_specials(which: str, values: dict) -> None:
    from . import settings

    keys = set(special_keys())
    values = {k: v for k, v in values.items() if k in keys}
    if which == CURRENT:
        s = settings.load()
        s.update(values)
        settings.save(s)
        return
    cur = specials(which)
    cur.update(values)
    f = _specials_file(which)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(cur, indent=2))
    tmp.replace(f)


# --------------------------------------------------------------------------- state

def exists(which: str) -> bool:
    if which == CURRENT:
        return True
    return paths.fs42_work_dir(which).is_dir()


def load_channels(which: str):
    from . import model

    if which != CURRENT and not exists(which):
        return []
    with paths.using_schedule(which):
        f = paths.channels_file()
        if which != CURRENT and not f.exists():
            return []
        return model.load()


def save_channels(which: str, channels) -> None:
    from . import model

    with paths.using_schedule(which):
        model.save(channels)


def info(which: str) -> dict:
    """{"when": unix time it was made / replaced, "how": "blank" | "copy" | "export" | "restore"}."""
    try:
        return json.loads((paths.schedule_root(which) / "schedule_info.json").read_text())
    except (OSError, ValueError):
        return {}


def _set_info(which: str, how: str) -> None:
    try:
        (paths.schedule_root(which) / "schedule_info.json").write_text(json.dumps({"when": time.time(), "how": how}))
    except OSError as e:
        _log.warning("couldn't note when the %s schedule changed: %s", which, e)


# --------------------------------------------------------------------------- copying and moving

def _copy_tree(src: Path, dst: Path, skip: tuple[str, ...] = ()) -> None:
    """Copy a work dir: symlinks stay symlinks (they point at the owner's media, which is never copied),
    and on btrfs (Fedora's default) the copy shares the data blocks, so it's instant."""
    dst.mkdir(parents=True, exist_ok=True)
    for entry in src.iterdir():
        if entry.name in skip:
            continue
        r = subprocess.run(["cp", "-a", "--reflink=auto", str(entry), str(dst)], capture_output=True, text=True)
        if r.returncode != 0:
            if entry.is_symlink() or not entry.is_dir():
                shutil.copy2(entry, dst / entry.name, follow_symlinks=False)
            else:
                shutil.copytree(entry, dst / entry.name, symlinks=True, dirs_exist_ok=True)


def _db(work: Path) -> Path:
    return work / "runtime" / "fs42_fluid.db"


def _copy_db(src_work: Path, dst_work: Path) -> None:
    """FS42's database, copied consistently even while TV mode reads it."""
    src = _db(src_work)
    dst = _db(dst_work)
    dst.parent.mkdir(parents=True, exist_ok=True)
    for extra in ("", "-journal", "-wal", "-shm"):
        Path(str(dst) + extra).unlink(missing_ok=True)
    if not src.exists():
        return
    a = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=30)
    b = sqlite3.connect(dst)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()


def _prefixes(work: Path) -> list[str]:
    out = [str(work)]
    real = os.path.realpath(work)
    if real not in out:
        out.append(real)
    return out


def _relocate(work: Path, olds: list[str], new: str) -> dict:
    """Rewrite absolute paths that point into a schedule's old folder so they point at `new`: in the FS42
    confs and any other JSON, in FS42's database (text columns), and in symlinks. Media paths (outside the
    data folder) are never matched, and media is never touched."""
    olds = [o.rstrip("/") for o in olds if o.rstrip("/") != new.rstrip("/")]
    new = new.rstrip("/")
    counts = {"files": 0, "rows": 0, "links": 0}
    if not olds:
        return counts
    pats = [re.compile(re.escape(o) + r"(?=[/\"\\])") for o in olds]
    # symlinks and JSON files
    for root, dirs, files in os.walk(work):
        for name in dirs + files:
            p = os.path.join(root, name)
            if os.path.islink(p):
                t = os.readlink(p)
                for o in olds:
                    if t == o or t.startswith(o + "/"):
                        os.unlink(p)
                        os.symlink(new + t[len(o):], p)
                        counts["links"] += 1
                        break
        for name in files:
            p = os.path.join(root, name)
            if not name.endswith(".json") or os.path.islink(p):
                continue
            try:
                text = Path(p).read_text()
            except (OSError, UnicodeDecodeError):
                continue
            out = text
            for pat in pats:
                out = pat.sub(new.replace("\\", "\\\\"), out)
            if out != text:
                Path(p).write_text(out)
                counts["files"] += 1
    # FS42's database
    db = _db(work)
    if db.exists():
        con = sqlite3.connect(db, timeout=60)
        try:
            tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                                "AND name NOT LIKE 'sqlite_%'")]
            for t in tables:
                cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")') if "TEXT" in (r[2] or "").upper()]
                for c in cols:
                    for o in olds:
                        for a, b in ((o + "/", new + "/"), (o + '"', new + '"')):
                            cur = con.execute(f'UPDATE "{t}" SET "{c}" = replace("{c}", ?, ?) '
                                              f'WHERE instr("{c}", ?) > 0', (a, b, a))
                            counts["rows"] += cur.rowcount
                        cur = con.execute(f'UPDATE "{t}" SET "{c}" = ? WHERE "{c}" = ?', (new, o))
                        counts["rows"] += cur.rowcount
            con.commit()
        finally:
            con.close()
    _log.info("relocated %s from %s to %s: %s", work, olds, new, counts)
    return counts


def _rehash(channels, src: str, dst: str) -> None:
    """A channel's built mark is a hash of its FS42 conf, which holds the schedule folder's paths. Carry
    "built" over to where the schedule now lives (a channel that needed a build still needs one)."""
    from . import channel_writer as cw

    for ch in channels:
        if not ch.built_hash:
            continue
        with paths.using_schedule(src):
            before = cw.preview_hash(ch)
        if before != ch.built_hash:
            continue
        with paths.using_schedule(dst):
            after = cw.preview_hash(ch)
        if after:
            ch.built_hash = after


def _remove(which: str) -> None:
    """Delete a Future or Last schedule's folder. Only ever inside schedules/; symlinks are removed, never
    followed (the owner's media is never touched)."""
    if which == CURRENT:
        raise ValueError("the Current schedule is never deleted")
    root = paths.schedule_root(which)
    base = paths.data_dir() / "schedules"
    if not root.exists() and not root.is_symlink():
        return
    if root.is_symlink() or os.path.realpath(root.parent) != os.path.realpath(base):
        raise ScheduleError(f"Refusing to delete {root}: it isn't a schedule folder.")
    shutil.rmtree(root)


# --------------------------------------------------------------------------- locks

class _Locks:
    """Hold the upkeep / build lock of several schedules (builds, upkeep and a swap never overlap)."""

    def __init__(self, whiches: list[str], wait: float = 60):
        self.whiches, self.wait, self.held = whiches, wait, []

    def __enter__(self):
        from . import assets_gen

        deadline = time.monotonic() + self.wait
        for w in self.whiches:
            if not paths.fs42_work_dir(w).is_dir():
                continue
            lock = paths.fs42_work_dir(w) / "upkeep.lock"
            while not assets_gen._take_lock(lock):
                if time.monotonic() >= deadline:
                    self.release()
                    raise ScheduleError("A schedule update or a build is still running. Try again in a minute.")
                time.sleep(1)
            self.held.append(w)
        return self

    def release(self):
        for w in self.held:
            (paths.fs42_work_dir(w) / "upkeep.lock").unlink(missing_ok=True)
        self.held = []

    def __exit__(self, *exc):
        if self.held:
            self.release()
        return False


# --------------------------------------------------------------------------- Future

def _seed(work: Path, which: str) -> None:
    """A new schedule folder with Current's generated clips, music and FS42's database (it remembers every
    file's length and break points, so building there doesn't read the whole library again)."""
    cur = paths.fs42_work_dir(CURRENT)
    for d in ("confs", "catalog", "runtime"):
        (work / d).mkdir(parents=True, exist_ok=True)
    rt = cur / "runtime"
    if rt.is_dir():
        _copy_tree(rt, work / "runtime", skip=("fs42_fluid.db", "fs42_fluid.db-journal", "fs42_fluid.db-wal",
                                               "fs42_fluid.db-shm", "channel.socket", "play_status.socket"))
    main = cur / "confs" / "main_config.json"
    if main.exists():
        shutil.copy2(main, work / "confs" / main.name)
    _copy_db(cur, work)


def make_blank_future() -> None:
    """Future starts with no channels; its On Demand and live channels start as Current's."""
    with _Locks([CURRENT]):
        _make_future(copy=False)


def copy_current_to_future() -> int:
    """Future becomes a copy of Current: the same channels, built, with in-order shows where they are now."""
    with _Locks([CURRENT, FUTURE] if exists(FUTURE) else [CURRENT]) as locks:
        n = _make_future(copy=True)
        locks.held = [w for w in locks.held if w != FUTURE]      # that folder was replaced
    return n


def _make_future(copy: bool) -> int:
    root = paths.schedule_root(FUTURE)
    tmp = root.with_name("future.new")
    if tmp.exists():
        shutil.rmtree(tmp)
    work = tmp / "fs42"
    cur = paths.fs42_work_dir(CURRENT)
    chans = []
    if copy:
        _copy_tree(cur, work, skip=("upkeep.lock",))
        _copy_db(cur, work)
        chans = load_channels(CURRENT)
    else:
        _seed(work, FUTURE)
    _relocate(work, _prefixes(cur), str(paths.fs42_work_dir(FUTURE)))
    (tmp / "specials.json").write_text(json.dumps(specials(CURRENT), indent=2))
    if root.exists():
        _remove(FUTURE)
    tmp.rename(root)
    _rehash(chans, CURRENT, FUTURE)
    save_channels(FUTURE, chans)
    _set_info(FUTURE, "copy" if copy else "blank")
    return len(chans)


def erase_future() -> None:
    with _Locks([FUTURE]) as locks:
        _remove(FUTURE)
        locks.held = []
    make_blank_future()


def ensure_future() -> None:
    if not exists(FUTURE):
        make_blank_future()


# --------------------------------------------------------------------------- export and restore

def _swap(incoming: str, outgoing_to: str, how: str) -> None:
    """Put `incoming` (Future or Last) on the air; Current moves to `outgoing_to` (always Last: for a restore
    that is also where `incoming` came from, so the two swap). Caller holds the locks."""
    from . import model

    in_root = paths.schedule_root(incoming)
    out_root = paths.schedule_root(outgoing_to)
    in_chans = load_channels(incoming)
    in_specials = specials(incoming)
    cur_specials = specials(CURRENT)

    # the incoming folder's paths, and its built marks, as they'll be on the air
    _relocate(in_root / "fs42", _prefixes(in_root / "fs42"), str(paths.fs42_work_dir(CURRENT)))
    _rehash(in_chans, incoming, CURRENT)

    staging = out_root.with_name(f"{outgoing_to}.old")
    if staging.exists():
        shutil.rmtree(staging)
    if out_root.exists() and out_root != in_root:
        out_root.rename(staging)            # the previous Last, deleted once the swap worked
    hold = out_root if out_root != in_root else out_root.with_name(f"{outgoing_to}.swap")
    if hold.exists():
        shutil.rmtree(hold)
    hold.mkdir(parents=True)
    moved_cur = False
    try:
        os.rename(paths.fs42_work_dir(CURRENT), hold / "fs42")
        moved_cur = True
        if paths.channels_file(CURRENT).exists():
            os.replace(paths.channels_file(CURRENT), hold / "channels.json")
        os.rename(in_root / "fs42", paths.fs42_work_dir(CURRENT))
    except OSError as e:
        if moved_cur and not paths.fs42_work_dir(CURRENT).exists():
            os.rename(hold / "fs42", paths.fs42_work_dir(CURRENT))
            if (hold / "channels.json").exists():
                os.replace(hold / "channels.json", paths.channels_file(CURRENT))
        if staging.exists() and not out_root.exists():
            staging.rename(out_root)
        raise ScheduleError(f"Couldn't swap the schedules ({e}). Nothing was changed.") from e
    with paths.using_schedule(CURRENT):
        model.save(in_chans)
    save_specials(CURRENT, in_specials)
    (hold / "specials.json").write_text(json.dumps(cur_specials, indent=2))
    if in_root.exists():
        shutil.rmtree(in_root)
    if hold != out_root:
        hold.rename(out_root)
    if staging.exists():
        shutil.rmtree(staging)
    _set_info(outgoing_to, how)
    for w in (CURRENT, outgoing_to):
        (paths.fs42_work_dir(w) / "upkeep.lock").unlink(missing_ok=True)


def export_future() -> None:
    """Future goes on the air now; Current becomes Last (the old Last is deleted); Future is blank again."""
    if not exists(FUTURE):
        raise ScheduleError("There's no Future schedule to export yet.")
    with _Locks([CURRENT, FUTURE]) as locks:
        _swap(FUTURE, LAST, "export")
        locks.held = []
    try:
        make_blank_future()
    except Exception as e:                      # the export itself worked; Future is made on the next visit
        _log.warning("couldn't make a blank Future schedule: %s", e)


def restore_last() -> None:
    """Last goes back on the air; Current becomes Last (so a restore can be undone the same way)."""
    if not exists(LAST):
        raise ScheduleError("There's no Last schedule to restore.")
    with _Locks([CURRENT, LAST]) as locks:
        _swap(LAST, LAST, "restore")
        locks.held = []

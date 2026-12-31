"""What this computer is busy with right now (building channels, topping up schedules, updating), for the
Head-end / Cable box tab: a head-end tells its cable boxes, and its own Settings shows it.

One small file in the data folder, `activity.json` = {"what", "detail", "since", "pid"}, written when the work
starts and removed when it ends. A file left behind by a process that died counts as nothing. It never holds
anything about content or viewing (no channel or show names): only the kind of work and a count.
"""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path

from . import paths

# what -> how Settings words it
WORDS = {
    "building": "Building channels",
    "building_future": "Building channels for the Future schedule",
    "upkeep": "Topping up the schedules",
    "updating": "Updating",
}


def _file() -> Path:
    return paths.data_dir() / "activity.json"


def start(what: str, detail: str = "") -> None:
    try:
        paths.data_dir().mkdir(parents=True, exist_ok=True)
        tmp = _file().with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps({"what": what, "detail": detail, "since": time.time(), "pid": os.getpid()}))
        tmp.replace(_file())
    except OSError:
        pass


def update(detail: str) -> None:
    """New progress text for the work this process started (ignored if another process owns the file)."""
    cur = _read()
    if cur.get("pid") == os.getpid():
        start(cur.get("what", ""), detail)


def done() -> None:
    cur = _read()
    if cur.get("pid") in (None, os.getpid()):
        try:
            _file().unlink(missing_ok=True)
        except OSError:
            pass


@contextlib.contextmanager
def doing(what: str, detail: str = ""):
    """with activity.doing("building", "3 channels"): ...  (nested use keeps the outer one)"""
    mine = not current()
    if mine:
        start(what, detail)
    try:
        yield
    finally:
        if mine:
            done()


def _read() -> dict:
    try:
        d = json.loads(_file().read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def current() -> dict:
    """{"what", "detail", "since"} of work still going on, else {}."""
    from . import assets_gen

    d = _read()
    try:
        pid = int(d.get("pid") or 0)
    except (TypeError, ValueError):
        pid = 0
    if not pid or not assets_gen._pid_alive(pid):
        return {}
    return {"what": str(d.get("what", "")), "detail": str(d.get("detail", ""))[:80],
            "since": float(d.get("since") or 0)}


def describe(act: dict) -> str:
    """"Building channels (2 of 5)" from current()'s dict; "" when idle."""
    if not act or not act.get("what"):
        return ""
    words = WORDS.get(act["what"], act["what"].replace("_", " ").capitalize())
    return f"{words} ({act['detail']})" if act.get("detail") else words

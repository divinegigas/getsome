"""The TV's picture mode while RetroDECK is open (channel 98).

Why (owner, 9 Dec): the living-room TV takes 4K only at 30 Hz, and the desktop is scaled to 260% so it can be read
from the sofa. Games need 60 Hz (RetroArch syncs to the screen, so at 30 Hz they run at half speed), and RetroDECK
runs under XWayland, which KDE gives a small screen and stretches (everything looks zoomed in). So while RetroDECK is
open the TV goes to 1920x1080 at about 60 Hz with no scaling, and afterwards back to exactly what it was.

KDE Plasma only (kscreen-doctor, which the owner's Fedora KDE has); elsewhere nothing changes. What was there before is
kept in a file until it's put back, so if anything crashes while a game is on, the next start of Neon Cable 42 puts
the desktop back (restore_if_left()).
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess

from . import paths

_log = logging.getLogger("getsome.display")
GAME_W, GAME_H = 1920, 1080


def _state_file():
    return paths.config_dir() / "display-before-games.json"


def _env():
    from .vacuumtube import child_env

    return child_env()


def _doctor(*args: str, timeout: float = 15) -> subprocess.CompletedProcess | None:
    exe = shutil.which("kscreen-doctor")
    if not exe:
        return None
    try:
        return subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout,
                              env=_env(), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info("kscreen-doctor: %s", e)
        return None


def outputs() -> list[dict]:
    """The screens that are on: [{"name", "mode": {...}, "modes": [...], "scale"}] (kscreen-doctor's JSON)."""
    r = _doctor("-j")
    if r is None or r.returncode != 0:
        return []
    try:
        data = json.loads(r.stdout)
    except ValueError:
        return []
    out = []
    for o in data.get("outputs") or []:
        if not (o.get("enabled") and o.get("connected")):
            continue
        modes = [m for m in o.get("modes") or [] if isinstance(m, dict)]
        cur = next((m for m in modes if str(m.get("id")) == str(o.get("currentModeId"))), None)
        if cur is None:
            continue
        out.append({"name": o.get("name") or "", "mode": cur, "modes": modes, "scale": float(o.get("scale") or 1)})
    return out


def _size(m: dict) -> tuple[int, int]:
    s = m.get("size") or {}
    return int(s.get("width") or 0), int(s.get("height") or 0)


def _hz(m: dict) -> float:
    return float(m.get("refreshRate") or 0)


def needs_change(o: dict) -> bool:
    """Games would run slowly (under 50 Hz) or look zoomed in (scaled) on this screen."""
    return _hz(o["mode"]) < 49.5 or abs(o["scale"] - 1.0) > 0.01


def _game_mode(o: dict) -> dict | None:
    """Fast enough already (only scaled): keep its own resolution. Too slow (e.g. a TV's 4K at 30 Hz): 1920x1080
    at the rate nearest 60 Hz (at least 50), else the biggest mode at 50 Hz or more."""
    if _hz(o["mode"]) >= 49.5:
        return o["mode"]
    fast = [m for m in o["modes"] if _hz(m) >= 49.5]
    hd = [m for m in fast if _size(m) == (GAME_W, GAME_H)]
    if hd:
        return min(hd, key=lambda m: abs(_hz(m) - 60))
    if fast:
        return max(fast, key=lambda m: (_size(m)[0] * _size(m)[1], -abs(_hz(m) - 60)))
    return None


def for_games() -> bool:
    """Switch every screen that needs it to its games mode. True if something changed (restore() later)."""
    if _state_file().exists():
        restore()                            # left over from a crash: start from the real desktop settings
    before, args = [], []
    for o in outputs():
        if not needs_change(o):
            continue
        m = _game_mode(o)
        if m is None:
            _log.info("%s: no mode at 50 Hz or more; left as it is", o["name"])
            continue
        w, h = _size(o["mode"])
        before.append({"name": o["name"], "width": w, "height": h, "hz": _hz(o["mode"]), "scale": o["scale"]})
        args += [f"output.{o['name']}.mode.{m['id']}", f"output.{o['name']}.scale.1"]
    if not args:
        return False
    _state_file().parent.mkdir(parents=True, exist_ok=True)
    _state_file().write_text(json.dumps(before))
    r = _doctor(*args)
    ok = r is not None and r.returncode == 0
    _log.info("screen for games: %s -> %s", before, "ok" if ok else (r.stderr.strip() if r else "no kscreen-doctor"))
    return ok


def restore() -> None:
    """Put back the screen modes and scaling from before the games."""
    f = _state_file()
    try:
        before = json.loads(f.read_text())
    except (OSError, ValueError):
        return
    now = {o["name"]: o for o in outputs()}
    args = []
    for b in before:
        o = now.get(b["name"])
        if o is None:
            continue
        same = [m for m in o["modes"] if _size(m) == (b["width"], b["height"])]
        if not same:
            continue
        m = min(same, key=lambda m: abs(_hz(m) - b["hz"]))
        args += [f"output.{b['name']}.mode.{m['id']}", f"output.{b['name']}.scale.{b['scale']:g}"]
    if args:
        r = _doctor(*args)
        _log.info("screen back: %s", "ok" if r is not None and r.returncode == 0 else (r.stderr.strip() if r else "?"))
    try:
        f.unlink()
    except OSError:
        pass


def restore_if_left() -> None:
    """At start: a games mode left behind by a crash is undone."""
    if _state_file().exists():
        try:
            restore()
        except Exception as e:                # never in the way of starting
            _log.warning("putting the screen back: %s", e)

"""Channel 97: Steam in Big Picture (owner, 9 Dec). TV side: tv/steamchannel.py. (Not getsome/steam.py: that one is
about Neon Cable 42 itself being started from Steam.)

Uses the Steam already on the computer (Fedora's RPM Fusion package: `steam`, or the Flathub Flatpak); if there is
none, installs the Flatpak from Flathub for this user (no password), like RetroDECK on 98.

Steam doesn't end when you leave Big Picture ("Exit Big Picture" leaves its desktop window), so "Steam is open" means
any process called steam / steamwebhelper of this user, whoever started it. Back to the cable when Steam has quit
(Power → Exit Steam in Big Picture), or by holding Select + Start (shutdown()).
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path

from . import paths
from .vacuumtube import VTError, child_env, flatpak_bin

_log = logging.getLogger("getsome.steamapp")
NAME = "Steam"
FLATPAK_ID = "com.valvesoftware.Steam"
STEAM_PROCS = ("steam", "steamwebhelper")


def log_path() -> Path:
    return paths.data_dir() / "logs" / "steam.log"


def command() -> list[str] | None:
    """How to run Steam here: the installed program first, else the Flatpak; None if there's neither."""
    exe = shutil.which("steam")
    if exe:
        return [exe]
    fp = flatpak_bin()
    if fp:
        try:
            r = subprocess.run([fp, "info", FLATPAK_ID], capture_output=True, text=True, timeout=15, env=child_env())
            if r.returncode == 0:
                return [fp, "run", FLATPAK_ID]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def installed() -> bool:
    return command() is not None


def is_open() -> bool:
    """Any Steam process of this user (Steam keeps running after Big Picture is left; started by us or not)."""
    uid = os.getuid()
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            if os.stat(f"/proc/{d}").st_uid != uid:
                continue
            if Path(f"/proc/{d}/comm").read_text().strip() in STEAM_PROCS:
                return True
        except OSError:
            continue
    return False


def launch() -> subprocess.Popen:
    """Steam in Big Picture: a fresh start, or the one that's already running brought up in Big Picture."""
    cmd = command()
    if cmd is None:
        raise VTError("Steam isn't on this computer")
    args = cmd + (["steam://open/bigpicture"] if is_open() else ["-gamepadui"])
    log_path().parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path(), "a")
    try:
        _log.info("starting %s: %s", NAME, " ".join(args))
        return subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                env=child_env(), cwd=str(Path.home()), start_new_session=True)
    except OSError as e:
        raise VTError(f"Steam didn't start: {e}") from e
    finally:
        log.close()


def shutdown() -> None:
    """Quit Steam (its games are asked to close first, as with Power → Exit Steam)."""
    cmd = command()
    if cmd is None:
        return
    try:
        subprocess.Popen(cmd + ["-shutdown"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         stdin=subprocess.DEVNULL, env=child_env(), start_new_session=True)
        _log.info("asked Steam to quit")
    except OSError as e:
        _log.warning("quitting Steam: %s", e)


def log_tail(lines: int = 6) -> str:
    try:
        return "\n".join(log_path().read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


def install(progress=None) -> None:
    """Steam's Flatpak from Flathub, for this user (no password; Fedora's own `steam` package needs one)."""
    from . import retrodeck

    retrodeck.install(progress, FLATPAK_ID, NAME)

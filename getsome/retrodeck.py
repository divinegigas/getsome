"""Channel 98: RetroDECK (a separate, free retro-games app; Flatpak only, from Flathub). This module finds it,
installs it, reads where its "retrodeck" folder is (games, BIOS, saves), and starts / stops it. The TV side
is tv/retrochannel.py; like VacuumTube (vacuumtube.py), nothing about it involves a head-end: each computer
has its own (owner, 9 Dec: works the same on a cable box and on a head-end).

Where the games live: RetroDECK's own one-time setup asks for the location (Internal / SD Card / Custom) in
desktop pop-ups that also do a lot of other first-run work (every emulator's settings), so we don't fake it.
Instead the channel mounts the drive the owner picked (drives.py), shows which choice to make, then starts
RetroDECK; afterwards it reads RetroDECK's own settings (retrodeck.json "rd_home_path") to know which drive
to keep mounted. An existing "retrodeck" folder from another computer (ROMs, BIOS, saves) is reused by
picking that drive in the setup: RetroDECK creates the folders that are missing and leaves the rest.
Nothing here writes RetroDECK's settings or touches the games.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path

from . import drives, paths
from .vacuumtube import FLATHUB_REPO, Offline, VTError, child_env, flatpak_bin, online

_log = logging.getLogger("getsome.retrodeck")
NAME = "RetroDECK"
FLATPAK_ID = "net.retrodeck.retrodeck"


def _data() -> Path:
    return Path.home() / ".var" / "app" / FLATPAK_ID / "config" / "retrodeck"


def log_path() -> Path:
    return paths.data_dir() / "logs" / "retrodeck.log"


def installed() -> bool:
    fp = flatpak_bin()
    if not fp:
        return False
    try:
        r = subprocess.run([fp, "info", FLATPAK_ID], capture_output=True, text=True, timeout=15, env=child_env())
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def set_up() -> bool:
    """RetroDECK's one-time setup has been done on this computer."""
    return (_data() / ".lock").exists() and home_path() != ""


def home_path() -> str:
    """Where RetroDECK's "retrodeck" folder is (from its own settings), or ""."""
    try:
        conf = json.loads((_data() / "retrodeck.json").read_text())
        p = (conf.get("paths") or {}).get("rd_home_path") or ""
        if p:
            return p
    except (OSError, ValueError, AttributeError):
        pass
    try:                                          # older RetroDECK versions: retrodeck.cfg, "rdhome=..."
        m = re.search(r"^rdhome=(.+)$", (_data() / "retrodeck.cfg").read_text(), re.M)
        if m:
            return m.group(1).strip()
    except OSError:
        pass
    return ""


def find_existing(mountpoint: str) -> str:
    """A "retrodeck" folder with games in it on this drive (at the top, or one folder down), or ""."""
    if not mountpoint:
        return ""
    cands = [Path(mountpoint) / "retrodeck"]
    try:
        cands += [p / "retrodeck" for p in sorted(Path(mountpoint).iterdir()) if p.is_dir()
                  and not p.name.startswith((".", "$", "lost+found"))]
    except OSError:
        pass
    for c in cands:
        try:
            if (c / "roms").is_dir() or (c / "bios").is_dir():
                return str(c)
        except OSError:
            continue
    return ""


def writable(folder: str) -> bool:
    """Can this computer's user write there (saves, states)? A folder made on another PC (btrfs/ext4 keep the
    other PC's user number) may not be, and RetroDECK then fails to save without saying why."""
    for sub in ("", "saves", "states"):
        p = Path(folder) / sub
        if p.is_dir() and not os.access(p, os.W_OK):
            return False
    return True


def count_systems(folder: str) -> int:
    """How many game systems have something in roms/ (for "your games: 12 systems")."""
    n = 0
    try:
        for d in (Path(folder) / "roms").iterdir():
            if d.is_dir() and any(f.is_file() and not f.name.startswith(("systeminfo", ".")) for f in d.iterdir()):
                n += 1
    except OSError:
        pass
    return n


def drive_status() -> tuple[str, str]:
    """For a set-up RetroDECK: ("ok" | "missing" | "home", what to call its drive). "missing" = its folder
    is on a drive that isn't connected (or won't mount)."""
    home = home_path()
    if not home:
        return "home", ""
    if os.path.isdir(home):
        return ("home" if home.startswith(str(Path.home())) else "ok"), Path(home).parent.name
    return "missing", Path(home).parent.name


def ready_drive() -> tuple[bool, str]:
    """Before starting RetroDECK: make sure the drive with its folder is mounted (the remembered one).
    (ok, the drive's name). RetroDECK started without its folder asks to "browse" for it and may lose track."""
    from . import settings

    home = home_path()
    if not home or os.path.isdir(home):
        return True, ""
    for uuid in (settings.load().get("retrodeck_drive") or {}).get("uuid", ""), *(settings.load().get("auto_mount") or []):
        if uuid and drives.mount(uuid) and os.path.isdir(home):
            return True, ""
    return False, Path(home).parent.name


def remember_drive_of_home() -> None:
    """After the first setup: remember (and keep mounting) the drive RetroDECK's folder ended up on."""
    from . import settings

    home = home_path()
    uuid = drives.uuid_for_path(home) if home and os.path.isdir(home) else ""
    if not uuid:
        return
    s = settings.load()
    d = drives.by_uuid(uuid) or {}
    if (s.get("retrodeck_drive") or {}).get("uuid") != uuid:
        s["retrodeck_drive"] = {"uuid": uuid, "label": drives.name(d) if d else ""}
        settings.save(s)
    drives.remember(uuid)


# --------------------------------------------------------------------------- starting it

def launch() -> subprocess.Popen:
    fp = flatpak_bin()
    if not fp:
        raise VTError("Flatpak isn't on this computer")
    log_path().parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path(), "w")
    cmd = [fp, "run", FLATPAK_ID]
    log.write(f"$ {' '.join(cmd)}\n")
    log.flush()
    _log.info("starting %s", NAME)
    try:
        proc = subprocess.Popen(cmd, env=child_env(), stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                cwd=str(Path.home()), start_new_session=True)
    except OSError as e:
        log.close()
        raise VTError(f"{NAME} wouldn't start: {e}") from e
    log.close()
    return proc


def stop(proc: subprocess.Popen) -> None:
    """Close RetroDECK and the game it's running (Flatpak's own "kill", then its process group)."""
    if proc.poll() is not None:
        return
    fp = flatpak_bin()
    if fp:
        try:
            subprocess.run([fp, "kill", FLATPAK_ID], capture_output=True, timeout=10, env=child_env())
        except (OSError, subprocess.SubprocessError):
            pass
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, 15)
        except OSError:
            proc.terminate()


def log_tail(lines: int = 6) -> str:
    try:
        return "\n".join(log_path().read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


# --------------------------------------------------------------------------- getting it

def install(progress=None) -> None:
    """RetroDECK from Flathub, for this user only (no password). progress(text) gets each step and, while
    downloading, the percentage Flatpak reports."""
    fp = flatpak_bin()
    if not fp:
        raise VTError("Flatpak isn't on this computer")
    if not online():
        raise Offline("No internet connection")
    env = child_env()
    if progress:
        progress("Connecting to Flathub")
    r = subprocess.run([fp, "remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO],
                       capture_output=True, text=True, timeout=120, env=env, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        raise VTError(f"Flatpak: {msg[-1] if msg else 'failed'}")
    if progress:
        progress("Installing from Flathub")
    proc = subprocess.Popen([fp, "install", "--user", "--noninteractive", "-y", "flathub", FLATPAK_ID],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                            stdin=subprocess.DEVNULL, bufsize=1)
    tail: list[str] = []
    buf = ""
    assert proc.stdout is not None
    while True:                                   # Flatpak redraws its progress with \r: read characters
        ch = proc.stdout.read(1)
        if not ch:
            break
        if ch in "\r\n":
            line, buf = buf.strip(), ""
            if line:
                tail = (tail + [line])[-8:]
                m = re.search(r"(\d{1,3})%", line)
                if progress and m:
                    progress(f"Installing from Flathub  {m.group(1)}%")
            continue
        buf += ch
    rc = proc.wait()
    if rc != 0:
        _log.warning("flatpak install %s:\n%s", FLATPAK_ID, "\n".join(tail))
        raise VTError(f"Flatpak: {tail[-1] if tail else 'failed'}")
    _log.info("%s installed", NAME)

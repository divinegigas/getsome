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
import time
import threading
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


# RetroDECK's own machinery around a game (its menu, shells, the sandbox): never "the game"
NOT_GAMES = {"es-de", "bash", "sh", "dash", "bwrap", "flatpak", "flatpak-spawn", "flatpak-portal", "xdg-dbus-proxy",
             "zenity", "timeout", "env", "sleep", "tee", "cat", "dbus-daemon", "dbus-launch", "pipewire", "wireplumber"}
MENU = "es-de"


def _procs() -> dict[int, tuple[int, str]]:
    """pid -> (parent pid, name), for every process."""
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            stat = Path(f"/proc/{d}/stat").read_text()
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            ppid = int(stat[stat.rindex(")") + 2:].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        try:                    # the program itself: a script (RetroDECK's component_launcher.sh) counts as its shell
            name = os.path.basename(os.readlink(f"/proc/{d}/exe")).removesuffix(" (deleted)") or name
        except OSError:
            pass
        out[int(d)] = (ppid, name)
    return out


def _below(root: int, procs: dict[int, tuple[int, str]]) -> list[int]:
    kids: dict[int, list[int]] = {}
    for pid, (ppid, _n) in procs.items():
        kids.setdefault(ppid, []).append(pid)
    found, todo = [], list(kids.get(root, []))
    while todo:
        pid = todo.pop()
        found.append(pid)
        todo += kids.get(pid, [])
    return found


def running_game(proc: subprocess.Popen) -> list[int]:
    """The game RetroDECK started (the emulator: RetroArch, DuckStation, PCSX2…), as process ids; [] in its menu.
    A game is whatever runs under RetroDECK's menu (ES-DE) that isn't a shell or part of the sandbox."""
    procs = _procs()
    mine = _below(proc.pid, procs)
    menus = [p for p in mine if procs[p][1] == MENU]
    games = []
    for m in menus:
        games += [p for p in _below(m, procs) if procs[p][1] not in NOT_GAMES]
    return games


def close_game(proc: subprocess.Popen) -> str:
    """Hold-to-quit (owner, 9 Dec: no keyboard, and the emulators have no exit button set up yet): close the game
    the way its window's X button would (SIGTERM; SIGKILL after 5 s if it hangs), back to RetroDECK's menu.
    In the menu itself: close RetroDECK (back to the cable). Returns "game" or "retrodeck"."""
    games = running_game(proc)
    if not games:
        stop(proc)
        return "retrodeck"
    _log.info("closing the game (hold Select + Start): %s", games)
    for pid in games:
        try:
            os.kill(pid, 15)
        except OSError:
            pass

    names = {pid: n for pid, (_pp, n) in _procs().items() if pid in games}

    def make_sure():
        time.sleep(5)
        now = _procs()
        for pid in games:
            if pid in now and now[pid][1] == names.get(pid):     # still that game (not a new process on its number)
                try:
                    os.kill(pid, 9)
                except OSError:
                    pass
    threading.Thread(target=make_sure, name="close-game", daemon=True).start()
    return "game"


def log_tail(lines: int = 6) -> str:
    try:
        return "\n".join(log_path().read_text(errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


# --------------------------------------------------------------------------- getting it

def install(progress=None, app_id: str = FLATPAK_ID, name: str = NAME) -> None:
    """An app from Flathub (RetroDECK; Steam for channel 97), for this user only (no password). progress(text) gets each step and, while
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
    proc = subprocess.Popen([fp, "install", "--user", "--noninteractive", "-y", "flathub", app_id],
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
        _log.warning("flatpak install %s:\n%s", app_id, "\n".join(tail))
        raise VTError(f"Flatpak: {tail[-1] if tail else 'failed'}")
    _log.info("%s installed", name)

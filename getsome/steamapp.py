"""Channel 97: Steam in Big Picture (owner, 9 Dec). TV side: tv/steamchannel.py. (Not getsome/steam.py: that one is
about Neon Cable 42 itself being started from Steam.)

Uses the Steam already on the computer (Fedora's RPM Fusion package `steam` first, or an older Flathub Flatpak); if
there is none, installs Fedora's `steam` package, adding RPM Fusion first when it's needed (owner, 12 Dec: "full fat"
Steam; the Flatpak refused a library folder on a second drive). That needs root: steam_helper.py runs through pkexec,
so a password box comes up. Settings → System & fixes → Steam can remove an old Flatpak Steam (remove_flatpak()).

Steam doesn't end when you leave Big Picture ("Exit Big Picture" leaves its desktop window), so "Steam is open" means
any process called steam / steamwebhelper of this user, whoever started it. Back to the cable when Steam has quit
(Power → Exit Steam in Big Picture), or by holding Select + Start (shutdown()).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from . import paths
from .vacuumtube import Offline, VTError, child_env, flatpak_bin, online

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


def app_installed() -> bool:
    """Fedora's own Steam (not the Flatpak)."""
    return bool(shutil.which("steam"))


def _flatpak_where() -> str:
    """Where the Flatpak Steam is installed: "user", "system" or "" (not installed / no Flatpak)."""
    fp = flatpak_bin()
    if not fp:
        return ""
    for where in ("user", "system"):
        try:
            r = subprocess.run([fp, "info", f"--{where}", FLATPAK_ID], capture_output=True, text=True, timeout=15,
                               env=child_env())
            if r.returncode == 0:
                return where
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def flatpak_installed() -> bool:
    return bool(_flatpak_where())


def remove_flatpak() -> tuple[bool, str]:
    """Quit and uninstall the Flatpak Steam. Its data (games it downloaded, settings) stays in
    ~/.var/app/com.valvesoftware.Steam: nothing is deleted. Returns (worked, a plain message for the owner)."""
    where = _flatpak_where()
    if not where:
        return True, "The Flatpak Steam isn't on this computer, so there's nothing to remove."
    fp = flatpak_bin()
    env = child_env()
    try:
        subprocess.run([fp, "kill", FLATPAK_ID], capture_output=True, text=True, timeout=30, env=env)
        r = subprocess.run([fp, "uninstall", f"--{where}", "--noninteractive", "-y", FLATPAK_ID],
                           capture_output=True, text=True, timeout=300, env=env, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        return False, f"That didn't work: {e}"
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().splitlines()
        _log.warning("removing the Flatpak Steam: %s", "\n".join(msg[-5:]))
        return False, "That didn't work: " + (msg[-1] if msg else "Flatpak failed") + " Nothing was deleted."
    _log.info("Flatpak Steam removed (%s install; its data folder kept)", where)
    return True, ("Done: the Flatpak Steam is removed. Its downloaded games and settings are still in your home "
                  "folder (~/.var/app/com.valvesoftware.Steam), so nothing was lost.")


# --------------------------------------------------------------------------- installing Fedora's Steam

def helper_command() -> list[str]:
    """pkexec + steam_helper.py install. Inside the AppImage the helper is copied out first: root can't read
    files in another user's AppImage mount."""
    src = Path(__file__).resolve().with_name("steam_helper.py")
    helper = src
    if paths.APPIMAGE:
        helper = paths.data_dir() / "helpers" / "steam_helper.py"
        helper.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, helper)
    py = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    return ["pkexec", py, "-I", str(helper), "install"]


def pkexec_message(rc: int, err: str) -> str:
    """What to tell the owner when pkexec itself stopped (the helper never ran)."""
    low = err.lower()
    if "authentication agent" in low or "no session" in low:
        return ("No password box could open here (no password helper is running on this screen). Try from a "
                "desktop session: Settings → System & fixes → Steam.")
    if rc == 126 or "dismissed" in low or "not authorized" in low:
        return "Cancelled: no password was given. Nothing was changed."
    return f"The password box didn't work: {err.strip().splitlines()[-1] if err.strip() else rc}"


def install(progress=None, asking=None) -> None:
    """Fedora's Steam package (RPM Fusion added first if needed), as root through pkexec. progress(text) gets each
    step, with "  N%" while dnf counts; asking(True/False) while the password box is up (TV mode hides meanwhile)."""
    if app_installed():
        return
    if not shutil.which("pkexec"):
        raise VTError("This needs pkexec (polkit) for the password box, and it isn't on this computer.")
    if not online():
        raise Offline("No internet connection")
    say = progress or (lambda _t: None)
    say("Type your password in the box that pops up")
    up = False
    if asking:
        asking(True)
        up = True
    try:
        proc = subprocess.Popen(helper_command(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                stdin=subprocess.DEVNULL, env=child_env(), bufsize=1)
    except OSError as e:
        if up and asking:
            asking(False)
        raise VTError(f"The password box didn't open: {e}") from e
    started, done, error = False, False, ""
    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            try:
                st = json.loads(line)
            except ValueError:
                continue
            s = st.get("status")
            if s == "started":
                started = True
                if up and asking:
                    asking(False)
                    up = False
                say("Getting ready")
            elif s == "step":
                say(st.get("text", ""))
            elif s == "progress":
                say(f"{st.get('text', 'Installing Steam')}  {st.get('pct', 0)}%")
            elif s == "done":
                done = True
            elif s == "error":
                error = st.get("message", "")
        rc = proc.wait()
        err = proc.stderr.read() if proc.stderr else ""
    finally:
        if up and asking:
            asking(False)
    if done and app_installed():
        _log.info("Steam installed (Fedora's package)")
        return
    if error:
        _log.warning("installing Steam: %s", error)
        raise VTError(error)
    if not started:
        _log.warning("pkexec: exit %s: %s", rc, err.strip())
        raise VTError(pkexec_message(rc, err))
    raise VTError(f"Installing Steam stopped (exit {rc}). Nothing else was changed.")

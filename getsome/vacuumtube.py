"""Channel 1: VacuumTube, a separate free app that shows YouTube's TV interface (github.com/shy1132/VacuumTube).

Not part of this program and not bundled: TV mode finds it and starts it, and when it closes you are back on
the cable. Where it looks, in order:
  1. the copy this program downloaded:   ~/.local/share/getsome/apps/VacuumTube-x86_64.AppImage
  2. an AppImage you saved yourself:     ~/Applications, ~/Downloads, ~/Desktop, ~ (VacuumTube*.AppImage)
  3. a normal install (rpm / deb / tar):  `vacuumtube` on PATH, /opt/VacuumTube
  4. the Flatpak:                         rocks.shy.VacuumTube (user or system)
None of them: the channel offers to download the AppImage from VacuumTube's GitHub Releases (checked against
the sha256 GitHub publishes for it), and if that can't be used, to install the Flatpak from Flathub.

This is the only part of the program that uses the internet, and only when the owner presses OK on channel 1.
Nothing about the computer or its library is sent.
"""

from __future__ import annotations

import ctypes.util
import glob
import hashlib
import json
import logging
import os
import platform
import shutil
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import paths

_log = logging.getLogger("getsome.vacuumtube")

NAME = "VacuumTube"
REPO = "shy1132/VacuumTube"
FLATPAK_ID = "rocks.shy.VacuumTube"
FLATHUB_REPO = "https://dl.flathub.org/repo/flathub.flatpakrepo"
ARGS = ["--fullscreen"]                 # VacuumTube's own flag (see its README)


class VTError(Exception):
    """Something went wrong, said in plain words for the screen."""


class Offline(VTError):
    pass


@dataclass
class Install:
    kind: str            # "appimage" | "system" | "flatpak"
    cmd: list[str]
    where: str           # for the log and the screen

    @property
    def ours(self) -> bool:
        return self.kind == "appimage" and Path(self.cmd[0]) == appimage_path()


def _arch() -> str:
    return "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "x86_64"


def asset_name() -> str:
    return f"{NAME}-{_arch()}.AppImage"


def apps_dir() -> Path:
    return paths.data_dir() / "apps"


def appimage_path() -> Path:
    return apps_dir() / asset_name()


def log_path() -> Path:
    return paths.data_dir() / "logs" / "vacuumtube.log"


# --------------------------------------------------------------------------- finding it

def _user_appimages() -> list[Path]:
    home = Path.home()
    found = []
    for d in (home / "Applications", home / "Downloads", home / "Desktop", home / ".local" / "bin", home):
        for f in sorted(glob.glob(str(d / "[Vv]acuum[Tt]ube*.AppImage")), reverse=True):
            p = Path(f)
            arm = "arm64" in p.name.lower() or "aarch64" in p.name.lower()
            if p.is_file() and arm == (_arch() == "arm64"):
                found.append(p)
    return found


def flatpak_bin() -> str | None:
    return shutil.which("flatpak", path=_host_path())


def _flatpak_installed() -> bool:
    fp = flatpak_bin()
    if not fp:
        return False
    try:
        r = subprocess.run([fp, "info", FLATPAK_ID], capture_output=True, text=True, timeout=15, env=child_env())
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def find() -> Install | None:
    own = appimage_path()
    if own.is_file():
        return Install("appimage", [str(own)], str(own))
    for p in _user_appimages():
        return Install("appimage", [str(p)], str(p))
    for name in ("vacuumtube", "VacuumTube"):
        exe = shutil.which(name, path=_host_path())
        if exe:
            return Install("system", [exe], exe)
    for exe in ("/opt/VacuumTube/vacuumtube", "/opt/vacuumtube/vacuumtube", "/usr/lib/vacuumtube/vacuumtube"):
        if os.access(exe, os.X_OK):
            return Install("system", [exe], exe)
    if _flatpak_installed():
        return Install("flatpak", [flatpak_bin(), "run", FLATPAK_ID], f"Flatpak {FLATPAK_ID}")
    return None


# --------------------------------------------------------------------------- starting it

def _host_path() -> str:
    """PATH without the AppImage's own bin folder (its ffmpeg etc. are ours, not the computer's)."""
    here = os.environ.get("APPDIR", "")
    parts = [p for p in os.environ.get("PATH", "/usr/bin:/bin").split(":") if p and not (here and p.startswith(here))]
    return ":".join(parts) or "/usr/bin:/bin"


def child_env() -> dict[str, str]:
    """The environment for VacuumTube: this program's own settings (the AppImage's Python, Qt and our
    edition switches) taken out, so it starts as if from the app menu."""
    env = dict(os.environ)
    for k in list(env):
        if k.startswith(("GETSOME_", "PYTHON", "QT_", "APPIMAGE_")) or k in (
                "APPIMAGE", "APPDIR", "ARGV0", "OWD", "LD_LIBRARY_PATH", "SSL_CERT_FILE"):
            env.pop(k, None)
    if "SYSTEM_LD_LIBRARY_PATH" in os.environ:          # under Steam: the computer's own library path
        env["LD_LIBRARY_PATH"] = os.environ["SYSTEM_LD_LIBRARY_PATH"]
    env["PATH"] = _host_path()
    return env


def needs_extract(inst: Install) -> bool:
    """An AppImage mounts itself with FUSE 2; without it (no libfuse.so.2, or no /dev/fuse) it can unpack
    itself to a temporary folder instead (slower to start, otherwise the same)."""
    return inst.kind == "appimage" and (not ctypes.util.find_library("fuse") or not os.path.exists("/dev/fuse"))


def launch(inst: Install, extract: bool = False) -> subprocess.Popen:
    env = child_env()
    if extract:
        env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    if inst.kind == "appimage" and not os.access(inst.cmd[0], os.X_OK):
        try:                                    # a saved download isn't marked as a program yet
            os.chmod(inst.cmd[0], os.stat(inst.cmd[0]).st_mode | 0o755)
        except OSError:
            pass
    log_path().parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path(), "w")
    cmd = inst.cmd + ARGS
    log.write(f"$ {' '.join(cmd)}{'  (APPIMAGE_EXTRACT_AND_RUN=1)' if extract else ''}\n")
    log.flush()
    _log.info("starting %s (%s)%s", NAME, inst.where, " unpacked" if extract else "")
    try:
        proc = subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                cwd=str(Path.home()), start_new_session=True)
    except OSError as e:
        log.close()
        raise VTError(f"{NAME} wouldn't start: {e}") from e
    log.close()          # the child has its own copy
    return proc


def stop(proc: subprocess.Popen) -> None:
    """Close VacuumTube (its whole process group: Electron starts several)."""
    if proc.poll() is not None:
        return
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

def online(timeout: float = 4) -> bool:
    try:
        socket.create_connection(("api.github.com", 443), timeout=timeout).close()
        return True
    except OSError:
        return False


def _http(url: str, accept: str = "application/vnd.github+json", timeout: float = 30):
    from .updater import UpdateError, _http as get

    try:
        return get(url, accept, timeout)
    except UpdateError as e:
        raise Offline(str(e).replace("GitHub", "the internet")) from e


def download(progress: Callable[[int, int], None] | None = None) -> Path:
    """The newest VacuumTube AppImage from its GitHub Releases into apps/, checked against GitHub's sha256."""
    if not online():
        raise Offline("No internet connection")
    want, url, size = "", f"https://github.com/{REPO}/releases/latest/download/{asset_name()}", 0
    try:
        with _http(f"https://api.github.com/repos/{REPO}/releases/latest") as r:
            rel = json.loads(r.read())
        asset = next((a for a in rel.get("assets", []) if a.get("name") == asset_name()), None)
        if asset is None:
            raise VTError(f"VacuumTube's newest release ({rel.get('tag_name', '?')}) has no {asset_name()}")
        url, size = asset["browser_download_url"], int(asset.get("size") or 0)
        digest = str(asset.get("digest") or "")
        want = digest.split(":", 1)[1].lower() if digest.startswith("sha256:") else ""
        _log.info("downloading %s %s (%d MB)", NAME, rel.get("tag_name"), size >> 20)
    except (VTError, ValueError, KeyError) as e:
        # GitHub's API allows 60 questions an hour per address; the file itself has no such limit
        _log.warning("release details unavailable (%s): downloading the latest file directly", e)
    target = appimage_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f".{target.name}.download")
    h = hashlib.sha256()
    done = 0
    try:
        with _http(url, "application/octet-stream", timeout=60) as r, open(part, "wb") as f:
            size = size or int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                h.update(chunk)
                f.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, size)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise Offline(f"The download stopped ({e})") from e
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    if want and h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise VTError("The download was damaged on the way (checksum didn't match). Press OK to try again.")
    if size and done < size:
        part.unlink(missing_ok=True)
        raise Offline("The download was cut short")
    part.chmod(0o755)
    os.replace(part, target)
    _log.info("saved %s", target)
    return target


def install_flatpak(progress: Callable[[str], None] | None = None) -> Install:
    """Fallback: VacuumTube from Flathub, for this user only (no password needed)."""
    fp = flatpak_bin()
    if not fp:
        raise VTError("Flatpak isn't on this computer")
    if not online():
        raise Offline("No internet connection")
    env = child_env()

    def run(args: list[str], what: str, timeout: float) -> None:
        if progress:
            progress(what)
        try:
            r = subprocess.run([fp, *args], capture_output=True, text=True, timeout=timeout, env=env,
                               stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as e:
            raise VTError("Flathub took too long") from e
        if r.returncode != 0:
            msg = (r.stderr or r.stdout).strip().splitlines()
            _log.warning("flatpak %s: %s", args[0], "\n".join(msg[-5:]))
            raise VTError(f"Flatpak: {msg[-1] if msg else 'failed'}")

    run(["remote-add", "--user", "--if-not-exists", "flathub", FLATHUB_REPO], "Connecting to Flathub", 120)
    run(["install", "--user", "--noninteractive", "-y", "flathub", FLATPAK_ID], "Installing from Flathub", 1800)
    return Install("flatpak", [fp, "run", FLATPAK_ID], f"Flatpak {FLATPAK_ID}")


def remove_ours() -> None:
    """Forget the AppImage this program downloaded (used when it can't run here, before the Flatpak)."""
    appimage_path().unlink(missing_ok=True)

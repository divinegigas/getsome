"""Filesystem locations used by GetSome.

Everything user-specific lives under XDG dirs so the app itself (repo checkout or
AppImage) stays read-only:

    $XDG_CONFIG_HOME/getsome/      settings.json, keymap.json
    $XDG_DATA_HOME/getsome/fs42/   FS42 working dir (confs/, runtime/, catalog/)
    $XDG_DATA_HOME/getsome/overrides/  user art/clips that replace generated assets
    $XDG_DATA_HOME/getsome/schedules/future/  the Future schedule (its own fs42/ and channels.json)
    $XDG_DATA_HOME/getsome/schedules/last/    the schedule the last export replaced (to restore)

The Current schedule (what TV mode plays) always stays at fs42/ + channels.json, so an older copy of
the app sees the same channels. See schedules.py.
"""

import os
import threading
from contextlib import contextmanager
from pathlib import Path

# Editions: the same program under two names and looks, with completely separate data.
#   Neon Cable 42 (getsome.sh): synthwave neon; folders ~/.local/share/getsome, ~/.config/getsome
#   XCable (xcable.sh sets GETSOME_EDITION=xcable): black & gold club look, jazz; folders .../xcable
XCABLE = os.environ.get("GETSOME_EDITION", "").strip().lower() == "xcable"
EDITION = "xcable" if XCABLE else "neon"
APP_NAME = "XCable" if XCABLE else "Neon Cable 42"     # the name people see
APP_SLUG = "xcable" if XCABLE else "getsome"           # folder names, app-menu id, Wayland app id
LAUNCHER = "xcable.sh" if XCABLE else "getsome.sh"
# Inside an AppImage the runtime sets APPIMAGE to the .AppImage file itself. Anything that must outlive the
# current window (menus, Steam, the sharing service, restarts) launches that file, not the files inside it.
APPIMAGE = os.environ.get("APPIMAGE", "")


def launcher_path() -> Path:
    """What menus, Steam and autostart should run: the AppImage, or the checkout's launcher script."""
    return Path(APPIMAGE) if APPIMAGE else APP_DIR.parent / LAUNCHER


def in_settings(where: str) -> str:
    """Where something is in Settings, for on-screen hints: "Settings → Libraries → Music" (Neon Cable 42 has tabs since
    2 Dec); XCable keeps its single page, so there it's "Settings → Music"."""
    tab, sep, rest = where.partition(" → ")
    return "Settings → " + (rest if XCABLE and sep else where)


def launch_hint() -> str:
    """How the owner starts it from a terminal, for messages: ./getsome.sh or ./NeonCable42-x86_64.AppImage."""
    return f"./{Path(APPIMAGE).name}" if APPIMAGE else f"./{LAUNCHER}"


def launch_cmd() -> list[str]:
    """argv prefix to start this program as a fresh, independent process."""
    return [APPIMAGE] if APPIMAGE else ["/bin/bash", str(APP_DIR.parent / LAUNCHER)]


def version() -> str:
    """The AppImage's release (baked in at build time), or the checkout's git commit."""
    v = os.environ.get("GETSOME_VERSION", "").strip()
    if v:
        return v
    import subprocess

    try:
        return subprocess.run(["git", "-C", str(APP_DIR.parent), "rev-parse", "HEAD"], capture_output=True,
                              text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
APP_DIR = Path(__file__).resolve().parent
ASSETS_DIR = APP_DIR / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"


def _repo_root() -> Path:
    return APP_DIR.parent


def fs42_source_dir() -> Path:
    """Location of the (unmodified) FieldStation42 checkout."""
    env = os.environ.get("GETSOME_FS42_DIR")
    if env:
        return Path(env)
    return _repo_root() / "vendor" / "FieldStation42"


def _xdg(var: str, fallback: str) -> Path:
    base = os.environ.get(var) or str(Path.home() / fallback)
    return Path(base) / APP_SLUG


def config_dir() -> Path:
    return _xdg("XDG_CONFIG_HOME", ".config")


def data_dir() -> Path:
    env = os.environ.get("GETSOME_DATA_DIR")
    if env:
        return Path(env)
    return _xdg("XDG_DATA_HOME", ".local/share")


# ---- which schedule: Current (on the air), Future (being made) or Last (the one an export replaced)
CURRENT, FUTURE, LAST = "current", "future", "last"
_tl = threading.local()


def process_schedule() -> str:
    """The schedule this whole process works on: Current, unless started with GETSOME_SCHEDULE=future
    (the setup window builds the Future schedule in such a child process, so FS42 never mixes the two)."""
    v = os.environ.get("GETSOME_SCHEDULE", "").strip().lower()
    return v if v in (FUTURE, LAST) else CURRENT


def schedule() -> str:
    """The schedule file operations go to: this thread's choice (using_schedule), else the process's."""
    return getattr(_tl, "which", None) or process_schedule()


@contextmanager
def using_schedule(which: str):
    """Point this thread's file operations (channels.json, FS42 confs, link folders) at another schedule.
    Only for file work: FS42 itself refuses to run in-process under it (fs42.init)."""
    prev = getattr(_tl, "which", None)
    _tl.which = which
    try:
        yield
    finally:
        _tl.which = prev


def set_thread_schedule(which: str | None) -> None:
    """The setup window's thread follows its Current / Future / Last tab (None = the process's)."""
    _tl.which = which


def schedule_root(which: str | None = None) -> Path:
    which = which or schedule()
    return data_dir() if which == CURRENT else data_dir() / "schedules" / which


def channels_file(which: str | None = None) -> Path:
    return schedule_root(which) / "channels.json"


def fs42_work_dir(which: str | None = None) -> Path:
    """FS42 resolves every path relative to its cwd; this is that cwd."""
    return schedule_root(which) / "fs42"


def overrides_dir() -> Path:
    return data_dir() / "overrides"


def ensure_dirs() -> None:
    work = fs42_work_dir()
    for d in (config_dir(), work / "confs", work / "runtime", work / "catalog", overrides_dir()):
        d.mkdir(parents=True, exist_ok=True)

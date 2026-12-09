"""Drives this computer can use: list them, mount one the way the file manager does (udisks: no password
for the person sitting at the computer), and keep the ones Neon Cable 42 relies on mounted at start-up.

Why (9 Dec, owner): the living-room PC logs straight into Neon Cable 42, and a USB drive (RetroDECK's
games, later the 14 TB library) is only mounted when someone opens it in the file manager. So the app
mounts the drives it needs itself: settings["auto_mount"] is a list of filesystem UUIDs (a drive keeps
its UUID whatever port or letter it gets), mounted by ensure_mounted() when the setup window or TV mode
starts. udisks mounts at /run/media/<user>/<label>, so a drive keeps its path as long as its label stays.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import threading

_log = logging.getLogger("getsome.drives")
SYSTEM_MOUNTS = ("/", "/boot", "/boot/efi", "/efi", "/home", "/var", "/usr", "/sysroot", "/var/home", "[SWAP]")
SKIP_FS = ("swap", "LVM2_member", "crypto_LUKS", "linux_raid_member", "squashfs", "iso9660", "udf", "")


def _run(args: list[str], timeout: float = 20) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info("%s: %s", args[0], e)
        return None


def _size(n: int) -> str:
    for unit, div in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6)):
        if n >= div:
            v = n / div
            return f"{v:.1f} {unit}" if v < 10 else f"{v:.0f} {unit}"
    return f"{n} B"


def list_drives() -> list[dict]:
    """Every filesystem this computer could store things on, except the system's own (/, /boot, /home…):
    [{"uuid", "dev", "label", "fstype", "size", "size_text", "mountpoint" ("" if not mounted), "usb", "model",
    "free_text"}], biggest first."""
    if not shutil.which("lsblk"):
        return []
    r = _run(["lsblk", "-J", "-b", "-o", "NAME,PATH,SIZE,FSTYPE,LABEL,UUID,MOUNTPOINTS,TRAN,TYPE,MODEL,HOTPLUG"])
    if r is None or r.returncode != 0:
        return []
    try:
        tree = json.loads(r.stdout).get("blockdevices") or []
    except ValueError:
        return []
    out: list[dict] = []

    def walk(devs, parent=None):
        for d in devs:
            kids = d.get("children") or []
            mounts = [m for m in (d.get("mountpoints") or []) if m]
            fs = d.get("fstype") or ""
            top = parent or d
            if d.get("uuid") and fs not in SKIP_FS and d.get("type") in ("part", "disk", "crypt", "lvm") \
                    and not any(m in SYSTEM_MOUNTS for m in mounts):
                # a system disk's other partitions (e.g. Windows) are still offered; the mount decides
                mp = mounts[0] if mounts else ""
                item = {"uuid": d["uuid"], "dev": d.get("path") or "", "label": d.get("label") or "",
                        "fstype": fs, "size": int(d.get("size") or 0), "mountpoint": mp,
                        "usb": (top.get("tran") or "") == "usb" or bool(top.get("hotplug")),
                        "model": (top.get("model") or "").strip()}
                item["size_text"] = _size(item["size"])
                if mp:
                    try:
                        item["free_text"] = _size(shutil.disk_usage(mp).free) + " free"
                    except OSError:
                        item["free_text"] = ""
                out.append(item)
            if kids:
                walk(kids, top)

    walk(tree)
    out.sort(key=lambda d: -d["size"])
    return out


def name(d: dict) -> str:
    """How to call a drive on screen: its label, else its model, else its size."""
    return d.get("label") or d.get("model") or f"{d.get('size_text', '')} drive"


def by_uuid(uuid: str) -> dict | None:
    return next((d for d in list_drives() if d["uuid"] == uuid), None)


def mountpoint(uuid: str) -> str:
    d = by_uuid(uuid)
    return d["mountpoint"] if d else ""


def mount(uuid: str) -> str:
    """Mount this drive (as the file manager would) and return where it is; "" if it isn't connected or
    couldn't be mounted. Already mounted: just its mount point."""
    d = by_uuid(uuid)
    if d is None:
        return ""
    if d["mountpoint"]:
        return d["mountpoint"]
    if not shutil.which("udisksctl"):
        _log.warning("udisksctl isn't installed: can't mount %s", name(d))
        return ""
    r = _run(["udisksctl", "mount", "-b", d["dev"], "--no-user-interaction"], timeout=60)
    if r is None or r.returncode != 0:
        _log.warning("couldn't mount %s: %s", name(d), ((r.stderr or r.stdout).strip() if r else "")[:200])
        return ""
    m = re.search(r" at (.+?)\.?\s*$", r.stdout.strip())
    where = m.group(1) if m else mountpoint(uuid)
    _log.info("mounted %s at %s", name(d), where)
    return where


def uuid_for_path(path: str) -> str:
    """The UUID of the filesystem a folder is on ("" for the system's own or unknown)."""
    if not path or not shutil.which("findmnt"):
        return ""
    r = _run(["findmnt", "-n", "-o", "UUID,TARGET", "--target", path])
    if r is None or r.returncode != 0 or not r.stdout.strip():
        return ""
    uuid, _, target = r.stdout.strip().partition(" ")
    return "" if target.strip() in SYSTEM_MOUNTS else uuid.strip()


# ------------------------------------------------------------------ drives to keep mounted

def remember(uuid: str) -> None:
    """Mount this drive every time Neon Cable 42 starts."""
    from . import settings

    if not uuid:
        return
    s = settings.load()
    keep = list(s.get("auto_mount") or [])
    if uuid not in keep:
        keep.append(uuid)
        s["auto_mount"] = keep
        settings.save(s)


def forget(uuid: str) -> None:
    """Stop mounting this drive at start (it stays mounted now; nothing on it is touched)."""
    from . import settings

    s = settings.load()
    keep = [u for u in s.get("auto_mount") or [] if u != uuid]
    if keep != list(s.get("auto_mount") or []):
        s["auto_mount"] = keep
        settings.save(s)


LIBRARY_KEYS = ("library_folders", "movie_folders", "music_folders", "book_folders", "commercial_folders")


def remember_library_drives() -> list[str]:
    """Remember the drives the library folders (shows, films, music, audiobooks, commercials) are on, so they're
    mounted at every start too (owner, 9 Dec: the head PC's 14 TB drive wasn't mounted after a restart until opened
    in the file manager). A drive is learnt while it's mounted: the first time after this was added, or after a
    folder is added, the drive has to be open once. Settings → Libraries can switch this off."""
    from . import settings

    s = settings.load()
    if not s.get("auto_mount_libraries"):
        return []
    keep = list(s.get("auto_mount") or [])
    new = []
    for key in LIBRARY_KEYS:
        for folder in s.get(key) or []:
            uuid = uuid_for_path(folder) if folder else ""
            if uuid and uuid not in keep:
                keep.append(uuid)
                new.append(uuid)
    if new:
        s["auto_mount"] = keep
        settings.save(s)
        _log.info("library drives remembered for mounting at start: %s", new)
    return new


def ensure_mounted() -> list[str]:
    """Mount every remembered drive that is connected but not mounted (then remember any library drive that's
    new). Returns the mount points."""
    from . import settings

    done = []
    for uuid in settings.load().get("auto_mount") or []:
        where = mount(uuid)
        if where:
            done.append(where)
    try:
        remember_library_drives()
    except Exception as e:
        _log.warning("remembering library drives: %s", e)
    return done


def ensure_mounted_in_background() -> None:
    def work():
        try:
            ensure_mounted()
        except Exception as e:                    # never in the way of starting up
            _log.warning("mounting drives: %s", e)
    threading.Thread(target=work, name="mount-drives", daemon=True).start()

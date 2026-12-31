"""The head-end's Wi-Fi: is power saving on, and switch it off (Settings → Head-end / Cable box).

Why (8 Dec, owner report): both cable boxes lost the head-end at the same time while the PC was on
and awake; its network icon showed "connected" but kept spinning, and only using the PC's own internet
(opening the browser) brought the boxes back. That is what Wi-Fi power saving does: an idle Wi-Fi card
dozes and misses the boxes' knocks (incoming connections) until the PC itself sends something. The PC
is a server for the boxes, so its Wi-Fi must stay awake. NetworkManager keeps the setting per Wi-Fi
connection (802-11-wireless.powersave: 0 default, 1 ignore, 2 disable, 3 enable); "default" usually
means the driver's choice, which is power saving on.

Everything goes through `nmcli` (on every Fedora / Bazzite desktop); changing a connection may ask for
the owner's password (polkit). Nothing here is needed on a cable box: a box starts every conversation.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path

_log = logging.getLogger("getsome.wifi")


def _run(args: list[str], timeout: float = 10) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info("%s: %s", args[0], e)
        return None


def _split_terse(line: str, n: int) -> list[str]:
    """nmcli -t output: fields joined by ':', with ':' and '\\' inside a field escaped by '\\'."""
    out, cur, esc = [], "", False
    for ch in line:
        if esc:
            cur, esc = cur + ch, False
        elif ch == "\\":
            esc = True
        elif ch == ":" and len(out) < n - 1:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur]


def active() -> dict:
    """The Wi-Fi connection this computer is on: {"uuid", "device", "name", "powersave"} with
    powersave "on" / "off" / "" (unknown), or {} when it isn't on Wi-Fi (or nmcli isn't there)."""
    if not shutil.which("nmcli"):
        return {}
    r = _run(["nmcli", "-t", "-f", "UUID,TYPE,DEVICE,NAME", "connection", "show", "--active"])
    if r is None or r.returncode != 0:
        return {}
    for line in r.stdout.splitlines():
        uuid, kind, dev, name = (_split_terse(line, 4) + ["", "", "", ""])[:4]
        if kind in ("802-11-wireless", "wifi") and uuid:
            return {"uuid": uuid, "device": dev, "name": name, "powersave": _powersave(uuid, dev)}
    return {}


def _powersave(uuid: str, dev: str) -> str:
    # what the card is doing right now, when `iw` is installed: the surest answer
    if dev and shutil.which("iw"):
        r = _run(["iw", "dev", dev, "get", "power_save"])
        if r is not None and r.returncode == 0:
            m = re.search(r"power save:\s*(on|off)", r.stdout, re.I)
            if m:
                return m.group(1).lower()
    r = _run(["nmcli", "-g", "802-11-wireless.powersave", "connection", "show", uuid])
    value = (r.stdout.strip().lower() if r is not None and r.returncode == 0 else "")
    if "2" in value or "disable" in value:
        return "off"
    if "3" in value or "enable" in value:
        return "on"
    if "0" in value or "default" in value:
        g = _global_default()
        return "off" if g == "2" else "on" if g == "3" else "on"     # unset: the driver's choice, usually on
    return ""                                     # 1 / ignore: left to the driver; we can't tell


def _global_default() -> str:
    """wifi.powersave from NetworkManager's own config files ("" when not set)."""
    files = [Path("/etc/NetworkManager/NetworkManager.conf")]
    for d in ("/usr/lib/NetworkManager/conf.d", "/etc/NetworkManager/conf.d"):
        try:
            files += sorted(Path(d).glob("*.conf"))
        except OSError:
            pass
    found = ""
    for f in files:                               # later files win, like NetworkManager reads them
        try:
            for line in f.read_text(errors="replace").splitlines():
                m = re.match(r"\s*wifi\.powersave\s*=\s*(\d)", line)
                if m:
                    found = m.group(1)
        except OSError:
            pass
    return found


def keep_awake(conn: dict) -> tuple[bool, str]:
    """Switch power saving off for this Wi-Fi connection, for good. The Wi-Fi reconnects once
    (a few seconds) so the card picks it up. Returns (worked, a plain message for the owner)."""
    uuid, dev = conn.get("uuid", ""), conn.get("device", "")
    r = _run(["nmcli", "connection", "modify", uuid, "802-11-wireless.powersave", "2"], timeout=120)
    if r is None or r.returncode != 0:
        why = (r.stderr or r.stdout).strip() if r is not None else "nmcli didn't run"
        _log.warning("wifi power saving: modify failed: %s", why)
        if "privilege" in why.lower() or "not authorized" in why.lower():
            return False, "Not allowed (no password given?). Nothing was changed."
        return False, f"That didn't work: {why[:200]}"
    # apply it now: reapply keeps the connection up where NetworkManager allows; otherwise reconnect
    r = _run(["nmcli", "device", "reapply", dev], timeout=30) if dev else None
    if r is None or r.returncode != 0:
        r = _run(["nmcli", "connection", "up", uuid], timeout=60)
    _log.info("wifi power saving switched off")
    return True, ("Done: this computer's Wi-Fi now stays awake, so the cable boxes can always reach it. "
                  "(It stays that way after a restart.)")

"""Install Fedora's own Steam package (owner, 12 Dec: "full fat" Steam, not the Flatpak). Run as root through pkexec
by channel 97 (getsome/steamapp.py) and by Settings → System & fixes → Steam.

  install   Steam already installed → done. Otherwise, when the `steam` package isn't in the enabled repositories,
            add RPM Fusion (free + nonfree, Fedora's usual source for Steam) for this Fedora release; then
            `dnf install -y steam`.

Why not the Flatpak any more: on the owner's living-room PC the Flatpak refused a library folder on a second drive
("not a supported location"), even with filesystem access granted. The regular Steam has no sandbox in the way.

Prints one JSON object per line for the caller: {"status": "started" | "step" | "progress" | "done" | "error", ...}.
Standard library only (it runs as root with `python3 -I`). Takes no other arguments, so nothing the caller passes
reaches dnf.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys

RPMFUSION = "https://mirrors.rpmfusion.org/{kind}/fedora/rpmfusion-{kind}-release-{ver}.noarch.rpm"
SAFE_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


def say(**kw) -> None:
    print(json.dumps(kw), flush=True)


def tool(name: str) -> str:
    return shutil.which(name, path=SAFE_PATH) or ""


def run(cmd: list[str], timeout: float = 120) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None


def have(pkg: str) -> bool:
    r = run([tool("rpm") or "rpm", "-q", "--quiet", pkg], 30)
    return r is not None and r.returncode == 0


def fedora_version() -> str:
    r = run([tool("rpm") or "rpm", "-E", "%fedora"], 30)
    ver = r.stdout.strip() if r is not None and r.returncode == 0 else ""
    return ver if ver.isdigit() else ""


def available(dnf: str, pkg: str) -> bool:
    """Is the package in the enabled repositories (refreshes their lists if they're old)?"""
    r = run([dnf, "-q", "repoquery", "--available", pkg], 900)
    return r is not None and r.returncode == 0 and any(pkg in line for line in r.stdout.splitlines())


def stream(cmd: list[str], first: str) -> tuple[int, list[str]]:
    """Run dnf, passing on its progress: "[ 12/80]" (dnf5) or "12/80" at the end of a line (dnf4), as a
    percentage of the current stage (downloading, then installing)."""
    stage = first
    tail: list[str] = []
    try:
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                stdin=subprocess.DEVNULL, bufsize=1)
    except OSError as e:
        return 1, [str(e)]
    assert proc.stdout is not None
    buf, last = "", -1
    while True:                                   # dnf redraws progress with \r: read characters
        ch = proc.stdout.read(1)
        if not ch:
            break
        if ch not in "\r\n":
            buf += ch
            continue
        line, buf = buf.strip(), ""
        if not line:
            continue
        tail = (tail + [line])[-10:]
        low = line.lower()
        if "running transaction" in low and first == "Downloading Steam":
            if stage != "Installing Steam":
                stage, last = "Installing Steam", -1
                say(status="step", text=stage)
        m = (re.search(r"\[\s*(\d+)\s*/\s*(\d+)\s*\]", line) or re.match(r"\((\d+)/(\d+)\)", line)
             or re.search(r"\s(\d+)/(\d+)\s*$", line))
        if m and int(m.group(2)) > 0:
            pct = min(100, int(m.group(1)) * 100 // int(m.group(2)))
            if pct != last:
                last = pct
                say(status="progress", text=stage, pct=pct)
    return proc.wait(), tail


def install() -> int:
    say(status="started")
    if have("steam"):
        say(status="done", already=True)
        return 0
    dnf = tool("dnf")
    if not dnf:
        say(status="error", message="dnf isn't on this computer (is it Fedora?). Nothing was changed.")
        return 1
    if not have("rpmfusion-nonfree-release"):
        say(status="step", text="Looking for Steam in your software sources")
        if not available(dnf, "steam"):
            ver = fedora_version()
            if not ver:
                say(status="error", message="Couldn't tell which Fedora release this is. Nothing was changed.")
                return 1
            say(status="step", text="Adding RPM Fusion (Fedora's usual source for Steam)")
            urls = [RPMFUSION.format(kind=k, ver=ver) for k in ("free", "nonfree")
                    if not have(f"rpmfusion-{k}-release")]
            rc, tail = stream([dnf, "install", "-y"] + urls, "Adding RPM Fusion")
            if rc != 0:
                say(status="error", message="Adding RPM Fusion didn't work: " + (tail[-1] if tail else "dnf failed"))
                return 1
    say(status="step", text="Downloading Steam")
    rc, tail = stream([dnf, "install", "-y", "steam"], "Downloading Steam")
    if rc != 0 or not have("steam"):
        say(status="error", message="Installing Steam didn't work: " + (tail[-1] if tail else "dnf failed"))
        return 1
    say(status="done")
    return 0


if __name__ == "__main__":
    os.environ["PATH"] = SAFE_PATH
    if os.geteuid() != 0:
        say(status="error", message="needs to run as root (through pkexec)")
        sys.exit(2)
    if sys.argv[1:] == ["install"]:
        sys.exit(install())
    say(status="error", message="usage: install")
    sys.exit(2)

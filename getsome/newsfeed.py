"""News channels (74–76 by default): live news from the internet, played inside TV mode.

Owner's request (2 Dec): "special channels like VacuumTube that pull a live news feed and contain it within that
channel", as "its own little sub program so there is no online interaction with the rest of the program". So:

  * This module is the **only** part of TV mode that goes online, and it never runs inside TV mode. Tuning to a news
    channel starts it as a separate process (`getsome newsfeed KEY --status-fd N`); TV mode itself only reads a pipe.
  * The helper finds the live stream (a broadcaster's own stream address, BBC's media selector, or a YouTube live
    page through yt-dlp) and runs ffmpeg to copy it, untouched, into that pipe as MPEG-TS. TV mode's own player plays
    the pipe, so the picture appears in TV mode's window with the usual static in between: you never leave the app.
  * Status lines (JSON, one per line) go back on a second pipe: what it's doing, which source is on, what went wrong.
  * Changing channel kills the helper's whole process group (it, yt-dlp and ffmpeg) and nothing more goes online.
  * Off by default; Settings → News channels switches each one on. Not in XCable (owner, 2 Dec: XCable stays the
    original offline concept) and not on the Android cable box.

Tools it needs, downloaded into apps/ under the data folder the first time (sha256 checked against GitHub):
  yt-dlp  (github.com/yt-dlp/yt-dlp, the single-file Python build, run with our own Python) for YouTube pages, and
  deno    (github.com/denoland/deno) only if yt-dlp says YouTube needs a JavaScript runtime and none is installed
          (node on PATH is used if present). yt-dlp is updated (`--update`) at most once a day when a feed fails.
ffmpeg is the computer's own (the same one the rest of the program uses).

Feeds are tried in order (the last one that worked first). Nothing about this computer or its library is sent:
the requests are the same a web browser makes to play the stream.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import paths

_log = logging.getLogger("getsome.newsfeed")

YTDLP_REPO = "yt-dlp/yt-dlp"
YTDLP_ASSET = "yt-dlp"                   # the zipimport build: one ~3 MB file, runs with any Python ≥ 3.10
DENO_REPO = "denoland/deno"
DENO_ASSET = "deno-x86_64-unknown-linux-gnu.zip"
UPDATE_EVERY = 20 * 3600                 # seconds between yt-dlp self-updates (only tried after a failure)
STALL_SECONDS = 25                       # ffmpeg with no new data for this long: the feed is lost
FIRST_DATA_SECONDS = 15                  # a source that sends nothing for this long is skipped
YTDLP_TIMEOUT = 45                       # seconds for yt-dlp to find a YouTube live stream
CACHE_FOR = 45 * 60                      # a stream address found ahead of time is used for this long (TV mode looks
                                         # them up every 30 min, and when you land next to a news channel)
BROWSER_UA = "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0"


@dataclass(frozen=True)
class Source:
    label: str          # what the screen says is on ("Global News")
    kind: str           # "url" (a stream address) | "bbc" (BBC media selector id) | "youtube" (a live page)
    target: str
    referer: str = ""   # some broadcasters' streams only answer players that say which page they're on
    mine: bool = False  # the owner's own link, pasted in Settings (always tried first)

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.target}"


@dataclass(frozen=True)
class Feed:
    key: str
    name: str           # Settings and the guide
    short: str          # the channel's name in TV mode (neon text, guide cell)
    number: int         # default channel number
    radio: bool         # sound only (a drawn card instead of a picture)
    blurb: str          # the guide's line and the banner
    sources: tuple[Source, ...] = field(default_factory=tuple)

    @property
    def on_key(self) -> str:
        return f"news_{self.key}_on"

    @property
    def channel_key(self) -> str:
        return f"news_{self.key}_channel"


FEEDS: tuple[Feed, ...] = (
    Feed("aje", "Al Jazeera English", "AL JAZEERA", 74, False, "24-hour international news, live from Doha",
         (Source("Al Jazeera English", "url", "https://live-hls-web-aje.getaj.net/AJE/index.m3u8",
                 "https://www.aljazeera.com/live"),
          Source("Al Jazeera English", "youtube", "https://www.youtube.com/@aljazeeraenglish/live"),
          # its 24/7 YouTube stream by address (owner, 2 Dec: plays in the browser when the others don't)
          Source("Al Jazeera English", "youtube", "https://www.youtube.com/watch?v=gCNeDWCI0vo"))),
    # BBC News TV isn't free outside the UK and US; the World Service on the radio is, everywhere (owner's choice)
    Feed("bbc", "BBC World Service (radio)", "BBC WORLD SERVICE", 75, True,
         "International news and current affairs on the radio, live from London",
         (Source("BBC World Service", "bbc", "bbc_world_service"),
          Source("BBC World Service", "url", "https://as-hls-ww-live.akamaized.net/pool_904/live/ww/bbc_world_service/"
                 "bbc_world_service.isml/bbc_world_service-audio%3d96000.norewind.m3u8"),
          Source("BBC World Service", "url", "https://as-hls-ww-live.akamaized.net/pool_87948813/live/ww/"
                 "bbc_world_service/bbc_world_service.isml/bbc_world_service-audio%3d96000.norewind.m3u8"),
          Source("BBC World Service", "url", "http://stream.live.vc.bbcmedia.co.uk/bbc_world_service"))),
    # whichever Canadian 24-hour stream is on the air (owner: "whatever source we can reliably mirror")
    Feed("ca", "Global News / CBC News (Canada)", "CANADA NEWS", 76, False,
         "Canadian news, live: Global News, or CBC News when Global is off the air",
         (Source("Global News", "youtube", "https://www.youtube.com/@globalnews/live"),
          Source("CBC News", "youtube", "https://www.youtube.com/@CBCNews/live"))),
)

BY_KEY = {f.key: f for f in FEEDS}

# The owner's own live channels (owner, 2 Dec): no built-in sources, just the link pasted in Settings and a name
# the owner picks. Settings keys news_<key>_on / _channel / _link / _name, like the news channels. Seven of them, so
# that with the news channels the whole of 70–79 is live channels (owner: "make it an even 10").
CUSTOM: tuple[tuple[str, int], ...] = (("my1", 77), ("my2", 78), ("my3", 79), ("my4", 70), ("my5", 71),
                                       ("my6", 72), ("my7", 73))


def custom_feed(key: str, number: int, s: dict | None = None) -> Feed:
    if s is None:
        from . import settings

        s = settings.load()
    number = int(s.get(f"news_{key}_channel") or number)
    name = " ".join(str(s.get(f"news_{key}_name") or "").split())[:40] or f"Live {number}"
    link = str((_LINKS.get(key) if key in _LINKS else s.get(f"news_{key}_link")) or "").strip()
    src = link_source(Feed(key, name, name.upper(), number, False, ""), link) if link else None
    host = _host_of(src.target)[0].removeprefix("www.") if src else ""
    return Feed(key, name, name.upper(), number, False, f"Live from {host}" if host else "No link yet")


def all_feeds(s: dict | None = None) -> list[Feed]:
    """The news channels, then the owner's own live channels (names from Settings)."""
    if s is None:
        from . import settings

        s = settings.load()
    return list(FEEDS) + [custom_feed(k, n, s) for k, n in CUSTOM]


def feed_of(key: str) -> Feed | None:
    if key in BY_KEY:
        return BY_KEY[key]
    return next((f for f in all_feeds() if f.key == key), None)


class NewsError(Exception):
    """kind: offline | geo | notlive | blocked | tools | failed (| nolink). The message is plain words for the screen."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


# --------------------------------------------------------------------------- settings side (no network)

def enabled(s: dict | None = None) -> list[tuple[Feed, int]]:
    """(feed, channel number) for every news channel switched on in Settings (or in `s`: a cable box passes
    the head-end's). Never in XCable."""
    if paths.XCABLE:
        return []
    if s is None:
        from . import settings

        s = settings.load()
    out = []
    for f in all_feeds(s):
        n = int(s.get(f.channel_key) or 0)
        if s.get(f.on_key) and n > 0:
            out.append((f, n))
    return out


def apps_dir() -> Path:
    return paths.data_dir() / "apps"


def ytdlp_path() -> Path:
    return apps_dir() / YTDLP_ASSET


def deno_path() -> Path:
    return apps_dir() / "deno" / "deno"


def log_path() -> Path:
    return paths.data_dir() / "logs" / "newsfeed.log"


def _state_path() -> Path:
    return apps_dir() / "newsfeed.json"


def _state() -> dict:
    try:
        return json.loads(_state_path().read_text())
    except (OSError, ValueError):
        return {}


def _save_state(**kw) -> None:
    data = _state()
    data.update(kw)
    try:
        _state_path().parent.mkdir(parents=True, exist_ok=True)
        _state_path().write_text(json.dumps(data, indent=1))
    except OSError as e:
        _log.debug("state: %s", e)


def tools_ready() -> bool:
    return ytdlp_path().is_file()


def needs_ytdlp(feed: Feed) -> bool:
    return any(s.kind == "youtube" for s in feed.sources)


# A cable box plays the head-end's live channels (they belong to its schedule): TV mode puts their links here and
# the helper gets them as --link (the helper otherwise reads this computer's own settings).
SHARED_LINKS: dict[str, str] | None = None


def helper_cmd(*args: str) -> list[str]:
    links = [a for k, v in sorted((SHARED_LINKS or {}).items()) for a in ("--link", f"{k}={v or ''}")]
    return [sys.executable, "-m", "getsome", "newsfeed", *args, *links]


def start_helper(feed: Feed, video_fd: int, status_fd: int) -> subprocess.Popen:
    """TV mode: start the helper for one feed. Its stdout is the picture pipe, status_fd its status pipe. It runs
    in its own session so stop() takes yt-dlp and ffmpeg down with it."""
    log_path().parent.mkdir(parents=True, exist_ok=True)
    try:
        if log_path().exists() and log_path().stat().st_size > 2_000_000:
            log_path().replace(log_path().with_name("newsfeed.log.1"))
    except OSError:
        pass
    log = open(log_path(), "ab")
    try:
        return subprocess.Popen(helper_cmd(feed.key, "--status-fd", str(status_fd)), stdin=subprocess.DEVNULL,
                                stdout=video_fd, stderr=log, pass_fds=(status_fd,), start_new_session=True,
                                cwd=str(paths.APP_DIR.parent))
    finally:
        log.close()


def start_prefetch(keys: list[str]) -> subprocess.Popen:
    """TV mode: look the feeds' stream addresses up ahead of time, in the helper (a separate process), quietly."""
    log_path().parent.mkdir(parents=True, exist_ok=True)
    log = open(log_path(), "ab")
    try:
        return subprocess.Popen(helper_cmd("--prefetch", *keys), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=log, start_new_session=True, cwd=str(paths.APP_DIR.parent))
    finally:
        log.close()


def stop(proc: subprocess.Popen | None) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        os.killpg(proc.pid, signal.SIGTERM)
    except OSError:
        proc.terminate()


# --------------------------------------------------------------------------- the helper process (online)

class _Say:
    def __init__(self, fd: int | None):
        self.f = os.fdopen(fd, "w", buffering=1) if fd is not None else None

    def close(self) -> None:
        if self.f is not None:
            try:
                self.f.close()
            except OSError:
                pass
            self.f = None

    def __call__(self, state: str, **kw) -> None:
        kw["state"] = state
        line = json.dumps(kw)
        _log.info("status: %s", line)
        if self.f is not None:
            try:
                self.f.write(line + "\n")
            except OSError:
                pass


def _host_of(url: str) -> tuple[str, int]:
    u = urllib.parse.urlparse(url)
    return u.hostname or "", u.port or (443 if u.scheme == "https" else 80)


def _reachable(url: str, timeout: float = 5) -> str:
    """"ok", "noname" (the server's name doesn't look up: that server is gone, or there's no network at all) or
    "noconnect". Only when every source says "noname" is the computer taken to be offline."""
    host, port = _host_of(url)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return "noname"
    for fam, typ, proto, _c, addr in infos[:2]:
        try:
            with socket.socket(fam, typ, proto) as s:
                s.settimeout(timeout)
                s.connect(addr)
                return "ok"
        except OSError:
            continue
    return "noconnect"


def _http_json(url: str, timeout: float = 20):
    import urllib.request

    from .updater import _ssl_context

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
        return json.loads(r.read())


# ---- tools

def _github_asset(repo: str, asset: str, target: Path, progress: Callable[[str], None]) -> Path:
    """The newest release's file from GitHub, checked against the sha256 GitHub publishes for it."""
    import hashlib

    from .vacuumtube import _http, Offline, VTError

    url, want, size = f"https://github.com/{repo}/releases/latest/download/{asset}", "", 0
    try:
        with _http(f"https://api.github.com/repos/{repo}/releases/latest") as r:
            rel = json.loads(r.read())
        a = next((x for x in rel.get("assets", []) if x.get("name") == asset), None)
        if a:
            url, size = a["browser_download_url"], int(a.get("size") or 0)
            d = str(a.get("digest") or "")
            want = d.split(":", 1)[1].lower() if d.startswith("sha256:") else ""
    except (VTError, ValueError, KeyError) as e:
        _log.warning("release details for %s unavailable (%s): downloading directly", repo, e)
    if not want and repo == YTDLP_REPO:
        try:                                # yt-dlp also publishes its checksums as a file next to the downloads
            with _http(f"https://github.com/{repo}/releases/latest/download/SHA2-256SUMS", "text/plain") as r:
                for ln in r.read().decode(errors="replace").splitlines():
                    parts = ln.split()
                    if len(parts) == 2 and parts[1].lstrip("*") == asset:
                        want = parts[0].lower()
        except (VTError, OSError) as e:
            _log.warning("no checksum list for %s (%s)", repo, e)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(f".{target.name}.download")
    h, done = hashlib.sha256(), 0
    try:
        with _http(url, "application/octet-stream", timeout=60) as r, open(part, "wb") as f:
            size = size or int(r.headers.get("Content-Length") or 0)
            last = 0.0
            while True:
                chunk = r.read(1 << 18)
                if not chunk:
                    break
                h.update(chunk)
                f.write(chunk)
                done += len(chunk)
                if time.monotonic() - last > 0.4:
                    last = time.monotonic()
                    progress(f"{done / 1e6:.0f} of {size / 1e6:.0f} MB" if size else f"{done / 1e6:.0f} MB")
    except (OSError, Offline) as e:
        part.unlink(missing_ok=True)
        raise NewsError("offline", f"The download stopped ({e})") from e
    if want and h.hexdigest() != want:
        part.unlink(missing_ok=True)
        raise NewsError("tools", "A download was damaged on the way (checksum didn't match)")
    if size and done < size:
        part.unlink(missing_ok=True)
        raise NewsError("offline", "A download was cut short")
    os.replace(part, target)
    _log.info("saved %s", target)
    return target


def get_ytdlp(progress: Callable[[str], None]) -> Path:
    progress("Getting yt-dlp")
    p = _github_asset(YTDLP_REPO, YTDLP_ASSET, ytdlp_path(), lambda s: progress(f"Getting yt-dlp  {s}"))
    p.chmod(0o755)
    _save_state(ytdlp_updated=time.time())
    return p


def get_deno(progress: Callable[[str], None]) -> Path:
    import zipfile

    progress("Getting deno")
    z = _github_asset(DENO_REPO, DENO_ASSET, apps_dir() / DENO_ASSET, lambda s: progress(f"Getting deno  {s}"))
    try:
        with zipfile.ZipFile(z) as zf:
            data = zf.read("deno")
    except (OSError, KeyError, zipfile.BadZipFile) as e:
        raise NewsError("tools", f"The deno download wasn't usable ({e})") from e
    finally:
        z.unlink(missing_ok=True)
    out = deno_path()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(".deno.part")
    tmp.write_bytes(data)
    tmp.chmod(0o755)
    os.replace(tmp, out)
    return out


def _js_args() -> list[str]:
    """yt-dlp's JavaScript runtime for YouTube: our deno, the computer's deno, or the computer's node."""
    if deno_path().is_file():
        return ["--js-runtimes", f"deno:{deno_path()}"]
    if shutil.which("deno"):
        return []                                       # yt-dlp's default
    node = shutil.which("node")
    if node:
        return ["--no-js-runtimes", "--js-runtimes", f"node:{node}"]
    return []


def _have_js() -> bool:
    return deno_path().is_file() or bool(shutil.which("deno") or shutil.which("node"))


def ensure_tools(progress: Callable[[str], None], deno: bool = False) -> None:
    if not ytdlp_path().is_file():
        get_ytdlp(progress)
    if deno and not _have_js():
        get_deno(progress)


def update_ytdlp(progress: Callable[[str], None]) -> bool:
    """yt-dlp's own updater, at most once in UPDATE_EVERY. True if it ran."""
    if time.time() - float(_state().get("ytdlp_updated") or 0) < UPDATE_EVERY:
        return False
    progress("Updating yt-dlp")
    _save_state(ytdlp_updated=time.time())
    try:
        r = subprocess.run([sys.executable, str(ytdlp_path()), "--update"], capture_output=True, text=True,
                           timeout=120, stdin=subprocess.DEVNULL)
        _log.info("yt-dlp --update: %s", (r.stdout + r.stderr).strip()[-400:])
    except (OSError, subprocess.SubprocessError) as e:
        _log.warning("yt-dlp --update: %s", e)
        get_ytdlp(progress)
    return True


# ---- finding the stream

def _resolve_bbc(vpid: str) -> list[str]:
    """BBC's own media selector: the current stream addresses for a station, best first."""
    last: Exception | None = None
    for mediaset in ("pc", "apple-ipad-hls"):
        url = (f"https://open.live.bbc.co.uk/mediaselector/6/select/version/2.0/mediaset/{mediaset}/vpid/{vpid}"
               "/format/json")
        try:
            data = _http_json(url)
        except Exception as e:                      # HTTP errors carry a JSON "result" too
            last = e
            continue
        if data.get("result") in ("geolocation", "selectionunavailable"):
            raise NewsError("geo", "The BBC says this stream isn't available here")
        found = []
        for m in sorted(data.get("media", []), key=lambda m: -int(m.get("bitrate") or 0)):
            for c in m.get("connection", []):
                if c.get("transferFormat") == "hls" and c.get("href", "").startswith("https"):
                    found.append(c["href"])
        if found:
            return found
    raise NewsError("failed", f"The BBC's stream list didn't answer ({last})" if last else "No BBC stream found")


_YT_ERRORS = (
    (re.compile(r"not currently live|will begin|premieres in|live event will|is offline|no live", re.I), "notlive",
     "isn't live on YouTube right now"),
    (re.compile(r"not (made )?available in your country|geo.?restrict|blocked it in your country", re.I), "geo",
     "isn't available in this country"),
    (re.compile(r"confirm you.?re not a bot|sign in to confirm|HTTP Error 429|too many requests", re.I), "blocked",
     "YouTube is refusing automatic players right now"),
    (re.compile(r"getaddrinfo|Name or service not known|Temporary failure in name resolution|Network is unreachable",
                re.I), "offline", "No internet connection"),
)

_JS_HINTS = re.compile(r"javascript runtime|js runtime|n challenge|signature|requested format is not available|"
                       r"only images are available|formats may be missing", re.I)


def _resolve_youtube(page: str, say: _Say, label: str) -> list[str]:
    def run() -> subprocess.CompletedProcess:
        cmd = [sys.executable, str(ytdlp_path()), "--ignore-config", "-g", "--no-playlist",
               "-f", "b[height<=1080][protocol^=m3u8]/b[height<=1080]/bv*[height<=1080]+ba/b",
               "--remote-components", "ejs:github", *_js_args(), page]
        _log.info("$ %s", " ".join(cmd))
        return subprocess.run(cmd, capture_output=True, text=True, timeout=YTDLP_TIMEOUT, stdin=subprocess.DEVNULL)

    def classify(r: subprocess.CompletedProcess) -> NewsError:
        full = (r.stderr or "").strip()
        _log.warning("yt-dlp for %s:\n%s", page, full[-1500:])
        err = "\n".join(ln for ln in full.splitlines() if "ERROR" in ln) or full   # not its passing warnings
        for rx, kind, msg in _YT_ERRORS:
            if rx.search(err):
                return NewsError(kind, msg if kind == "offline" else f"{label} {msg}")
        tail = [ln for ln in err.splitlines() if "ERROR" in ln] or err.splitlines() or ["no details"]
        return NewsError("failed", tail[-1].replace("ERROR: ", "")[:160])

    say("resolving", source=label, step="Finding the live stream")
    try:
        ensure_tools(lambda s: say("setup", step=s))
        r = run()
        if r.returncode != 0 or not r.stdout.strip():
            e = classify(r)
            if e.kind in ("failed", "blocked") and (_JS_HINTS.search(r.stderr or "") or e.kind == "failed"):
                if not _have_js():
                    ensure_tools(lambda s: say("setup", step=s), deno=True)
                    say("resolving", source=label, step="Finding the live stream")
                    r = run()
                if (r.returncode != 0 or not r.stdout.strip()) and update_ytdlp(lambda s: say("setup", step=s)):
                    say("resolving", source=label, step="Finding the live stream")
                    r = run()
            if r.returncode != 0 or not r.stdout.strip():
                raise classify(r)
    except subprocess.TimeoutExpired as e:
        raise NewsError("failed", "YouTube took too long to answer") from e
    except OSError as e:
        raise NewsError("tools", f"yt-dlp wouldn't run ({e})") from e
    urls = [ln.strip() for ln in r.stdout.splitlines() if ln.strip().startswith("http")]
    if not urls:
        raise NewsError("failed", "yt-dlp found no stream")
    return urls[:2]


def resolve(src: Source, say: _Say) -> list[str]:
    """One source -> the stream address(es) ffmpeg reads (two = separate picture and sound)."""
    if src.kind == "url":
        return [src.target]
    if src.kind == "bbc":
        return _resolve_bbc(src.target)[:1]
    if src.kind == "youtube":
        return _resolve_youtube(src.target, say, src.label)
    raise NewsError("failed", f"unknown source kind {src.kind}")


# ---- relaying it

def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise NewsError("tools", "ffmpeg isn't on this computer")
    return exe


def relay(urls: list[str], say: _Say, label: str, out_fd: int = 1, seconds: float | None = None,
          referer: str = "") -> str:
    """Copy the stream into out_fd as MPEG-TS (no re-encoding). Returns "early" if nothing ever came (try the next
    source), "lost" if it was streaming and stopped, "done" when `seconds` ran out (a test)."""
    cmd = [_ffmpeg(), "-nostdin", "-hide_banner", "-loglevel", "warning", "-progress", "pipe:2", "-nostats"]
    for u in urls:
        if u.startswith("http"):
            cmd += ["-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "4",
                    "-rw_timeout", str(STALL_SECONDS * 1_000_000), "-user_agent", BROWSER_UA]
            if referer:
                origin = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(referer))
                cmd += ["-referer", referer, "-headers", f"Origin: {origin}\r\n"]
        if ".m3u8" in u or "manifest" in u:
            cmd += ["-live_start_index", "-2"]          # a little behind live: starts sooner, still smooth
        cmd += ["-i", u]
    if len(urls) > 1:
        cmd += ["-map", "0:v:0", "-map", "1:a:0"]
    if seconds:
        cmd += ["-t", str(seconds)]
    cmd += ["-c", "copy", "-f", "mpegts", "-mpegts_flags", "+resend_headers", "pipe:1"]
    _log.info("$ %s", " ".join(c if not c.startswith("http") else c.split("?")[0] + "?…" for c in cmd))
    say("connecting", source=label, step="Tuning in")
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=out_fd, stderr=subprocess.PIPE,
                            start_new_session=False)
    started, streaming, last_size, last_change = time.monotonic(), False, 0, time.monotonic()
    import selectors

    sel = selectors.DefaultSelector()
    sel.register(proc.stderr, selectors.EVENT_READ)
    buf = b""
    try:
        while True:
            ready = sel.select(timeout=2)
            if ready:
                chunk = os.read(proc.stderr.fileno(), 65536)
                if not chunk:
                    break
                buf += chunk
                *lines, buf = buf.split(b"\n")
                for ln in lines:
                    s = ln.decode(errors="replace").strip()
                    if s.startswith("total_size="):
                        try:
                            size = int(s.split("=", 1)[1])
                        except ValueError:
                            continue
                        if size > last_size:
                            last_size, last_change = size, time.monotonic()
                            if not streaming and size > 0:
                                streaming = True
                                say("streaming", source=label)
                    elif s and "=" not in s.split(" ", 1)[0]:
                        _log.info("ffmpeg: %s", s)
            now = time.monotonic()
            if not streaming and now - started > FIRST_DATA_SECONDS:
                _log.warning("%s sent nothing in %d s", label, FIRST_DATA_SECONDS)
                break
            if streaming and now - last_change > STALL_SECONDS:
                _log.warning("%s stalled", label)
                break
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
        proc.wait()
    _log.info("ffmpeg ended (exit %s, %d bytes)", proc.returncode, last_size)
    if seconds and streaming:
        return "done"
    return "lost" if streaming else "early"


# Links typed in Settings but not saved yet (the Test button passes them with --link KEY=URL)
_LINKS: dict[str, str] = {}

_DIRECT = re.compile(r"\.(m3u8|mpd|ts|mp3|aac|m4a|ogg|opus|flv)$", re.I)


def user_link(feed: Feed) -> str:
    """The owner's own stream link for this feed (Settings → News channels), or ""."""
    if feed.key in _LINKS:
        return _LINKS[feed.key].strip()
    from . import settings

    return str(settings.load().get(f"news_{feed.key}_link") or "").strip()


def link_source(feed: Feed, link: str) -> Source | None:
    """A pasted link as a source: a stream address (…m3u8, …mp3, an Icecast stream) is played as it is; anything
    else (a YouTube video or channel page, or another site's page) goes through yt-dlp."""
    link = link.strip()
    if link and "://" not in link and "." in link.split("/")[0]:
        link = "https://" + link                       # "youtube.com/watch?v=…" copied without the start
    if not link.lower().startswith(("http://", "https://")) or " " in link:
        return None
    path = urllib.parse.urlsplit(link).path
    host = _host_of(link)[0].lower()
    page = any(h in host for h in ("youtube.", "youtu.be"))
    direct = not page and (_DIRECT.search(path) or "icecast" in host or "/stream" in path.lower())
    labels = list(dict.fromkeys(x.label for x in feed.sources))
    label = (labels[0] if len(labels) == 1 else           # "Canada News" when it could be either
             feed.short.title() if labels else feed.name)  # the owner's own channels: their name
    return Source(label, "url" if direct else "youtube", link, mine=True)


def sources(feed: Feed) -> list[Source]:
    """The owner's pasted link (if any) first, then the feed's sources, or the ones in
    ~/.config/getsome/news_sources.json if that file names this feed:
    {"aje": [{"label": "Al Jazeera English", "kind": "url", "target": "https://…"}]}. For when a broadcaster
    moves its stream before an update catches up, and for testing."""
    mine = link_source(feed, user_link(feed))
    first = [mine] if mine else []
    try:
        data = json.loads((paths.config_dir() / "news_sources.json").read_text())
        extra = [Source(str(x.get("label") or feed.short), str(x["kind"]), str(x["target"]))
                 for x in data.get(feed.key, [])]
        if extra:
            return first + extra
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        _log.warning("news_sources.json ignored: %s", e)
    return first + [x for x in feed.sources if not mine or x.target != mine.target]


def _ordered(feed: Feed) -> list[Source]:
    """The owner's own link first (always), then the source that worked last time."""
    good = _state().get("good", {}).get(feed.key)
    srcs = sources(feed)
    srcs.sort(key=lambda s: 0 if s.mine else 1 if s.key == good else 2)
    return srcs


def _remember(feed: Feed, src: Source) -> None:
    good = dict(_state().get("good", {}))
    good[feed.key] = f"{src.kind}:{src.target}"
    _save_state(good=good)


def run(key: str, status_fd: int | None = None, test: bool = False) -> int:
    """The helper's main: exit 0 = test passed, 3 = was streaming and stopped (TV mode tunes in again),
    1/2 = couldn't (the last status line says why)."""
    say = _Say(status_fd)
    try:
        return _run(key, say, test)
    finally:
        say.close()                                     # TV mode sees the end of the status pipe


def _cache() -> dict:
    return dict(_state().get("found", {}))


def _expires(urls: list[str]) -> float:
    """YouTube's stream addresses say when they stop working (expire/<unix time>)."""
    found = [int(m.group(1)) for u in urls for m in [re.search(r"expire[/=](\d{9,})", u)] if m]
    return min(found) if found else float("inf")


def _cached(feed: Feed) -> tuple[Source, list[str]] | None:
    """A stream address found ahead of time (prefetch), if it's still fresh."""
    e = _cache().get(feed.key)
    if not e:
        return None
    srcs = sources(feed)
    src = next((x for x in srcs if x.key == e.get("source")), None)
    now = time.time()
    if any(x.mine for x in srcs) and src is not None and not src.mine:
        return None                                     # a link was pasted since: that one goes first
    if src is None or now - float(e.get("at") or 0) > CACHE_FOR or _expires(e.get("urls") or []) - now < 600:
        return None
    return src, list(e["urls"])


def _store(feed: Feed, src: Source | None, urls: list[str] | None) -> None:
    found = _cache()
    if src is None:
        found.pop(feed.key, None)
    else:
        found[feed.key] = {"source": src.key, "urls": urls, "at": time.time()}
    _save_state(found=found)


def _play(feed: Feed, src: Source, urls: list[str], say: _Say, test: bool) -> str:
    if not test:
        return relay(urls, say, src.label, referer=src.referer)
    null = os.open(os.devnull, os.O_WRONLY)
    try:
        return relay(urls, say, src.label, out_fd=null, seconds=6, referer=src.referer)
    finally:
        os.close(null)


def _finish(feed: Feed, src: Source, say: _Say, test: bool, mine_failed: bool = False) -> int:
    _remember(feed, src)
    if test:
        say("ok", source="your link" if src.mine else src.label,
            note="your link didn't play, so it used the built-in stream" if mine_failed else "")
        return 0
    say("lost", source=src.label)
    return 3


def _run(key: str, say: _Say, test: bool) -> int:
    feed = feed_of(key)
    if feed is None:
        say("error", kind="failed", message=f"No news feed called {key!r}")
        return 1
    if not sources(feed):
        say("error", kind="nolink", message="This channel has no stream link yet")
        return 1
    hit = None if test else _cached(feed)
    if hit:                                             # found ahead of time: straight to the stream
        src, urls = hit
        _log.info("%s: using the stream found ahead of time (%s)", feed.key, src.label)
        if _play(feed, src, urls, say, test) != "early":
            return _finish(feed, src, say, test)
        _store(feed, None, None)                        # it had gone stale: look it up again below
    errors: list[NewsError] = []
    reach: list[str] = []
    mine_failed = False
    for src in _ordered(feed):
        try:
            r = _reachable(src.target if src.kind != "bbc" else "https://open.live.bbc.co.uk/")
            reach.append(r)
            if r != "ok":
                raise NewsError("failed", f"Couldn't reach {src.label}")
            urls = resolve(src, say)
            if src.kind != "url":
                _store(feed, src, urls)
            res = _play(feed, src, urls, say, test)
        except NewsError as e:
            _log.warning("%s (%s %s): %s", feed.key, src.kind, src.target, e)
            errors.append(e)
            mine_failed = mine_failed or src.mine
            continue                                    # one source failing never stops the next one
        if res == "early":
            _store(feed, None, None)
            errors.append(NewsError("failed", f"{src.label} sent nothing"))
            mine_failed = mine_failed or src.mine
            continue
        return _finish(feed, src, say, test, mine_failed)
    if reach and all(r == "noname" for r in reach) and not _reachable_any():
        say("error", kind="offline", message="No internet connection")
        return 2
    best = next((e for e in errors if e.kind in ("geo", "blocked", "tools", "notlive")), None)
    if best is None:
        names = " or ".join(["your link"] * mine_failed + list(dict.fromkeys(s.label for s in sources(feed)
                                                                          if not s.mine)))
        best = NewsError("failed", f"Couldn't get {names} to play. The internet itself is working.")
    say("error", kind=best.kind, message=str(best))
    return 1


def _reachable_any() -> bool:
    """Is there a network at all? (Every news source's server name failing to look up.) Asks the other feeds'
    servers, so no new address is contacted."""
    for f in FEEDS:
        for src in sources(f):
            if src.kind != "bbc" and _reachable(src.target, timeout=3) == "ok":
                return True
    return False


def prefetch(keys: list[str]) -> None:
    """Find the feeds' live stream addresses ahead of time (TV mode runs this every 30 min, and when you land next to
    a news channel), so tuning in skips the slow part. Only looks the streams up: no video is downloaded."""
    say = _Say(None)
    for key in keys:
        feed = feed_of(key)
        if feed is None or _cached(feed):
            continue
        for src in _ordered(feed):
            if src.kind == "url":
                break                                   # nothing to look up: it plays the address as it is
            try:
                if _reachable(src.target if src.kind != "bbc" else "https://open.live.bbc.co.uk/") != "ok":
                    continue
                _store(feed, src, resolve(src, say))
                _log.info("%s: found ahead of time (%s)", feed.key, src.label)
                break
            except NewsError as e:
                _log.info("%s: couldn't find %s ahead of time: %s", feed.key, src.label, e)


def main(argv: list[str]) -> int:
    """`getsome newsfeed KEY [--status-fd N]` (TV mode), `--test KEY…` (Settings), `--get-tools` (Settings)."""
    import argparse

    ap = argparse.ArgumentParser(prog="getsome newsfeed")
    ap.add_argument("keys", nargs="*")
    ap.add_argument("--status-fd", type=int)
    ap.add_argument("--test", action="store_true", help="check each feed for a few seconds and say which work")
    ap.add_argument("--get-tools", action="store_true", help="download yt-dlp (and deno if needed) now")
    ap.add_argument("--prefetch", action="store_true", help="find the feeds' stream addresses ahead of time")
    ap.add_argument("--link", action="append", default=[], metavar="KEY=URL",
                    help="use this stream link for a feed instead of the saved one (Settings' Test button)")
    a = ap.parse_args(argv)
    for x in a.link:
        k, _, url = x.partition("=")
        _LINKS[k] = url
    fmt = "%(asctime)s %(levelname)s %(name)s: %(message)s"
    if a.status_fd is not None or a.prefetch:          # TV mode: stderr is logs/newsfeed.log
        logging.basicConfig(level=logging.INFO, format=fmt, stream=sys.stderr, force=True)
    else:                                               # Settings reads stdout: keep it to the result lines
        log_path().parent.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(level=logging.INFO, format=fmt, filename=str(log_path()), force=True)
    if a.status_fd is not None:
        signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # TV mode went away: stop at once
    if a.prefetch:
        prefetch(a.keys or [f.key for f in FEEDS])
        return 0
    if a.get_tools:
        try:
            ensure_tools(lambda s: print(s, flush=True), deno=False)
            print("READY", flush=True)
            return 0
        except NewsError as e:
            print(f"FAILED {e}", flush=True)
            return 1
    if a.test:
        rc = 0
        for k in a.keys or [f.key for f in FEEDS]:
            r, w = os.pipe()
            run(k, w, test=True)                        # closes w
            with os.fdopen(r) as f:
                lines = [json.loads(x) for x in f.read().splitlines() if x.strip()]
            last = lines[-1] if lines else {}
            name = f.name if (f := feed_of(k)) else k
            if last.get("state") == "ok":
                note = f" ({last['note']})" if last.get("note") else ""
                print(f"OK {k} {name}: {last.get('source', '')} is on the air{note}", flush=True)
            else:
                print(f"FAILED {k} {name}: {last.get('message', 'no answer')}", flush=True)
                rc = 1
        return rc
    if len(a.keys) != 1:
        ap.error("one feed key")
    return run(a.keys[0], a.status_fd)

"""Head-end: share this computer's channels with cable boxes on the home network.

A cable box (another computer running Neon Cable 42, see cablebox.py) asks the head-end what is on,
and streams the files from it; it draws everything else itself. Nothing leaves the home network,
nothing is converted (so the head-end barely works), and there are no accounts.

  UDP 4243  discovery: a box broadcasts b"NC42?" and every head-end answers with its hello JSON
  TCP 4242  HTTP (also reachable over Tailscale, at the address tailscale() finds, for away from home):
    GET  /api/hello                        no auth: name, version, whether pairing is open
    POST /api/pair    {"code", "box"}      the 6-digit code shown in Settings -> a token
    POST /api/call    {"fn", "args"}       token: schedule questions (CALLS below); "box_report" is a box
                                           saying what it's on, answered with this computer's status
    GET  /f/<token>/<quoted path>          token: one file, with HTTP Range (seeking)
    GET  /api/boxes                        this computer only (loopback): the boxes' live status, for Settings
    POST /api/boxes/update {"ids"}         this computer only: ask those boxes to run their own updater (the
                                           box hears it in its next report's answer, "update_now")

Security: only paired boxes (token in the request), and only files inside the folders that make up
the channels (Neon Cable 42's data folder, the library and movie folders, channels' own ad and
infomercial folders), checked after resolving symlinks.
Fedora Workstation's firewall allows ports 1025-65535 by default, so nothing needs opening there.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import json
import logging
import os
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

from . import paths

_log = logging.getLogger("getsome.headend")
PORT, DISCOVERY_PORT = (4252, 4253) if paths.XCABLE else (4242, 4243)   # editions never mix
PROTOCOL = 1
PAIR_MINUTES = 10


# ------------------------------------------------------------------ pairing (shared with the GUI via files)

def _boxes_file() -> Path:
    return paths.config_dir() / "cable_boxes.json"


def _code_file() -> Path:
    return paths.config_dir() / "pair_code.json"


def paired_boxes() -> dict:
    try:
        return json.loads(_boxes_file().read_text())
    except (OSError, ValueError):
        return {}


def forget_boxes() -> None:
    _boxes_file().unlink(missing_ok=True)


def new_pair_code() -> str:
    """Called by Settings: a 6-digit code the box must enter within PAIR_MINUTES."""
    code = f"{secrets.randbelow(1_000_000):06d}"
    paths.ensure_dirs()
    _code_file().write_text(json.dumps({"code": code, "until": time.time() + PAIR_MINUTES * 60}))
    return code


def close_pairing() -> None:
    _code_file().unlink(missing_ok=True)


def _pair(code: str, box: str) -> str | None:
    try:
        c = json.loads(_code_file().read_text())
    except (OSError, ValueError):
        return None
    if time.time() > c.get("until", 0) or not secrets.compare_digest(str(code).strip(), c.get("code", "")):
        return None
    token = secrets.token_urlsafe(24)
    boxes = paired_boxes()
    boxes[token] = {"name": (box or "cable box")[:60], "added": dt.datetime.now().isoformat(timespec="seconds")}
    _boxes_file().write_text(json.dumps(boxes, indent=1))
    close_pairing()
    return token


# ------------------------------------------------------------------ what the box may ask

def _allowed_roots() -> list[str]:
    from . import model, settings

    s = settings.load()
    roots = [paths.data_dir()] + [Path(f) for f in s.get("library_folders", []) + s.get("movie_folders", [])
                                  + s.get("commercial_folders", []) + s.get("music_folders", [])
                                  + s.get("book_folders", [])]
    for c in model.load():
        roots += [Path(f) for f in (c.ad_folder, c.infomercials) if f]
        roots += [Path(sh.folder) for sh in c.all_show_refs()]
        roots += [Path(m).parent for m in c.movies]
    out = []
    for r in roots:
        try:
            out.append(os.path.realpath(r).rstrip("/") + "/")
        except OSError:
            pass
    return sorted(set(out))


def _dt(x):
    return dt.datetime.fromisoformat(x) if isinstance(x, str) else x


def _prog(p) -> dict | None:
    if p is None:
        return None
    return {"title": p.title, "start": p.start.isoformat(), "end": p.end.isoformat(), "path": p.path,
            "ep": list(p.episode()) if p.path else ["", ""]}


def _seg(s) -> dict:
    return {"path": s.path, "file_pos": s.file_pos, "file_end": s.file_end, "starts_at": s.starts_at.isoformat(),
            "ends_at": s.ends_at.isoformat(), "skip": s.skip, "title": s.title, "content_type": s.content_type,
            "media_type": s.media_type, "is_stream": s.is_stream}


def _info() -> dict:
    from . import fs42, model, schedules, settings

    s = settings.load()
    return {
        "channels": [{"number": c.number, "name": c.name, "network_type": c.network_type, "hidden": c.hidden}
                     for c in fs42.channels()],
        "guide_channel": int(s.get("guide_channel") or 0),
        "ondemand_channel": int(s.get("ondemand_channel") or 0),
        "music_channel": int(s.get("music_channel") or 0),
        "book_channel": int(s.get("book_channel") or 0),
        "restricted": [{"number": c.number, "name": c.name, "lock_mode": c.lock_mode, "free_from": c.free_from,
                        "free_to": c.free_to} for c in model.load() if c.restricted],
        "restricted_pin": str(s.get("restricted_pin") or "69"),
        "relock_minutes": int(s.get("relock_minutes", 120)),
        "ondemand_actor_fetch": bool(s.get("ondemand_actor_fetch", True)),
        "roots": [paths.data_dir().as_posix()] + _allowed_roots(),
        # On Demand and the live / news channels belong to the schedule (owner, 21 Dec): boxes take them from
        # here (older boxes ignore these keys and keep their own settings)
        "specials": {k: s.get(k) for k in schedules.special_keys()},
        # changes when an export or restore swaps the schedule, so boxes re-tune even if the line-up looks alike
        "schedule": _schedule_id(),
    }


def _schedule_id() -> str:
    try:
        st = os.stat(paths.fs42_work_dir())
        return f"{st.st_dev}:{st.st_ino}"
    except OSError:
        return ""


def _segment_at(name, when):
    from . import fs42

    try:
        return _seg(fs42.segment_at(name, _dt(when)))
    except fs42.NoSignal as e:
        return {"nosignal": str(e)}


def _guide_rows(names, when) -> list[dict]:
    """The guide on a phone: what's on now and next on each channel, titles and times only (no episode
    details, which would read every episode's .nfo from the library drive). One request for all."""
    from . import fs42

    out = []
    for name in names:
        try:
            cur, nxt = fs42.now_and_next(name, _dt(when))
        except Exception:
            cur = nxt = None
        out.append({"name": name, "now": cur.title if cur else "", "next": nxt.title if nxt else "",
                    "next_start": nxt.start.isoformat() if nxt else ""})
    return out


def _calls() -> dict:
    from . import ads, artwork, fill, fs42, ondemand

    return {
        "info": lambda: _info(),
        "segment_at": _segment_at,
        "programme_at": lambda name, when: _prog(fs42.programme_at(name, _dt(when))),
        "programmes": lambda name, start, end, limit=40: [_prog(p) for p in
                                                          fs42.programmes(name, _dt(start), _dt(end), limit)],
        "now_and_next": lambda name, when: [_prog(p) for p in fs42.now_and_next(name, _dt(when))],
        "guide_rows": _guide_rows,
        "card_for": ads.card_for,
        "promo_for": ads.promo_for,
        "on_this_day": lambda path, day=None: list(ads.on_this_day(path, dt.date.fromisoformat(day) if day else None)),
        "episode_details": lambda path: list(ads.episode_details(path)),
        "artwork": artwork.for_programme,
        "movie_card": ads.movie_card,
        "programme_details": _programme_details,
        # commercials for long waits on timed channels without breaks (fill.py)
        "fill_pool": lambda name: fill.pool(name),
        # On Demand (no FS42 involved, so these don't wait for the schedule lock)
        "ondemand_catalog": lambda: ondemand.catalog(),
        "ondemand_show": lambda folder: ondemand.show_detail(folder),
        "ondemand_find": lambda path: ondemand.find_item(path),
        # Music On Demand
        "music_catalog": _music_catalog,
        # Audiobooks
        "book_catalog": _book_catalog,
    }


# "info" only reads the channel list FS42 loaded at start-up (see serve) and our own json files, so a
# box starting up never waits behind slow schedule queries (3 Dec: a box restarted during a long build
# timed out on it and came up with only its own channels)
NO_LOCK = {"info", "ondemand_catalog", "ondemand_show", "ondemand_find", "music_catalog", "book_catalog",
           "programme_details", "fill_pool"}
_roots_cache: tuple[float, list[str]] = (0.0, [])


def _programme_details(path: str) -> dict:
    """TV mode's info panel (programme_info.details): only for files the channels use."""
    global _roots_cache
    from . import programme_info

    if time.monotonic() - _roots_cache[0] > 30:
        _roots_cache = (time.monotonic(), _allowed_roots())
    if path and not os.path.isabs(path):
        path = str(paths.fs42_work_dir() / path)
    try:
        real = os.path.realpath(path)
    except (OSError, TypeError):
        return {}
    if not any(real.startswith(r) for r in _roots_cache[1]):
        _log.warning("refused details outside the channels: %s", path)
        return {}
    return programme_info.details(path)
_music_scanning = threading.Lock()


def _music_catalog() -> dict:
    """The music library for a box; reads the music folders again in the background when it's been a while."""
    from . import musiclib

    if musiclib.needs_scan() and _music_scanning.acquire(blocking=False):
        def scan():
            try:
                musiclib.scan()
            except Exception as e:
                _log.warning("music scan: %s", e)
            finally:
                _music_scanning.release()
        threading.Thread(target=scan, name="music-scan", daemon=True).start()
    return musiclib.catalog()


_book_scanning = threading.Lock()


def _book_catalog() -> dict:
    """The audiobook library for a box; read again in the background when it's been a while."""
    from . import booklib

    if booklib.needs_scan() and _book_scanning.acquire(blocking=False):
        def scan():
            try:
                booklib.scan()
            except Exception as e:
                _log.warning("audiobook scan: %s", e)
            finally:
                _book_scanning.release()
        threading.Thread(target=scan, name="book-scan", daemon=True).start()
    return booklib.catalog()


# ------------------------------------------------------------------ HTTP

class _Handler(BaseHTTPRequestHandler):
    server_version = "NeonCable42"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):     # quiet; errors are logged below
        pass

    def _json(self, obj, code: int = 200) -> None:
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _token_ok(self, token: str | None) -> bool:
        return bool(token) and token in paired_boxes()

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 1_000_000:
            return {}
        try:
            return json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return {}

    def do_GET(self):
        if self.path == "/api/hello":
            return self._json(self.server.hello())
        if self.path == "/api/boxes":
            # the setup window on this computer asks; nothing else may (the address can't be faked over TCP)
            if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return self._json({"error": "not allowed"}, 403)
            return self._json({"boxes": self.server.box_status(), "head": head_status(self.server)})
        if self.path.startswith("/f/"):
            parts = self.path.split("/", 3)
            if len(parts) < 4 or not self._token_ok(parts[2]):
                return self._json({"error": "not paired"}, 403)
            self.server.seen(self.client_address[0], parts[2])
            return self._file(unquote(parts[3]), parts[2])
        self._json({"error": "not found"}, 404)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        body = self._body()
        if self.path == "/api/boxes/update":            # Settings on this computer: "Update" on a box
            if self.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
                return self._json({"error": "not allowed"}, 403)
            ids = [str(i) for i in (body.get("ids") or [])][:50]
            return self._json({"result": self.server.ask_update(ids)})
        if self.path == "/api/pair":
            token = _pair(body.get("code", ""), body.get("box", ""))
            if not token:
                return self._json({"error": "That code is wrong or has expired."}, 403)
            _log.info("paired cable box %r", body.get("box"))
            return self._json({"token": token, **self.server.hello()})
        if self.path == "/api/call":
            token = self.headers.get("X-NC42-Token")
            if not self._token_ok(token):
                return self._json({"error": "not paired"}, 403)
            self.server.seen(self.client_address[0], token)
            if body.get("fn") == "box_report":         # what the box is on (kept in memory only)
                args = body.get("args") or [{}]
                rep = args[0] if isinstance(args[0], dict) else {}
                self.server.report(token, rep)
                res = head_status(self.server)
                if rep.get("where") == "tv" and self.server.take_update(token):   # TV mode does the updating
                    # only a nudge: the box runs its own updater (GitHub Releases, checksum checked), never
                    # anything from here
                    res["update_now"] = True
                return self._json({"result": res})
            fn = self.server.calls.get(body.get("fn", ""))
            if fn is None:
                return self._json({"error": "unknown call"}, 400)
            try:
                if body.get("fn") in NO_LOCK:
                    result = fn(*body.get("args", []))
                else:
                    with self.server.lock:          # FS42's queries aren't made for many threads
                        result = fn(*body.get("args", []))
            except Exception as e:
                _log.warning("call %s failed: %s", body.get("fn"), e)
                return self._json({"error": str(e)}, 500)
            return self._json({"result": result})
        self._json({"error": "not found"}, 404)

    def _file(self, path: str, token: str | None = None) -> None:
        if path and not os.path.isabs(path):     # FS42 keeps some paths relative to its work folder
            path = str(paths.fs42_work_dir() / path)
        try:
            real = os.path.realpath(path)
        except OSError:
            return self._json({"error": "not found"}, 404)
        if not any(real.startswith(r) for r in self.server.roots()) or not os.path.isfile(real):
            _log.warning("refused file outside the channels: %s", path)
            return self._json({"error": "not allowed"}, 403)
        self.server.streaming()
        size = os.path.getsize(real)
        start, end = 0, size - 1
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes="):
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                if a:
                    start = int(a)
                    end = int(b) if b else end
                elif b:
                    start = max(0, size - int(b))
            except ValueError:
                pass
            if start >= size:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        import mimetypes

        self.send_header("Content-Type", mimetypes.guess_type(real)[0] or "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        if self.command == "HEAD":
            return
        try:
            with open(real, "rb") as f:
                f.seek(start)
                left = end - start + 1
                heard = time.monotonic()
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
                    if time.monotonic() - heard >= SEEN_WHILE_STREAMING:
                        # a box still reading a film (On Demand, one long request) is a box that's on
                        heard = time.monotonic()
                        self.server.seen(self.client_address[0], token)
                        self.server.streaming()
        except (BrokenPipeError, ConnectionResetError):
            pass                     # the box tuned away mid-file: normal


class HeadEnd(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, port: int = PORT):
        super().__init__(("0.0.0.0", port), _Handler)
        self.lock = threading.Lock()
        self.calls = _calls()
        self._roots: list[str] = []
        self._roots_at = 0.0
        self._last_stream = 0.0
        self._boxes: dict[str, float] = {}      # address -> last time a paired box asked something
        # token hash -> {"seen", ...the box's last report}. Memory only: the head-end keeps no record of what
        # boxes watched; a box's channel is only what it says it's on now, and goes when it goes quiet.
        self._reports: dict[str, dict] = {}
        self.started = time.time()
        self._update_asks: dict[str, float] = {}  # token hash -> when Settings asked that box to update
        self.pending_restart = False            # the channels changed: restarting once they settle

    def seen(self, host: str, token: str | None = None) -> None:
        self._boxes[host] = time.time()
        if token:
            r = self._reports.setdefault(token_hash(token), {})
            r["seen"] = time.time()

    def report(self, token: str, rep: dict) -> None:
        def text(k, n=60):
            v = rep.get(k)
            return str(v)[:n] if v not in (None, "") else ""

        where = rep.get("where") if rep.get("where") in ("tv", "setup", "off") else "setup"
        try:
            ch = int(rep["channel"]) if where == "tv" and rep.get("channel") not in (None, "") else None
        except (TypeError, ValueError):
            ch = None
        tv = where == "tv"
        self._reports[token_hash(token)] = {
            "seen": time.time(), "reported": time.time(), "version": text("version", 80), "where": where,
            "channel": ch, "channel_name": text("channel_name") if tv else "", "screen": text("screen", 40) if tv else "",
            "update": text("update", 120)}

    def ask_update(self, ids: list[str]) -> int:
        known = {token_hash(t) for t in paired_boxes()}
        n = 0
        for i in ids:
            if i in known:
                self._update_asks[i] = time.time()
                n += 1
        return n

    def take_update(self, token: str) -> bool:
        return self._update_asks.pop(token_hash(token), None) is not None

    def box_status(self) -> list[dict]:
        """Every paired box, with how long since it was last heard from and (if it reported lately) what it's
        on. A box quiet for more than a few minutes loses its channel: only "now" is ever shown."""
        now = time.time()
        out = []
        for token, info in paired_boxes().items():
            h = token_hash(token)
            r = dict(self._reports.get(h) or {})
            seen = r.get("seen")
            if not r.get("reported") or now - r["reported"] > REPORT_STALE:
                for k in ("channel", "channel_name", "screen", "where"):
                    r.pop(k, None)
            out.append({"id": h, "name": info.get("name", "cable box"), "added": info.get("added", ""),
                        "ago": round(now - seen) if seen else None, "update_asked": h in self._update_asks,
                        **{k: v for k, v in r.items() if k not in ("seen", "reported")}})
        return out

    def box_addresses(self) -> list[str]:
        """Addresses paired boxes used in the last day (home network or Tailscale)."""
        now = time.time()
        return [h for h, t in list(self._boxes.items()) if now - t < 86400]

    def hello(self) -> dict:
        try:
            pairing = time.time() < json.loads(_code_file().read_text()).get("until", 0)
        except (OSError, ValueError):
            pairing = False
        out = {"app": paths.APP_NAME, "protocol": PROTOCOL, "name": socket.gethostname(),
               "port": self.server_address[1], "pairing": pairing}
        ts = tailscale()
        if ts:                       # boxes found on Wi-Fi can offer the away-from-home address too
            out["tailscale"] = ts["ip"]
        return out

    def roots(self) -> list[str]:
        if time.monotonic() - self._roots_at > 30:          # channels can change while we run
            self._roots, self._roots_at = _allowed_roots(), time.monotonic()
        return self._roots

    def streaming(self) -> None:
        self._last_stream = time.monotonic()

    def busy(self) -> bool:
        return time.monotonic() - self._last_stream < 120


REPORT_STALE = 180        # seconds: a report older than this no longer says what a box is on
SEEN_WHILE_STREAMING = 10  # seconds: how often a box streaming one long file counts as heard from


def head_status(server: HeadEnd | None = None) -> dict:
    """What this head-end is doing, for its cable boxes and its own Settings: version, building / topping up /
    updating (activity.py), restarting with new channels, and how many channels it shares."""
    from . import activity

    act = activity.current()
    try:
        from . import fs42

        n = len(fs42.channels())
    except Exception:
        n = None
    return {"name": socket.gethostname(), "version": _code_version(), "activity": act,
            "doing": activity.describe(act), "restarting": bool(server and server.pending_restart),
            "channels": n, "up_since": server.started if server else None}


def _discovery(server: HeadEnd) -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        s.bind(("0.0.0.0", DISCOVERY_PORT))
    except OSError as e:
        _log.warning("discovery unavailable (%s); boxes can still connect by address", e)
        return
    while True:
        try:
            data, addr = s.recvfrom(64)
        except OSError:
            continue
        if data.strip() == b"NC42?":
            try:
                s.sendto(json.dumps(server.hello()).encode(), addr)
            except OSError:
                pass


NUDGE_SECONDS = 20


def _gateway() -> str:
    """The home router's address (the default route), or ""."""
    try:
        for line in Path("/proc/net/route").read_text().splitlines()[1:]:
            f = line.split()
            if len(f) > 2 and f[1] == "00000000" and f[2] != "00000000":
                return socket.inet_ntoa(bytes.fromhex(f[2])[::-1])
    except (OSError, ValueError):
        pass
    return ""


def _nudge(server: HeadEnd) -> None:
    """Send a tiny packet to the router and to the boxes seen lately (port 9, "discard": nothing
    answers). Wi-Fi power saving lets an idle card doze and miss the boxes' knocks until this
    computer sends something itself (8 Dec: both boxes lost the head-end until the browser was
    opened on it). Sending a little every 20 s keeps the card and the network's address tables
    awake; Settings → Head-end / Cable box can also switch power saving off for good (wifi.py)."""
    targets = [h for h in [_gateway(), *server.box_addresses()] if h]
    if not targets:
        return
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for h in targets:
            try:
                s.sendto(b"NC42.", (h, 9))
            except OSError:
                pass
    finally:
        s.close()


def _signature() -> str:
    """Changes when the app is updated or the channels change (builds rewrite the FS42 confs, the
    channel list or settings are edited). FS42 keeps its station list in memory and this process keeps
    its code, so the service restarts itself when this changes."""
    import subprocess

    parts = []
    if paths.APPIMAGE:                    # an update replaces the AppImage file
        try:
            st = os.stat(paths.APPIMAGE)
            parts.append(f"{st.st_size}:{st.st_mtime_ns}")
        except OSError:
            pass
    else:
        try:
            parts.append(subprocess.run(["git", "-C", str(paths.APP_DIR.parent), "rev-parse", "HEAD"],
                                        capture_output=True, text=True, timeout=10).stdout.strip())
        except (OSError, subprocess.SubprocessError):
            pass
    return "|".join(parts + [_lineup_signature()])


def _lineup_signature() -> str:
    """The channels part of _signature: FS42's confs, the channel list, settings, and which folder is the
    Current schedule (an export from the Future tab swaps that folder: the service then restarts in it)."""
    parts = []
    try:
        st = os.stat(paths.fs42_work_dir())
        parts.append(f"work:{st.st_dev}:{st.st_ino}")
    except OSError:
        pass
    confs = paths.fs42_work_dir() / "confs"
    try:
        parts += [f"{f.name}:{f.stat().st_mtime_ns}" for f in sorted(confs.glob("*.json"))]
    except OSError:
        pass
    for f in (paths.data_dir() / "channels.json", paths.config_dir() / "settings.json"):
        try:
            parts.append(f"{f.name}:{f.stat().st_mtime_ns}")
        except OSError:
            pass
    return "|".join(parts)


def serve(port: int = PORT) -> None:
    """`getsome serve`: run until stopped. Keeps the computer awake while a box is streaming, keeps
    schedules topped up (the setup window or TV mode may not be open on the head-end), and restarts
    itself when the app is updated or the channels change (so boxes always get the current line-up)."""
    import sys
    from logging.handlers import RotatingFileHandler

    from . import upkeep

    # a log the owner (or the next session) can read: the service has no terminal
    try:
        log_file().parent.mkdir(parents=True, exist_ok=True)
        fh = RotatingFileHandler(log_file(), maxBytes=1_000_000, backupCount=1)
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger()
        if not sys.stderr.isatty():               # stderr already goes to this file (enable())
            for h in list(root.handlers):
                if isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler):
                    root.removeHandler(h)
        root.addHandler(fh)
        logging.getLogger().setLevel(logging.INFO)
    except OSError:
        pass
    # restarts in the last 2 minutes (passed on through execv): 3 or more means something keeps
    # changing; then the next restart waits for things to stay quiet longer (never "no more restarts":
    # that left boxes on the old line-up for good after a long "Build all changed", 30 Nov)
    now = time.time()
    recent = [float(t) for t in os.environ.get("GETSOME_HEADEND_RESTARTS", "").split(",") if t]
    recent = [t for t in recent if now - t < 120]
    settle = SETTLE_SECONDS if len(recent) < 3 else 120
    if len(recent) >= 3:
        _log.warning("restarted %d times in 2 minutes: the next restart waits for 2 quiet minutes", len(recent))
    try:                                          # the library drive(s) first: boxes ask for those files
        from . import drives

        mounted = drives.ensure_mounted()
        if mounted:
            _log.info("drives ready: %d", len(mounted))
    except Exception as e:
        _log.warning("mounting drives: %s", e)
    server = None
    for attempt in range(20):                     # a copy being replaced may still hold the port briefly
        try:
            server = HeadEnd(port)
            break
        except OSError as e:
            if attempt == 19:
                _log.error("can't share on port %d: %s (is another copy already sharing?)", port, e)
                raise
            time.sleep(0.5)
    server.restart = False

    def _stopped(signum, _frame):                # so the log says why sharing ended (8 Dec: it just vanished)
        _log.warning("stopped by signal %s (%s)", signum, signal.Signals(signum).name)
        pidfile().unlink(missing_ok=True)
        os._exit(0)
    import signal

    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        try:
            signal.signal(sig, _stopped)
        except (ValueError, OSError):
            pass
    try:                                  # FS42 loads its channel list once: do it now, before any thread asks
        from . import fs42

        fs42.channels()
    except Exception as e:
        _log.warning("couldn't read the channels: %s", e)
    started_sig = _signature()
    _write_pidfile(_lineup_signature())
    threading.Thread(target=_discovery, args=(server,), name="discovery", daemon=True).start()

    def warm():                          # On Demand's catalog: ready before a box asks for it
        try:
            from . import ondemand

            ondemand.catalog()
        except Exception as e:
            _log.warning("on demand catalog: %s", e)
        try:
            _music_catalog()
        except Exception as e:
            _log.warning("music catalog: %s", e)
        try:
            _book_catalog()
        except Exception as e:
            _log.warning("audiobook catalog: %s", e)
    threading.Thread(target=warm, name="ondemand-warm", daemon=True).start()

    def keeper():
        nonlocal started_sig
        awake = None
        last_upkeep = 0.0
        last_nudge = 0.0
        seen_sig, seen_at = started_sig, time.monotonic()
        while True:
            time.sleep(5)
            if time.monotonic() - last_nudge >= NUDGE_SECONDS:
                last_nudge = time.monotonic()
                try:
                    _nudge(server)
                except Exception as e:
                    _log.debug("nudge: %s", e)
            sig = _signature()
            if sig != seen_sig:                # still changing (a build writes one channel after another)
                seen_sig, seen_at = sig, time.monotonic()
            server.pending_restart = sig != started_sig
            if (sig != started_sig and time.monotonic() - seen_at >= settle and not _building()):
                _log.info("channels or app changed: restarting the sharing service")
                server.restart = True
                server.shutdown()          # serve_forever returns in the main thread
                return
            if time.monotonic() - last_upkeep > 3600 and sig == started_sig:
                last_upkeep = time.monotonic()
                try:
                    upkeep.run()
                except Exception as e:
                    _log.warning("upkeep failed: %s", e)
                started_sig = seen_sig = _signature()   # our own top-ups don't count as "the channels changed"
                _write_pidfile(_lineup_signature())
            try:
                if server.busy():
                    if awake is None:
                        from .tv.awake import KeepAwake

                        awake = KeepAwake()
                    if not awake.active:
                        awake.start()
                elif awake is not None and awake.active:
                    awake.stop()
            except Exception as e:
                _log.debug("keep-awake: %s", e)

    threading.Thread(target=keeper, name="headend-keeper", daemon=True).start()
    _log.info("sharing channels on port %d", port)
    try:
        from . import wifi

        w = wifi.active()
        if w:
            _log.info("on Wi-Fi, power saving %s", w["powersave"] or "unknown")
            if w["powersave"] == "on":
                _log.info("Wi-Fi power saving is on: boxes may lose this computer while it's idle "
                             "(Settings → Head-end / Cable box → Keep Wi-Fi awake)")
    except Exception as e:
        _log.debug("wifi check: %s", e)
    try:
        server.serve_forever()
    finally:
        server.server_close()
        if not server.restart:
            pidfile().unlink(missing_ok=True)
    if server.restart:                     # same command, fresh process (new code, new line-up)
        os.chdir(paths.APP_DIR.parent)
        os.environ["GETSOME_HEADEND_RESTARTS"] = ",".join(str(t) for t in recent + [now])
        if paths.APPIMAGE:                 # start the (possibly updated) AppImage file, not the old mount
            os.execv(paths.APPIMAGE, [paths.APPIMAGE, "serve", "--port", str(port)])
        os.execv(sys.executable, [sys.executable, "-m", "getsome", "serve", "--port", str(port)])


def log_file() -> Path:
    return paths.data_dir() / "logs" / "headend.log"


def last_error() -> str:
    """The last warning or error the sharing service logged (for Settings)."""
    try:
        lines = log_file().read_text(errors="replace").splitlines()
    except OSError:
        return ""
    for line in reversed(lines[-200:]):
        if " ERROR " in line or " WARNING " in line or "Traceback" in line or "Error:" in line:
            return line.split(": ", 1)[-1][:200]
    return ""


# ------------------------------------------------------------------ running it in the background

def pidfile() -> Path:
    return paths.data_dir() / "headend.pid"


SETTLE_SECONDS = 20      # the channels must stay unchanged this long before the service restarts


def _sig_hash(lineup: str) -> str:
    return hashlib.sha256(lineup.encode()).hexdigest()[:16]


def _write_pidfile(lineup: str) -> None:
    """pid, code version, and the line-up it loaded (so the setup window can tell if it's out of date)."""
    try:
        pidfile().write_text(f"{os.getpid()}\n{_code_version()}\n{_sig_hash(lineup)}")
    except OSError:
        pass


def _building() -> bool:
    """A build or schedule update holds the upkeep lock (any process): don't restart in the middle."""
    from . import assets_gen, upkeep

    try:
        pid = int(upkeep._lock().read_text().strip() or "0")
    except (OSError, ValueError):
        return False
    return bool(pid) and pid != os.getpid() and assets_gen._pid_alive(pid)


_version_cache: list[str] = []


def _code_version() -> str:
    if not _version_cache:               # a git checkout asks git: once per process (an update restarts us)
        _version_cache.append(paths.version())
    return _version_cache[0]

def ensure_current() -> None:
    """Setup window start: a sharing service still running older code (from before an update) is
    restarted, so cable boxes get the current line-up and fixes."""
    if not enabled() or not running():
        return
    try:
        lines = pidfile().read_text().split()
    except OSError:
        return
    if len(lines) < 2 or lines[1] != _code_version():
        _log.info("restarting the sharing service (it was running older code)")
        disable_process_only()
        enable()
    elif (len(lines) < 3 or lines[2] != _sig_hash(_lineup_signature())) and not _building():
        # it's still on an older line-up (it restarts itself normally; this catches one that didn't)
        _log.info("restarting the sharing service (the channels changed since it started)")
        disable_process_only()
        enable()


def disable_process_only() -> None:
    try:
        os.kill(int(pidfile().read_text().split()[0]), 15)
    except (OSError, ValueError, IndexError):
        pass
    for _ in range(30):                  # wait for the port to be free
        if not running():
            break
        time.sleep(0.1)
    pidfile().unlink(missing_ok=True)


def running() -> bool:
    try:
        pid = int(pidfile().read_text().split()[0])
        os.kill(pid, 0)
        return Path(f"/proc/{pid}/cmdline").read_bytes().find(b"serve") >= 0
    except (OSError, ValueError, IndexError):
        return False


def _autostart_file() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "autostart" / f"{'xcable' if paths.XCABLE else 'neon-cable-42'}-headend.desktop"


def enable() -> None:
    """Start sharing now and every time this user logs in."""
    import subprocess

    from . import desktop

    f = _autostart_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(f"[Desktop Entry]\nType=Application\nName={paths.APP_NAME} head-end\n"
                 f'Exec="{desktop.launcher()}" serve\nNoDisplay=true\nX-GNOME-Autostart-enabled=true\n')
    if not running():
        log_file().parent.mkdir(parents=True, exist_ok=True)
        if _start_detached():
            return
        out = open(log_file(), "a")           # start-up failures (before logging starts) land here too
        subprocess.Popen(paths.launch_cmd() + ["serve"], cwd=str(Path.home()),
                         stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        out.close()


def _start_detached() -> bool:
    """Start the service as its own little background job of the user's session (systemd-run --user),
    not as a child of whatever opened it. 8 Dec: started from the setup window or TV mode opened in
    Steam, it was part of the "game", and quitting cleaned it up with everything else (Steam ends all
    of a game's processes, even ones in their own session), so the boxes lost the head-end every day
    when the owner closed TV mode. False when systemd-run isn't there or refuses: then the caller
    starts it the old way."""
    import shutil
    import subprocess

    exe = shutil.which("systemd-run")
    if not exe:
        return False
    keep = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "PATH", "LANG")
    env = [f"--setenv={k}={v}" for k, v in os.environ.items()
           if (k in keep or k.startswith("GETSOME_")) and k not in ("GETSOME_FROM_SETUP", "GETSOME_HEADEND_RESTARTS")
           and "\n" not in v]
    cmd = [exe, "--user", "--collect", "--quiet", f"--unit={'xcable' if paths.XCABLE else 'neon-cable-42'}-headend-{int(time.time())}",
           f"--description={paths.APP_NAME} channel sharing", f"--working-directory={Path.home()}",
           "-p", f"StandardOutput=append:{log_file()}", "-p", f"StandardError=append:{log_file()}",
           *env, *paths.launch_cmd(), "serve"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError) as e:
        _log.info("systemd-run: %s", e)
        return False
    if r.returncode != 0:
        _log.info("systemd-run refused (%s): starting the sharing service the old way", (r.stderr or "").strip()[:200])
        return False
    return True


def keep_running() -> bool:
    """Sharing is ticked but the service isn't there (stopped, killed): start it again. True if it did."""
    if not enabled() or running():
        return False
    _log.warning("the sharing service wasn't running: starting it again")
    enable()
    return True


def disable() -> None:
    _autostart_file().unlink(missing_ok=True)
    disable_process_only()


def enabled() -> bool:
    return _autostart_file().exists()


def addresses() -> list[str]:
    """This computer's home-network addresses (for showing in Settings)."""
    out = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))          # no packet is sent; picks the outgoing interface
        out.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return out


_TAILNET = ipaddress.ip_network("100.64.0.0/10")     # the addresses Tailscale gives out
_ts_cache: tuple[float, dict] = (0.0, {})


def tailscale() -> dict:
    """This computer's Tailscale address, for watching away from home: {"ip", "name"} ("name" may be
    ""), or {} when Tailscale isn't installed or isn't connected. Checked at most once a minute."""
    global _ts_cache
    if time.monotonic() - _ts_cache[0] < 60:
        return _ts_cache[1]
    import subprocess

    found: dict = {}
    try:
        st = json.loads(subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True,
                                       timeout=5).stdout or "{}")
        me = st.get("Self") or {}
        if st.get("BackendState", "Running") == "Running":
            for ip in me.get("TailscaleIPs") or []:
                if ipaddress.ip_address(ip).version == 4:
                    found = {"ip": ip, "name": (me.get("DNSName") or "").rstrip(".")}
                    break
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    if not found:                    # no tailscale command (e.g. inside a sandbox): look at the interfaces
        try:
            for line in subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True,
                                       timeout=5).stdout.splitlines():
                parts = line.split()
                ip = parts[3].split("/")[0] if len(parts) > 3 else ""
                if ip and ipaddress.ip_address(ip) in _TAILNET:
                    found = {"ip": ip, "name": ""}
                    break
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    _ts_cache = (time.monotonic(), found)
    return found


def live_status(timeout: float = 5.0) -> dict | None:
    """Settings on this computer: {"boxes": [...], "head": {...}} from the running sharing service, or None
    if it isn't answering (an older service without /api/boxes answers None too)."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # this computer: never a proxy
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/api/boxes", timeout=timeout) as r:
            d = json.loads(r.read())
    except (OSError, ValueError):
        return None
    return d if isinstance(d, dict) and "boxes" in d else None


def ask_boxes_to_update(ids: list[str]) -> int:
    """Settings: ask these boxes (token_hash ids) to run their own updater; how many were asked (None-safe: 0
    when the sharing service isn't answering)."""
    import urllib.request

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/boxes/update", method="POST",
                                 data=json.dumps({"ids": ids}).encode(), headers={"Content-Type": "application/json"})
    try:
        with opener.open(req, timeout=3) as r:
            return int(json.loads(r.read()).get("result") or 0)
    except (OSError, ValueError, TypeError):
        return 0


def forget_box(box_id: str) -> None:
    """Forget one paired box (by its token_hash id); it needs a new pairing code to watch again."""
    boxes = {t: v for t, v in paired_boxes().items() if token_hash(t) != box_id}
    _boxes_file().write_text(json.dumps(boxes, indent=1))


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:12]

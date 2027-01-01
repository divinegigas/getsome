"""Cable box: watch the channels of a head-end (headend.py) on this computer, with no library or
channels of its own. Everything on screen is still drawn here; the head-end answers the schedule
questions and streams the files.

Activation: settings["cable_box"] = {"host", "port", "token", "name"} (set by pairing in Settings) and
TV mode calling install(), which reroutes the few functions TV mode asks (fs42.channels/segment_at/
programme_at/programmes/now_and_next, ads.card_for/promo_for/on_this_day/episode_details, fill.pool,
artwork.for_programme, model.load for restricted channels) to the head-end. media(path) turns a
head-end path into a URL for mpv; fetch(path) downloads a small file (artwork) into a cache.
Generated media this computer makes itself (bars, static, guide music, beds) stays local.
carry (carryover.py): after 5 minutes on one programme the box copies the rest of that episode here, and
media() / segment_at play it from this drive until it ends, so a head-end that drops out doesn't cut it off.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote

from . import paths

_log = logging.getLogger("getsome.cablebox")
_conf: dict | None = None
_info: dict = {}
_reached = False          # the head-end has answered "info" at least once since TV mode started
carry = None              # carryover.Carryover while TV mode runs on a cable box
STARTUP_WAIT = 20         # seconds TV mode keeps asking a slow head-end before starting without it


class Unreachable(Exception):
    pass


def config() -> dict:
    from . import settings

    c = settings.load().get("cable_box") or {}
    return c if c.get("host") and c.get("token") else {}


def active() -> bool:
    return _conf is not None


def connected() -> bool:
    """True once the head-end has sent its line-up. False: TV mode started without it (it was off,
    or too busy to answer in time) and only this computer's own channels are known so far."""
    return _reached


def base() -> str:
    from .headend import PORT

    return f"http://{_conf['host']}:{_conf.get('port', PORT)}"


# ------------------------------------------------------------------ talking to the head-end

def _post(url: str, body: dict, token: str | None = None, timeout: float = 6.0) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", **({"X-NC42-Token": token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read())
        except ValueError:
            return {"error": f"head-end answered {e.code}"}
    except (OSError, ValueError) as e:
        raise Unreachable(str(e)) from e


_down_until = 0.0
DOWN_FOR = 15             # seconds: while an episode plays from this box's copy, a head-end that didn't
                          # answer isn't asked again for this long (each try could hold the picture 6 s)


def call(fn: str, *args, timeout: float = 6.0):
    global _down_until
    carrying = carry is not None and carry.any_ready()
    if carrying and time.monotonic() < _down_until:
        raise Unreachable("head-end not answering (asking again shortly)")
    try:
        res = _post(base() + "/api/call", {"fn": fn, "args": list(args)}, _conf["token"], timeout)
    except Unreachable:
        if carrying:
            _down_until = time.monotonic() + DOWN_FOR
        raise
    _down_until = 0.0
    if "error" in res:
        raise Unreachable(res["error"])
    return res["result"]


def discover(wait: float = 1.5) -> list[dict]:
    """Head-ends on the home network (UDP broadcast). [{host, port, name, pairing}]"""
    from .headend import DISCOVERY_PORT

    out, seen = [], set()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.settimeout(0.3)
    try:
        for _ in range(2):
            s.sendto(b"NC42?", ("255.255.255.255", DISCOVERY_PORT))
        end = time.monotonic() + wait
        while time.monotonic() < end:
            try:
                data, addr = s.recvfrom(4096)
            except socket.timeout:
                continue
            try:
                hello = json.loads(data)
            except ValueError:
                continue
            if hello.get("app") != paths.APP_NAME:
                continue                      # the other edition's head-end
            if addr[0] not in seen:
                seen.add(addr[0])
                out.append({"host": addr[0], **hello})
    except OSError as e:
        _log.info("discovery failed: %s", e)
    finally:
        s.close()
    return out


def hello(host: str, port: int | None = None) -> dict:
    from .headend import PORT

    port = port or PORT
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/hello", timeout=4) as r:
            return json.loads(r.read())
    except (OSError, ValueError) as e:
        raise Unreachable(str(e)) from e


def pair(host: str, code: str, port: int | None = None) -> dict:
    """Pair with a head-end using the code it shows; saves and returns the cable-box settings."""
    from . import settings

    from .headend import PORT

    port = port or PORT
    res = _post(f"http://{host}:{port}/api/pair", {"code": code, "box": socket.gethostname()})
    if "token" not in res:
        raise Unreachable(res.get("error", "pairing failed"))
    conf = {"host": host, "port": port, "token": res["token"], "name": res.get("name", host)}
    s = settings.load()
    s["cable_box"] = conf
    settings.save(s)
    return conf


def unpair() -> None:
    from . import settings

    s = settings.load()
    s["cable_box"] = {}
    settings.save(s)


# ------------------------------------------------------------------ files

def _local_runtime() -> str:
    return (paths.fs42_work_dir() / "runtime").as_posix().rstrip("/") + "/"


def media(path: str) -> str:
    """What mpv should open: generated media made here stays local, an episode copied to this box (carry)
    plays from its copy, everything else streams."""
    if not active() or not path or "://" in path:
        return path
    if _made_here(path):
        return path
    if carry is not None:
        local = carry.local(path)
        if local:
            return local
    return stream_url(path)


def stream_url(path: str) -> str:
    """The head-end's URL for one of its files (always the stream, never a local copy)."""
    return f"{base()}/f/{_conf['token']}/{quote(path, safe='')}"


def _made_here(path: str) -> bool:
    return path.startswith(_local_runtime()) and os.path.exists(path)


def watch(channel: str | None, seg) -> None:
    """TV mode, every few seconds: what's on screen (see carryover.Carryover.watch)."""
    if carry is not None:
        carry.watch(channel, seg)


def finish() -> None:
    """TV mode is closing: stop copying, delete the copies."""
    if carry is not None:
        carry.finish()


def _cache_dir() -> Path:
    d = paths.data_dir() / "cablebox_cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def fetch(path: str) -> str:
    """A small head-end file (artwork) as a local file; "" if it can't be had."""
    if not active() or not path:
        return path
    if _made_here(path):
        return path
    ext = os.path.splitext(path)[1][:6]
    local = _cache_dir() / (hashlib.sha1(path.encode()).hexdigest() + ext)
    if local.exists():
        return str(local)
    try:
        with urllib.request.urlopen(media(path), timeout=8) as r:
            data = r.read(40 << 20)
        tmp = local.with_suffix(local.suffix + ".part")
        tmp.write_bytes(data)
        tmp.replace(local)
        return str(local)
    except (OSError, ValueError) as e:
        _log.debug("couldn't fetch %s: %s", path, e)
        return ""


# ------------------------------------------------------------------ rerouting TV mode

def _d(x):
    return dt.datetime.fromisoformat(x) if x else None


def install() -> bool:
    """Called before TV mode starts. Returns True when this computer is a cable box."""
    global _conf, _info, carry
    conf = config()
    if not conf:
        return False
    _conf = conf
    from . import ads, artwork, fs42, model

    class RemoteProgramme(fs42.Programme):
        def episode(self):
            return tuple(self._ep) if getattr(self, "_ep", None) else ("", "")

    def prog(d):
        if not d:
            return None
        p = RemoteProgramme(d["title"], _d(d["start"]), _d(d["end"]), d.get("path"))
        p._ep = d.get("ep") or ["", ""]
        return p

    def remote_segment_at(name, when):
        try:
            d = call("segment_at", name, when.isoformat())
        except Unreachable as e:
            raise fs42.NoSignal(f"can't reach the head-end: {e}") from e
        if "nosignal" in d:
            raise fs42.NoSignal(d["nosignal"])
        return fs42.Segment(d["path"], d["file_pos"], d["file_end"], _d(d["starts_at"]), _d(d["ends_at"]),
                            d["skip"], d["title"], d["content_type"], d["media_type"], d["is_stream"])

    def segment_at(name, when):
        # an episode copied to this box plays out from its saved schedule, whatever the head-end says (it may
        # be rebooting, rebuilding or off the Wi-Fi); after the episode the head-end decides again
        seg = carry.segment(name, when) if carry is not None else None
        return seg if seg is not None else remote_segment_at(name, when)

    def remote_programme_at(name, when):
        return prog(call("programme_at", name, when.isoformat()))

    def programme_at(name, when):
        try:
            return remote_programme_at(name, when)
        except Unreachable as e:
            p = carry.programme(name, when) if carry is not None else None
            if p is None:
                _log.warning("head-end unreachable: %s", e)
            return p

    def now_and_next(name, when):
        try:
            return tuple(prog(p) for p in call("now_and_next", name, when.isoformat()))
        except Unreachable as e:
            p = carry.programme(name, when) if carry is not None else None
            if p is None:
                _log.warning("head-end unreachable: %s", e)
            return (p, None)

    def safe(fn, default):
        def wrapped(*a, **k):
            try:
                return fn(*a, **k)
            except Unreachable as e:
                _log.warning("head-end unreachable: %s", e)
                return default() if callable(default) else default
        return wrapped

    # a head-end that is busy (a long build finding act breaks keeps its drive and processor working
    # hard) may answer slowly: keep asking for a while before starting with only our own channels
    global _reached
    deadline = time.monotonic() + STARTUP_WAIT
    while True:
        try:
            _info = call("info", timeout=8)
            _reached = True
            break
        except Unreachable as e:
            if time.monotonic() >= deadline:
                _log.warning("head-end %s unreachable: %s (TV mode keeps trying)", conf.get("host"), e)
                _info = {"channels": [], "restricted": [], "guide_channel": 0, "ondemand_channel": 0,
                         "music_channel": 0, "book_channel": 0}
                break
            _log.info("head-end not answering yet (%s), asking again", e)
            time.sleep(2)

    fs42.channels = lambda include_hidden=False: [
        fs42.Channel(c["number"], c["name"], c["network_type"], c["hidden"]) for c in _info.get("channels", [])
        if include_hidden or not c["hidden"]]
    fs42.segment_at = segment_at
    fs42.programme_at = programme_at
    fs42.programmes = safe(lambda name, start, end, limit=40: [
        prog(p) for p in call("programmes", name, start.isoformat(), end.isoformat(), limit)], list)
    fs42.now_and_next = now_and_next
    ads.card_for = safe(lambda path: call("card_for", path), dict)
    ads.promo_for = safe(lambda path: call("promo_for", path), dict)
    ads.on_this_day = safe(lambda path, when=None: tuple(call("on_this_day", path, when.isoformat() if when else None)),
                           ("ON THIS DAY", []))
    ads.episode_details = safe(lambda path: tuple(call("episode_details", path)), ("", ""))
    ads.movie_card = safe(lambda path: call("movie_card", path), dict)
    from . import fill

    def fill_pool(name):
        try:
            return call("fill_pool", name)
        except Unreachable as e:
            if "unknown call" not in str(e):
                _log.info("fill pool: %s", e)
            return []                       # an older head-end: waits keep the intermission screen
    fill.pool = fill_pool
    from . import programme_info

    def details(path):
        try:
            return call("programme_details", path, timeout=30)
        except Unreachable as e:
            if "unknown call" not in str(e):
                _log.info("programme details: %s", e)
                return {}
            title, plot = ads.episode_details(path)        # an older head-end: what it can say
            return {k: v for k, v in (("title", title), ("plot", plot)) if v}
    programme_info.details = details
    artwork.for_programme = safe(lambda path: call("artwork", path) if path else {}, dict)
    from . import ondemand

    def od_catalog():
        try:
            return call("ondemand_catalog", timeout=90)
        except Unreachable as e:
            msg = str(e)
            if "unknown call" in msg:
                msg = "Update the head-end computer to use On Demand on this cable box."
            else:
                msg = f"Can't reach the head-end for On Demand ({msg})."
            return {"items": [], "note": msg}
    ondemand.catalog = od_catalog
    ondemand.show_detail = lambda folder: call("ondemand_show", folder, timeout=30)
    ondemand.find_item = safe(lambda path: call("ondemand_find", path, timeout=30), dict)
    from . import musiclib

    def music_catalog():
        try:
            return call("music_catalog", timeout=90)
        except Unreachable as e:
            msg = str(e)
            msg = ("Update the head-end computer to use Music on this cable box." if "unknown call" in msg
                   else f"Can't reach the head-end for Music ({msg}).")
            return {"tracks": [], "albums": [], "artists": [], "note": msg}
    musiclib.catalog = music_catalog
    from . import booklib

    def book_catalog():
        try:
            return call("book_catalog", timeout=90)
        except Unreachable as e:
            msg = str(e)
            msg = ("Update the head-end computer to use Audiobooks on this cable box." if "unknown call" in msg
                   else f"Can't reach the head-end for Audiobooks ({msg}).")
            return {"tracks": [], "albums": [], "artists": [], "note": msg}
    booklib.catalog = book_catalog
    model.load = lambda: [model.Channel(r["number"], r["name"], restricted=True, lock_mode=r["lock_mode"],
                                        free_from=r["free_from"], free_to=r["free_to"])
                          for r in _info.get("restricted", [])]
    from .carryover import Carryover

    carry = Carryover(_cache_dir() / "carryover", stream_url, remote_segment_at, remote_programme_at,
                      is_remote=lambda p: bool(p) and "://" not in p and not _made_here(p))
    carry.start()
    _log.info("cable box mode: watching %s (%s)", conf.get("name"), conf.get("host"))
    return True


def refresh() -> bool:
    """Ask the head-end for its current line-up again. True if the channels (or what's restricted,
    the guide channel, the PIN) changed since we last asked."""
    global _info, _reached
    if not active():
        return False
    try:
        new = call("info", timeout=8)
    except Unreachable as e:
        _log.info("line-up check: head-end not answering (%s)", e)
        return False
    _reached = True
    keys = ("channels", "restricted", "guide_channel", "ondemand_channel", "music_channel", "book_channel",
            "restricted_pin", "relock_minutes", "specials", "schedule")
    changed = any(new.get(k) != _info.get(k) for k in keys)
    _info = new
    return changed


# ------------------------------------------------------------------ status, both ways (Head-end / Cable box tab)

_my_version: list[str] = []
_report_busy = False
last_head_status: dict = {}       # the head-end's answer to this box's latest report (TV mode)
update_wanted = False             # the head-end's Settings asked this box to update (TV mode acts on it)
update_state = ""                 # what this box's own update is doing, sent with each report


def my_version() -> str:
    if not _my_version:
        _my_version.append(paths.version())
    return _my_version[0]


def report(where: str, channel: int | None = None, channel_name: str = "", screen: str = "",
           conf: dict | None = None, timeout: float = 5.0) -> dict:
    """Tell the head-end what this box is doing (where: "tv" or "setup"; the channel it's on now, nothing
    else) and get back the head-end's status: {"version", "doing", "restarting", "channels", ...}.
    Raises Unreachable; an older head-end answers "unknown call" (Unreachable too)."""
    from .headend import PORT

    conf = conf or _conf or config()
    if not conf:
        raise Unreachable("not a cable box")
    rep = {"version": my_version(), "where": where, "channel": channel, "channel_name": channel_name,
           "screen": screen, "update": update_state}
    url = f"http://{conf['host']}:{conf.get('port', PORT)}/api/call"
    res = _post(url, {"fn": "box_report", "args": [rep]}, conf["token"], timeout)
    if "error" in res:
        raise Unreachable(res["error"])
    return res.get("result") or {}


# TV mode's check-ins run on their own thread (owner, 1 Jan: a box in On Demand showed as "Off or not connected"
# on the head PC). They used to hang off a timer on TV mode's screen thread, so anything that kept that thread
# busy (On Demand's pages, a long film streaming) could leave the head-end hearing nothing for minutes. Now the
# screen only says what it's on (set_now_on) and this thread tells the head-end every HEARTBEAT_S seconds,
# whatever the screen is doing.
HEARTBEAT_S = 30
HEARTBEAT_TIMEOUT = 10.0          # a busy Wi-Fi (a film streaming) can make one answer slow: wait for it
_now_on: dict = {"channel": None, "channel_name": "", "screen": ""}
_heart: threading.Thread | None = None
_heart_wake = threading.Event()
_heart_stop = threading.Event()
_fails = 0                         # check-ins in a row that didn't reach the head-end (logged, so tv.log shows it)


def set_now_on(channel: int | None, channel_name: str = "", screen: str = "") -> bool:
    """TV mode: what's on screen now (only this; nothing is kept). True if it changed."""
    new = {"channel": channel, "channel_name": channel_name or "", "screen": screen or ""}
    changed = new != _now_on
    _now_on.update(new)
    return changed


def report_now() -> None:
    """Send a check-in straight away (a new channel, a new update state), from any thread."""
    _heart_wake.set()


def _check_in() -> None:
    global last_head_status, update_wanted, _fails
    now = dict(_now_on)
    try:
        last_head_status = report("tv", now["channel"], now["channel_name"], now["screen"],
                                  timeout=HEARTBEAT_TIMEOUT)
        if last_head_status.get("update_now"):
            update_wanted = True
        if _fails >= 2:
            _log.info("check-ins reach the head-end again")
        _fails = 0
    except Exception as e:                      # Unreachable or anything else: never let it stop the thread
        _fails += 1
        (_log.info if _fails in (2, 20) else _log.debug)(
            "check-in with the head-end failed (%d in a row): %s", _fails, e)


def start_heartbeat(interval: float = HEARTBEAT_S) -> None:
    """TV mode on a box: start the check-in thread (once)."""
    global _heart
    if not active() or (_heart is not None and _heart.is_alive()):
        return
    _heart_stop.clear()

    def loop():
        while True:
            _heart_wake.wait(interval)          # a report_now() cuts the wait short; either way the next
            _heart_wake.clear()                 # check-in comes at most `interval` after the last
            if _heart_stop.is_set():
                return
            _check_in()

    _heart = threading.Thread(target=loop, name="box-check-in", daemon=True)
    _heart.start()


def stop_heartbeat(wait: float = 2.0) -> None:
    """TV mode closing: stop checking in (it then says "off" itself)."""
    global _heart
    _heart_stop.set()
    _heart_wake.set()
    if _heart is not None and _heart is not threading.current_thread():
        _heart.join(wait)
    _heart = None


def report_in_background(channel: int | None, channel_name: str = "", screen: str = "") -> None:
    """TV mode: say what's on now and check in straight away, never holding the picture. With the check-in
    thread running it does the sending; without it (older callers) a one-off worker thread does."""
    global _report_busy
    set_now_on(channel, channel_name, screen)
    if not active():
        return
    if _heart is not None and _heart.is_alive():
        report_now()
        return
    if _report_busy:
        return
    _report_busy = True

    def work():
        global _report_busy
        try:
            _check_in()
        finally:
            _report_busy = False
    threading.Thread(target=work, name="box-report", daemon=True).start()


def shared_settings() -> dict:
    """The head-end's settings that decide what the box shows."""
    keys = ("guide_channel", "ondemand_channel", "music_channel", "book_channel", "restricted_pin", "relock_minutes",
            "ondemand_actor_fetch")
    out = {k: _info[k] for k in keys if k in _info}
    # On Demand and the live / news channels come with the head-end's schedule (owner, 21 Dec); a head-end
    # from before that doesn't send them, and the box keeps its own
    sp = _info.get("specials")
    if isinstance(sp, dict):
        out.update({k: v for k, v in sp.items() if v is not None})
    return out

"""A cable box finishes the episode on screen when the head-end drops out (getsome/carryover.py and its
wiring in cablebox.py). A small fake head-end serves the schedule and the files. No Qt, mpv or FS42 needed.
Run: python3 -m pytest tests"""

from __future__ import annotations

import datetime as dt
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from getsome import carryover, fs42  # noqa: E402

T0 = dt.datetime(2026, 12, 28, 20, 6, 0)
EP = "/media/tv/Some Show/S01E05.mkv"
NEXT = "/media/tv/Some Show/S01E06.mkv"
AD1, AD2 = "/media/ads/ad_01.mp4", "/media/ads/ad_02.mp4"
BUMP = "/media/ads/id_1.mp4"
FILES = {EP: bytes(range(256)) * 2400, NEXT: b"n" * 5000, AD1: b"a" * 3000, AD2: b"b" * 4000, BUMP: b"i" * 500}


def _t(minutes: float) -> dt.datetime:
    return T0 + dt.timedelta(minutes=minutes)


def _seg(path, start, end, skip, ctype="feature"):
    file_end = skip + (end - start).total_seconds()
    return fs42.Segment(path, skip, file_end, start, end, skip, "Some Show", ctype, "video", False)


# the episode began 6 minutes ago: part 1, two commercials, part 2, a station id, then the next episode
SCHEDULE = [
    _seg(EP, _t(-6), _t(4), 0),
    _seg(AD1, _t(4), _t(4.5), 0, "commercial"),
    _seg(AD2, _t(4.5), _t(5), 0, "commercial"),
    _seg(EP, _t(5), _t(15), 600),
    _seg(BUMP, _t(15), _t(15.5), 0, "bumper"),
    _seg(NEXT, _t(15.5), _t(45), 0),
]
PROG = fs42.Programme("Some Show", _t(-6), _t(15.5), EP)


def segment_at(name, when):
    for s in SCHEDULE:
        if s.starts_at <= when < s.ends_at:
            return s
    raise fs42.NoSignal("nothing")


class HeadEnd:
    """Serves /f/<token>/<path> with Range, and /api/call for the few calls TV mode makes."""

    def __init__(self):
        self.up = True
        self.drop_after: int | None = None      # cut the next file transfer off after this many bytes
        self.ranges: list[str] = []
        head = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                if not head.up:
                    self.connection.close()
                    return
                path = unquote(self.path.split("/", 3)[3])
                data = FILES[path]
                start = 0
                rng = self.headers.get("Range", "")
                head.ranges.append(rng)
                if rng:
                    start = int(rng[6:].split("-")[0])
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                else:
                    self.send_response(200)
                self.send_header("Content-Length", str(len(data) - start))
                self.end_headers()
                body = data[start:]
                if head.drop_after is not None:
                    body, head.drop_after = body[:head.drop_after], None
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def do_POST(self):
                if not head.up:
                    self.connection.close()
                    return
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                fn, args = body["fn"], body["args"]
                if fn == "info":
                    res = {"channels": [{"number": 6, "name": "Sci-fi", "network_type": "standard", "hidden": False}],
                           "restricted": [], "guide_channel": 5}
                elif fn == "segment_at":
                    s = segment_at(args[0], dt.datetime.fromisoformat(args[1]))
                    res = {"path": s.path, "file_pos": s.file_pos, "file_end": s.file_end,
                           "starts_at": s.starts_at.isoformat(), "ends_at": s.ends_at.isoformat(), "skip": s.skip,
                           "title": s.title, "content_type": s.content_type, "media_type": s.media_type,
                           "is_stream": s.is_stream}
                elif fn == "programme_at":
                    when = dt.datetime.fromisoformat(args[1])
                    res = ({"title": PROG.title, "start": PROG.start.isoformat(), "end": PROG.end.isoformat(),
                            "path": PROG.path, "ep": ["S01E05", "Episode Five"]}
                           if PROG.start <= when < PROG.end else None)
                else:
                    res = None
                out = json.dumps({"result": res}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def url(self, path):
        from urllib.parse import quote

        return f"http://127.0.0.1:{self.port}/f/tok/{quote(path, safe='')}"


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.now = T0

    def mono(self):
        return self.t

    def wall(self):
        return self.now


@pytest.fixture()
def head():
    h = HeadEnd()
    yield h
    h.server.shutdown()


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    monkeypatch.setattr(carryover, "MIN_RATE", 10 << 20)     # tests don't wait on the throttle
    monkeypatch.setattr(carryover, "RETRY_WAIT", 0.05)


def _carry(tmp_path, head, clock):
    return carryover.Carryover(tmp_path / "carry", head.url, segment_at,
                               lambda name, when: PROG if PROG.start <= when < PROG.end else None,
                               clock=clock.mono, now=clock.wall)


def _wait(c, path=EP, done=True):
    for _ in range(200):
        cp = [x for x in c.copies if x.path == path]
        if cp and (cp[0].done if done else cp[0].ready):
            return cp[0]
        time.sleep(0.02)
    raise AssertionError("copy didn't finish")


def test_nothing_is_copied_before_five_minutes(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 299
    c.watch("Sci-fi", SCHEDULE[0])
    assert c.copies == [] and head.ranges == []


def test_channel_surfing_restarts_the_five_minutes(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 200
    c.watch("Movies", _seg("/media/films/x.mkv", _t(-1), _t(90), 0))
    clock.t += 10
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 200
    c.watch("Sci-fi", SCHEDULE[0])                # 410 s since first, but only 200 s since coming back
    assert c.copies == []


def test_a_commercial_break_keeps_the_clock_going(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 200
    c.watch("Sci-fi", SCHEDULE[1])                # the episode's own commercials
    clock.t += 100
    c.watch("Sci-fi", SCHEDULE[0])
    assert len(c.copies) == 1
    _wait(c)


def test_after_five_minutes_the_episode_and_its_commercials_are_copied(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    cp = _wait(c)
    assert Path(c.local(EP)).read_bytes() == FILES[EP]
    assert Path(c.local(AD1)).read_bytes() == FILES[AD1] and Path(c.local(AD2)).read_bytes() == FILES[AD2]
    assert c.local(NEXT) is None and c.local(BUMP) is None      # the next programme isn't copied
    assert [s.path for s in cp.plan] == [EP, AD1, AD2, EP]       # the station id after the episode is left out
    assert cp.ends == _t(15)
    assert not list((tmp_path / "carry").glob("*.part"))


def test_the_saved_schedule_answers_until_the_episode_ends(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    _wait(c)
    assert c.segment("Sci-fi", _t(4.2)).path == AD1
    part2 = c.segment("Sci-fi", _t(10))
    assert part2.path == EP and part2.position_at(_t(10)) == pytest.approx(900)
    assert c.segment("Sci-fi", _t(15.2)) is None                    # after the episode: ask the head-end
    assert c.segment("Other", _t(10)) is None
    assert c.programme("Sci-fi", _t(10)) is PROG


def test_a_broken_copy_picks_up_where_it_stopped(tmp_path, head):
    head.drop_after = 100_000
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    _wait(c)
    assert Path(c.local(EP)).read_bytes() == FILES[EP]
    assert "bytes=100000-" in head.ranges


def test_leaving_before_the_copy_is_done_drops_it(tmp_path, head, monkeypatch):
    monkeypatch.setattr(carryover, "MIN_RATE", 50_000)
    monkeypatch.setattr(carryover, "MAX_SPEED", 0.001)     # ~1 s per 50 KB: still copying when we leave
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    time.sleep(0.5)
    thread = c.copies[0].thread
    c.watch("Movies", _seg("/media/films/x.mkv", _t(-1), _t(90), 0))
    thread.join(timeout=5)
    assert c.copies == [] and c.local(EP) is None
    assert list((tmp_path / "carry").iterdir()) == []


def test_the_throttle_keeps_the_copy_gentle(tmp_path, head, monkeypatch):
    monkeypatch.setattr(carryover, "MIN_RATE", 1)
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    cp = carryover.Copy("Sci-fi", EP)
    cp.ends = _t(15)
    size = len(FILES[EP])
    # 3x the bitrate of a 20-minute file; 15 minutes left is plenty, so no faster
    assert c._rate(cp, size, 0, 1200) == pytest.approx(3 * size / 1200)
    cp.ends = _t(4)            # 4 minutes left: faster, but never past 6x
    assert c._rate(cp, size, 0, 1200) == pytest.approx(6 * size / 1200)
    monkeypatch.setattr(carryover, "MIN_RATE", 400_000)
    monkeypatch.setattr(carryover, "MAX_SPEED", 0.001)
    started = time.monotonic()
    c.folder.mkdir(parents=True)
    c._fetch(cp, EP, duration=1200)
    assert time.monotonic() - started > 1.0               # 614 KB at 400 KB/s


def test_copies_go_when_the_episode_has_ended(tmp_path, head):
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    _wait(c)
    clock.now = _t(15) + dt.timedelta(seconds=carryover.GRACE - 5)
    c.watch("Sci-fi", SCHEDULE[3])
    assert c.local(EP)                                     # still just inside the grace time
    clock.now = _t(15) + dt.timedelta(seconds=carryover.GRACE + 5)
    c.watch("Sci-fi", SCHEDULE[5])
    assert c.copies == [] and list((tmp_path / "carry").iterdir()) == []


def test_tv_mode_start_and_close_clear_the_folder(tmp_path, head):
    folder = tmp_path / "carry"
    folder.mkdir()
    (folder / "old.mkv.part").write_bytes(b"x")
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.start()
    assert list(folder.iterdir()) == []
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    _wait(c)
    c.finish()
    assert list(folder.iterdir()) == [] and c.local(EP) is None


def test_not_enough_room_copies_nothing(tmp_path, head, monkeypatch):
    monkeypatch.setattr(carryover, "SPARE", 1 << 62)
    clock = Clock()
    c = _carry(tmp_path, head, clock)
    c.watch("Sci-fi", SCHEDULE[0])
    clock.t += 300
    c.watch("Sci-fi", SCHEDULE[0])
    c.copies[0].thread.join(timeout=5)
    assert c.local(EP) is None and not list((tmp_path / "carry").glob("*"))


# ------------------------------------------------------------------ wired into a cable box

MODULE_ATTRS = {
    "fs42": ("channels", "segment_at", "programme_at", "programmes", "now_and_next"),
    "ads": ("card_for", "promo_for", "on_this_day", "episode_details", "movie_card"),
    "fill": ("pool",), "programme_info": ("details",), "artwork": ("for_programme",),
    "ondemand": ("catalog", "show_detail", "find_item"), "musiclib": ("catalog",), "booklib": ("catalog",),
    "model": ("load",),
}


@pytest.fixture()
def box(tmp_path, monkeypatch, head):
    """This computer as a cable box of the fake head-end (install() reroutes module functions: put them back)."""
    import importlib

    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    from getsome import cablebox, paths, settings

    paths.set_thread_schedule(None)
    for mod, names in MODULE_ATTRS.items():
        m = importlib.import_module(f"getsome.{mod}")
        for n in names:
            monkeypatch.setattr(m, n, getattr(m, n))
    for n in ("_conf", "_info", "_reached", "carry", "_down_until"):
        monkeypatch.setattr(cablebox, n, getattr(cablebox, n))
    s = settings.load()
    s["cable_box"] = {"host": "127.0.0.1", "port": head.port, "token": "tok", "name": "head"}
    settings.save(s)
    assert cablebox.install()
    yield cablebox
    cablebox.finish()


def test_a_cable_box_finishes_the_episode_when_the_head_end_goes(box, head, monkeypatch):
    clock = Clock()
    box.carry.clock, box.carry.now = clock.mono, clock.wall
    assert box.media(EP).startswith("http://")              # streams until copied
    box.watch("Sci-fi", fs42.segment_at("Sci-fi", T0))
    clock.t += 300
    box.watch("Sci-fi", fs42.segment_at("Sci-fi", T0))
    _wait(box.carry)
    local = box.media(EP)
    assert "://" not in local and Path(local).read_bytes() == FILES[EP]
    assert box.stream_url(EP).startswith("http://")

    head.up = False                                         # the head PC reboots
    seg = fs42.segment_at("Sci-fi", _t(10))                   # part 2 still comes, from the saved schedule
    assert seg.path == EP and seg.position_at(_t(10)) == pytest.approx(900)
    assert fs42.segment_at("Sci-fi", _t(4.2)).path == AD1
    assert "://" not in box.media(AD1)
    assert fs42.programme_at("Sci-fi", _t(10)).title == "Some Show"      # the banner still knows the show
    with pytest.raises(fs42.NoSignal):                      # after the episode: the usual no signal
        fs42.segment_at("Sci-fi", _t(16))
    started = time.monotonic()
    with pytest.raises(fs42.NoSignal):
        fs42.segment_at("Sci-fi", _t(16))
    assert time.monotonic() - started < 1                   # not asked again straight away

    head.up = True                                          # back: after the episode it decides again
    monkeypatch.setattr(box, "_down_until", 0.0)
    assert fs42.segment_at("Sci-fi", _t(16)).path == NEXT


# ------------------------------------------------------------------ TV mode's switch to the copy

def _tv_app():
    try:
        from getsome.tv import app
    except Exception as e:                    # no PySide6 / libmpv here
        pytest.skip(f"TV mode can't load here: {e}")
    return app


def _fake_tv(seg, player):
    from types import SimpleNamespace

    loads = []
    tv = SimpleNamespace(seg=seg, tuning=False, _closing=False, token=7, _stalls=1,
                         video=SimpleNamespace(player=player), _load_now=loads.append)
    return tv, loads


def _player(**kw):
    from types import SimpleNamespace

    base = dict(path="http://head:4242/f/tok/x", demuxer_cache_state={"eof": False, "cache-end": 40.0},
                duration=1500.0, paused_for_cache=False, eof_reached=False)
    base.update(kw)
    return SimpleNamespace(**base)


@pytest.fixture()
def copied(monkeypatch):
    from types import SimpleNamespace

    from getsome import cablebox

    monkeypatch.setattr(cablebox, "carry", SimpleNamespace(local=lambda p: "/box/copy.mkv" if p == EP else None))


def test_tv_switches_to_the_copy_when_the_stream_stops_short(copied):
    app = _tv_app()
    now = dt.datetime.now()
    seg = _seg(EP, now - dt.timedelta(minutes=8), now + dt.timedelta(minutes=2), 0)
    # playing normally from the head-end: nothing to do
    tv, loads = _fake_tv(seg, _player())
    assert not app.TVWindow._carry_switch(tv, "stalled") and loads == []
    # the head-end went: the read-ahead stops short of the file's end -> switch while it still plays
    tv, loads = _fake_tv(seg, _player(demuxer_cache_state={"eof": True, "cache-end": 530.0}))
    assert app.TVWindow._carry_switch(tv, "stalled") and loads == [7] and tv._stalls == 0
    # ...or it already ran dry (sits at "end of file", or waits for the cache)
    for kw in ({"eof_reached": True}, {"paused_for_cache": True}):
        tv, loads = _fake_tv(seg, _player(**kw))
        assert app.TVWindow._carry_switch(tv, "stalled") and loads == [7]
    # already on the copy, or the file isn't copied, or the part ends in a moment: leave it
    tv, loads = _fake_tv(seg, _player(path="/box/copy.mkv", eof_reached=True))
    assert not app.TVWindow._carry_switch(tv, "stalled")
    tv, loads = _fake_tv(_seg(NEXT, seg.starts_at, seg.ends_at, 0), _player(eof_reached=True))
    assert not app.TVWindow._carry_switch(tv, "stalled")
    ending = _seg(EP, now - dt.timedelta(minutes=8), now + dt.timedelta(seconds=2), 0)
    tv, loads = _fake_tv(ending, _player(eof_reached=True))
    assert not app.TVWindow._carry_switch(tv, "stalled") and loads == []


def test_tv_switches_on_a_stream_error_but_not_over_and_over(copied):
    app = _tv_app()
    now = dt.datetime.now()
    seg = _seg(EP, now - dt.timedelta(minutes=8), now + dt.timedelta(minutes=2), 0)
    tv, loads = _fake_tv(seg, _player(path=None))
    assert app.TVWindow._carry_switch(tv, "broke off") and loads == [7]
    assert not app.TVWindow._carry_switch(tv, "broke off") and loads == [7]     # once a minute at most

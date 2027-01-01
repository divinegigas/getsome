"""A cable box in On Demand showed as "Off or not connected" on the head PC (owner, 1 Jan). Check-ins now run on
their own thread (cablebox.start_heartbeat), a box streaming one long film counts as heard from all along, and the
tab shows On Demand / Music / Audiobooks with a purple dot. Server parts need no Qt; the tab test needs PySide6.
Run: QT_QPA_PLATFORM=offscreen python3 -m pytest tests"""

from __future__ import annotations

import sys
import time
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from test_headend_status import _box, env, server  # noqa: E402,F401  (fixtures)


def _row(srv, name="living-room"):
    return {b["name"]: b for b in srv.box_status()}[name]


def _wait(cond, secs=5.0):
    deadline = time.time() + secs
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.02)
    return False


@pytest.fixture()
def box(server, monkeypatch):
    from getsome import cablebox

    srv, port = server
    monkeypatch.setattr(cablebox, "_conf", _box(port))
    cablebox.set_now_on(None)
    yield srv, port
    cablebox.stop_heartbeat()
    cablebox.set_now_on(None)


def test_check_ins_keep_going_with_the_screen_quiet(box):
    """The screen says once that it's in On Demand and then does nothing more (busy, or stuck): the check-in
    thread still tells the head-end, again and again."""
    from getsome import cablebox

    srv, _port = box
    cablebox.set_now_on(4, "On Demand", "On Demand")
    cablebox.start_heartbeat(interval=0.15)
    cablebox.report_now()
    assert _wait(lambda: _row(srv).get("screen") == "On Demand")
    first = srv._reports[next(iter(srv._reports))]["reported"]
    assert _wait(lambda: srv._reports[next(iter(srv._reports))]["reported"] > first + 0.2)
    row = _row(srv)
    assert row["ago"] < 2 and row["channel"] == 4 and row["where"] == "tv"


def test_report_now_is_quick_and_only_one_thread(box):
    from getsome import cablebox

    srv, _port = box
    cablebox.start_heartbeat(interval=60)
    cablebox.start_heartbeat(interval=60)              # a second start is a no-op
    assert sum(t.name == "box-check-in" for t in __import__("threading").enumerate()) == 1
    cablebox.report_in_background(12, "Cartoon Classics", "")   # what TV mode calls on a change
    assert _wait(lambda: _row(srv).get("channel") == 12, 3)
    cablebox.report_in_background(12, "Cartoon Classics", "Music")
    assert _wait(lambda: _row(srv).get("screen") == "Music", 3)


def test_stopped_check_ins_stay_stopped(box):
    from getsome import cablebox

    srv, _port = box
    cablebox.start_heartbeat(interval=0.1)
    cablebox.stop_heartbeat()
    srv._reports.clear()
    time.sleep(0.4)
    assert not srv._reports                           # nothing says "tv" after TV mode said "off"


def test_an_unreachable_head_end_never_stops_the_thread(env, monkeypatch, caplog):
    from getsome import cablebox

    monkeypatch.setattr(cablebox, "_conf", {"host": "127.0.0.1", "port": 9, "token": "t", "name": "head"})
    monkeypatch.setattr(cablebox, "HEARTBEAT_TIMEOUT", 0.5)
    monkeypatch.setattr(cablebox, "_fails", 0)
    caplog.set_level("INFO", logger=cablebox._log.name)
    cablebox.start_heartbeat(interval=0.05)
    try:
        assert _wait(lambda: cablebox._fails >= 3)
        assert cablebox._heart is not None and cablebox._heart.is_alive()
        assert any("check-in with the head-end failed" in r.message for r in caplog.records)   # tv.log shows it
    finally:
        cablebox.stop_heartbeat()


def test_a_long_film_keeps_the_box_heard_from(box, monkeypatch, tmp_path):
    """On Demand plays a film as one long request: the head-end keeps counting the box (and itself as busy)
    while the bytes flow, not only when the film started."""
    from getsome import headend

    srv, port = box
    film = tmp_path / "films" / "film.mkv"
    film.parent.mkdir()
    film.write_bytes(b"x" * (3 << 20) + b"y")
    monkeypatch.setattr(srv, "roots", lambda: [str(film.parent)])
    monkeypatch.setattr(headend, "SEEN_WHILE_STREAMING", 0)
    calls = []
    real_seen = srv.seen
    monkeypatch.setattr(srv, "seen", lambda host, token=None: (calls.append(token), real_seen(host, token)))
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    from urllib.parse import quote

    with opener.open(f"http://127.0.0.1:{port}/f/tok-living-room/{quote(str(film), safe='')}", timeout=10) as r:
        assert len(r.read()) == (3 << 20) + 1
    assert len(calls) >= 4 and set(calls) == {"tok-living-room"}
    assert _row(srv)["ago"] < 2 and srv.busy()


def test_tab_shows_library_screens_purple():
    pytest.importorskip("PySide6")
    from getsome.gui import headend_tab as t

    for screen in ("On Demand", "Music", "Audiobooks"):
        colour, text = t.box_line({"ago": 10, "where": "tv", "channel": 4, "channel_name": screen, "screen": screen})
        assert colour == t.PURPLE and text == f"In {screen} (from channel 4)"
    assert t.box_line({"ago": 10, "where": "tv", "channel": 9, "channel_name": "Movies", "screen": "TV guide"}) == (
        t.GREEN, "Watching channel 9 · Movies (TV guide)")
    assert t.box_line({"ago": 500, "where": "tv", "channel": 4, "screen": "On Demand"})[0] == t.RED   # really gone
    assert t.box_line({"ago": 10, "version": "v2027.01.01"}) == (t.GREEN, "On")     # heard from, report stale
    assert t.box_line({"ago": 10}) == (t.GREEN, "On (update it to see its channel)")

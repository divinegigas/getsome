"""Settings → Head-end / Cable box (owner, 31 Dec): boxes report what they're on, the head-end says what it's
doing, and "Update" asks a box to run its own updater. Server parts need no Qt; the tab tests need PySide6.
Run: QT_QPA_PLATFORM=offscreen python3 -m pytest tests"""

from __future__ import annotations

import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setenv("GETSOME_VERSION", "v2026.12.31")
    from getsome import paths

    paths.set_thread_schedule(None)
    (tmp_path / "data" / "fs42" / "runtime").mkdir(parents=True)
    paths.ensure_dirs()
    paths.config_dir().mkdir(parents=True, exist_ok=True)
    return tmp_path


# ------------------------------------------------------------------ activity.py

def test_activity_says_what_and_forgets_dead_processes(env, monkeypatch):
    from getsome import activity, assets_gen

    alive = {"yes": True}
    monkeypatch.setattr(assets_gen, "_pid_alive", lambda pid: alive["yes"])
    assert activity.current() == {}
    with activity.doing("building", "3 channels"):
        activity.update("2 of 3")
        cur = activity.current()
        assert cur["what"] == "building" and cur["detail"] == "2 of 3"
        assert activity.describe(cur) == "Building channels (2 of 3)"
        with activity.doing("upkeep"):            # nested: the outer one stays
            assert activity.current()["what"] == "building"
    assert activity.current() == {}
    activity.start("updating")
    alive["yes"] = False                          # the process that wrote it died
    assert activity.current() == {}
    assert activity.describe({}) == ""


# ------------------------------------------------------------------ the head-end service

@pytest.fixture()
def server(env, monkeypatch):
    from getsome import assets_gen, fs42, headend

    monkeypatch.setattr(assets_gen, "_pid_alive", lambda pid: True)
    monkeypatch.setattr(fs42, "channels", lambda include_hidden=False: [object()] * 7)
    tokens = {"tok-living-room": {"name": "living-room", "added": "2026-12-09T10:00:00"},
              "tok-bedroom": {"name": "bedroom", "added": "2026-12-20T10:00:00"}}
    headend._boxes_file().write_text(json.dumps(tokens))
    srv = headend.HeadEnd(0)
    port = srv.server_address[1]
    monkeypatch.setattr(headend, "PORT", port)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, port
    srv.shutdown()
    srv.server_close()


def _box(port, token="tok-living-room"):
    return {"host": "127.0.0.1", "port": port, "token": token, "name": "head"}


def test_box_report_and_live_status(server):
    from getsome import activity, cablebox, headend

    srv, port = server
    st = cablebox.report("tv", 12, "Cartoon Classics", "", conf=_box(port))
    assert st["version"] == "v2026.12.31" and st["channels"] == 7 and st["doing"] == ""
    assert not st.get("update_now")
    live = headend.live_status()
    rows = {b["name"]: b for b in live["boxes"]}
    assert rows["living-room"]["channel"] == 12 and rows["living-room"]["channel_name"] == "Cartoon Classics"
    assert rows["living-room"]["version"] == "v2026.12.31" and rows["living-room"]["ago"] < 5
    assert rows["bedroom"]["ago"] is None and "channel" not in rows["bedroom"]
    assert all("tok-" not in json.dumps(b) for b in live["boxes"])      # tokens never leave the service

    # the head-end building: the box hears it
    activity.start("building", "1 of 2")
    st = cablebox.report("tv", 12, "Cartoon Classics", conf=_box(port))
    assert st["doing"] == "Building channels (1 of 2)"
    activity.done()
    srv.pending_restart = True
    assert cablebox.report("setup", conf=_box(port))["restarting"] is True

    # the setup window on a box: no channel; TV mode closed: no channel
    rows = {b["name"]: b for b in headend.live_status()["boxes"]}
    assert rows["living-room"]["where"] == "setup" and rows["living-room"]["channel"] is None
    cablebox.report("off", 5, "should not be kept", conf=_box(port))
    rows = {b["name"]: b for b in headend.live_status()["boxes"]}
    assert rows["living-room"]["channel"] is None and rows["living-room"]["channel_name"] == ""


def test_channel_is_only_now(server, monkeypatch):
    """A report goes stale: after REPORT_STALE the head-end no longer says what a box was on."""
    from getsome import cablebox, headend

    srv, port = server
    cablebox.report("tv", 9, "Movies", conf=_box(port))
    real = time.time
    monkeypatch.setattr(headend.time, "time", lambda: real() + headend.REPORT_STALE + 5)
    row = {b["name"]: b for b in srv.box_status()}["living-room"]
    assert "channel" not in row and "channel_name" not in row and row["ago"] > headend.REPORT_STALE


def test_unpaired_and_remote_callers_refused(server):
    from getsome import cablebox

    srv, port = server
    with pytest.raises(cablebox.Unreachable):
        cablebox.report("tv", 1, conf=_box(port, "not-a-token"))
    assert not srv._reports


def test_update_request_reaches_tv_mode_only(server):
    from getsome import cablebox, headend

    srv, port = server
    ids = {b["name"]: b["id"] for b in headend.live_status()["boxes"]}
    assert headend.ask_boxes_to_update([ids["living-room"], "nonsense"]) == 1
    rows = {b["name"]: b for b in headend.live_status()["boxes"]}
    assert rows["living-room"]["update_asked"] and not rows["bedroom"]["update_asked"]
    # the setup window on the box doesn't take it (TV mode does the updating)
    assert not cablebox.report("setup", conf=_box(port)).get("update_now")
    assert cablebox.report("tv", 3, "News", conf=_box(port)).get("update_now") is True
    assert not cablebox.report("tv", 3, "News", conf=_box(port)).get("update_now")      # once
    # the box's own update state shows on its row
    cablebox.update_state = "downloading the update"
    try:
        cablebox.report("tv", 3, "News", conf=_box(port))
    finally:
        cablebox.update_state = ""
    row = {b["name"]: b for b in headend.live_status()["boxes"]}["living-room"]
    assert row["update"] == "downloading the update" and not row["update_asked"]


def test_forget_one_box(server):
    from getsome import headend

    ids = {b["name"]: b["id"] for b in headend.live_status()["boxes"]}
    headend.forget_box(ids["bedroom"])
    assert [v["name"] for v in headend.paired_boxes().values()] == ["living-room"]


def test_boxes_endpoint_refuses_other_addresses(server):
    """Same handler, a caller that isn't this computer: 403."""
    from getsome import headend

    srv, port = server
    h = headend._Handler.__new__(headend._Handler)
    sent = {}
    h.client_address = ("192.168.1.50", 5555)
    h.path = "/api/boxes"
    h.server = srv
    h._json = lambda obj, code=200: sent.update(obj=obj, code=code)
    h.do_GET()
    assert sent["code"] == 403
    h.path = "/api/boxes/update"
    h._body = lambda: {"ids": ["x"]}
    h.do_POST()
    assert sent["code"] == 403


# ------------------------------------------------------------------ the tab (PySide6)

def test_text_helpers():
    pytest.importorskip("PySide6")
    from getsome.gui import headend_tab as t

    assert t.short_version("d7d9c0c" + "0" * 33) == "d7d9c0c"
    assert t.version_text("v2026.12.30", "v2026.12.30")[1] is True
    assert "not the same" in t.version_text("v2026.12.28", "v2026.12.30")[0]
    colour, text = t.box_line({"ago": 4, "where": "tv", "channel": 12, "channel_name": "Cartoons"})
    assert colour == t.GREEN and text == "Watching channel 12 · Cartoons"
    assert t.box_line({"ago": 400})[0] == t.RED
    assert t.box_line({"ago": None})[0] == t.RED
    assert t.head_line(None)[0] == t.RED
    assert t.head_line({"doing": "Updating"}) == (t.AMBER, "Updating")
    assert t.head_line({"channels": 7, "doing": ""})[1].startswith("Sharing 7 channels")
    assert t.update_text({"update_asked": True}).startswith("Update asked for")
    assert t.update_text({"update": "already up to date", "where": "tv"}) == "Update: already up to date"


def test_settings_tabs_tidy(env):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getsome import paths, settings
    from getsome.gui.dialogs import SettingsDialog

    if paths.XCABLE:
        pytest.skip("Neon Cable 42 layout")
    s = settings.load()
    s["guide_channel"] = 8
    settings.save(s)
    d = SettingsDialog(None)
    names = [d.tabs.tabText(i) for i in range(d.tabs.count())]
    assert names == ["Main", "Libraries", "Head-end / Cable box", "System && fixes"]
    main = d._pages[0]
    for k in ("guide", "ondemand", "vacuumtube", "retrodeck", "steam", "news"):   # in the channel list now
        assert not main.isAncestorOf(d._sections[k])
    assert d._pages[2].isAncestorOf(d.headend_section)
    assert d._pages[3].isAncestorOf(d._sections["remote"])
    d._save_settings()                       # the unplaced sections still save what they hold
    assert settings.load()["guide_channel"] == 8


def test_head_tab_shows_boxes(server, monkeypatch):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QLabel

    app = QApplication.instance() or QApplication([])
    from getsome import cablebox, headend
    from getsome.gui import headend_tab
    from getsome.gui.dialogs import SettingsDialog

    srv, port = server
    monkeypatch.setattr(headend, "enabled", lambda: True)
    monkeypatch.setattr(headend, "running", lambda: True)
    monkeypatch.setattr(headend, "addresses", lambda: [])
    monkeypatch.setattr(headend, "tailscale", lambda: {})
    cablebox.report("tv", 12, "Cartoon Classics", conf=_box(port))
    d = SettingsDialog(None)
    d.tabs.setCurrentIndex(2)
    d.show()
    sec = d.headend_section
    assert sec._mode == headend_tab.HEAD
    deadline = time.time() + 10
    while time.time() < deadline and sec.box_rows.count() < 2:
        app.processEvents()
        time.sleep(0.05)
    texts = [lab.text() for lab in sec.findChildren(QLabel)]
    assert "Watching channel 12 · Cartoon Classics" in texts
    assert any(t.startswith("Off or not connected") for t in texts)
    d.close()


# ------------------------------------------------------------------ a box updating itself (TV mode)

def _tv_stub(monkeypatch, busy=False):
    pytest.importorskip("PySide6")
    import importlib.util
    import types

    if "mpv" not in sys.modules and importlib.util.find_spec("mpv") is None:    # TV mode's player isn't used here: a stand-in lets it import
        monkeypatch.setitem(sys.modules, "mpv", types.ModuleType("mpv"))
    from getsome.tv import app as tvapp

    closed = []
    reports = []
    stub = types.SimpleNamespace(
        _box_update={}, channels=[types.SimpleNamespace(number=12, name="Saturday Morning")], index=0,
        windowed=False, vod=types.SimpleNamespace(mode="play" if busy else None), vtube=types.SimpleNamespace(active=False),
        apps=[], state=types.SimpleNamespace(banner_info=None, banner_fade=types.SimpleNamespace(show=lambda s: None)),
        close=lambda: closed.append(True))
    stub._audio_svc = lambda: None
    stub._report_soon_from_thread = lambda: reports.append(True)
    stub._report_to_headend = lambda force=False: reports.append(True)
    stub._box_update_work = lambda: tvapp.TVWindow._box_update_work(stub)
    monkeypatch.setattr(tvapp.QTimer, "singleShot", staticmethod(lambda ms, fn: fn()))
    return tvapp, stub, closed


def test_box_update_downloads_then_restarts_on_same_channel(env, monkeypatch):
    from getsome import cablebox, updater

    tvapp, stub, closed = _tv_stub(monkeypatch)
    applied = []
    monkeypatch.setattr(updater, "available", lambda: True)
    monkeypatch.setattr(updater, "check", lambda: updater.Check(behind=1, changes=["x"]))
    monkeypatch.setattr(updater, "apply", lambda: applied.append(True))
    monkeypatch.setattr(cablebox, "report", lambda *a, **k: {})
    monkeypatch.setattr(cablebox, "update_wanted", True)
    tvapp.TVWindow._box_update_tick(stub)          # starts the worker
    deadline = time.time() + 5
    while stub._box_update.get("running") and time.time() < deadline:
        time.sleep(0.02)
    assert applied and stub._box_update.get("ready") and not cablebox.update_wanted
    tvapp.TVWindow._box_update_tick(stub)          # nothing open: restart now
    assert closed and stub.restart_args == ["tv", "--channel", "12"]
    assert cablebox.update_state == "restarting"
    cablebox.update_state = ""


def test_box_update_waits_while_on_demand_and_says_up_to_date(env, monkeypatch):
    from getsome import cablebox, updater

    tvapp, stub, closed = _tv_stub(monkeypatch, busy=True)
    stub._box_update.update(ready=True)
    tvapp.TVWindow._box_update_tick(stub)
    assert not closed and "restarts when" in cablebox.update_state
    # already up to date: nothing installed, no restart
    tvapp, stub, closed = _tv_stub(monkeypatch)
    monkeypatch.setattr(updater, "available", lambda: True)
    monkeypatch.setattr(updater, "check", lambda: updater.Check(behind=0))
    monkeypatch.setattr(updater, "apply", lambda: pytest.fail("nothing to install"))
    tvapp.TVWindow._box_update_work(stub)
    assert cablebox.update_state == "already up to date" and not stub._box_update.get("ready")
    tvapp.TVWindow._box_update_tick(stub)
    assert not closed
    cablebox.update_state = ""

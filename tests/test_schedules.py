"""Current / Future / Last schedules (getsome/schedules.py). Run: python3 -m pytest tests

Builds a fake data folder: a Current work dir whose FS42 conf, FS42 database and symlinks hold absolute
paths into it (as real builds do), plus a media folder outside. Then copies it to Future, exports, restores,
and checks every path points at the folder the schedule now lives in, and that media is never touched."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    data, conf, media = tmp_path / "data", tmp_path / "config", tmp_path / "media"
    monkeypatch.setenv("GETSOME_DATA_DIR", str(data))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(conf))
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    from getsome import paths

    paths.set_thread_schedule(None)
    show = media / "Show (1999)" / "Season 1"
    show.mkdir(parents=True)
    for e in (1, 2, 3):
        (show / f"Show S01E0{e}.mkv").write_bytes(b"x" * 10)
    _fake_current(data / "fs42", media)
    return data, media


def _fake_current(work: Path, media: Path) -> None:
    for d in ("confs", "catalog/Toons/Show", "runtime/upnext", "ads/Toons"):
        (work / d).mkdir(parents=True, exist_ok=True)
    (work / "runtime" / "static.mp4").write_bytes(b"static")
    (work / "runtime" / "upnext" / "upnext_1.mp4").write_bytes(b"clip")
    ep = media / "Show (1999)" / "Season 1" / "Show S01E01.mkv"
    os.symlink(ep, work / "catalog" / "Toons" / "Show" / "Show - S01E01.mkv")              # into the media
    os.symlink(work / "runtime" / "upnext" / "upnext_1.mp4", work / "ads" / "Toons" / "a.mp4")   # into the work dir
    conf = {"station_conf": {"network_name": "Toons", "channel_number": 6, "content_dir": "catalog/Toons",
                             "end_bump": str(work / "runtime" / "upnext"), "commercial_dir": str(work / "ads" / "Toons"),
                             "_getsome": {"managed": True}}}
    (work / "confs" / "Toons.json").write_text(json.dumps(conf, indent=2))
    con = sqlite3.connect(work / "runtime" / "fs42_fluid.db")
    con.execute("CREATE TABLE catalog_entries (id INTEGER PRIMARY KEY, station TEXT, path TEXT, realpath TEXT)")
    con.execute("CREATE TABLE liquid_blocks (id INTEGER PRIMARY KEY, station TEXT, content_json TEXT)")
    con.execute("INSERT INTO catalog_entries (station, path, realpath) VALUES (?,?,?)",
                ("Toons", "catalog/Toons/Show/Show - S01E01.mkv", str(ep)))
    con.execute("INSERT INTO catalog_entries (station, path, realpath) VALUES (?,?,?)",
                ("Toons", str(work / "ads" / "Toons" / "a.mp4"), str(work / "runtime" / "upnext" / "upnext_1.mp4")))
    con.execute("INSERT INTO liquid_blocks (station, content_json) VALUES (?,?)",
                ("Toons", json.dumps([{"path": str(work / "ads" / "Toons" / "a.mp4")}, {"path": str(ep)}])))
    con.commit()
    con.close()


def _all_text(work: Path) -> str:
    out = [(work / "confs" / "Toons.json").read_text()]
    con = sqlite3.connect(work / "runtime" / "fs42_fluid.db")
    out += [" ".join(map(str, r)) for r in con.execute("SELECT * FROM catalog_entries")]
    out += [" ".join(map(str, r)) for r in con.execute("SELECT * FROM liquid_blocks")]
    con.close()
    out.append(os.readlink(work / "ads" / "Toons" / "a.mp4"))
    return "\n".join(out)


def _channel(media: Path, built: str = "x"):
    from getsome import model

    ch = model.Channel(number=6, name="Toons")
    ch.shows = [model.ShowRef(folder=str(media / "Show (1999)"))]
    ch.built_hash, ch.built_name = built, "Toons"
    return ch


def test_paths_follow_the_schedule(env):
    from getsome import paths

    data, _media = env
    assert paths.fs42_work_dir() == data / "fs42"
    assert paths.channels_file() == data / "channels.json"
    with paths.using_schedule(paths.FUTURE):
        assert paths.fs42_work_dir() == data / "schedules" / "future" / "fs42"
        assert paths.channels_file() == data / "schedules" / "future" / "channels.json"
    assert paths.fs42_work_dir() == data / "fs42"


def test_fs42_refuses_another_schedule_in_process(env):
    from getsome import fs42, paths

    with paths.using_schedule(paths.FUTURE):
        with pytest.raises(RuntimeError):
            fs42.init()
        with pytest.raises(RuntimeError):
            fs42.run_station42(["-l"])


def test_blank_future(env):
    from getsome import paths, schedules

    data, media = env
    schedules.save_channels(paths.CURRENT, [_channel(media)])
    schedules.make_blank_future()
    fut = paths.fs42_work_dir(paths.FUTURE)
    assert (fut / "runtime" / "static.mp4").read_bytes() == b"static"        # clips come along
    assert not list((fut / "confs").glob("*.json"))
    assert schedules.load_channels(paths.FUTURE) == []
    assert str(data / "fs42") + "/" not in _db_text(fut)                       # database points at Future


def _db_text(work: Path) -> str:
    con = sqlite3.connect(work / "runtime" / "fs42_fluid.db")
    try:
        return "\n".join(" ".join(map(str, r)) for t in ("catalog_entries", "liquid_blocks")
                         for r in con.execute(f"SELECT * FROM {t}"))
    finally:
        con.close()


def test_copy_export_restore(env):
    from getsome import paths, schedules

    data, media = env
    cur, fut = data / "fs42", data / "schedules" / "future" / "fs42"
    schedules.save_channels(paths.CURRENT, [_channel(media)])
    schedules.save_specials(paths.CURRENT, {"ondemand_channel": 4, "news_my1_on": True, "news_my1_link": "a.example"})
    media_before = sorted(str(p) for p in media.rglob("*"))

    assert schedules.copy_current_to_future() == 1
    text = _all_text(fut)
    assert str(cur) + "/" not in text and str(fut) + "/" in text               # Future points at itself
    assert str(media) in text                                                  # media paths untouched
    assert os.readlink(fut / "catalog" / "Toons" / "Show" / "Show - S01E01.mkv").startswith(str(media))
    assert str(cur) + "/" in _all_text(cur)                                    # Current unchanged

    # change Future: another On Demand number, the live channel off, the channel renumbered
    chans = schedules.load_channels(paths.FUTURE)
    chans[0].number = 9
    schedules.save_channels(paths.FUTURE, chans)
    schedules.save_specials(paths.FUTURE, {"ondemand_channel": 40, "news_my1_on": False})
    assert schedules.specials(paths.CURRENT)["ondemand_channel"] == 4

    old_ino = os.stat(cur).st_ino
    schedules.export_future()
    assert os.stat(cur).st_ino != old_ino                                      # TV mode sees the swap
    assert schedules.load_channels(paths.CURRENT)[0].number == 9
    assert schedules.specials(paths.CURRENT)["ondemand_channel"] == 40
    assert schedules.specials(paths.CURRENT)["news_my1_on"] is False
    text = _all_text(cur)
    assert str(fut) not in text and str(cur) + "/" in text                     # on the air: points at Current
    # Last: the old Current, unchanged inside (it's only played after a restore, from the Current folder)
    last = data / "schedules" / "last" / "fs42"
    assert schedules.load_channels(paths.LAST)[0].number == 6
    assert schedules.specials(paths.LAST)["ondemand_channel"] == 4
    assert str(cur) + "/" in _all_text(last)
    # Future is blank again
    assert schedules.exists(paths.FUTURE) and schedules.load_channels(paths.FUTURE) == []
    # no lock files left behind
    assert not list(data.rglob("upkeep.lock"))

    schedules.restore_last()
    assert schedules.load_channels(paths.CURRENT)[0].number == 6
    assert schedules.specials(paths.CURRENT)["ondemand_channel"] == 4
    assert schedules.specials(paths.CURRENT)["news_my1_on"] is True
    assert schedules.load_channels(paths.LAST)[0].number == 9               # swap back possible
    assert str(cur) + "/" in _all_text(cur)
    assert sorted(str(p) for p in media.rglob("*")) == media_before          # media never touched


def test_erase_future(env):
    from getsome import paths, schedules

    _data, media = env
    schedules.save_channels(paths.CURRENT, [_channel(media)])
    schedules.copy_current_to_future()
    schedules.erase_future()
    assert schedules.load_channels(paths.FUTURE) == []
    assert schedules.load_channels(paths.CURRENT)                              # Current untouched


def test_built_mark_carries_over(env):
    """A channel built in Future still reads as built once it's on the air (its conf's paths changed)."""
    from getsome import channel_writer as cw
    from getsome import paths, schedules

    _data, media = env
    ch = _channel(media, built="")
    with paths.using_schedule(paths.CURRENT):
        h_cur = cw.preview_hash(ch)
    if h_cur is None:
        pytest.skip("this channel's conf can't be made here")
    ch.built_hash = h_cur
    schedules.save_channels(paths.CURRENT, [ch])
    schedules.copy_current_to_future()
    fch = schedules.load_channels(paths.FUTURE)[0]
    with paths.using_schedule(paths.FUTURE):
        assert fch.built_hash == cw.preview_hash(fch)
    schedules.export_future()
    nch = schedules.load_channels(paths.CURRENT)[0]
    assert nch.built_hash == cw.preview_hash(nch)


def test_a_locked_schedule_is_not_swapped(env):
    from getsome import paths, schedules

    _data, media = env
    schedules.save_channels(paths.CURRENT, [_channel(media)])
    schedules.make_blank_future()
    import subprocess

    holder = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "getsome build"])
    lock = paths.fs42_work_dir(paths.CURRENT) / "upkeep.lock"
    lock.write_text(str(holder.pid))                         # a running build holds it
    try:
        with pytest.raises(schedules.ScheduleError):
            with schedules._Locks([paths.CURRENT, paths.FUTURE], wait=1):
                pass
        assert lock.exists()                                 # someone else's lock is left alone
        assert not (paths.fs42_work_dir(paths.FUTURE) / "upkeep.lock").exists()
    finally:
        holder.kill()
        lock.unlink()


def test_headend_sends_the_schedules_specials(env):
    from getsome import cablebox, schedules

    cablebox._info = {"guide_channel": 5, "specials": {"ondemand_channel": 12, "news_my1_link": "x.example"}}
    sh = cablebox.shared_settings()
    assert sh["guide_channel"] == 5 and sh["ondemand_channel"] == 12 and sh["news_my1_link"] == "x.example"
    cablebox._info = {"guide_channel": 5}                    # an older head-end: the box keeps its own
    assert "ondemand_channel" not in cablebox.shared_settings()
    assert set(schedules.special_keys()) >= {"ondemand_channel", "news_aje_on", "news_my7_link"}


def test_news_links_go_to_the_helper(env):
    from getsome import newsfeed

    newsfeed.SHARED_LINKS = {"my1": "a.example", "aje": ""}
    try:
        cmd = newsfeed.helper_cmd("my1", "--status-fd", "5")
        assert cmd[-4:] == ["--link", "aje=", "--link", "my1=a.example"]
    finally:
        newsfeed.SHARED_LINKS = None
    assert "--link" not in newsfeed.helper_cmd("my1")
    s = {"news_my1_on": True, "news_my1_channel": 77, "news_my1_link": "https://a.example/live", "news_aje_on": False}
    assert [n for _f, n in newsfeed.enabled(s)] == [77]


def test_tv_mode_notices_the_swap(env, monkeypatch):
    """TV mode works inside the Current folder; after an export that folder is the Last schedule, and
    fs42.swapped() says so (TV mode then reloads and re-tunes)."""
    from getsome import fs42, paths, schedules

    _data, media = env
    schedules.save_channels(paths.CURRENT, [_channel(media)])
    schedules.copy_current_to_future()
    monkeypatch.chdir(paths.fs42_work_dir())
    monkeypatch.setattr(fs42, "_loaded", True)
    assert not fs42.swapped()
    schedules.export_future()
    assert fs42.swapped()
    os.chdir(paths.fs42_work_dir())
    assert not fs42.swapped()

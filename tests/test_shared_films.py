"""Films shared by several channels air hours apart (getsome/fs42_hook/spaced_station42.py), and a film
deleted from the library marks its channels "needs build" (channel_writer.film_gone / films_signature).
Run: python3 -m pytest tests

Owner, 1 Jan: "i have 2 differnt channels playing shrek 2 30 min apart. its a comedy and a animated film so
it should be on both, but not at the same time. also when i delete a movie from my library ... it should
mark as needing a rebuild".

The spacing tests build real schedules with FS42's own LiquidSchedule on a throwaway work dir. FS42's
media module wants ffmpeg-python at import; nothing here probes a file, so a stand-in is enough."""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor" / "FieldStation42"))
sys.path.insert(0, str(ROOT / "getsome" / "fs42_hook"))

GAP = dt.timedelta(hours=3)
DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


# ------------------------------------------------------------------ spacing

@pytest.fixture()
def fs42_env(tmp_path, monkeypatch):
    if "ffmpeg" not in sys.modules:
        stand_in = types.ModuleType("ffmpeg")
        stand_in.probe = lambda *a, **k: {}
        monkeypatch.setitem(sys.modules, "ffmpeg", stand_in)
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    from getsome import paths

    paths.set_thread_schedule(None)
    paths.ensure_dirs()
    work = paths.fs42_work_dir()
    monkeypatch.chdir(work)
    (work / "confs").mkdir(exist_ok=True)
    for f in ("bars.mp4", "signoff.mp4", "standby.png", "brb.png"):
        (work / "runtime" / f).write_bytes(b"x")
    media = tmp_path / "media"
    media.mkdir()
    from fs42.liquid_schedule import LiquidSchedule

    # the hook patches a class attribute: put FS42's own back after each test
    monkeypatch.setattr(LiquidSchedule, "_build_exclusion_index", LiquidSchedule._build_exclusion_index)
    return work, media


def _channel(work: Path, media: Path, name: str, number: int, films: list[str], tag: str = "Movies") -> None:
    """A back-to-back film channel (its own content_dir, as every Neon Cable 42 channel has) and its catalog."""
    from fs42.catalog_api import CatalogAPI
    from fs42.catalog_entry import CatalogEntry

    slug = name.lower()
    d = work / "catalog" / slug / tag
    d.mkdir(parents=True, exist_ok=True)
    week = {day: {str(h): {"tags": tag} for h in range(24)} for day in DAYS}
    conf = {"network_name": name, "channel_number": number, "network_type": "standard",
            "schedule_increment": 0, "commercial_free": True, "break_strategy": "end",
            "content_dir": f"catalog/{slug}", "off_air_video": "runtime/bars.mp4",
            "sign_off_video": "runtime/signoff.mp4", "standby_image": "runtime/standby.png",
            "be_right_back_media": "runtime/brb.png", **week}
    (work / "confs" / f"{slug}.json").write_text(json.dumps({"station_conf": conf}))
    entries = []
    for f in films:
        (media / f).write_bytes(b"x")
        link = d / f
        if not link.is_symlink():
            os.symlink(media / f, link)
        e = CatalogEntry(str(link.relative_to(work)), 5400.0, tag)
        e.realpath = str(media / f)
        entries.append(e)
    CatalogAPI.set_entries({"network_name": name}, entries)


def _stations():
    from fs42.station_manager import StationManager

    StationManager().load_json_stations()
    return {s["network_name"]: s for s in StationManager().stations}


def _schedule(name: str) -> list[tuple[dt.datetime, dt.datetime, str]]:
    from fs42.liquid_io import LiquidIO

    return [(b.start_time, b.end_time, Path(b.content.realpath).name)
            for b in LiquidIO().get_liquid_blocks(name) if b.content and not isinstance(b.content, list)]


def _too_close(a: str, b: str) -> list:
    """Showings of the same film on channels a and b less than GAP apart."""
    return [(x, y) for x in _schedule(a) for y in _schedule(b)
            if x[2] == y[2] and y[0] < x[1] + GAP and x[0] < y[1] + GAP]


FILMS = [f"Film {c}.mkv" for c in "ABCDEFGHIJ"]


def test_without_spacing_fs42_puts_shared_films_close_together(fs42_env):
    """Why the hook exists: each channel has its own content_dir, so FS42's sibling check never applies."""
    from fs42.liquid_schedule import LiquidSchedule

    work, media = fs42_env
    _channel(work, media, "Comedy", 6, FILMS)
    _channel(work, media, "Animated", 7, FILMS)
    for conf in _stations().values():
        LiquidSchedule(conf).add_week()
    assert _too_close("Comedy", "Animated")


def test_shared_films_air_at_least_the_gap_apart(fs42_env):
    import spaced_station42 as hook
    from fs42.liquid_schedule import LiquidSchedule

    work, media = fs42_env
    _channel(work, media, "Comedy", 6, FILMS)
    _channel(work, media, "Animated", 7, FILMS[:6] + ["Cartoon X.mkv", "Cartoon Y.mkv"])
    hook._install(GAP)
    confs = _stations()
    for conf in confs.values():
        LiquidSchedule(conf).add_week()
    assert _schedule("Comedy") and _schedule("Animated")
    assert not _too_close("Comedy", "Animated")
    # upkeep's extra week keeps to it too
    LiquidSchedule(confs["Animated"]).add_week()
    LiquidSchedule(confs["Comedy"]).add_week()
    assert not _too_close("Comedy", "Animated")


def test_rotation_still_plays_every_film(fs42_env):
    """FS42 still picks fewest plays first: spacing only skips a film for now, it doesn't drop it."""
    import spaced_station42 as hook
    from fs42.liquid_schedule import LiquidSchedule

    work, media = fs42_env
    _channel(work, media, "Comedy", 6, FILMS)
    _channel(work, media, "Animated", 7, FILMS)
    hook._install(GAP)
    for conf in _stations().values():
        LiquidSchedule(conf).add_week()
    for name in ("Comedy", "Animated"):
        plays = [s[2] for s in _schedule(name)]
        counts = [plays.count(f) for f in FILMS]
        assert min(counts) >= 1 and max(counts) - min(counts) <= 2, (name, counts)


def test_a_time_blocks_films_are_spaced_but_episodes_are_not_touched(fs42_env):
    import spaced_station42 as hook

    assert hook._is_film(types.SimpleNamespace(tag="Movies"))
    assert hook._is_film(types.SimpleNamespace(tag="Movies_late"))
    assert not hook._is_film(types.SimpleNamespace(tag="The Simpsons"))
    assert not hook._is_film(types.SimpleNamespace(tag="Alternating"))


def test_too_few_films_still_builds(fs42_env):
    """Two channels sharing only two films: every pick clashes sometimes, FS42 falls back, nothing fails."""
    import spaced_station42 as hook
    from fs42.liquid_schedule import LiquidSchedule

    work, media = fs42_env
    _channel(work, media, "Comedy", 6, FILMS[:2])
    _channel(work, media, "Animated", 7, FILMS[:2])
    hook._install(GAP)
    for conf in _stations().values():
        LiquidSchedule(conf).add_week()
    assert _schedule("Comedy") and _schedule("Animated")


def test_schedule_builds_go_through_the_hook(monkeypatch, tmp_path):
    """-w (Build, line-up, upkeep) runs through the hook with the gap; other FS42 commands don't."""
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    from getsome import fs42, paths

    paths.set_thread_schedule(None)
    seen = []

    class FakeProc:
        def __init__(self, cmd, env=None, **kw):
            seen.append((cmd, env))
            self.stdout = iter(())

        def wait(self):
            return 0

    monkeypatch.setattr(fs42.subprocess, "Popen", FakeProc)
    monkeypatch.setattr(fs42, "init", lambda: None)
    fs42.run_station42(["-w", "Comedy"])
    fs42.run_station42(["-r", "Comedy"])
    (w_cmd, w_env), (r_cmd, r_env) = seen
    assert w_cmd[1].endswith("fs42_hook/spaced_station42.py") and w_cmd[2].endswith("station_42.py")
    assert w_cmd[3:] == ["-w", "Comedy"]
    assert w_env["GETSOME_FILM_GAP_MINUTES"] == "180"
    assert r_cmd[1].endswith("station_42.py") and "GETSOME_FILM_GAP_MINUTES" not in r_env
    # the hook's folder holds nothing that could hide FS42's own modules
    assert sorted(p.name for p in (ROOT / "getsome" / "fs42_hook").glob("*.py")) == ["spaced_station42.py"]


# ------------------------------------------------------------------ deleted films

def _built(monkeypatch, films):
    from getsome import channel_writer as cw
    from getsome import model

    cw._gone_cache.clear()
    ch = model.Channel(number=9, name="Films", kind=model.MOVIES, movies=[str(f) for f in films])
    monkeypatch.setattr(cw, "preview_hash", lambda c: "conf")
    ch.built_hash = "conf"
    ch.built_films = cw.films_signature(ch)
    return ch


def test_deleted_film_needs_build_and_a_build_clears_it(tmp_path, monkeypatch):
    from getsome import channel_writer as cw

    lib = tmp_path / "Movies"
    for t in ("Shrek 2 (2004)", "Up (2009)"):
        (lib / t).mkdir(parents=True)
        (lib / t / f"{t}.mkv").write_bytes(b"x")
    films = [lib / "Shrek 2 (2004)" / "Shrek 2 (2004).mkv", lib / "Up (2009)" / "Up (2009).mkv"]
    ch = _built(monkeypatch, films)
    assert not cw.needs_build(ch)
    films[0].unlink()                              # the bad transfer, deleted
    cw._gone_cache.clear()
    assert cw.needs_build(ch)
    assert str(films[0]) in ch.movies              # still on the list: the build skips it
    ch.built_films = cw.films_signature(ch)        # what a build stores
    assert not cw.needs_build(ch)
    films[0].write_bytes(b"x")                     # copied back: on the channel again at the next build
    cw._gone_cache.clear()
    assert cw.needs_build(ch)


def test_deleted_film_folder_counts_too(tmp_path, monkeypatch):
    import shutil

    from getsome import channel_writer as cw

    lib = tmp_path / "Movies"
    (lib / "Shrek 2 (2004)").mkdir(parents=True)
    f = lib / "Shrek 2 (2004)" / "Shrek 2 (2004).mkv"
    f.write_bytes(b"x")
    (lib / "Up.mkv").write_bytes(b"x")
    ch = _built(monkeypatch, [f, lib / "Up.mkv"])
    shutil.rmtree(lib / "Shrek 2 (2004)")
    cw._gone_cache.clear()
    assert cw.needs_build(ch)


def test_unplugged_drive_flags_nothing(tmp_path, monkeypatch):
    from getsome import channel_writer as cw

    drive = tmp_path / "Drive"
    (drive / "Movies" / "Up (2009)").mkdir(parents=True)
    f = drive / "Movies" / "Up (2009)" / "Up (2009).mkv"
    f.write_bytes(b"x")
    ch = _built(monkeypatch, [f])
    monkeypatch.setattr(cw, "_holds_mounts", lambda d: False)
    import shutil

    shutil.rmtree(drive / "Movies")                 # the whole library folder gone: drive not mounted
    cw._gone_cache.clear()
    assert not cw.needs_build(ch)


@pytest.mark.parametrize("path", ["/run/media/arlo/Drive/Shrek 2.mkv", "/media/arlo/Drive/Shrek 2.mkv",
                                  "/mnt/Drive/Shrek 2.mkv"])
def test_films_on_an_unmounted_drive_root_are_not_gone(path):
    from getsome import channel_writer as cw

    cw._gone_cache.clear()
    assert not cw.film_gone(path)

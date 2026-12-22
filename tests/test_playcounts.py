"""Play counts kept through a Build (getsome/playcounts.py). Run: python3 -m pytest tests

Uses FS42's own catalog code (CatalogAPI.set_entries is what `station_42.py -r` writes with, and
update_play_counts is what a schedule build counts plays with) on a throwaway database, so these
tests see the same rows a real Build does. No Qt, no ffmpeg."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "vendor" / "FieldStation42"))

NOW = dt.datetime(2026, 12, 22, 15, 0)
MIDNIGHT = dt.datetime(2026, 12, 22)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    from getsome import paths

    paths.set_thread_schedule(None)
    paths.ensure_dirs()
    work = paths.fs42_work_dir()
    monkeypatch.chdir(work)                 # FS42 opens runtime/fs42_fluid.db relative to its cwd
    media = tmp_path / "media"
    media.mkdir()
    for f in ("Film A.mkv", "Film B.mkv", "Film C.mkv", "Film D.mkv"):
        (media / f).write_bytes(b"x")
    return work, media


def _rescan(station: str, work: Path, media: Path, films: list[str], tag: str = "Movies",
            folder: str | None = None, extra: dict[str, list[str]] | None = None) -> None:
    """What `station_42.py -r` does to the catalog: delete the channel's rows, write fresh ones (count 0)."""
    from fs42.catalog_api import CatalogAPI
    from fs42.catalog_entry import CatalogEntry

    entries = []
    for t, names in {tag: films, **(extra or {})}.items():
        d = work / "catalog" / (folder or station) / t
        d.mkdir(parents=True, exist_ok=True)
        for n in names:
            link = d / f"link {n}"
            if not link.is_symlink():
                os.symlink(media / n, link)
            e = CatalogEntry(str(link.relative_to(work)), 7200.0, t)
            e.realpath = str(media / n)
            entries.append(e)
    CatalogAPI.set_entries({"network_name": station}, entries)


def _counts(station: str) -> dict[tuple[str, str], int]:
    from fs42.catalog_api import CatalogAPI

    return {(e.tag, Path(e.realpath).name): e.count for e in CatalogAPI.get_entries({"network_name": station})}


def _play(station: str, name: str, times: int = 1, tag: str = "Movies") -> None:
    from fs42.catalog_api import CatalogAPI

    entry = next(e for e in CatalogAPI.get_entries({"network_name": station})
                 if e.tag == tag and Path(e.realpath).name == name)
    for _ in range(times):
        CatalogAPI.update_play_counts({"network_name": station}, [entry])


def _blocks_table(con) -> None:
    # FS42's liquid_blocks schema (fs42/liquid_io.py); its module needs ffmpeg-python, so not imported here
    con.execute("""CREATE TABLE IF NOT EXISTS liquid_blocks (
                   id INTEGER PRIMARY KEY AUTOINCREMENT, station TEXT NOT NULL, liquid_type TEXT NOT NULL,
                   start_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP, end_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                   break_strategy TEXT NOT NULL, title TEXT NOT NULL, sequence_key TEXT, break_info TEXT,
                   content_json TEXT NOT NULL, plan_json TEXT NOT NULL)""")


def _schedule(station: str, picks: list[tuple[str, dt.datetime]]) -> None:
    """A schedule with these films at these times, stored and counted the way a schedule build does
    (LiquidIO.put_liquid_blocks: content_json is the catalog row id; update_play_counts)."""
    from fs42.catalog_api import CatalogAPI

    by_name = {Path(e.realpath).name: e for e in CatalogAPI.get_entries({"network_name": station})
               if e.tag == "Movies"}
    con = sqlite3.connect("runtime/fs42_fluid.db")
    _blocks_table(con)
    for n, t in picks:
        con.execute("INSERT INTO liquid_blocks (station, liquid_type, start_time, end_time, break_strategy, "
                    "title, content_json, plan_json) VALUES (?,?,?,?,?,?,?,?)",
                    (station, "LiquidBlock", str(t), str(t + dt.timedelta(hours=2)), "end", n,
                     json.dumps(by_name[n].dbid), "[]"))
    con.commit()
    con.close()
    CatalogAPI.update_play_counts({"network_name": station}, [by_name[n] for n, _t in picks])


def _delete_schedule(station: str) -> None:
    con = sqlite3.connect("runtime/fs42_fluid.db")
    _blocks_table(con)
    con.execute("DELETE FROM liquid_blocks WHERE station = ?", (station,))
    con.commit()
    con.close()


def test_fs42_rescan_really_zeroes_counts(env):
    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv"])
    _play("Flicks", "Film A.mkv", 3)
    assert _counts("Flicks")[("Movies", "Film A.mkv")] == 3
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv"])
    assert set(_counts("Flicks").values()) == {0}       # the reason this module exists


def test_counts_survive_a_rescan_and_new_films_start_at_zero(env):
    from getsome import playcounts

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv", "Film C.mkv"])
    _play("Flicks", "Film A.mkv", 2)
    _play("Flicks", "Film B.mkv", 1)
    saved = playcounts.save("Flicks", since=MIDNIGHT)
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv", "Film C.mkv", "Film D.mkv"])
    assert playcounts.restore("Flicks", saved) == 3
    assert _counts("Flicks") == {("Movies", "Film A.mkv"): 2, ("Movies", "Film B.mkv"): 1,
                                 ("Movies", "Film C.mkv"): 0, ("Movies", "Film D.mkv"): 0}


def test_the_part_of_the_schedule_a_rebuild_replaces_is_not_counted(env):
    from getsome import playcounts

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv", "Film C.mkv"])
    _schedule("Flicks", [("Film A.mkv", MIDNIGHT - dt.timedelta(hours=5)),    # aired yesterday: stays
                         ("Film B.mkv", MIDNIGHT + dt.timedelta(hours=2)),    # today/tomorrow: built again
                         ("Film A.mkv", MIDNIGHT + dt.timedelta(days=1))])
    assert _counts("Flicks")[("Movies", "Film A.mkv")] == 2
    saved = playcounts.save("Flicks", since=MIDNIGHT)
    assert saved[("Movies", str(media / "Film A.mkv"))] == 1
    assert saved[("Movies", str(media / "Film B.mkv"))] == 0


def test_forget_schedule_takes_off_a_schedule_about_to_be_made_again(env):
    from getsome import playcounts

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv"])
    _play("Flicks", "Film A.mkv", 4)                                  # plays from before today
    _schedule("Flicks", [("Film B.mkv", MIDNIGHT + dt.timedelta(hours=1))])
    playcounts.forget_schedule("Flicks", since=MIDNIGHT)
    assert _counts("Flicks") == {("Movies", "Film A.mkv"): 4, ("Movies", "Film B.mkv"): 0}


def test_renamed_channel_and_links_still_match_by_real_file(env):
    from getsome import playcounts

    work, media = env
    _rescan("Old Name", work, media, ["Film A.mkv"], folder="old-name")
    _play("Old Name", "Film A.mkv", 5)
    saved = playcounts.save("Old Name", since=MIDNIGHT)
    _rescan("New Name", work, media, ["Film A.mkv"], folder="new-name")
    playcounts.restore("New Name", saved)
    assert _counts("New Name") == {("Movies", "Film A.mkv"): 5}


def test_each_pool_keeps_its_own_count(env):
    """A film in the channel's films and in a time block's films is two pools, as in FS42."""
    from getsome import playcounts

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv"], extra={"Movies_late": ["Film A.mkv"]})
    _play("Flicks", "Film A.mkv", 1, tag="Movies")
    _play("Flicks", "Film A.mkv", 3, tag="Movies_late")
    saved = playcounts.save("Flicks", since=MIDNIGHT)
    _rescan("Flicks", work, media, ["Film A.mkv"], extra={"Movies_late": ["Film A.mkv"]})
    playcounts.restore("Flicks", saved)
    assert _counts("Flicks") == {("Movies", "Film A.mkv"): 1, ("Movies_late", "Film A.mkv"): 3}


def test_no_database_yet_is_fine(env):
    from getsome import playcounts

    assert playcounts.save("Nothing") == {}
    assert playcounts.restore("Nothing", {("Movies", "/x"): 2}) == 0


def _fake_station42(work: Path, media: Path, films: list[str], log: list):
    def run(args, on_line=None):
        log.append(args[0])
        if args[0] == "-r":
            _rescan("Flicks", work, media, films)
        elif args[0] == "-w":
            _schedule("Flicks", [("Film C.mkv", MIDNIGHT + dt.timedelta(hours=3))])
        elif args[0] == "-x":
            _delete_schedule("Flicks")
        return 0
    return run


def test_build_keeps_counts(env, monkeypatch):
    """A channel Build (builder.build_channel) with FS42's steps faked: the rescan zeroes, we restore."""
    from getsome import builder, channel_writer as cw, fs42, model

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film B.mkv", "Film C.mkv"])
    _play("Flicks", "Film A.mkv", 2)
    _schedule("Flicks", [("Film B.mkv", MIDNIGHT + dt.timedelta(hours=1))])   # old schedule: rebuilt
    steps: list[str] = []
    monkeypatch.setattr(fs42, "run_station42", _fake_station42(work, media, ["Film A.mkv", "Film B.mkv",
                                                                             "Film C.mkv", "Film D.mkv"], steps))
    monkeypatch.setattr(cw, "write_conf", lambda ch, log=None, alt=None: "hash")
    monkeypatch.setattr(builder, "_check_lengths", lambda ch, log, step: False)
    monkeypatch.setattr(builder, "_sequence_hours", lambda name: {})
    monkeypatch.setattr(builder.playcounts, "rebuild_start", lambda now=None: MIDNIGHT)
    ch = model.Channel(number=40, name="Flicks", kind=model.MOVIES, movies=[str(media / "Film A.mkv")])
    ch.built_hash, ch.built_name = "old", "Flicks"
    builder.build_channel(ch, log=lambda s: None)
    assert steps == ["-r", "-x", "-a", "-w"]
    # A kept its 2; B's play was in the replaced part; C got the new schedule's play; D is new
    assert _counts("Flicks") == {("Movies", "Film A.mkv"): 2, ("Movies", "Film B.mkv"): 0,
                                 ("Movies", "Film C.mkv"): 1, ("Movies", "Film D.mkv"): 0}


def test_rebuild_all_keeps_counts(env, monkeypatch):
    from getsome import fs42

    work, media = env
    _rescan("Flicks", work, media, ["Film A.mkv", "Film C.mkv"])
    _play("Flicks", "Film A.mkv", 3)
    steps: list[str] = []
    monkeypatch.setattr(fs42, "run_station42", _fake_station42(work, media, ["Film A.mkv", "Film C.mkv"], steps))
    assert fs42.rebuild_all(names=["Flicks"]) == 0
    assert _counts("Flicks")[("Movies", "Film A.mkv")] == 3

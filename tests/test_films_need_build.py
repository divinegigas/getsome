"""Adding or removing films marks a channel "needs build" (channel_writer.needs_build).
Run: python3 -m pytest tests

The FS42 conf only names the film link folders, so the conf hash alone missed film changes."""

from __future__ import annotations

import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from getsome import channel_writer as cw  # noqa: E402
from getsome import model  # noqa: E402


def _built(monkeypatch, films):
    ch = model.Channel(number=9, name="Films", kind=model.MOVIES, movies=list(films))
    monkeypatch.setattr(cw, "preview_hash", lambda c: "conf")
    ch.built_hash = "conf"
    ch.built_films = cw.films_signature(ch)
    return ch


def test_unchanged_films_need_no_build(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv", "/m/B.mkv"])
    assert not cw.needs_build(ch)
    ch.movies = ["/m/B.mkv", "/m/A.mkv"]            # order doesn't matter
    assert not cw.needs_build(ch)


def test_added_film_needs_build(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv"])
    ch.movies.append("/m/New.mkv")
    assert cw.needs_build(ch)


def test_removed_film_needs_build(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv", "/m/B.mkv"])
    ch.movies.remove("/m/B.mkv")
    assert cw.needs_build(ch)


def test_film_added_to_a_time_block_needs_build(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv"])
    ch.blocks.append(model.Block(id="late", movies=["/m/Late.mkv"]))
    assert cw.needs_build(ch)


def test_channels_built_before_this_update_start_tracking(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv"])
    ch.built_films = None
    assert not cw.needs_build(ch)                  # today's list is taken as the built one
    ch.movies.append("/m/New.mkv")
    assert cw.needs_build(ch)                      # and the next film added is caught


def test_conf_change_still_needs_build(monkeypatch):
    ch = _built(monkeypatch, ["/m/A.mkv"])
    monkeypatch.setattr(cw, "preview_hash", lambda c: "other")
    assert cw.needs_build(ch)


def test_built_films_survives_save_and_load():
    ch = model.Channel(number=9, name="Films", kind=model.MOVIES, movies=["/m/A.mkv"], built_films="abc")
    again = model.Channel.from_dict(json.loads(json.dumps(asdict(ch))))
    assert again.built_films == "abc"
    old = asdict(ch)
    del old["built_films"]
    assert model.Channel.from_dict(old).built_films is None

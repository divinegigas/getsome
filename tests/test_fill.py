"""Commercials for long waits on timed channels without breaks (getsome/fill.py). No Qt or FS42 needed.
Run: python3 -m pytest tests"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from getsome import fill, model  # noqa: E402

T0 = dt.datetime(2026, 12, 21, 20, 22, 0)
POOL = [["/x/ads/ch/card_promo_a.mp4", 20], ["/x/ads/ch/card_fact_001.mp4", 15], ["/x/ads/ch/ad_03.mp4", 30],
        ["/x/ads/ch/ad_06.mp4", 15], ["/x/ads/ch/id_1.mp4", 5], ["/x/ads/ch/id_3.mp4", 10],
        ["/x/ads/ch/id_4.mp4", 2]]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    from getsome import paths

    paths.set_thread_schedule(None)
    (tmp_path / "data" / "fs42" / "runtime" / "ads").mkdir(parents=True)
    return tmp_path


def _gap(seconds):
    return T0, T0 + dt.timedelta(seconds=seconds)


def test_short_wait_keeps_the_intermission():
    assert fill.plan(*_gap(65), POOL, 1) == []          # 65 s or less: no commercials (owner's number)
    assert fill.plan(*_gap(30), POOL, 1) == []
    assert fill.plan(*_gap(66), POOL, 1) != []
    assert fill.plan(*_gap(600), [], 1) == []           # no pool: nothing to play


@pytest.mark.parametrize("wait", [66, 90, 187, 431, 1500, 3540])
def test_plan_fills_the_wait_and_ends_on_time(wait):
    start, end = _gap(wait)
    slots = fill.plan(start, end, POOL, 42)
    assert slots
    assert slots[0].start == start
    for a, b in zip(slots, slots[1:]):
        assert a.end == b.start                           # back to back
        assert a.path != b.path                           # never the same clip twice in a row
    tail = (end - slots[-1].end).total_seconds()
    assert fill.TAIL <= tail < fill.TAIL + 2              # the countdown screen's last seconds, little dead air


def test_plan_is_the_same_every_time_and_varies_by_gap():
    a = fill.plan(*_gap(900), POOL, 7)
    assert a == fill.plan(*_gap(900), POOL, 7)            # tuning away and back lands on the same commercial
    assert [s.path for s in a] != [s.path for s in fill.plan(*_gap(900), POOL, 8)]


def test_ids_only_fill_short_spaces():
    slots = fill.plan(*_gap(1800), POOL, 3)
    main = [s for s in slots[:-3] if "/id_" not in s.path]
    assert len(main) >= len(slots) - 6                    # mostly cards and ads; IDs top up the end
    # every main clip plays before one repeats
    first = [s.path for s in slots if "/id_" not in s.path][:4]
    assert len(set(first)) == 4


def test_qualifies():
    tv_timed = model.Channel(6, "A", start_mode=model.HOUR)
    assert fill.qualifies(tv_timed)
    assert fill.qualifies(model.Channel(7, "B", start_mode=model.HALF_HOUR))
    assert not fill.qualifies(model.Channel(8, "C"))                     # back to back
    assert not fill.qualifies(model.Channel(9, "D", start_mode=model.HOUR, commercials=True))   # FS42 fills it
    movies = model.Channel(10, "E", kind=model.MOVIES, start_mode=model.HALF_HOUR, commercials=True)
    assert fill.qualifies(movies)                         # movie channels never have breaks of their own


def test_manifest_lengths_and_pool(env, tmp_path):
    from getsome import ads, channel_writer as cw

    src = ads.ads_dir()
    for name in ("ad_01.mp4", "id_3.mp4", "card_rock_20_2.mp4", "card_jrpg_15_1.mp4"):
        (src / name).write_bytes(b"x")
    own = tmp_path / "own.mp4"
    own.write_bytes(b"x")
    pool = ads.channel_dir(cw.slug("Movie Time"))
    pool.mkdir(parents=True)
    (pool / "ad_01.mp4").symlink_to(src / "ad_01.mp4")
    (pool / "id_3.mp4").symlink_to(src / "id_3.mp4")
    (pool / "card_promo_x.mp4").symlink_to(src / "card_rock_20_2.mp4")
    (pool / "card_fact_001.mp4").symlink_to(src / "card_jrpg_15_1.mp4")
    (pool / "own_001.mp4").symlink_to(own)
    (pool / "cards.json").write_text("{}")
    key = f"{own.resolve()}|{own.stat().st_mtime_ns}"
    fill.write_manifest(pool, {"clips": [{"name": "own_001.mp4", "seconds": 12.5, "key": key}]})
    got = {c["name"]: c["seconds"] for c in json.loads((pool / "fill.json").read_text())["clips"]}
    assert got == {"ad_01.mp4": ads.ADS[0].seconds, "id_3.mp4": ads.IDS[2], "card_promo_x.mp4": 20,
                   "card_fact_001.mp4": 15, "own_001.mp4": 12.5}
    assert sorted(Path(p).name for p, _s in fill.pool("Movie Time")) == sorted(got)
    assert all(Path(p).parent == pool for p, _s in fill.pool("Movie Time"))
    fill.remove_manifest(pool)
    assert fill.pool("Movie Time") == []                  # not a channel in channels.json


def test_built_before_this_update_uses_generated_ads(env):
    from getsome import ads

    for name in ("ad_01.mp4", "id_1.mp4"):
        (ads.ads_dir() / name).write_bytes(b"x")
    model.save([model.Channel(6, "Late Show", start_mode=model.HOUR, shows=[model.ShowRef("/s")])])
    got = fill.pool("Late Show")
    assert sorted(Path(p).name for p, _s in got) == ["ad_01.mp4", "id_1.mp4"]


def test_fill_channels_need_one_build(env, monkeypatch):
    from getsome import channel_writer as cw

    conf = {"network_name": "A", "x": 1}
    timed = model.Channel(6, "A", start_mode=model.HOUR)
    plain = model.Channel(6, "A")
    assert cw.channel_hash(timed, conf) != cw.conf_hash(conf)        # depends on the pool too
    assert cw.channel_hash(plain, conf) == cw.conf_hash(conf)        # back-to-back channels: unchanged
    before = cw.channel_hash(timed, conf)
    monkeypatch.setattr(fill, "FILL_VERSION", "test")
    assert cw.channel_hash(timed, conf) != before


def test_at_finds_the_commercial_on_now_and_the_tail():
    start, end = _gap(600)
    slots = fill.plan(start, end, POOL, 5)
    second = slots[1]
    got, pos = fill.at(slots, second.start + dt.timedelta(seconds=3))
    assert got == second and pos == pytest.approx(3)
    # a clip with less than 0.3 s left counts as over: the next one is loaded instead of a sliver
    got, pos = fill.at(slots, second.end - dt.timedelta(seconds=0.1))
    assert got == slots[2] and pos == 0
    # the last seconds are the intermission's tail
    assert fill.at(slots, end - dt.timedelta(seconds=3)) == (None, 0.0)
    assert fill.at(slots, slots[-1].end) == (None, 0.0)
    assert fill.at([], start) == (None, 0.0)


def test_preview_and_tv_mode_agree():
    """The guide preview and TV mode each make the plan from the same gap and pool (seeded by the gap's
    start and the channel number), so at any moment they pick the same commercial at the same point."""
    start, end = _gap(1234)
    seed = int(start.timestamp()) + 53
    for k in range(0, 1234, 7):
        when = start + dt.timedelta(seconds=k)
        tv = fill.at(fill.plan(start, end, POOL, seed), when)
        guide = fill.at(fill.plan(start, end, [list(c) for c in POOL], seed), when)
        assert tv == guide

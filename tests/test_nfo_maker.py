"""Episode info maker (getsome/nfo_maker.py, getsome/episode_lookup.py, gui/nfo_maker_dialog.py): numbers
from file names, rip-order numbering, the .nfo files it writes and how this app reads them back, Undo, and
the rule that nothing goes online without the owner's Yes on the confirm box. Shows here are invented.
Run: python3 -m pytest tests"""

from __future__ import annotations

import io
import json
import os
import socket
import sys
import time
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from getsome import episode_lookup, media_index, nfo_maker  # noqa: E402

SHOW = "Grimoire Knights"


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path


@pytest.fixture()
def no_network(monkeypatch):
    calls = []

    def boom(*a, **k):
        calls.append(a)
        raise AssertionError(f"went online: {a!r}")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    return calls


# ------------------------------------------------------------------ numbers from names

@pytest.mark.parametrize("stem,expect", [
    (f"{SHOW} - 061 - The Bell Tower", (61, None, None, False)),
    (f"{SHOW} S01E061", (61, None, None, False)),
    (f"{SHOW} - S01E07 - Night March", (7, None, None, False)),
    (f"{SHOW} - S02E05 - Night March", (None, 2, 5, False)),
    (f"[Group] {SHOW} - 12 [1080p][ABCD1234]", (12, None, None, False)),
    (f"{SHOW} (2017) - 101 - A Title", (101, None, None, False)),
    ("Episode 7", (7, None, None, False)),
    (f"{SHOW} Ep.15 720p x264", (15, None, None, False)),
    ("061", (61, None, None, False)),
    ("061 - Opening Night", (61, None, None, False)),
    (f"{SHOW} S00E01", (None, 0, 1, True)),
    (f"{SHOW} OVA 1", (1, None, None, True)),
    (f"{SHOW} 1080p x265 10bit", (None, None, None, False)),
])
def test_numbers_from_names(stem, expect):
    assert nfo_maker.number_from_name(stem, SHOW) == expect


def test_digits_in_the_show_name_are_not_the_episode():
    assert nfo_maker.number_from_name("Mobile Suit 00 - 012", "Mobile Suit 00")[0] == 12
    assert nfo_maker.number_from_name("Mobile Suit 00 012", "Mobile Suit 00")[0] == 12


# ------------------------------------------------------------------ a messed-up show folder

def _video(p: Path, t: float) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"video " + p.name.encode())
    os.utime(p, (t, t))
    return p


@pytest.fixture()
def messy(tmp_path):
    """10 episodes ripped in order 1-10. A tagger renamed 6-8 to season 2 names; 9-10 kept their numbers."""
    show = tmp_path / "lib" / f"{SHOW} (2017)"
    t0 = 1_700_000_000
    vids = []
    for n in range(1, 6):
        vids.append(_video(show / "Season 1" / f"{SHOW} - S01E{n:03d} - Old {n}.mkv", t0 + n * 60))
    for i, n in enumerate(range(6, 9), 1):
        vids.append(_video(show / "Season 2" / f"{SHOW} - S02E{i:02d} - Wrong {i}.mkv", t0 + n * 60))
    for n in (9, 10):
        vids.append(_video(show / f"{SHOW} - {n:03d}.mkv", t0 + n * 60))
    _video(show / "Extras" / "Making of.mkv", t0)
    _video(show / f"{SHOW} - 003-trailer.mkv", t0)
    (show / "Season 2" / f"{SHOW} - S02E01 - Wrong 1.nfo").write_text(
        "<episodedetails><title>Wrong 1</title><season>2</season><episode>1</episode></episodedetails>")
    (show / "tvshow.nfo").write_text(f"<tvshow><title>{SHOW}</title></tvshow>")
    return show, vids


def test_scan_skips_extras_and_reads_existing_nfo(messy):
    show, vids = messy
    files = nfo_maker.scan_folder(show, nfo_maker.show_name(show))
    assert nfo_maker.show_name(show) == SHOW
    assert len(files) == 10
    wrong = [f for f in files if f.nfo_now]
    assert len(wrong) == 1 and wrong[0].nfo_now["title"] == "Wrong 1" and wrong[0].nfo_now["season"] == "2"
    names = nfo_maker.number(files, "names")
    assert sorted(n for n in names.values() if n) == list(range(1, 11))
    season_style = [f for f in files if f.name_season == 2]       # counted on after season 1's last (5)
    assert sorted(names[f.path] for f in season_style) == [6, 7, 8]


def test_rip_order_recovers_the_absolute_numbers(messy):
    show, vids = messy
    files = nfo_maker.scan_folder(show, SHOW)
    nums = nfo_maker.number(files, "dates")
    assert [nums[v] for v in vids] == list(range(1, 11))
    nums = nfo_maker.number(files, "dates", first=101)
    assert nums[vids[0]] == 101 and nums[vids[-1]] == 110
    assert not nfo_maker.duplicates(nums)


def test_folder_order_and_duplicates(messy):
    show, _ = messy
    files = nfo_maker.scan_folder(show, SHOW)
    nums = nfo_maker.number(files, "folder")
    assert sorted(nums.values()) == list(range(1, 11))
    nums[files[0].path] = 5
    assert nfo_maker.duplicates(nums) == {5}


# ------------------------------------------------------------------ writing, reading back, undo

def _eps(n: int) -> list[dict]:
    return [{"number": i, "title": f"Chapter {i} & more", "aired": f"2017-10-{i:02d}", "plot": "A <plot>.",
             "source": "tvmaze", "source_id": 1000 + i} for i in range(1, n + 1)]


def test_written_nfo_is_read_by_the_app(messy):
    show, vids = messy
    xml = nfo_maker.episode_xml(_eps(10)[6], 7, SHOW)
    assert "&amp;" in xml and "&lt;plot&gt;" in xml and "<season>1</season>" in xml and "<episode>7</episode>" in xml
    nfo = vids[6].with_suffix(".nfo")
    nfo.write_text(xml)
    ep = media_index._episode_info(vids[6])
    assert (ep.season, ep.episode, ep.title) == (1, 7, "Chapter 7 & more")
    show_xml = nfo_maker.tvshow_xml({"title": SHOW, "plot": "P", "premiered": "2017-10-03", "genres": ["Action"],
                                     "source": "tvmaze", "id": 5})
    assert "<genre>Action</genre>" in show_xml and '<uniqueid type="tvmaze" default="true">5</uniqueid>' in show_xml


def test_write_then_undo_puts_everything_back(env, messy):
    show, vids = messy
    before = {v: (v.read_bytes(), v.stat().st_mtime) for v in vids}
    old_nfo = vids[5].with_suffix(".nfo")
    old_text = old_nfo.read_text()
    files = nfo_maker.scan_folder(show, SHOW)
    nums = nfo_maker.number(files, "dates")
    eps = nfo_maker.by_number(_eps(10))
    plan = [(f.path.with_suffix(".nfo"), nfo_maker.episode_xml(eps[nums[f.path]], nums[f.path], SHOW)) for f in files]
    res = nfo_maker.write(show, plan)
    assert res == {"written": 10, "replaced": 1, "errors": []}
    assert all(v.read_bytes() == b and v.stat().st_mtime == t for v, (b, t) in before.items())   # videos untouched
    order = media_index.scan_show(show).episodes
    assert [e.path for e in order] == vids and [e.episode for e in order] == list(range(1, 11))
    assert not list(show.rglob(".*.part"))

    # someone edits one file afterwards: undo leaves that one alone
    changed = vids[0].with_suffix(".nfo")
    changed.write_text("<episodedetails><title>hand made</title></episodedetails>")
    runs = nfo_maker.runs()
    assert len(runs) == 1 and runs[0]["count"] == 10
    u = nfo_maker.undo(runs[0]["dir"])
    assert u["restored"] == 1 and u["removed"] == 8 and u["skipped"] == [str(changed)] and not u["errors"]
    assert old_nfo.read_text() == old_text
    assert changed.read_text().endswith("hand made</title></episodedetails>")
    assert not vids[9].with_suffix(".nfo").exists()
    assert nfo_maker.runs() == []                   # an undone write isn't offered again
    assert all(v.read_bytes() == b for v, (b, _t) in before.items())


def test_write_refuses_anything_but_nfo(env, messy):
    show, vids = messy
    res = nfo_maker.write(show, [(vids[0], "<x/>")])
    assert res["written"] == 0 and res["errors"] and vids[0].read_bytes().startswith(b"video ")


# ------------------------------------------------------------------ the lookup: never online without the Yes

def test_no_lookup_without_a_permission(env, no_network):
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search("", "tvmaze", SHOW)
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search("made-up", "tvmaze", SHOW)
    t = episode_lookup.grant("tvmaze", "search")
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.episodes(t, "tvmaze", [1])          # a search permission isn't an episode-list one
    t = episode_lookup.grant("mal", "search")
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search(t, "tvmaze", SHOW)            # nor for the other site
    assert no_network == []


def test_permission_runs_out_and_setting_off(env, no_network, monkeypatch):
    t = episode_lookup.grant("tvmaze", "search")
    real = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: real + episode_lookup.GRANT_SECONDS + 5)
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search(t, "tvmaze", SHOW)
    monkeypatch.undo()
    from getsome import settings
    s = settings.load()
    s["nfo_lookup"] = False
    settings.save(s)
    assert not episode_lookup.lookup_allowed()
    t = episode_lookup.grant("tvmaze", "search")
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search(t, "tvmaze", SHOW)
    assert no_network == []


class _Resp(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(json.dumps(data).encode())
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_site(monkeypatch, answers: dict, redirect: str | None = None):
    asked = []

    def urlopen(req, timeout=None):
        url = req.full_url
        asked.append(url)
        for k, v in answers.items():
            if k in url:
                return _Resp(v, redirect or url)
        raise AssertionError(f"unexpected {url}")
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(episode_lookup.time, "sleep", lambda s: None)
    return asked


def test_a_permission_works_once_and_only_on_the_named_site(env, monkeypatch):
    asked = _fake_site(monkeypatch, {"/search/shows": [{"score": 1, "show": {"id": 5, "name": SHOW,
                                                                              "premiered": "2017-10-03"}}]})
    t = episode_lookup.grant("tvmaze", "search")
    res = episode_lookup.search(t, "tvmaze", SHOW)
    assert res[0]["id"] == 5 and res[0]["year"] == 2017
    assert all(u.startswith("https://api.tvmaze.com/") for u in asked)
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search(t, "tvmaze", SHOW)            # used up
    assert len(asked) == 1
    log = (env / "data" / "logs" / "episode_lookup.log").read_text()
    assert "api.tvmaze.com" in log and "1 found" in log and "stopped" in log
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup._get_json("https://elsewhere.example/x", "api.tvmaze.com")
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup._get_json("http://api.tvmaze.com/x", "api.tvmaze.com")


def test_a_redirect_to_another_site_is_refused(env, monkeypatch):
    _fake_site(monkeypatch, {"/search/shows": []}, redirect="https://elsewhere.example/x")
    t = episode_lookup.grant("tvmaze", "search")
    with pytest.raises(episode_lookup.NotAllowed):
        episode_lookup.search(t, "tvmaze", SHOW)


def test_tvmaze_episodes_in_absolute_order(env, monkeypatch):
    eps = [{"id": 30 + i, "name": f"E{i}", "season": 2 if i > 3 else 1, "number": i - 3 if i > 3 else i,
            "airdate": f"2018-01-{i:02d}", "summary": "<p>Plot &amp; more</p>", "type": "regular"} for i in range(1, 6)]
    eps.insert(2, {"id": 99, "name": "Special", "season": 1, "number": None, "type": "significant_special"})
    _fake_site(monkeypatch, {"/shows/5/episodes": list(reversed(eps))})
    t = episode_lookup.grant("tvmaze", "episodes")
    out = episode_lookup.episodes(t, "tvmaze", [5])
    assert [e["title"] for e in out] == ["E1", "E2", "E3", "E4", "E5"]
    assert [e["number"] for e in out] == [1, 2, 3, 4, 5]
    assert out[0]["plot"] == "Plot & more" and out[3]["guide"] == "S02E01"


def test_myanimelist_parts_are_joined_and_paged(env, monkeypatch):
    def page(ids, more):
        return {"pagination": {"has_next_page": more},
                "data": [{"mal_id": i, "title": f"T{i}", "aired": "2019-01-01T00:00:00+00:00", "filler": i == 2}
                         for i in ids]}
    asked = _fake_site(monkeypatch, {"/anime/10/episodes?page=1": page([1, 2], True),
                                     "/anime/10/episodes?page=2": page([3], False),
                                     "/anime/20/episodes?page=1": page([1, 2], False)})
    t = episode_lookup.grant("mal", "episodes")
    out = episode_lookup.episodes(t, "mal", [10, 20])
    assert [e["number"] for e in out] == [1, 2, 3, 4, 5]
    assert [e["title"] for e in out] == ["T1", "T2", "T3", "T1", "T2"] and out[1]["filler"]
    assert [e["part"] for e in out] == [1, 1, 1, 2, 2] and out[0]["aired"] == "2019-01-01"
    assert all(u.startswith("https://api.jikan.moe/") for u in asked)


# ------------------------------------------------------------------ the window

@pytest.fixture()
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_window_saying_no_never_goes_online(env, qapp, messy, no_network, monkeypatch):
    from getsome.gui import nfo_maker_dialog as d

    show, _ = messy
    granted = []
    monkeypatch.setattr(episode_lookup, "grant", lambda *a: granted.append(a) or "t")
    monkeypatch.setattr(d, "ask_to_go_online", lambda *a: False)
    dlg = d.NfoMakerDialog(folder=str(show))
    dlg._search()
    assert granted == [] and no_network == []


def test_window_numbers_matches_and_writes(env, qapp, messy, monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QMessageBox

    from getsome.gui import nfo_maker_dialog as d

    show, vids = messy
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    dlg = d.NfoMakerDialog(folder=str(show))
    assert dlg.name.text() == SHOW and dlg.table.rowCount() == 10
    dlg.mode.setCurrentIndex(nfo_maker.MODES.index("dates"))
    dlg.episodes, dlg.picked = _eps(10), [{"title": SHOW, "id": 5, "source": "tvmaze"}]
    dlg._refresh()
    ticked = [r for r in range(10) if dlg.table.item(r, d.COL_TICK).checkState() == Qt.Checked]
    assert len(ticked) == 10 and dlg.write_b.isEnabled()
    # typing a number that's already used unticks both until it's fixed
    own = dlg.table.item(0, d.COL_NUM).text()
    dlg.table.item(0, d.COL_NUM).setText("2")
    assert sum(dlg.table.item(r, d.COL_TICK).checkState() == Qt.Checked for r in range(10)) == 8
    dlg.table.item(0, d.COL_NUM).setText(own)
    dlg._write()
    order = media_index.scan_show(show).episodes
    assert [e.path for e in order] == vids and order[6].title == "Chapter 7 & more"
    assert not (show / "tvshow.nfo").read_text().count("uniqueid")      # its own tvshow.nfo is kept
    assert len(nfo_maker.runs()) == 1


def test_season_style_names_past_season_1_count_on(tmp_path):
    show = tmp_path / "Black Clover"
    for s, n in ((1, 3), (2, 2), (3, 2)):
        d = show / f"Season {s}"
        d.mkdir(parents=True)
        for e in range(1, n + 1):
            (d / f"Black Clover - S{s:02d}E{e:02d}.mkv").write_bytes(b"x")
    (show / "Season 3" / "Black Clover - S00E01 - OVA.mkv").write_bytes(b"x")
    files = nfo_maker.scan_folder(show, "Black Clover")
    nums = nfo_maker.number(files, "names")
    got = sorted(n for n in nums.values() if n is not None)
    assert got == [1, 2, 3, 4, 5, 6, 7]
    s3e2 = next(f.path for f in files if "S03E02" in f.rel)
    assert nums[s3e2] == 7


def test_a_missing_season_stops_the_counting(tmp_path):
    show = tmp_path / "Show"
    for s in (1, 3):
        d = show / f"Season {s}"
        d.mkdir(parents=True)
        (d / f"Show - S{s:02d}E01.mkv").write_bytes(b"x")
    nums = nfo_maker.number(nfo_maker.scan_folder(show, "Show"), "names")
    assert sorted(v for v in nums.values() if v is not None) == [1]


def test_rename_to_straight_through_names_and_undo(env, tmp_path):
    show = tmp_path / "Black Clover"
    show.mkdir()
    names = ["Black Clover - S01E01.mkv", "Black Clover - S01E02.mkv", "Black Clover - S02E01.mkv"]
    for n in names:
        (show / n).write_bytes(n.encode())
    (show / "Black Clover - S02E01.nfo").write_text("<episodedetails/>")
    (show / "Black Clover - S02E01.en.srt").write_text("1")
    files = nfo_maker.scan_folder(show, "Black Clover")
    nums = nfo_maker.number(files, "names")
    plan = nfo_maker.rename_plan(files, nums, "Black Clover")
    assert nfo_maker.rename_problems(plan) == []
    res = nfo_maker.rename(show, plan)
    assert res["renamed"] == 3 and not res["errors"]      # S01E01, S01E02 already fit
    got = sorted(p.name for p in show.iterdir())
    assert got == ["Black Clover - S01E01.mkv", "Black Clover - S01E02.mkv", "Black Clover - S01E03.en.srt",
                   "Black Clover - S01E03.mkv", "Black Clover - S01E03.nfo"]
    assert (show / "Black Clover - S01E03.mkv").read_bytes() == b"Black Clover - S02E01.mkv"
    run = nfo_maker.rename_runs()[0]
    back = nfo_maker.rename_undo(run["dir"])
    assert back["restored"] == 3
    assert sorted(p.name for p in show.iterdir()) == sorted(names + ["Black Clover - S02E01.nfo",
                                                                     "Black Clover - S02E01.en.srt"])


def test_rename_swaps_and_refuses_a_taken_name(env, tmp_path):
    show = tmp_path / "Show"
    show.mkdir()
    a, b = show / "Show - S01E01.mkv", show / "Show - S01E02.mkv"
    a.write_bytes(b"a")
    b.write_bytes(b"b")
    files = nfo_maker.scan_folder(show, "Show")
    nums = {a: 2, b: 1}
    res = nfo_maker.rename(show, nfo_maker.rename_plan(files, nums, "Show"))
    assert res["renamed"] == 2 and a.read_bytes() == b"b" and b.read_bytes() == b"a"
    c = show / "Show - x.mkv"
    c.write_bytes(b"c")
    (show / "Show - 003.nfo").write_text("other")
    files = nfo_maker.scan_folder(show, "Show")
    plan = [(c, show / "Show - S01E02.mkv")]
    assert nfo_maker.rename_problems(plan)
    assert nfo_maker.rename(show, plan)["renamed"] == 0 and c.exists()


def test_rename_styles_and_widths(tmp_path):
    assert nfo_maker.rename_stem("BC", 7, 3, "sxe") == "BC - S01E007"
    assert nfo_maker.rename_stem("BC", 7, 1, "sxe") == "BC - S01E07"
    assert nfo_maker.rename_stem("BC", 7, 1, "plain") == "BC - 007"
    assert nfo_maker.rename_stem("BC", 101, 3, "e") == "BC - E101"
    for stem, n in (("BC - S01E101", 101), ("BC - E101", 101), ("BC - S01E07", 7)):
        assert nfo_maker.number_from_name(stem, "BC")[0] == n

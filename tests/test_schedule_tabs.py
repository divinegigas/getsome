"""The setup window's special-channel rows on the Current and Future tabs (getsome/gui/schedule_tabs.py).
Needs PySide6 (skipped without it). Run: QT_QPA_PLATFORM=offscreen python3 -m pytest tests"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("PySide6")


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("GETSOME_SCHEDULE", raising=False)
    from getsome import paths

    paths.set_thread_schedule(None)
    (tmp_path / "data" / "fs42" / "runtime").mkdir(parents=True)
    return tmp_path


def _rows(which):
    from getsome.gui.schedule_tabs import specials_for

    return {sp.name: sp for sp in specials_for(which)}


def test_future_lists_every_built_in_channel(env):
    from getsome import paths, schedules

    schedules.make_blank_future()
    cur, fut = _rows(paths.CURRENT), _rows(paths.FUTURE)
    assert set(fut) == set(cur)                      # the same line-up on both tabs (owner, 21 Dec)
    for name in ("TV guide", "Music", "Audiobooks", "VacuumTube", "Steam", "RetroDECK"):
        assert fut[name].read_only and not cur[name].read_only
        assert fut[name].number == cur[name].number
        assert "same on every schedule" in fut[name].subtitle
    for name in ("On Demand", "Live channels"):
        assert not fut[name].read_only               # these belong to the schedule: editable on Future


def test_read_only_rows_are_never_saved_from_future(env):
    from PySide6.QtWidgets import QApplication

    from getsome import paths, schedules, settings
    from getsome.gui.schedule_tabs import SpecialPanel

    app = QApplication.instance() or QApplication([])
    schedules.make_blank_future()
    before = settings.load()
    panel = SpecialPanel()
    steam = _rows(paths.FUTURE)["Steam"]
    panel.load(paths.FUTURE, steam)
    assert not panel.save_btn.isVisibleTo(panel) and panel.current_btn.isVisibleTo(panel)
    assert not panel._dlg._sections["steam"].isEnabled()
    panel._dlg.steam_ch.setValue(55)
    panel._save()
    panel._store({"steam_channel": 55})
    assert settings.load()["steam_channel"] == before["steam_channel"]
    assert "steam_channel" not in schedules.specials(paths.FUTURE)
    # an editable one still saves to the Future schedule only
    od = _rows(paths.FUTURE)["On Demand"]
    panel.load(paths.FUTURE, od)
    panel._dlg.ondemand.setValue(44)
    panel._save()
    assert schedules.specials(paths.FUTURE)["ondemand_channel"] == 44
    assert settings.load()["ondemand_channel"] == before["ondemand_channel"]
    app.processEvents()


def test_export_leaves_box_and_built_in_settings_alone(env):
    from getsome import paths, schedules, settings

    s = settings.load()
    s.update(steam_channel=97, retrodeck_channel=98, vacuumtube_channel=1, guide_channel=5, music_channel=3)
    settings.save(s)
    schedules.make_blank_future()
    s = settings.load()
    s.update(steam_channel=0, guide_channel=7)         # changed on Current after Future was made
    settings.save(s)
    schedules.export_future()
    s = settings.load()
    assert (s["steam_channel"], s["guide_channel"], s["retrodeck_channel"]) == (0, 7, 98)

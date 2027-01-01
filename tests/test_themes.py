"""Themes (owner, 31 Dec: "a theme menu ... 4 or 5 themes", swappable on the guide or in Settings): brand.THEMES,
the pick in settings, the guide menu's THEME row. Needs PySide6.
Run: QT_QPA_PLATFORM=offscreen python3 -m pytest tests"""

from __future__ import annotations

import colorsys
import importlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.delenv("GETSOME_THEME", raising=False)
    monkeypatch.delenv("GETSOME_EDITION", raising=False)
    (tmp_path / "config" / "getsome").mkdir(parents=True)
    return tmp_path


def _brand():
    from getsome import brand

    return brand


def _v(rgb) -> float:
    return colorsys.rgb_to_hsv(*(c / 255 for c in rgb))[2]


def test_the_themes_asked_for_are_there():
    brand = _brand()
    names = [brand.THEMES[t].name for t in brand.ORDER]
    assert names[0] == "Neon Cable"                      # today's look, first and the default
    for wanted in ("Code Rain", "Deep Space", "Blood Moon", "ArloTV", "Gold Club", "Toxic"):
        assert wanted in names
    assert brand.THEMES["arlotv"].station == "ArloTV"


def test_every_theme_font_is_bundled_with_its_licence():
    from getsome import paths

    brand = _brand()
    for t in brand.THEMES.values():
        assert set(t.fonts) == {"numbers", "text"}
        for file in t.fonts.values():
            assert (paths.FONTS_DIR / file).is_file(), file
    licences = {p.name for p in paths.FONTS_DIR.glob("OFL-*.txt")}
    fonts = {p.name for p in paths.FONTS_DIR.glob("*.ttf")}
    assert len(licences) == len(fonts)                   # one SIL OFL text per font
    for lic in licences:
        assert "SIL Open Font License" in (paths.FONTS_DIR / lic).read_text()


def test_neon_is_untouched_and_gold_club_is_xcables_look():
    brand = _brand()
    for c in ((255, 43, 214), (0, 240, 255), (7, 2, 26), (233, 228, 255)):
        assert brand.map_rgb_for("neon", *c) == c
    # XCable's palette, values from before themes existed (must never drift: XCable always uses it)
    old = {(255, 43, 214): (255, 194, 41), (0, 240, 255): (247, 218, 168), (7, 2, 26): (11, 4, 3),
           (255, 176, 0): (255, 172, 0), (233, 228, 255): (255, 244, 219), (124, 255, 79): (217, 198, 134),
           (255, 79, 109): (255, 198, 53)}
    for src, dst in old.items():
        assert brand.map_rgb_for("gold", *src) == dst


@pytest.mark.parametrize("tid", ["coderain", "space", "bloodmoon", "arlotv", "gold", "toxic"])
def test_each_theme_keeps_darks_dark_and_text_readable(tid):
    brand = _brand()
    m = lambda *c: brand.map_rgb_for(tid, *c)  # noqa: E731
    assert m(255, 43, 214) != (255, 43, 214)             # the main accent really changes
    for bg in ((7, 2, 26), (5, 1, 15), (22, 8, 56), (26, 6, 58)):
        assert _v(m(*bg)) < 0.25, bg                      # backgrounds stay dark
    for text in ((255, 255, 255), (233, 228, 255)):
        assert _v(m(*text)) > 0.85                        # white text stays light
    assert _v(m(150, 140, 210)) > 0.45                    # the dim lavender hints stay readable
    for accent in ((255, 43, 214), (0, 240, 255)):
        assert _v(m(*accent)) > 0.7                       # accents stay bright on the dark backgrounds


def test_pick_comes_from_settings_and_falls_back(env, monkeypatch):
    from getsome import settings

    brand = _brand()
    assert settings.DEFAULTS["theme"] == "neon"
    assert brand.chosen() == "neon"
    (env / "config" / "getsome" / "settings.json").write_text(json.dumps({"theme": "bloodmoon"}))
    assert settings.load()["theme"] == "bloodmoon"        # kept by settings.load (it's in DEFAULTS)
    assert brand.chosen() == "bloodmoon"
    (env / "config" / "getsome" / "settings.json").write_text(json.dumps({"theme": "nope"}))
    assert brand.chosen() == "neon"
    monkeypatch.setenv("GETSOME_THEME", "space")
    assert brand.chosen() == "space"


def test_xcable_always_has_its_own_look(env, monkeypatch):
    from getsome import paths

    brand = _brand()
    monkeypatch.setattr(paths, "XCABLE", True)
    monkeypatch.setattr(brand, "XCABLE", True)
    (env / "config" / "getsome" / "settings.json").write_text(json.dumps({"theme": "toxic"}))
    assert brand.chosen() == "gold"
    assert not brand.pickable()


def test_edition_look_swaps_the_theme_for_a_moment(monkeypatch):
    brand = _brand()
    monkeypatch.setattr(brand, "ACTIVE", brand.THEMES["toxic"])
    monkeypatch.setattr(brand, "MAPPED", True)
    assert brand.QColor(255, 43, 214).getRgb()[:3] == brand.map_rgb_for("toxic", 255, 43, 214)
    with brand.edition_look():
        assert brand.ACTIVE.id == brand.DEFAULT
        assert brand.QColor(255, 43, 214).getRgb()[:3] == brand.map_rgb_for(brand.DEFAULT, 255, 43, 214)
    assert brand.ACTIVE.id == "toxic"
    assert brand.restyle("color: #ff2bd6;") == "color: #%02x%02x%02x;" % brand.map_rgb_for("toxic", 255, 43, 214)


def test_guide_menu_theme_row(env, monkeypatch):
    brand = _brand()
    monkeypatch.setattr(brand, "ACTIVE", brand.THEMES["neon"])
    from getsome.tv import menu

    importlib.reload(menu)
    m = menu.MusicMenu()
    assert m.ROWS == ("sound", "music", "theme", "close")
    m.show([("shuffle", "Shuffle", True)], "shuffle")
    assert m.pending_theme() is None                      # opens on the theme that's on
    m.move(2)
    assert m.change(1) == ("theme", brand.ORDER[1])
    assert m.pending_theme() == brand.ORDER[1]
    for _ in range(len(brand.ORDER) - 1):                 # all the way round: back to the one that's on
        m.change(1)
    assert m.pending_theme() is None
    m.change(-1)
    assert m.pending_theme() == brand.ORDER[-1]
    m.show([("shuffle", "Shuffle", True)], "shuffle")     # opening again forgets an unswitched pick
    assert m.pending_theme() is None


def test_guide_menu_has_no_theme_row_in_xcable(env, monkeypatch):
    brand = _brand()
    monkeypatch.setattr(brand, "XCABLE", True)
    from getsome.tv import menu

    m = menu.MusicMenu()
    assert m.ROWS == ("sound", "music", "close")
    assert m.pending_theme() is None


def test_guide_menu_paints_in_every_theme(env):
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    brand = _brand()
    from getsome.tv import menu, overlays

    overlays.load_fonts()
    m = menu.MusicMenu()
    m.show([("crystal", "Crystal Caverns", True)], "crystal")
    m.move(2)
    img = QImage(960, 540, QImage.Format_RGB32)
    for _ in brand.ORDER:
        m.change(1)
        p = QPainter(img)
        m.paint(p, 960, 540)
        p.end()


@pytest.mark.parametrize("motif", ["rain", "stars"])
def test_backdrops_draw(env, motif):
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getsome.tv import backdrops, overlays

    overlays.load_fonts()
    img = backdrops.image(motif, 320, 180)
    assert img.width() == 320 and not img.isNull()


def test_on_screen_name_follows_the_theme_and_the_program_keeps_its_own(monkeypatch):
    from getsome import paths

    brand = _brand()
    for tid, name, short in (("neon", "Neon Cable 42", "NC42"), ("coderain", "Code Rain 42", "CR42"),
                             ("arlotv", "ArloTV", "ATV"), ("bloodmoon", "Blood Moon 42", "BM42")):
        monkeypatch.setattr(brand, "ACTIVE", brand.THEMES[tid])
        assert brand.station_name() == name
        assert brand.station_short() == short
        assert paths.APP_NAME == "Neon Cable 42"          # window titles, app menu, Settings: unchanged
    monkeypatch.setattr(brand, "XCABLE", True)
    assert brand.station_name() == paths.APP_NAME and brand.station_short() == "XC"


def test_slates_are_remade_only_when_the_theme_changes(env, monkeypatch):
    import shutil

    if not shutil.which("ffmpeg"):
        pytest.skip("needs ffmpeg")
    from getsome import assets_gen, paths

    brand = _brand()
    paths.ensure_dirs()
    for f in ("ensure_music", "ensure_upnext", "ensure_nobumps"):
        monkeypatch.setattr(assets_gen, f, lambda force=False: None)
    made = []
    real = assets_gen.subprocess.run
    monkeypatch.setattr(assets_gen.subprocess, "run",
                        lambda cmd, **kw: (made.append(Path(cmd[-1]).name.split("-", 2)[-1]), real(cmd, **kw))[1])
    monkeypatch.setattr(brand, "ACTIVE", brand.THEMES["coderain"])
    assets_gen.ensure_runtime_assets()
    assert {"signoff.mp4", "standby.png", "offair.png"} <= set(made)
    assert assets_gen.runtime_path(".look").read_text() == "coderain"
    made.clear()
    assets_gen.ensure_runtime_assets()
    assert made == []                                     # same theme: nothing remade
    monkeypatch.setattr(brand, "ACTIVE", brand.THEMES["space"])
    assets_gen.ensure_runtime_assets()
    assert sorted(made) == sorted(["signoff.mp4", *assets_gen.STILLS])   # bars and static stay
    assert not list(assets_gen.runtime_path("").glob(".part-*"))


def test_promos_name_the_channel_not_its_number(env, monkeypatch):
    """Owner, 1 Jan: "coming up on startrekTV or whatever iv named the channel", not "coming up on 35"."""
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from getsome.tv import ads_paint, art_paint, bumpers, overlays

    overlays.load_fonts()
    overlays.set_channel_names({7: "Sci-Fi Nights", 35: "Saturday Toons", 9: ""})
    assert overlays.channel_words(7) == "SCI-FI NIGHTS"
    assert overlays.channel_words("35") == "SATURDAY TOONS"
    assert overlays.channel_words(9) == "CHANNEL 9"         # no name: the number, as before
    assert overlays.channel_words(12) == "CHANNEL 12"
    assert overlays.channel_words("") == ""
    said = []
    real = ads_paint._text
    monkeypatch.setattr(ads_paint, "_text", lambda p, text, *a, **k: (said.append(text), real(p, text, *a, **k))[1])
    monkeypatch.setattr(art_paint, "_text", lambda p, text, *a, **k: (said.append(text), real(p, text, *a, **k))[1])
    img = QImage(640, 360, QImage.Format_RGB32)
    p = QPainter(img)
    ads_paint.paint(p, 640, 360, {"kind": "promo", "channel": 7, "promo": {"title": "Starlight Patrol", "channel": 35}},
                    3.0, 8.0)
    ads_paint.paint(p, 640, 360, {"kind": "lineup", "channel": 7, "progs": []}, 2.0, 6.0)
    ads_paint.paint(p, 640, 360, {"kind": "id", "channel": 7}, 2.0, 5.0)
    art_paint.spotlight(p, 640, 360, {"channel": 7, "title": "Starlight Patrol"}, 2.0, 6.0)
    bumpers.paint_bumper(p, 640, 360, {"style": 1, "title": "Starlight Patrol", "channel": 35, "start": "9:00 PM"},
                         3.0, 8.0)
    p.end()
    assert "COMING UP ON SATURDAY TOONS" in said
    assert "COMING UP ON SCI-FI NIGHTS" in said or any("SCI-FI NIGHTS" in s for s in said)
    assert "SCI-FI NIGHTS" in said                           # the ident: its name under the number
    assert any("ONLY ON SCI-FI NIGHTS" in s or "SCI-FI NIGHTS  ·" in s for s in said)
    assert not any("CHANNEL 7" in s or "CHANNEL 35" in s for s in said)
    assert bumpers._when_line({"start": "9:00 PM", "channel": 35}) == "9:00 PM  ·  SATURDAY TOONS"
    overlays.set_channel_names({})

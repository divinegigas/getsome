"""User settings (~/.config/getsome/settings.json). The setup GUI edits these in phase 5."""

from __future__ import annotations

import json
import logging
from typing import Any

from . import paths

_log = logging.getLogger("getsome.settings")

DEFAULTS: dict[str, Any] = {
    # The setup window has offered once to add Neon Cable 42 to the app menu
    "menu_offered": False,
    # The look (brand.THEMES): colours, fonts and backdrops of TV mode and this setup window. Neon Cable 42 only;
    # changed in Settings → Main → Look or with MENU on the guide channel; takes effect on a restart.
    "theme": "neon",
    # Start in TV mode instead of the setup screen
    "launch_into_tv": False,
    # mpv hardware decoding. "no" is the safe default; "auto-safe" offloads
    # decoding to the GPU (worth trying for 4K/HEVC) but some driver/compositor
    # combinations show a black picture with it.
    "hwdec": "no",
    "volume": 100,
    "hiss_volume": 35,
    "ad_volume": 50,            # commercials play at this percent of the TV volume (0 = silent)
    "remember_last_channel": True,
    # Stop the screen blanking / computer sleeping while TV mode is on
    "keep_awake": True,
    # ...but let it sleep after this many hours without a button press (0 = never)
    "keep_awake_hours": 4,
    # Pictures narrower than the screen (4:3): "black" bars or a "blur"red copy of the picture at the sides
    "side_fill": "black",
    # Picture (zoom) mode per show, picked in the TV menu: {show or film title: mode} (tv/menu.ZOOMS)
    "zoom_by_show": {},
    # Preferred audio / subtitle language codes picked in the TV menu ("" = file default, sub "off" = none)
    "audio_lang": "",
    "sub_lang": "",
    # Guide channel music: "shuffle" (every style), "shuffle_rpg", a track key (music.TRACKS or
    # assets_gen.GENRE_TRACKS), "classic" or "custom"
    "guide_music": "shuffle",
    # Live preview window on the guide: on/off, seconds per channel, and which channels
    # (1 = every channel in turn, 5 = every 5th channel)
    "guide_preview": True,
    "guide_preview_seconds": 8,
    "guide_preview_step": 1,
    # What you hear on the guide: "music" (guide music) or "preview" (the preview channel's sound)
    "guide_audio": "music",
    # Fake product ads in commercial breaks: "none", "few" or "lots" (show cards always play)
    "ads_products": "none" if paths.XCABLE else "few",
    # Window type when Steam starts Neon Cable 42 on a Wayland desktop: "wayland" (every remote button
    # works) or "x11" (fallback if Big Picture shows sound but no picture; the remote's OK key is lost)
    "steam_window": "wayland",
    # Cable box: the head-end this computer watches ({host, port, token, name}; {} = not a cable box)
    "cable_box": {},
    # PIN that unlocks restricted channels in TV mode (digits only)
    "restricted_pin": "69",
    # After the PIN: lock restricted channels again after this many minutes in a row spent
    # on other channels (0 = stay open until TV mode closes)
    "relock_minutes": 120,
    # The built-in channels (0 = none; a real channel on the same number keeps it, and On Demand and
    # Music are still in the BACK menu). Since 29 Nov: 3 Music, 4 On Demand, 5 the TV guide (1 and 2
    # are kept free for channels still to come); see CHANNEL_LAYOUT.
    "guide_channel": 5,
    "ondemand_channel": 4,
    "music_channel": 3,
    "book_channel": 2,
    # Channel 1 opens VacuumTube, a separate app for YouTube on the TV (getsome/vacuumtube.py; downloaded
    # when you first press OK there). Not in XCable.
    "vacuumtube_channel": 0 if paths.XCABLE else 1,
    # 98 opens RetroDECK, retro games (getsome/retrodeck.py; Flathub install when you first press OK there).
    # "retrodeck_drive": {"uuid", "label"} once a drive is picked for the games. Not in XCable.
    "retrodeck_channel": 0 if paths.XCABLE else 98,
    "retrodeck_drive": {},
    # While RetroDECK is open the TV goes to 1080p at 60 Hz with no scaling (games run at full speed and aren't
    # stretched), then back to the desktop's own mode and scaling (getsome/display.py; KDE Plasma).
    "retrodeck_game_screen": True,
    # Hold Select + Start this many seconds on a controller to close the game (in RetroDECK's menu: RetroDECK).
    # 0 = off. For when the emulators have no exit button set up, and there's no keyboard.
    "retrodeck_quit_hold": 6,
    # 97 opens Steam in Big Picture (getsome/steamapp.py; installs Fedora's steam on OK if it's missing). Not in XCable.
    "steam_channel": 0 if paths.XCABLE else 97,
    "steam_game_screen": True,    # 1080p 60 Hz, unscaled, while Steam is open (like retrodeck_game_screen)
    # Drives (filesystem UUIDs) this app mounts whenever it starts, if they're connected (getsome/drives.py).
    "auto_mount": [],
    # The drives the library folders are on join that list by themselves (drives.remember_library_drives).
    "auto_mount_libraries": not paths.XCABLE,   # XCable: off unless ticked (kept as it was)
    # News channels: live news from the internet inside TV mode (getsome/newsfeed.py, a separate helper process
    # does all the online work). Each one off until switched on in Settings; never in XCable.
    "news_aje_on": False,
    "news_aje_channel": 74,
    "news_bbc_on": False,
    "news_bbc_channel": 75,
    "news_ca_on": False,
    "news_ca_channel": 76,
    # Optional stream links pasted in Settings, tried before the built-in sources (a YouTube video or live page,
    # or a stream address)
    "news_aje_link": "",
    "news_bbc_link": "",
    "news_ca_link": "",
    # The owner's own live channels: any link pasted in Settings, with a name of the owner's choosing ("" = "Live
    # 77" and so on). Off until ticked; never in XCable. Added below DEFAULTS (newsfeed.CUSTOM's numbers: with the
    # news channels, all of 70–79).
    "channel_layout": 0,
    # On Demand: seconds resting on a title before its preview starts (0 = no previews), seconds of preview
    # before it carries on as the real thing (0 = only when OK is pressed), and two volumes as a percent of
    # the TV volume: the quiet browsing music (0 = none) and previews
    "ondemand_preview_after": 3,
    "ondemand_preview_for": 15,
    "ondemand_music_volume": 14,
    "ondemand_preview_volume": 70,
    # On Demand actor pages: show "Fetch from the internet" for actors with nothing local (it always asks first)
    "ondemand_actor_fetch": True,
    # Settings → TV library → Episode info maker: show "Look up episode list…" (it always asks before going online)
    "nfo_lookup": True,
    # Music On Demand: what the visualizer is ("random" changes it now and then, or a key from
    # tv/visualizers.NAMES), how often "random" changes ("track" or "minute"), and the play options
    "music_visualizer": "random",
    "music_viz_change": "track",
    "music_shuffle": False,
    "music_repeat": "all",
    # Folders of music (albums in folders, any layout; tags are read)
    "music_folders": [],
    # Audiobooks: folders of books (a folder per book, or one file with chapters), and the listening speed
    "book_folders": [],
    "book_speed": 1.0,
    # Folders that contain show folders (e.g. ".../Media/TV shows")
    "library_folders": [],
    # Folders that contain movies
    "movie_folders": [],
    # Folders of the owner's own commercials (subfolders too), used on every channel with commercial breaks
    "commercial_folders": [],
}


# the owner's own live channels (keep in step with newsfeed.CUSTOM, which can't be imported here)
for _i, _n in enumerate((77, 78, 79, 70, 71, 72, 73), 1):
    DEFAULTS.update({f"news_my{_i}_on": False, f"news_my{_i}_channel": _n, f"news_my{_i}_link": "",
                     f"news_my{_i}_name": ""})


# 1: guide 2, On Demand 1 (until 28 Nov). 2: Music 3, On Demand 4, guide 5 (owner's line-up, 29 Nov).
CHANNEL_LAYOUT = 2


def _migrate(data: dict[str, Any], user: dict[str, Any]) -> None:
    """Move the built-in channels to the new line-up, unless they were changed from the old defaults."""
    if int(user.get("channel_layout") or 0) >= CHANNEL_LAYOUT:
        return
    if "guide_channel" in user and int(user.get("guide_channel") or 0) == 2:
        data["guide_channel"] = 5
    if "ondemand_channel" in user and int(user.get("ondemand_channel") or 0) == 1:
        data["ondemand_channel"] = 4
    data["channel_layout"] = CHANNEL_LAYOUT


def load() -> dict[str, Any]:
    data = dict(DEFAULTS)
    data["channel_layout"] = CHANNEL_LAYOUT
    p = paths.config_dir() / "settings.json"
    if p.exists():
        try:
            user = json.loads(p.read_text())
            data.update({k: v for k, v in user.items() if k in DEFAULTS})
            _migrate(data, user)
        except Exception as e:
            _log.warning("ignoring unreadable %s: %s", p, e)
    return data


def save(data: dict[str, Any]) -> None:
    paths.ensure_dirs()
    p = paths.config_dir() / "settings.json"
    p.write_text(json.dumps({k: data.get(k, v) for k, v in DEFAULTS.items()}, indent=2))

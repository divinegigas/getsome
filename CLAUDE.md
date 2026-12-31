# CLAUDE.md: Neon Cable 42 project rules

The product is called **Neon Cable 42** (`paths.APP_NAME`); "GetSome" was a placeholder. Internals
(package `getsome`, `getsome.sh`, `~/.local/share/getsome`, `~/.config/getsome`, repo) keep the old
name for good (decided at the AppImage move: the AppImage and a git copy share the same data folders). Never show "GetSome" in anything the owner sees.

Read `HANDOFF.md` first for the current state, known issues and next steps.

## The brief
A 90s-cable-style TV experience from the owner's **local** media library, for personal use.
It is built on **FieldStation42** (`vendor/FieldStation42`, a git submodule, MPL-2.0), reusing its
scheduling and playback engine and adding a proper GUI and polish.
- **Platform:** Fedora only (owner, 9 Dec: Bazzite was dropped), shipped as a single-file AppImage. Offline, local files only, no accounts.
  **One exception (owner, 1 Dec):** channel 1 opens VacuumTube (a separate YouTube-on-TV app, `vacuumtube.py`) and
  downloads it when the owner presses OK; with no network it shows a "no network" card. **Second exception (owner,
  2 Dec): the news channels** (74 Al Jazeera, 75 BBC World Service radio, 76 Global/CBC News, plus the owner's own live
  channels on the rest of 70–79: any pasted link, named by the owner; off until ticked in Settings; not in XCable).
  Their online part is a separate helper process (`newsfeed.py`) that pipes the stream to TV mode. **Third (owner, 9 Dec):
  channel 98 installs RetroDECK** from Flathub when the owner presses OK (playing is offline), **and channel 97 opens
  Steam** in Big Picture (installs Fedora's `steam`, adding RPM Fusion if needed, if there's no Steam; owner, 12 Dec:
  the regular Steam, not the Flatpak). Nothing else goes online (apart from Check for updates). **Fourth (owner, 23 Dec): On Demand actor lookup**
  (`actors.py`): only when the owner presses "Fetch from the internet" on an actor's page AND says yes to a
  confirm box naming the sites; never in the background, at startup, in a Build or upkeep ("I don't want a
  backdoor"). `actors.fetch()` needs a one-time `actors.grant()` token; only the TV confirm box calls `grant()`.
  Keep it that way, and keep the tests in `tests/test_ondemand_browse.py` passing.
  **Fifth (owner, 25 Dec): the episode info maker's lookup** (`episode_lookup.py`, setup window → Settings → TV
  library → "Episode info maker…"): searching for a show and fetching its episode list (TVmaze or MyAnimeList
  through Jikan, no account or key) only after the owner says yes on a confirm box (default No) that names the
  site; one-time `episode_lookup.grant()` tokens per search / per episode list, called only from that box; never
  in the background, at startup, in a Build or upkeep; "Let the episode info maker look up…" off hides it and
  refuses; every lookup logged. It writes only `.nfo` files (copies of replaced ones kept for Undo), never
  renames, moves or changes a video. Keep the tests in `tests/test_nfo_maker.py` passing.
- **Setup window:** making channels must be as easy as possible. Sensible defaults, templates, folder pickers instead of typed paths. Sequential (remembers its place, staggered start points) or shuffle, per channel and per show. Time blocks, broadcast hours, sign-off, and off-air modes (static, bars, infomercials). Reads TinyMediaManager `.nfo` files. "Launch straight into TV" is OFF by default.
- **Channel line-up:** 1 VacuumTube, 97 Steam, 98 RetroDECK (none of them in XCable), 2 Audiobooks, 3 Music On Demand, 4 On Demand (video),
  5 the TV guide; the owner's channels start at 6 (`model.RESERVED_UP_TO`). 74–76 the news channels, 70–73 and 77–79 the owner's own live channels (when on).
- **Audiobooks:** the audiobook library (Settings → Audiobooks), place kept per book, chapters, speed, sleep timer;
  the cover art on screen (never a visualizer, owner's choice). Built on Music On Demand's screens (`BookDemand(MusicDemand)`).
- **Music On Demand:** the music library (Settings → Music folders) to browse and play, with original
  visualizers (`tv/visualizers.py`, incl. flying through space; WMP-inspired), on channel 3 and in the BACK menu.
- **TV mode:** fullscreen, live-feeling (tuning in at 12:38 lands about 38 min in), only the current channel decodes, big neon channel numbers, a static-and-hiss transition that covers loading, a guide channel, SMPTE bars with a 1 kHz tone off-air, and a user override folder for custom assets.
- **Controls:** USB IR remotes act as keyboards (PgUp/PgDn, digits), and keys are remappable.
- **Stretch:** commercials inside episodes at chapter markers; without chapters, at the **typical act-break
  positions for the episode's length** (owner's decision, 23 Nov: instant, no scanning; fixed positions,
  never random), or per channel "find the real act breaks" (breaks.py: silence + fade to black, slower
  first build). Commercial folders in Settings.
- **Look:** an 80s vision of the future (synthwave, neon magenta and cyan, chrome). Guide music: RPG-flavoured synth with some metal.

## Hard rules
- **Never modify FS42 core.** All FS42 access goes through `getsome/fs42.py` (queries) and `station_42.py` subprocesses (builds). If FS42 lacks something, work around it on our side and document it in HANDOFF.md.
- **Never reproduce copyrighted works**: no melodies from game or film soundtracks, no logos or characters. Music, visuals and jingles are original and generated in code (`synth.py`, `music.py`, `assets_gen.py`, `tv/bumpers.py`).
- **Fonts**: bundled SIL OFL only (Monoton, Tilt Neon; XCable / Gold Club: Limelight, Playfair Display; the other
  themes: VT323, Orbitron, Exo 2, Metal Mania, Oswald, Bungee, Righteous, Bangers), with their OFL texts. Assets are
  generated, never downloaded at runtime.
- **Themes** (owner, 31 Dec; `brand.THEMES`, Settings → Main → Look or MENU on the guide; Neon only): draw in the
  neon palette with `brand.QColor` / `restyle()` (every inline stylesheet too) and fonts through `overlays.font()`,
  never a raw `QtGui.QColor` for themed things, and every theme follows. Check new screens in a couple of themes.
- **Two editions, one codebase** (`paths.XCABLE`): `./getsome.sh` = Neon Cable 42; `./xcable.sh` sets
  `GETSOME_EDITION=xcable` = **XCable**, a separate install for a separate library: own data/config folders
  (`~/.local/share/xcable`, `~/.config/xcable`), app-menu id, Steam shortcut, head-end ports 4252/4253;
  black-and-gold "premium cable" look and jazz music; no restrictions or fake product ads by default.
  Never hard-code the name, folders or launcher: use `paths.APP_NAME`, `APP_SLUG`, `LAUNCHER`. Draw with
  `brand.QColor` (maps the neon palette to gold/oxblood for XCable, identity for Neon) and run stylesheets
  through `brand.restyle`; music styles come from `beds.edition_genres()`. Check changes in both editions.
- **Never touch the user's media**: channels use symlink folders under the FS42 work dir.
- FS42 returns exit code 0 on failure, so check its output (see `builder._run`).
- Keep sequential shows' positions across rebuilds: the builder's line-up pass, and `built_hash` / `start_pending`.
- When a setting or cached format changes, bump its version (`library.CACHE_VERSION`, `assets_gen.MUSIC_VERSION`, `ads.ADS_VERSION`) so existing installs regenerate. When the cards in a channel's commercial pool change, bump `ads.POOL_VERSION`: it is part of the channel hash (`channel_writer.channel_hash`), so those channels show "needs build" and the owner just presses "Build all changed".
- **No terminal needed**: everything the owner does must be possible from the GUI (Build all changed, Rebuild all channels…, Check for updates). Terminal commands are only a fallback in instructions.
- The owner is not deeply technical. Give exact copy-paste commands (`cd ~/getsome` first), and explain *what changed and what to test* in plain terms.

## Tech stack
Python ≥3.10 · PySide6 / Qt 6 (Widgets, QOpenGLWidget) · python-mpv (libmpv render API) · ffmpeg / ffprobe · numpy (synth) · FieldStation42 (SQLite schedules).
Dependencies are in `requirements.txt` (FS42's own requirements minus the Pi-only evdev and pyserial).

## Run
```bash
sudo dnf install mpv-libs ffmpeg-free python3     # Fedora
./getsome.sh            # setup window (first run creates .venv)
./getsome.sh tv         # TV mode (--windowed, --channel N)
./getsome.sh demo | list | build [NAME…] | upkeep | scan FOLDER | scan-music | scan-books | compose-music
```
- **AppImages** (what the owner runs from now on): `NeonCable42-x86_64.AppImage`, `XCable-x86_64.AppImage`
  from the repo's GitHub Releases. Built by `.github/workflows/appimage.yml` (push a tag `vYYYY.MM.DD`;
  same-day extras `vYYYY.MM.DD.2`) with `packaging/build_appimage.sh`; see HANDOFF "AppImages". Never
  hard-code `getsome.sh`: use `paths.launcher_path()` / `launch_cmd()` / `launch_hint()`.
- **User data:** `~/.local/share/getsome/` (`channels.json`, `library.json`, `movies.json`, `fs42/` work dir with `confs/`, `runtime/`, `catalog/`, `overrides/`, `logs/`).
  The Future and Last schedules (setup window tabs) live in `schedules/future/` and `schedules/last/`, each with its own
  `fs42/` and `channels.json`; Current never moves (see HANDOFF "Schedule tabs"). FS42 runs on one schedule per process.
- **Settings and keymap:** `~/.config/getsome/settings.json` and `keymap.json`.
- **For isolated testing:** `GETSOME_DATA_DIR=… XDG_CONFIG_HOME=…`. Headless: `Xvfb :99` + `DISPLAY=:99` (in the sandbox, llvmpipe sometimes renders mpv black, and Xvfb sometimes dies between long jobs; restart it).

## Code map
```
getsome/__main__.py      CLI
getsome/paths.py         XDG locations, edition switch (APP_NAME / APP_SLUG / LAUNCHER / XCABLE)
getsome/brand.py         themes (and XCable's look): palette-mapping QColor, restyle() for stylesheets, fonts, motifs
getsome/fs42.py          FS42 adapter (channels, segment_at, programmes, titles, builds)
getsome/model.py         Channel / ShowRef / Block (time blocks) / templates; channels.json
getsome/channel_writer.py  Channel -> plan (tags) -> FS42 conf with hourly slots + symlink folders
getsome/builder.py       build + sequence line-up with the clock
getsome/schedules.py     Current / Future / Last schedules: copy, erase, export (swap + path rewrite), restore; GUI gui/schedule_tabs.py
getsome/upkeep.py        keep schedules ahead of the clock (extend / rebuild expired), shared lock
getsome/playcounts.py    keep FS42's play counts (shuffle rotation) through a Build's catalog rescan
getsome/cleanup.py       find/fix leftover, broken, empty, duplicate-number channels
getsome/autopop.py       auto-create channels: group shows/films by genre, rating, decade; names, styles (GUI: gui/autopop_dialog.py)
getsome/artwork.py       finds poster/fanart/logo/episode-thumb art next to shows and films
getsome/subgenres.py     On Demand's finer genre rows (Treasure hunts, Martial arts...): rules + owner's overrides (GUI: gui/subgenre_dialog.py)
getsome/actors.py        On Demand cast + actor pages: NFO cast, .actors photos, the ask-first lookup (grant/fetch), its cache and log
getsome/nfo_maker.py     episode info maker (no network): numbers from names / rip dates / folder order, episode .nfo writing, Undo (GUI: gui/nfo_maker_dialog.py)
getsome/episode_lookup.py  its ask-first episode-list lookup (TVmaze, MyAnimeList via Jikan): grant/search/episodes, log
getsome/ondemand.py      On Demand data: catalog of the library (+NFO, art, restrictions), show episodes, viewing history
getsome/musiclib.py      Music On Demand data: music folders scan (mutagen tags), albums/artists, covers, history, visualizer analysis
getsome/booklib.py       Audiobooks data: books (folders or .m4b chapters), authors, narrators, descriptions, places per book
getsome/steam.py         running under Steam (Big Picture): env fixes, X11 window, launch log
getsome/steam_shortcut.py  "Add to Steam" (shortcuts.vdf, binary VDF) + startup artwork safety net; art in steam_art.py
getsome/headend.py       share channels on the home network (HTTP 4242 + UDP 4243 discovery, pairing, Range files, box status; GUI: gui/headend_tab.py)
getsome/activity.py      what this computer is busy with (building, topping up, updating) for the Head-end / Cable box tab
getsome/wifi.py          head-end Wi-Fi power saving: detect + "Keep Wi-Fi awake" (nmcli)
getsome/cablebox.py      watch a head-end's channels: reroutes TV mode's fs42/ads/artwork/model calls, URLs for mpv
getsome/carryover.py     cable box: after 5 min on a programme, copy the rest of the episode here and finish it if the head-end drops out
getsome/newsfeed.py      news channels' online helper (own process): feeds, yt-dlp/deno, ffmpeg -> pipe; TV side tv/newschannel.py
getsome/retrodeck.py     channel 98: RetroDECK (Flatpak) install / launch / its games folder; TV side tv/retrochannel.py
getsome/steamapp.py      channel 97: Steam (installed app, or an old Flatpak): Big Picture, is-it-open, shutdown, install, remove the Flatpak; TV side tv/steamchannel.py
getsome/steam_helper.py  installs Fedora's steam (+ RPM Fusion if needed) as root via pkexec; GUI: gui/steam_dialogs.py (System & fixes → Steam)
getsome/display.py       the TV to 1080p 60 Hz unscaled while RetroDECK is open, and back (KDE kscreen-doctor)
getsome/drives.py        drives: list (lsblk), mount without a password (udisksctl), remembered drives mounted at start
getsome/vacuumtube.py    channel 1: find / download (AppImage, Flatpak fallback) / start VacuumTube; TV side tv/vacuumchannel.py
getsome/ads.py           commercial pool: invented ads, IDs, show promos, own folder; per-channel links
getsome/fill.py          commercials over every wait longer than 10 s, every channel; countdown never over 10 s: pool manifest + plan (TV side tv/app.py _fill_segment)
getsome/programme_info.py  what's on now for TV mode's Left panel: episode/movie NFO (plot, cast…) + ffprobe (480i, codecs); tv/sidepanel.py draws Left/Right
getsome/schedule_pdf.py  a day's schedule per channel as a PDF (QPdfWriter; GUI: gui/schedule_dialog.py, "Print schedule…")
getsome/updater.py       Settings > Check for updates: git pull + restart, or (AppImage) newest GitHub Release, sha256, swap, restart
getsome/media_index.py   TV/movie NFO parsing, scans, link folders
getsome/library.py       library folders + scan caches
getsome/assets_gen.py    runtime media, up-next clips, guide-music composer process
getsome/synth.py, music.py   synthesizer + composer (10 original guide tracks)
getsome/beds.py          short original beds: jrpg, metal, rock, punk, reggae, ska (cards, ads, intermissions)
getsome/gui/             setup window (theme, main_window, channel_editor, schedule_editor, dialogs, headend_tab, workers)
packaging/               build_appimage.sh, AppRun, excludelist (AppImage build); .github/workflows/appimage.yml publishes
getsome/tv/              TV mode (app, mpv_widget, overlays, backdrops (theme backdrops), bumpers, intermissions, ads_paint, art_paint, guide, menu, ondemand, musicdemand, bookdemand, visualizers, vacuumchannel, newschannel, awake, hiss, keys, gamepad)
```

## Owner's setup
- Head-end / main PC: Fedora desktop (KDE Plasma) with an AMD graphics card. TV and movie libraries on an
  external drive (under `/run/media/…`, so it can be unplugged), organised by TinyMediaManager:
  `Show (Year)/Season N/` with `.nfo` files and artwork. The repo is cloned at `~/getsome`.
- Cable box (since 9 Dec): a living-room HTPC on Fedora 45 (older quad-core Intel, NVIDIA graphics, 12 GB RAM,
  small SSD) that logs in automatically and starts straight into Neon Cable 42. A powered USB drive holds a
  RetroDECK folder made on an earlier PC (channel 98). The library drive may move to this PC later (it would
  become the head-end), so drive handling must work the same on a box or a head-end. Bazzite is gone.
- Controls: a USB IR remote (keyboard on the back) and game controllers; Steam / Big Picture shortcuts.

## Privacy rules for these docs (the owner's aim: nothing that could open a path into their PCs, and no
record of what they watch)
- **OK to record:** anonymous hardware and system details (OS, edition, desktop, GPU make, what is
  installed) when they help development.
- **Never record:** network details (IP addresses, computer names, user names or paths containing them,
  ports opened or forwarded on the owner's network, firewall setup); anything about content or viewing
  (show or film titles, channel line-ups, library size, what or when they watch); secrets (PINs, tokens).
- The app's own built-in defaults (e.g. ports 4242/4243) are functionality, the same for every install,
  and may be documented.

## Git
Work on branch `claude/cable-tv-gui-review-gdkexf` (the only branch) and push there. **Every push to it is a
release** (owner's choice, 8 Dec: Claude sessions can't push tags, and releasing by hand was tedious): the
AppImages workflow picks the version itself (`vYYYY.MM.DD`, same-day extras `.2`, `.3`…), builds both AppImages
and publishes them; Check for updates finds it a few minutes later. So push only work
that is finished and tested, and bundle a job's commits into one push. Pushes that only change `*.md` files
don't release; to push code without releasing, put `[no release]` in the last commit's message. A session
that works on its own branch pushes to this branch only when the owner says so. Commit in logical steps with
clear, plain messages: they are the "What's new" list the owner sees in Settings → Check for updates.
Tag pushes from a session are refused (403); never try to get round a refused push. A hand-made release still
works: repo → Actions → "AppImages" → "Run workflow", or `git tag vYYYY.MM.DD && git push origin vYYYY.MM.DD`.

**Updater and history rewrites** (`updater.py`): Check for updates fetches, and if the local HEAD is an
ancestor of the remote branch it does `pull --ff-only`. If not (the remote history was rewritten, e.g.
squashed to remove old personal details), it `reset --hard`s to the remote, expires the reflog and runs
`gc --prune=now`, so old versions disappear from the owner's computer too. Local edits to tracked files
block both paths. A history rewrite is therefore safe to push **only after** the owner has installed an
updater that has this (added 19 Nov 2026); never rewrite history otherwise, and keep a single branch.
History was squashed to one commit on 20 Nov 2026 at the owner's request (old personal details removed).

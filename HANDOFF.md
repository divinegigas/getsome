# Neon Cable 42 (formerly GetSome): handoff notes

**Name:** the owner renamed the product to **Neon Cable 42**. Every visible string uses
`paths.APP_NAME` or the literal name (window titles, logo, guide, ads, teletext "NC42 TEXT", app-menu
entry, notifications, icon shows "42"). Internal names stay `getsome`: the package, `getsome.sh`,
env vars `GETSOME_*`, `~/.local/share/getsome` and `~/.config/getsome` (XCable: `xcable`). **Decided at the
AppImage move (24 Nov): no rename.** FS42 schedules and catalogs store absolute paths under the data folder,
so moving it would force full rebuilds; keeping it means the AppImage and a git checkout share the same
channels and settings with no migration (the owner keeps the old git install until happy with the AppImage).

_State at the end of the third session (19 Nov 2026), branch `claude/cable-tv-gui-review-gdkexf`. A fresh
session should start from the prompt in `docs/NEXT_SESSION_PROMPT.md`._

GetSome is a 90s-cable-style TV for a local Linux media library, built on an
**unmodified** FieldStation42 (FS42) submodule. There's a native setup window plus a fullscreen
TV mode. See `CLAUDE.md` for the brief and the ground rules, and
`docs/STEP0_REVIEW_AND_PLAN.md` for the original review and plan.

## Phase status

| Original plan phase | Status |
|---|---|
| 1 TV-mode MVP | ✅ done, confirmed by the owner on Fedora (picture, sound, static, live tune-in) |
| 2 AppImage (Fedora) | ✅ **confirmed by the owner (11 Dec)**: built 24 Nov (two files, GitHub Releases, own updater); see "AppImages" below |
| 3 Setup GUI | ✅ done |
| 4 Time blocks + broadcast hours + off-air modes | ✅ done · **confirmed by the owner (11 Dec)** |
| 5 Guide, overrides, settings, key-remap screen | ✅ guide, overrides and settings · remap screen not built (JSON file only); **owner, 11 Dec: the remote is fine as is, no remap screen for now** |
| 6 Stretch: commercials at real break points | ✅ v2: cards (promos, trivia, lineups, on this day), five-beat product ads, six music styles · owner liked promo cards, found v1 product ads weak; **confirmed by the owner (11 Dec)** (v2) |
| Session 3 | ✅ Steam Big Picture fix (confirmed), restricted channels with PIN + lock schedule, artwork cards + transitions |
| Audiobooks (29 Nov) | ✅ **confirmed by the owner (11 Dec)**: audiobook library, channel 2, places kept per book, chapters, speed, sleep timer, cover art (no visualizer), cable box; see "Audiobooks" |
| VacuumTube on channel 1 (1 Dec) | ✅ **confirmed by the owner** ("works great", coming back returns to the cable); OK button instead of a countdown since v2026.12.01.4: tune to 1 and VacuumTube (YouTube's TV interface, a separate app) opens; close it and you're back on the cable; downloads it on OK if missing (AppImage first, Flatpak fallback); not in XCable; see "VacuumTube (channel 1)" |
| Commercials for long waits (21 Dec) | ✅ **confirmed by the owner (21 Dec) on the head PC and the cable box** (v2026.12.21.3; a box needs the update too) · the guide preview showing them is 🔨 built, waiting on the owner's test: timed channels (on the hour, or hour and half hour; movie channels included) without commercial breaks play commercials when the wait for the next programme is over 65 s, with a "NEXT  Title  IN 3:42" countdown in the bottom-left corner; the last 10 s stay the intermission countdown; see "Commercials for long waits" |
| Head-end / Cable box tab + Settings tidy-up (31 Dec) | 🔨 built, waiting on the owner's test: Settings has a **Head-end / Cable box** tab (this computer is: just itself / the head-end / a cable box). The head-end view lists every paired box with a green/red dot, the channel it's on now, its version, and **Update** / **Update all** (the box runs its own updater); the box view shows the head-end's dot, what it's doing (building, topping up schedules, updating, restarting with new channels) and its version. The built-in channels' settings left Settings → Main (they're in the channel list's rows), and Rebuild all / Recheck / Mark for deletion left Settings → Maintenance (under the channel list). Head-end and boxes both need the update; see "Head-end / Cable box tab" |
| Countdowns never over 10 s (30 Dec) | 🔨 built, waiting on the owner's test: every channel (with or without commercial breaks, timed or back to back) plays commercials over any wait longer than 10 s, so the countdown screen shows for 2 to 10 seconds at most; a box needs the update too; see "Countdowns never over 10 seconds" |
| Box keeps the episode going (28 Dec) | 🔨 built, waiting on the owner's test: after 5 minutes on one programme a cable box quietly copies the rest of that episode (and its commercials) to its own drive at about 3x playback speed, so a head PC that reboots, rebuilds or drops off the Wi-Fi no longer cuts the show off; the box takes the head-end's line-up again after the episode; see "Box keeps the episode going" |
| Episode info maker (25 Dec) | 🔨 built, waiting on the owner's test: Settings → TV library → "Episode info maker…" writes episode .nfo files for shows numbered straight through (anime), with an ask-first episode-list lookup and Undo; see "Episode info maker" |
| Play counts kept through a Build (22 Dec) | 🔨 built, waiting on the owner's test: shuffled films and episodes carry on with their "fewest plays first" rotation after a Build instead of starting over, and films new to a channel come first; see "Play counts kept through a Build" |
| Schedule tabs (21 Dec) | 🔨 built, waiting on the owner's test: the setup window has Current / Future / Last tabs; Future is a whole second schedule (make, edit, build) that Export puts on the air at once, the old one kept on Last to restore; special channels listed with their settings; On Demand and the live channels belong to the schedule and go to the cable boxes; see "Schedule tabs" |
| Regular Steam for channel 97 (12 Dec) | ✅ **confirmed by the owner (21 Dec)**: channel 97 installs Fedora's Steam (adds RPM Fusion if needed, asks for the password), Settings → System & fixes → "Remove Flatpak Steam…" / "Install regular Steam…"; see "Steam (channel 97)" |
| RetroDECK on channel 98 (9 Dec) | ✅ **confirmed by the owner** (v2026.12.09.3): install, existing folder and art found, screen switch, back to the cable on exit (also when RetroDECK's ES-DE crashes on quit, which it does on this PC: SIGSEGV in es-de, RetroDECK's side), RetroArch games fine; Cemu too heavy for the GTX 950, DuckStation/PCSX2 need the owner's own setup (BIOS etc.), later. Open offer: copy old `roms/<system>/gamelist.xml` files to ES-DE's gamelists folder (ES-DE ignores them in roms/). Built: tune to 98, OK installs RetroDECK (Flathub), a remote-friendly drive picker finds an existing `retrodeck` folder, remembered drives are mounted at every start; not in XCable; see "RetroDECK (channel 98)" |
| News channels 74–76 (2 Dec) | ✅ **confirmed by the owner (11 Dec)**: live news inside TV mode (Al Jazeera English, BBC World Service radio, Global News / CBC News), off until ticked in Settings; a separate helper process does all the online work; LIVE rows in the guide; not in XCable or on Android; see "News channels" |
| Music On Demand (29 Nov) | ✅ **confirmed by the owner (11 Dec)**: music library, Music channel 3, albums/artists/mixes/search, 8 visualizers, cable box; new line-up 3 Music · 4 On Demand · 5 guide; see "Music On Demand" |
| On Demand (28 Nov) | ✅ browse + play the whole library, channel 1 (now 4) preview, search, favourites, previews, keep-watching corner picture, cable box; **confirmed by the owner on both PCs** ("everything works perfectly as we designed"); see "On Demand" |
| Added along the way | ✅ movie channels, films in TV channels, up-next bumpers, 5 intermission looks, audio/subtitle menu, 20 guide tracks (RPG + metal/rock/punk/reggae/ska), guide preview window + sound toggle, exit menu, keep-awake, every-episode rotation, clean-up tool, new-episode check, usage dots in pickers, one-click updater, app menu + desktop shortcut, rename to Neon Cable 42 |

## What's built (and working)

**Setup window** (`./getsome.sh` → `getsome/gui/`), styled as an 80s vision of the future (synthwave, neon, chrome):
- Channel list on the left (with a draggable divider) and the editor on the right. Edits auto-save to `~/.local/share/getsome/channels.json`. A channel shows "needs build" until it's built.
- Styles: **Series Marathon** (in order), **Shuffle Classics**, **24-Hour Mix** (order chosen per show), **Movie Channel**.
- Per show: order (channel default / in order / shuffle) and **Start at**, a searchable ▸ episode picker.
- **Switch shows** every episode, or every 1–6 h (rotation between in-order shows and the shuffle pool).
  Also per time block.
- **Start times**: back to back / on the half hour / on the hour. Timed channels fill the gap with a live intermission screen
  (with commercials and a corner countdown when the wait is over 10 s, on every channel since 30 Dec: see "Commercials for long waits"
  and "Countdowns never over 10 seconds").
- **Up-next bumpers** checkbox (back-to-back channels only).
- Show picker: search, genre filter (from `tvshow.nfo`), tick/untick all shown, "Add any folder…". If that folder holds several shows, it offers to add them separately.
- Movie picker: search, genre and decade filters, tick all shown, add any folder (no NFO needed).
- TV channels can include films (**+ Add movies**). The films rotate as one "Movies" entry, in release order or shuffled.
- **Time blocks & broadcast hours** (button on each channel → "THE WEEK", `gui/schedule_editor.py`):
  a 7-day grid laid out like a TV listing (columns are broadcast days, 6 AM to 6 AM). Drag across it
  to make a block, click a block to edit it. A block has days (presets: every day / weekdays / weekends),
  whole-hour start and end (may run past midnight), its own shows and/or films, play order, per-show
  order and start episode, and "switch shows every N hours". Overlapping blocks are refused.
  Hours outside blocks play the channel's regular show list; a channel with no regular shows is
  off the air outside its blocks.
- **Broadcast hours**: "Sign off at night", on the air from/to, optional "Good night" sign-off clip,
  and an off-air mode: bars + 1 kHz tone, static, or a folder of infomercials (shown as
  "Paid Programming", no sign-off). Blocks always air, even outside broadcast hours.
- **Recheck files…** (`recheck.py`; channel-list button + Settings → Maintenance; 29 Nov): for replaced or
  remuxed files. FS42 limits worked around on our side: it takes a file's length from its **first stream**
  (an MP4 with a subtitle track first gets the subtitle's length, e.g. 5 s for a 22-min episode, the same
  every rebuild), and never re-reads chapter markers / break points once stored. `recheck.verify()`
  measures with ffprobe's container duration, corrects `file_meta.duration` (stats left alone so FS42
  keeps it), drops stale chapter/break rows and `breaks_cache` entries, remembered per file in
  `lengths.json` (size + mtime_ns). Runs inside every build after `-r` (only new/changed files; a second
  `-r` if anything was fixed) and in full from the button, which also follows renamed films (same name,
  other video extension), lists unreadable files, and offers to rebuild only the affected channels.
- **Schedule upkeep** (`upkeep.py`): when the setup window opens, when TV mode starts and hourly while it
  runs, and on `getsome upkeep`. Extends schedules ending within 3 days; **rebuilds** ones that already
  ended, with in-order shows resuming after the last episode the old schedule aired.
- **Settings → Updates → "Check for updates"** (`updater.py`): `git fetch`, lists the new commit
  messages, `git pull --ff-only`, refreshes the FS42 submodule, then restarts through `getsome.sh`
  (which installs new Python packages if `requirements.txt` changed). Refuses (with a plain message)
  if tracked program files were edited locally. Never prompts for a password (`GIT_TERMINAL_PROMPT=0`).
  **Commit messages are what the owner sees as "What's new"**, so keep them plain and readable.
- **Show/movie pickers show where things already play**: a green dot = on a channel (hover lists the
  channels and time blocks), yellow = not on any channel; a filter "Everything / Not on any channel yet /
  Already on a channel" (`dialogs.library_usage`, `mark_usage`).
- **Check for new episodes** (channel list button; also a quiet check after upkeep when the setup window
  opens, which turns the button pink: "New episodes found (N shows)…"). `new_episodes.py` compares each
  show folder used on a channel with the real files that channel has linked under its catalog folder
  and offers to rebuild just those channels (`BuildDialog`); the picker's cached counts are refreshed.
  A show is only re-read when its folder or a season folder's mtime changed since the last clean check
  (`~/.local/share/getsome/episode_check.json`). Rebuilds already re-read folders, so in-order shows keep
  their place and new episodes slot in by number. New *shows* still come from Rescan in "Add shows".
- "Every episode" folders now run `lcm` of the show lengths rounds (capped at 30 000 links) so a
  shorter show never repeats an episode where the folder loops.
- **Settings scrolls** (it outgrew a 1080p screen, which hid the App menu button at the bottom); Save /
  Cancel stay fixed. **Settings → Shortcuts** is now first: app menu entry and a **desktop shortcut**
  (`desktop.install_desktop_shortcut`, executable + `gio` trusted). Menu refresh runs
  `update-desktop-database`, `kbuildsycoca6/5` (KDE Plasma caches its menu) and `xdg-desktop-menu`.
  The setup window offers the app-menu entry once on first open (`settings.menu_offered`).
- **App menu entry** (Settings → Shortcuts, or `getsome add-to-menu` / `remove-from-menu`; `desktop.py`):
  `~/.local/share/applications/getsome.desktop` in Sound & Video, with right-click actions Watch TV /
  Channel setup and a neon TV icon drawn in code (`~/.local/share/getsome/icon/getsome.png`). Both
  windows call `setDesktopFileName("getsome")` so GNOME groups them under the icon; the entry is
  refreshed on start if the checkout moved. `getsome.sh` shows a desktop notification on missing
  ffmpeg/libmpv when there's no terminal.
- Settings: TV and movie library folders, launch straight into TV (off by default), guide channel number (0 = off), guide music, hardware decoding, volumes.
- Build dialog: progress bar, step text and a details log. Real FS42 errors are surfaced.

**TV mode** (`./getsome.sh tv`, `getsome/tv/`):
- One embedded libmpv instance (render API in a `QOpenGLWidget`), so only the current channel decodes.
- Live tune-in at the correct offset. Drift is corrected after loading, and a watchdog resyncs if playback stalls or drifts more than 3 s. The segment timer is a `PreciseTimer`.
- Procedural static with a hiss (the hiss is a second, audio-only mpv). Neon channel numbers with a CRT colour split and etched scanlines.
- HUD banner: channel · show · episode code and NFO title (or a movie's year, rating, runtime and genre) · up next.
- **Guide channel** (default 2): a scrolling grid for every channel, a rotating "NOW ON" box, a clock, and "♪ now playing".
- **Up-next bumpers**: about 10 s each, three animated styles drawn live over generated jingle clips, so they always name the real next show.
- **Intermission** on timed channels: next feature, countdown, what's later, and music.
- **MENU** key: audio track and subtitle picker; choices persist as preferred languages. On the guide, MENU picks the music.
- Keys: PgUp/PgDn, ↑/↓, number keys, L (previous channel), I (info), M, [ and ], F, Menu/O/Tab.
  **BACK** (Backspace, Back, Esc, Q or Stop) opens the **exit menu**: Back to TV / Quit to setup /
  Quit to desktop (closes after 20 s untouched). Remappable in `~/.config/getsome/keymap.json`
  (action `back`). Buttons with no action are logged as "unassigned key" to help map IR remotes.
- Exit menu plumbing: "Quit to setup" just ends TV mode when the setup window started it
  (`GETSOME_FROM_SETUP=1`; the window comes back to the front); when TV was started on its own it
  `execv`s `getsome setup`. "Quit to desktop" exits with code 10 (`EXIT_TO_DESKTOP`) and a setup
  window that started TV closes too.
- **Keeps the computer awake** while TV mode is on (`tv/awake.py`, D-Bus via `jeepney`): GNOME
  SessionManager (idle + suspend), freedesktop ScreenSaver, KDE PowerManagement, and logind
  `idle:sleep`. All are released automatically if the process dies. Settings: "Keep the computer awake
  while watching TV … until no button is pressed for N hours" (default 4, like a TV's auto-off).
- **Guide preview window** (top right of the guide): a second, muted, audio-less libmpv instance
  (`MpvWidget.enable_preview`) renders into a 640x360 FBO in the same GL context; the frame is read back
  (`preview_image`) and painted by `GuideRenderer._preview`. It tunes a channel live every N seconds
  (settings `guide_preview`, `guide_preview_seconds` = 8, `guide_preview_step` = 1/2/3/5), starting
  with the channel you came from, with a static burst between channels. It is stopped (`stop_preview`)
  as soon as you leave the guide, so outside the guide only the current channel decodes. The guide
  grid now starts lower (shorter), with smaller rows, and scrolls at 22 px/s (was 38).
- **Clean up channels…** (Settings → Maintenance only since 29 Nov; `cleanup.py`): finds leftover FS42
  configs not in the channel list (the cause of a "second channel 9" after a failed first build and a
  rename), channels whose build never finished, empty channels, and duplicate/guide-clashing numbers;
  fixes the ticked ones. Builds now drop leftover configs on the same number first, and a failed
  *first* build removes its half-made config.
- **"Switch shows every episode"** (`rotate_hours = 0`, channel or block): FS42 has no strict
  per-episode rotation (only random picks or splitting each hour by the clock), so `channel_writer._link_alt`
  writes one interleaved folder per context (`Alternating`, `Alternating_<block id>`) with links
  `NNNNN Show - S01E02.ext` (one entry of each show in turn; shorter lists wrap round; shuffled entries
  are shuffled at build time) and FS42 plays it as a single sequence. Before each rebuild
  `builder._alt_starts` finds where every in-order show is up to (start_pending pick → its old hourly
  sequence → the old interleaved folder → its start episode) and whose turn it is (`__first__`), and
  the folder is written starting there; the sequence then starts at index 0. Show tags used only inside
  an interleaved folder aren't linked separately (`Plan.used`). `fs42.display_title` strips the
  `NNNNN ` prefix; films in an interleaved folder are recognised by having no SxxEyy code.
- **Guide music in every style**: ten full-length (150 s) genre tracks (`assets_gen.GENRE_TRACKS`, two
  each of metal, rock, punk, reggae, ska) composed by the background composer with `beds.compose`.
  "Shuffle all (every style)" mixes them with the ten RPG tracks; "Shuffle RPG tracks only" keeps the old
  rotation. Long pieces change section every 8 bars (new chords + motifs, same key/tempo) with a drum
  breakdown in the third section.
- **Music beds** (`beds.py`): original short pieces in six styles: jrpg, metal, rock, punk, reggae
  (one-drop, skank, melodica) and ska (upstrokes, walking bass, horn stabs), each with its own groove and
  a seeded motif lead. Used by every card and product ad (each clip a different style) and, as 60 s
  loops in `runtime/beds/`, by intermissions (picked per gap from beds + the guide's RPG tracks).
- **Commercial pool v2** (`ADS_VERSION 4`): mostly **cards** now: show promos, **"Did you know?"
  trivia** built only from the owner's NFOs (premiere date + network, cast roles, seasons and years from
  episode `<aired>`, first episode, most frequent director, longest season, episode count; films:
  director, tagline, cast, studio), **"Tonight on N" lineups** (live from the schedule) and **"On this
  day / This week in TV history"** (episodes first aired on today's date, from `cards.json`'s
  `onthisday` table). Product ads are proper five-beat commercials (hook, reveal, selling points,
  testimonial with a cartoon face, price slam + call to action); Settings → Commercial breaks →
  "Fake product ads: A few (5 per channel, default) / Lots / None". Card carrier clips are
  `runtime/ads/card_<genre>_<15|20>_<n>.mp4`; per-channel links `card_*` + `cards.json`
  (old `promo_*` + `promos.json` from v1 still play until a rebuild).
- **Commercials** (per channel, off by default; editor row "Commercial breaks"): `ads.py` + `tv/ads_paint.py`.
  * Pool: 14 invented 90s/2000s products (food, soda, tech, kids, local, "hero" looks), channel IDs
    (2–10 s), one promo per show (title/year/genres/plot from `tvshow.nfo`, local `poster.jpg` /
    `fanart.jpg`, "TONIGHT AT 9:00 PM" looked up live), plus the owner's own ad folder (`own_*`).
    Generated ones are jingle carrier clips (`runtime/ads/`, `ADS_VERSION`) drawn over live, like
    the up-next bumpers. Per channel `fs42/ads/<slug>/` holds symlinks + `promos.json`; FS42
    `commercial_dir` points there. Break stings ("We'll be right back" / "Now back to…" / "Stay
    tuned") are FS42 pre/post bumps in `runtime/breakbumps/{pre,post}/`; TV mode only says "back to"
    when the show really comes next.
  * Placement: conf `commercial_free: false`, `break_strategy: standard`, `break_duration: 60`.
    FS42 cuts at chapter markers, else fades to black (`-b`, opt-in "also at fades to black", slow,
    cached). **A file with neither would be split evenly by FS42 (arbitrary moments, against the
    brief)**, so `builder._find_breaks` writes a whole-file chapter marked `getsome_end_only`
    (`fs42.mark_end_only`, via FS42's own `FluidStatements`) → all its ads go at the end. Those
    markers are cleared before a fade-to-black scan. Note FS42 puts a single break at the end, so a
    file needs at least 2 usable chapter boundaries (and enough ad time) for a mid-show break.
  * Room for ads: FS42 only makes ad time by rounding a show up to the schedule increment, so a
    back-to-back channel with commercials uses increment 5 (shows start on 5-minute marks; ~2–6 min
    of ads each). Timed channels fill their gap with ads, leftovers fall to the intermission/BRB slate
    (since 30 Dec TV mode lays commercials over any such slate longer than 10 s: "Countdowns never over 10 seconds").
- **Intermissions come in five looks**, picked per gap (`tv/intermissions.py`): sunset (original),
  film leader, movie-palace marquee, hyperspace, and a teletext-style text page listing the next few
  programmes. The wording switches between films and TV episodes.
- Off-air: SMPTE bars with a 1 kHz tone, or static, per channel; the INFO banner says when it's back.

**Engine glue**:
- `fs42.py` is the only module that touches FS42 internals.
- `channel_writer.py` turns a channel into FS42 JSON plus per-show symlink folders.
- `builder.py` runs FS42 builds for each channel, then lines up in-order shows with the clock.
- `media_index.py` reads TV and movie NFOs; `library.py` keeps the scan caches; `assets_gen.py` generates runtime media.
- `music.py` and `synth.py` compose the guide tracks and jingles in code.

**CLI**: `getsome setup|tv|demo|scan|add-channel|remove-channel|list|build [NAME…]|extend|upkeep|compose-music`.

**Session 3 additions**:
- **Steam** (`steam.py`, `getsome.sh`): owner reported Big Picture → sound but no picture. Under Steam
  (`SteamGameId`/`SteamAppId`/`SteamOverlayGameId`/`SteamEnv`), `getsome.sh` drops
  `gameoverlayrenderer.so` from `LD_PRELOAD` and restores `SYSTEM_LD_LIBRARY_PATH`; `steam.prepare_qt()`
  forces `QT_QPA_PLATFORM=xcb` (Steam is an XWayland window and can't hand Wayland focus over, so KWin
  kept our fullscreen window behind Big Picture), only if libxcb-cursor exists; TV mode raises/activates
  itself at 0.3/1.2/3/6 s; with no subcommand it opens TV mode. Writes
  `~/.local/share/getsome/logs/steam_launch.log`. Overrides: `GETSOME_STEAM_PLATFORM=wayland`,
  or set `QT_QPA_PLATFORM` in Steam's launch options. **Not testable in the sandbox: needs owner's verdict.**
- **Restricted channels**: `Channel.restricted` (editor checkbox next to Time blocks; no rebuild),
  `settings.restricted_pin` (default "69", Settings → Restricted channels). TV mode (`app._apply_lock`):
  mpv `vf=lavfi=[scale=160:-2:flags=area,boxblur=6:3]` + `hwdec=no` + mute while locked; overlay
  `overlays.paint_lock` (padlock, "RESTRICTED", PIN dots); bumper/intermission/card overlays are not
  drawn while locked; info banner says "Restricted channel"; guide hides its titles
  (`GuideRenderer.hidden`) and the preview window skips it. OK (or M) opens the PIN pad; digits, OK,
  Left = delete, Back = cancel, channel keys close it and tune. One correct PIN unlocks all restricted
  channels until TV mode closes (`TVWindow.unlocked`).
  **Lock schedule** (owner request): `Channel.lock_mode` "always" | "hours" with `free_from`/`free_to`
  (whole hours, may wrap midnight; `Channel.locked_at(hour)`). Editor row: "Restricted … all day /
  except from [9 PM] to [6 AM]". TV mode re-checks every 20 s (`_check_lock_schedule`), so a channel opens
  and re-locks by itself while you watch; the lock panel and banner say "Opens by itself at 9 PM".
  **Silent relock** (`TVWindow._tick_relock`, setting `relock_minutes`, default 120, 0 = never; Settings →
  Restricted channels "Lock again after … away from them"): after the PIN, restricted channels lock again
  once that many minutes *in a row* were spent on non-restricted channels (guide included). Being on any
  restricted channel resets the count, so staying on one keeps them open indefinitely. No message on relock.
- **Age ratings in the pickers**: `media_index.clean_rating` (`<mpaa>`/`<certification>`, prefers the
  `US:` entry, strips `Rated `/country prefixes), `Show.rating` / `LibShow.rating` (`CACHE_VERSION` 3,
  movie cache now versioned too → one rescan). `dialogs.mark_usage` draws the usage dot + the rating in
  **plain text** as one icon (`_badge`, `BADGE_SIZE`) so ratings line up like a column; the owner asked for
  no colour coding (colour stays the dots' meaning). Tiers (`rating_tier`, also numeric ages like FSK 16)
  only drive the filter. "All ratings" filter combo in both pickers.
  Blur softened after owner feedback ("a vague idea of the content"): `scale=200 + boxblur=4:2`, veil alpha 70.
- **Artwork** (`artwork.py`, `tv/art_paint.py`): finds TMM/Kodi art (poster, fanart, clearlogo/logo,
  banner, landscape, clearart, `<episode>-thumb.jpg`; films `<stem>-poster.jpg` …), cached.
  `artwork.for_programme(path)` resolves a catalog symlink to the show/film. Uses: break stings over the
  show's backdrop + logo (`sting_art`), ~half of up-next bumpers get style `"art"` when the next show has
  fanart or a logo (`upnext_art`, seeded by start time), and new pool cards (`ads.link_pool`):
  `card_spot_<tag>` (spotlight, 15 s), `card_stills_<tag>` (filmstrip of up to 6 episode stills with NFO
  titles, 20 s, needs ≥3 thumbs), `card_wall_N` (channel ID over scrolling poster columns, needs ≥2 posters).
  `ads_paint._image` now decodes at most 1920 px (posters on the wall 480 px) into a 90-entry LRU.
  The demo generates fake art for three of its four shows. New cards need a channel rebuild.

**Session 4 (20 Nov) tweaks** (owner feedback: everything working; asked for these):
- Generated ads, cards, IDs and break stings at a third of the volume: `ads.AD_VOLUME = 0.33` applied when
  the carrier clips are encoded, `ADS_VERSION` 5 (regenerated on the next build; ~-9.6 dB measured).
  Up-next bumpers, intermission beds and the owner's own ad clips are unchanged.
- Promo card ("coming up … tonight at 9:30", the owner's favourite): the live `find_when` lookup also
  fills `next_ep` (code · episode title) and `next_plot` (that episode's NFO `<plot>`, via
  `ads.episode_details`), drawn under the genres in place of the show's plot (which stays the fallback).
- Trivia: the episode-count facts ("this channel has N episodes", "season N is the longest") are gone, and
  "role is played by name" was replaced by "<actor> (<role>) stars in [all] N episodes of <show>. Catch them
  all here on Channel N!" (counted from `<actor>` in the episode NFOs, top 4 with ≥2 episodes; falls back to
  tvshow.nfo's cast "… stars as <role> …"). `show_facts` now takes the channel number. Needs a rebuild.
  The demo now writes an invented cast into its NFOs.

**Session 4, later:** git history squashed to one "Fresh start" commit (owner asked; the new updater
follows it). **Rebuild all channels…** button under the channel list and in Settings → Maintenance
(`MainWindow.rebuild_all`, asks first). Channels with commercial breaks now include `ads.ADS_VERSION`,
`ads.POOL_VERSION` and the product-ads setting in their build hash, so updates/settings that change the
commercials mark them "needs build" automatically (this update does that once for every commercial channel).
- **Auto-create channels…** (button under "+ New channel"; `autopop.py` + `gui/autopop_dialog.py`). Owner's
  choices: keep existing channels and use *every* show in the picked folders (even ones already on a
  channel; mainly for new setups like a Bazzite PC), films only on separate movie channels, no automatic
  PIN restriction, no time blocks. Page 1: tick/add TV and movie folders (added to the library settings,
  scanned with `ScanDialog` if the cache is stale). Page 2: counts (suggested: ~8 shows per channel but at
  least one per main genre with a few shows; films: one per main genre with enough films, max 8), first
  channel number (after the highest existing), "Commercial breaks on the new TV channels" (off), and an
  editable tree: double-click to rename/renumber, style combo per TV channel, untick titles, drag titles
  between channels (a show dragged onto a movie channel turns it into a TV channel; films dragged onto a TV
  channel become its films). Create, or Create & build. Clashing numbers/names are refused.
  Grouping: weighted genre overlap (`_WEIGHT`: distinctive genres count more than "drama"), + decade
  nudge, + rating strain; family vs mature never share a channel (so asking for too few channels can give
  more); average-linkage merging with a size-balance term. Names from the strongest genre not yet used
  (`TV_NAMES` / `MOVIE_NAMES`, invented, never real networks), "90s " / "2010s " prefix when ≥70% share a
  decade; "Kid Zone" for kid-safe groups with kids/family genres. Episodic genres → Shuffle Classics, else
  Series Marathon. `media_index.rating_tier` is now shared by the pickers and autopop.

**Remote OK button under Steam (20 Nov)**: owner reported OK stopped working in TV menus (Enter still
did). Menus were fine in code (tested Return/Enter/Select). Cause: the Big Picture fix forced an X11 (xcb)
window, and X11 can't deliver evdev key codes above 255: a remote's KEY_OK (352) and KEY_SELECT (353)
never reach the app. Now `steam.window_type()`: Wayland on a Wayland desktop by default (overlay/libs/raise
fixes stay), X11 in Game Mode (gamescope) or when Settings → Shortcuts → "When Steam starts it" =
"Compatibility window" (`settings.steam_window` "x11"). **Owner to confirm** that Big Picture still shows
the picture with the Wayland window; if not, the X11 fallback costs the OK key (a future fix would be
reading the remote via evdev, which needs input-device permissions).

**Home network: head-end + cable box (22 Nov)** (owner: watch on the Bazzite PC without a second library).
- `headend.py` (`getsome serve`, started by Settings → Home network → "Share my channels…", which also writes
  `~/.config/autostart/neon-cable-42-headend.desktop`; pid in data dir): ThreadingHTTPServer on 4242 + UDP
  4243 discovery (box broadcasts `NC42?`). Pairing: Settings shows a 6-digit code (`pair_code.json`, 10 min,
  closed when the dialog closes) → token in `config/cable_boxes.json`. `/api/call` whitelist (info,
  segment_at, programme_at, programmes, now_and_next, card_for, promo_for, on_this_day, episode_details,
  artwork) serialised with a lock; programmes carry their `episode()` result (NFOs are on the head-end).
  `/f/<token>/<quoted path>` serves files with Range, only under realpath'd roots (data dir, library/movie
  folders, channels' show/film/ad/infomercial folders). The server runs hourly upkeep and keeps the PC awake
  while a box streamed in the last 2 min. Fedora Workstation's firewall zone already allows 1025-65535.
- `cablebox.py`: `settings.cable_box` {host, port, token, name}. `install()` (run_tv) monkeypatches fs42.channels/
  segment_at/programme_at/programmes/now_and_next, ads.card_for/promo_for/on_this_day/episode_details,
  artwork.for_programme and model.load (restricted list); TV mode takes guide channel / PIN / relock from the
  head-end (`shared_settings`) and skips its schedule keeper. `media(path)` → URL for mpv (load and
  load_preview; locally generated runtime files stay local), `fetch(path)` → cached artwork for `_image`.
  Unreachable head-end → NoSignal ("can't reach the head-end"); no channels → "NO SIGNAL" message.
- Settings → Home network (`gui/network_dialogs.py`): share toggle, status, "Pair a cable box…", "Forget cable
  boxes", "Connect to a head-end…" (discovery list, address, code), "Stop being a cable box". The setup
  window's note says when it's a cable box.
- Tested in the sandbox with two data dirs on one machine (discovery, pairing, wrong code/token/path refused,
  Range, TV tuning/playing over HTTP, restricted lock, guide). **Untested: real two-PC LAN, Bazzite.** The box
  still needs libmpv + ffmpeg (it generates its own bars/music); if Bazzite lacks them, the AppImage (phase 2)
  solves it, or `rpm-ostree install mpv-libs`. In Steam Game Mode the box gets an X11 window (remote OK lost there).
- First real setup (cable box: Bazzite deck edition, GNOME, NVIDIA; boots to Game Mode): Bazzite ships ffmpeg; mpv-libs needed `rpm-ostree install` and a
  restart (getsome.sh now says so on Atomic systems). Fixed: the setup window's Watch TV refused ("Build a
  channel first") on a box with no channels of its own; `MainWindow._watch` now skips the local checks in
  cable-box mode, pings the head-end (`cablebox.hello`) and explains if it can't be reached.

**Watching away from home over Tailscale (28 Nov)**: discovery is a Wi-Fi broadcast and boxes keep the
address they paired with, so a box paired to the PC's home address can't reach it away from home. Now
`headend.tailscale()` finds the PC's Tailscale address (`tailscale status --json`, else any 100.64.0.0/10
interface address; cached a minute). Settings shows it next to the home address, the pairing-code window lists
both, and `/api/hello` (and so discovery) carries an optional `"tailscale"` field. The desktop "Connect to a
head-end…" list and the Android pairing screen add a "Tailscale: home and away" entry for it. Pairing with that
address works at home and away (Tailscale on on both). Older apps ignore the new field. Tested: detection with and
without Tailscale, hello JSON, the pairing window. **Untested: the Android build (GitHub only) and a real tailnet.**
If a box can't reach the Tailscale address, check that the PC's firewall zone for `tailscale0` allows port 4242.

**New films missing after a rescan (1 Dec, owner report)**: they were DVD rips, which VLC plays as discs.
The movie scan silently ignored disc images (.iso) and would have listed a VIDEO_TS folder's .VOBs as
separate "films". Channels need one file per film (exact length from ffprobe, starting part-way in, Range
streaming to boxes), so discs are not supported: `scan_movies(root, left_out)` now records every file or
folder it passes over with a plain reason (`DISC_DIRS` VIDEO_TS/BDMV, `DISC_IMAGES` .iso/.img…, unknown
file types not in `SIDE_FILES`, unreadable folders, a missing movie folder); `movies.json` keeps it as
`left_out` (`library.movies_left_out()`), and "Add movies" → Rescan shows how many were found and new, the
folders searched, and the left-outs (trailers and extras only as a quiet count; `EXTRA_REASONS`). New films
go straight into the open list. The owner is told to convert discs to .mkv (MakeMKV). Also fixed false
"extras": `EXTRA_SUFFIX` now needs the Kodi/Plex style (`-trailer`, `-short`, `.sample`), so titles ending
in "… Short" / "… The Other" stay; `is_extra_name` never drops an SxxEyy episode; "Other"/"Shorts"/"Scenes"
folders (`AMBIGUOUS_DIRS`) are extras only inside a film's own folder, not at the top. More video types
(.m2t, .mk3d, .qt, .mxf…). CACHE_VERSION not bumped (format unchanged; old caches just miss a few films).
Idea if wanted later: convert disc rips to .mkv into the app's own data folder (never next to the media).
Then the owner said they were already .mp4, so this wasn't the cause; still unknown. Added `scan-movies
[--find WORDS]` (CLI fallback): rescans like the GUI, prints found/left-out, and for every file whose name
has the words (in the movie folders, ~ and /run/media, /media, /mnt) says OK + listed title / NO + reason
(incl. hidden dot-folders) / "--" not inside any movie folder. **Waiting on the owner's output.**

**Sharing service vanished when TV mode closed (8 Dec, cause of "both boxes lose the head-end")**: the owner's
logs: no Wi-Fi drop, no sleep, no OOM, no traceback; headend.log just stopped, and the journal showed TV mode
(run from Steam) closing at that moment; afterwards no `serve` process. The service had been (re)started from
the setup window / TV mode opened in Steam (`ensure_current` after the update, "Start sharing again"), and
Steam ends all of a game's processes when it quits, `start_new_session` or not. Fix: `headend.enable()` starts
it with `systemd-run --user --collect` (`_start_detached`, a transient user unit `neon-cable-42-headend-<time>`
/ `xcable-…`, GETSOME_*/XDG_*/PATH passed, stdout/stderr appended to headend.log); falls back to the old
Popen when systemd-run is missing or refuses. `headend.keep_running()`: setup window start and TV mode on the
head-end (every 2 min) restart a ticked-but-stopped service. `serve` logs "stopped by signal N" on
TERM/HUP/INT. Also: `/f/` and `programme_details` accept FS42's work-folder-relative paths (a box asked for
`catalog/…` and was refused). The Wi-Fi power-saving work above is kept (it was a reasonable guess, not the
cause). Tested in the sandbox: fallback path, keep_running, signal line, relative path → 206. **Untested:
systemd-run on the real PC** (the sandbox has no user systemd).

**Left / Right side panels on cable channels (8 Dec, owner request)**: Left = what's on now, Right = the
channel's next 24 hours; the opposite arrow, BACK or OK goes back to TV. `tv/sidepanel.py` (see-through panel
down one side, data loaded in a thread, "Looking…" until then; repainted through `animating()`), keys in
`TVWindow._handle` (before BACK; digits close it and tune; mute/volume/fullscreen pass through; menu/info/last
close it and work as usual), `_side_ok()` = not on built-in screens (guide, On Demand, Music, Audiobooks,
VacuumTube, news). Info: Up/Down change channel and the panel follows; schedule: Up/Down scroll. A restricted
channel shows "Restricted channel" only. Data: `programme_info.details(path)`: episode NFO (title, plot, aired,
runtime, director, credits, actors = this episode's cast; no episode actors → tvshow.nfo cast as "STARRING";
no plot → the show's), movie NFO, and `tech()` from ffprobe (480i/720p badge from height or width×9/16 and
field_order, codec, fps, aspect, audio codec/layout/language, tracks, size, bitrate). Head-end call
`programme_details` (NO_LOCK, only under the channels' roots); an older head-end → `episode_details` fallback.
Android box: not done (it doesn't use Left/Right for this yet). Tested in the sandbox: demo channels, both
editions, and a cable box against a head-end (keys open/close/scroll; interlaced MPEG-2 test file → "480i").

**Releases are automatic (8 Dec, owner's choice)**: `.github/workflows/appimage.yml` also runs on every push
to the main branch (not for `*.md`-only pushes or a last commit with `[no release]`); a `version` job picks the
next free `vYYYY.MM.DD[.N]` (UTC date) and the build/apk/publish jobs use it. Tags and "Run workflow" still work.

**Both boxes lost the head-end at once (8 Dec, owner report)**: head-end PC on and awake, both boxes (one
paired on the home address, one on Tailscale) disconnected together; restarting the head-end or the boxes
didn't help, opening the browser on the head-end did. The head-end is on **Wi-Fi**, its network icon showed
connected but spinning, no wallet/keyring prompt. Reading: Wi-Fi power saving: an idle card dozes and misses
incoming connections until the PC sends something itself. Fixes: (1) `wifi.py` (nmcli; `iw` when present)
finds the active Wi-Fi connection and its power saving; Settings → Home network shows "Keep Wi-Fi awake" when
sharing is on and power saving is on: `nmcli connection modify <uuid> 802-11-wireless.powersave 2`, then
`device reapply` or `connection up` (polkit may ask for the password; permanent). (2) the sharing service
nudges every `NUDGE_SECONDS` (20 s): one tiny UDP packet to the router (default route) and to every address a
paired box used in the last day (port 9, discard), so the card and the network's address tables stay awake
even before the fix. (3) `headend.log` says at start whether the PC is on Wi-Fi and if power saving is on.
Tested in the sandbox with a fake nmcli (detection, modify + reapply fallback, row hides afterwards) and a
real service (nudges reach a paired box's address every ~20 s). **Waiting on the owner: does it stay
connected after pressing "Keep Wi-Fi awake"?** If not, next suspects: the router's client isolation / DHCP
lease change (a box could rediscover the head-end by broadcast and update its address).

**Box came back with only VacuumTube and the news channels (3 Dec, owner report)**: during a long "find the
real act breaks" rebuild on the head-end, the Bazzite box (news switched on) froze mid-stream; after
restarting TV mode it had only its own channels (VacuumTube, news). A second box (Fedora, no news) kept playing.
Cause of the empty line-up: `cablebox.install()` asked the head-end for `info` once (8 s timeout) and on
failure carried on with an empty line-up and no guide/On Demand/Music/Audiobooks numbers. The "NO SIGNAL" card
only showed when there were no channels at all, so the box's own local channels hid the problem, and the
2-minute line-up check was the only way back. `info` also waited behind every other FS42 query on the
head-end's lock (a busy head-end, with slow queries queued from two boxes, can easily take more than 8 s).
Fixes: `install()` keeps asking for up to `STARTUP_WAIT` (20 s); `cablebox.connected()`; TV mode that started
without the head-end shows "NO SIGNAL / can't reach the head-end yet - still trying", checks every 10 s, and when
the head-end answers takes its line-up and tunes to the remembered channel (`_first_index`; if the owner had
already tuned to a local channel meanwhile, it stays there with "CHANNEL LINE-UP UPDATED"). Head-end: `info` is
in `NO_LOCK` (it only reads FS42's in-memory station list, now loaded in `serve` before any thread asks, plus
our json files). Tested in the sandbox: box started with the head-end off → NO SIGNAL card → head-end started
→ box on its remembered channel within 10 s; `info` answered in 0.01 s with the lock held; normal start
unchanged. **Not explained yet: the freeze itself.** Likely candidates: the head-end's drive and processor
busy with the act-break scan (ffmpeg reads whole episodes from the same external drive that streams), and box
calls to the head-end run on TV mode's main thread (up to 6 s each), so a slow head-end can stall the picture.
Waiting on the box's `logs/tv.log` / `tv.log.1` from that session. Possible follow-up: move the box's
head-end calls off the main thread.

**Boxes stuck on the old line-up after rebuilding (30 Nov, owner report)**: the sharing service restarts
itself when the channels change (FS42's StationManager is a borg singleton that loads the confs once per
process), but it restarted every 15 s while confs changed and, after 3 restarts in 2 minutes, set
`auto_restart = False` for the rest of its life. A "Build all changed" of several channels rewrites confs
one after another, so it hit that and kept serving the old line-up; restarting the setup window or boxes
didn't help (`ensure_current` only compared the code version). Now: the keeper (every 5 s) restarts only
when the line-up has stayed unchanged for `SETTLE_SECONDS` (20 s; 2 min after 3 quick restarts, never
"off") and no build holds `upkeep.lock` (`_building()`, another live pid). The pidfile's 3rd line is a hash
of the line-up the service loaded (`_lineup_signature`, the confs/channels.json/settings.json part of
`_signature`, so a git setup window and an AppImage service don't disagree), and `ensure_current` restarts
a service whose hash is stale. Tested in the sandbox: rename + build → box sees it ~20 s later, one restart;
a 90 s "build" (lock held, confs touched every 15 s) → no restarts during, one after; stale pidfile → restart.

**TV mode crashing silently (29 Nov, owner report: new Fedora laptop cable box, AppImage, "Watch TV does
nothing")**: no warning, so the head-end answered `cablebox.hello` and TV mode itself died. Not reproduced
in the sandbox (git copy, a test head-end and box on one machine: TV starts on every built-in channel and a
built one). The setup window threw away TV mode's output, so now `_start_tv` writes it to `logs/tv.log` (the
run before is kept as `tv.log.1`), and if TV mode exits with an error (anything but 0, EXIT_TO_DESKTOP, or
-15 from Settings restarting it) the setup window shows "TV mode stopped" with the log's last lines.
`EXIT_TO_DESKTOP` moved to `tv/__init__.py`: reading it from `tv/app.py` loaded libmpv, so a broken libmpv
crashed the setup window as well. **Cause found** (the laptop's log): `OSError: libXpresent.so.1: cannot open
shared object file`. `build_appimage.sh` skipped every `libX*`/`libxcb*` library, but only core X11 (libX11,
libX11-xcb, libxcb, xcb-dri2/3: in `excludelist`) is on every desktop; the PCs that worked had mpv installed,
which brought the rest. Now the smaller X11 extension libraries libmpv/ffmpeg use (libXpresent, libXss, libXv,
libXrandr, libXi, libXcursor, libxcb-shm/-shape/-render/-xfixes...) are bundled, like the AppImage project
does. Checked in the sandbox: they're bundled and libmpv loads from them. **Waiting on the laptop's test.**

**Sharing service robustness (23 Nov, owner report: after the last updates the PCs can't see each other)**:
not reproduced in the sandbox (real path via getsome.sh + venv: enable → ensure_current → self-restart all
answer on 4242). Hardening: `serve` logs to `logs/headend.log` (rotating; `enable()` also sends the
process's stdout/stderr there, so start-up crashes are kept; no duplicate lines); binding the port retries
for 10 s (a copy being replaced may still hold it: before, the new copy died silently and nothing was
shared); restarts are counted through execv (`GETSOME_HEADEND_RESTARTS`), >3 in 2 min → stay up without
auto-restart; the service's own hourly upkeep refreshes the signature so it can't restart itself in a
loop. Settings → Home network shows "Sharing is ticked, but the sharing service isn't running" with the
last logged problem (`headend.last_error`) and a "Start sharing again" button. **Waiting on the owner's
headend.log if it still fails.**

**Blurred sides for 4:3 (23 Nov, owner request)**: TV MENU row SIDES: Black bars / Blurred picture
(`settings.side_fill`, one global choice). `TVWindow._apply_sides` (after `_apply_zoom` on every playback
restart and on menu changes) builds `_sides_filter()` only for features (`_zoom_key()`), in Normal / Force 4:3 /
Force 16:9, when the picture is narrower than the screen (`player.video_params` dw/dh, NOT `player["video-params"]`,
which python-mpv maps to options/): lavfi split → bg scale 320x180, boxblur 10:2, eq darker, scale to W×H
(screen aspect, H = video height ≤ 1080) | fg scaled to its aspect at H → overlay centred. Force 4:3/16:9 drop
`video-aspect-override` while the filter runs (it already makes the shape). `_update_vf` is now the single place
setting mpv `vf` (+ `hwdec=no` while any filter runs): the restricted lock blur replaces the sides while locked.
Tested: 4:3 clip fills the width with blurred sides, middle sharp; 16:9 clip untouched; lock still blurs.

**Blurred top and bottom too (14 Dec, owner request: the TV is 16:10)**: the MENU row is now BARS: Black / Blurred
(same `side_fill` setting, no migration). The shape maths moved to `tv/barfill.py` (`bar_fill_graph`, no Qt/mpv,
tested by `tests/test_barfill.py`: `python3 -m pytest tests`). Narrower than the screen: sides, as before (same
graph). A little wider than the screen up to `WIDE_LIMIT` 1.9:1 (16:9 and 1.85 on a 16:10 TV): picture full
width, blurred bars top and bottom. Wider (2.35/2.39 "21:9" films): plain black bars, on purpose. Within 3% of
the screen's shape: nothing. A wide film stored as a 16:9 file with black bars baked in counts as 16:9, but the
blurred copy of its own black bars is black, so it looks like plain black bars (checked with ffmpeg); no crop
detection. **Confirmed by the owner (21 Dec).**

**Cable box showed the old line-up and buffered a lot (23 Nov, owner report)**: the head-end service
(`getsome serve`, started once at login) never reloaded: FS42's StationManager keeps the station list in
memory and the process kept its old code, so after the owner rebuilt everything it served the old channels,
whose catalog links were gone (the box retried and buffered). Fixes:
- `headend.serve` keeper checks `_signature()` (git HEAD, FS42 confs + mtimes, channels.json, settings.json)
  every 15 s; on change it shuts the server down and `execv`s itself (same pid, fresh FS42 state, new code).
- pidfile now "pid\nHEAD"; `headend.ensure_current()` (setup window start) restarts a service that runs older
  code (or has an old-style pidfile), so the update reaches services started before this fix.
- Box: `cablebox.refresh()` + `TVWindow._refresh_lineup` every 2 min (new channel list, restricted set, guide
  channel/PIN; stays on the same channel number, re-tunes if it's gone; banner "CHANNEL LINE-UP UPDATED").
  mpv network buffering on the box: cache=yes, demuxer-max-bytes 300MiB, readahead/cache-secs 30.
Tested in the sandbox: removing a channel and building a new one on the head-end restarted the service by
itself within ~15 s and the box's line-up followed.

**Commercials inside episodes (23 Nov)**: owner: scanning by default takes hours on a library, so the
**default is typical positions**: `breaks.typical(duration)` (<8 min none; <16 min middle; <35 min 12/52/88 %
= cold open | act 1 | act 2 | tag; <56 min 9/28/48/68/87 % = teaser + acts; longer every ~15 min), instant.
Per channel "find the real act breaks (slower first build)" (`Channel.black_detect`, now part of the
channel hash) uses `breaks.find` (silencedetect on audio → 3 s blackdetect at each of the 14 longest
silences; silent *and* dark, ≥90 s apart; falls back to typical if nothing found). `breaks.plan` caches per
file (size+mtime) with mode typical/detected in `breaks_cache.json` (VERSION 2); detected is never
downgraded; FS42's own earlier fade-to-black points (not in our cache) are kept. Chapters always win.
`fs42.set_break_points` writes FS42's break_points table in its own segment format and drops our end-only
chapter. Tested: 22-min episode in a half-hour slot → cold open 2:40, act 1, act 2, tag ending at 29:40
(build 6 s); detector on a test episode found both act breaks, ignoring a silent-not-dark and a
dark-not-silent decoy. `ads.POOL_VERSION` 3 → commercial channels rebuild once (fast with typical).
Channel editor: own-ads-folder button removed (Settings → Commercial folders); older channels' `ad_folder`
stays with a "Stop using … on this channel" button.

**Library scan fixes (23 Nov, owner report: new shows, some without NFOs, not appearing after Rescan)**:
- Show picker's Rescan now refreshes the open list in place (`ShowPicker._fill`), keeps ticks, says how many
  new shows; it used to only say "reopen Add shows". `ensure_library` rescans by itself when
  `library.has_new_folders()` (show folders on disk the last scan didn't see).
- `media_index.find_shows` opens category folders ("TV shows/Documentaries/…": no videos at its top level,
  not a show itself, ≥2 sub-folders with videos or show layout; `_category_shows`) into their shows.
- `scan_show`: a show with only season-0 "specials" (TMM's half-matched documentaries) plays them.
- More video types (`VIDEO_EXTS`: m2ts, mts, vob, 3gp, rmvb, rm, asf, f4v, m2v, ogm, mpe, dv). FS42 only
  catalogs mp4/mpg/mpeg/avi/mov/mkv/ts/m4v/webm/wmv (media_processor.VIDEO_FORMATS), so links are named with
  `media_index.fs42_suffix` (vob/mpe/m2v→.mpg, m2ts/mts→.ts, others→.mkv); players probe by content.
  Also for own-commercial links.
- Folders without episodes are recorded (`library.skipped()`, cache key "skipped" with a plain reason from
  `why_no_episodes`) and listed under the picker as "Not listed: …".

**Picture / zoom in the TV menu (23 Nov, owner request)**: MENU has a PICTURE row (`menu.ZOOMS`): Normal,
Zoom (mpv `panscan=1`: a 16:9 picture boxed inside a 4:3 frame fills the screen), Cinema zoom (panscan 1 +
`video-zoom=log2(2.35/1.78)`), Stretch (`keepaspect=no`), Force 4:3 / 16:9 (`video-aspect-override`).
Remembered per show/film in `settings.zoom_by_show` (key from the file name: show title before " - SxxEyy",
else the film's file name; same on every channel; Normal removes the entry). `TVWindow._apply_zoom` runs on
every playback restart: features get their show's mode, commercials/cards/bumpers/images play Normal.
Measured in the sandbox on a windowboxed clip: Normal 160-1119×90-629, Zoom/Cinema full screen, Stretch and
16:9 full width with the clip's own bars, 4:3 = Normal.

**Film cards before features (23 Nov, owner request)**: the countdown screen only shows for the last 3
minutes (`tv/app.CARDS_BEFORE` = 180). In a longer gap before a film, `TVWindow._intermission` starts a
thread (`_film_cards`) that collects up to six films coming up on the channel in the next 36 h (next
feature first) via `fs42.programmes` + `ads.movie_card(path)` (title, year, rating, runtime, genres, NFO
plot/tagline, `movie_facts`, `artwork.movie_art`; finds the film in the movie-library cache by file name,
because catalog links resolve symlinks). `bumpers.paint_intermission` draws `art_paint.film_cards`
while remaining > 180 s: 12 s per card ("coming up": backdrop Ken Burns, poster, logo/title, meta,
tagline, synopsis, when-bar "NEXT · 9:00 PM / TONIGHT AT / TOMORROW AT / <WEEKDAY> AT"; "did you know?":
fact + poster), fades between cards, corner "FEATURE PRESENTATION IN mm:ss". Gaps before TV episodes are
unchanged. Cable boxes get `movie_card` from the head-end.

**Commercial folders in Settings (23 Nov)**: `settings.commercial_folders` (list, edited like the library
folders). `ads.link_pool` links every video in them (subfolders, no dot-files, de-duplicated) as `own_NNN`
after the channel's own `ad_folder`, for every channel with commercial breaks. `ads.commercials_signature()`
(folder list + every subfolder's mtime, cached 10 s) is part of `channel_hash`, so adding/removing folders
or clips marks those channels "needs build" (and, once, every commercial channel after this update).
The head-end serves files from these folders to cable boxes.

**New-channel flow (23 Nov, owner request)**: name comes last. `NewChannelDialog` = style + number only
(placeholder name "Channel N"); then the picker; then `NameChannelDialog` (pre-filled with the first
show's title / film's title, selected; empty or untouched = that suggestion; a taken name is suggested as
"… 2"). `dialogs.enter_presses(dialog, ok)` makes Enter press only the "continue" button (the style
cards are QPushButtons and used to catch Enter) in the new-channel, name and both picker dialogs.

**XCable edition (23 Nov)**: the owner wanted a second, separate install for a separate library, hard to
confuse with Neon Cable 42: "premium cable" (black and gold, gentleman's club), groovy bass-led jazz,
no restrictions by default. Built as an edition of the same code (see CLAUDE.md "Two editions"):
- `xcable.sh` → `GETSOME_EDITION=xcable`; `paths` gives name/slug/launcher and the XDG folders; desktop
  entries, Wayland app id, head-end autostart and ports (4252/4253; discovery ignores the other edition),
  Steam shortcut matching (`paths.LAUNCHER` in Exe) and updater restart all follow it. Settings default
  `ads_products` = "none" in XCable.
- Look: `brand.QColor` subclass replaces PySide's QColor in every drawing module (tv/*, gui/theme,
  schedule_editor, steam_art, desktop icon); hue mapping magenta→gold, cyan→champagne, violet/navy→dark
  oxblood, yellow→amber, greens→olive gold, whites→ivory (copies of mapped colours aren't re-mapped;
  PySide can't copy a Python QColor subclass directly, so copies go by value). Stylesheet via
  `brand.restyle`. Fonts Limelight (numbers/headings) + Playfair Display (text) with lining figures
  (`QFont.setFeature("lnum")`, Qt ≥ 6.7). Picker usage dots stay green/yellow (meaningful).
- Music: `beds.JAZZ_GENRES` lounge (walking upright, brushes + swung ride, Rhodes Charleston comping, sax),
  groove (16th slap bass with pops, funk drums with ghost notes, Rhodes stabs, sax), velvet (slow: lazy
  upright, rim, Rhodes pad, vibes); bass mixed up front. XCable's guide tracks (`assets_gen.GENRE_TRACKS`,
  eight invented titles, "Shuffle all (late-night jazz)"), card/intermission beds, up-next jingles and
  break stings/IDs use them; `ads.intermission_beds` only returns the edition's styles.
- Art: Steam cover "X" over "CABLE", "XCABLE" logo/banner, TV icon with "X"; tagline "LATE-NIGHT PREMIUM CABLE".
- Untested by the owner. Possible follow-ups: Art Deco versions of the bumper/intermission scenes (they are
  recoloured synthwave now), jazzier sign-off clip.

**Remote OK button in Game Mode (23 Nov)**: on the cable box (Bazzite deck edition, Game Mode) OK did nothing:
gamescope runs apps under XWayland and X11 can't receive key codes above 255 (KEY_OK 352 / KEY_SELECT 353).
Fix: Settings → Remote control → "Fix the OK button…" runs `remote_helper.py install` as root via
`pkexec /usr/bin/python3 -I` (stdlib only). It listens (≤25 s) on keyboard-like `/dev/input/event*`
(from `/proc/bus/input/devices`) for KEY_OK/KEY_SELECT preceded by MSC_SCAN, writes
`/etc/udev/hwdb.d/70-neon-cable-42-remote.hwdb` (`evdev:input:b<bus>v<vendor>p<product>*` +
`KEYBOARD_KEY_<scan>=enter`, one block per remote), then `systemd-hwdb update` + `udevadm trigger`.
"Remove the fix" deletes it. Nothing typed is stored. Receivers that don't report scancodes can't be
remapped this way (the dialog says so). Tested with a fake event device; untested on the real remote.

**Mark for deletion… (29 Nov; replaced "Remove all channels…" of 22 Nov)**: channel-list button (where
"Clean up channels…" was) and Settings → Maintenance. `DeleteChannelsDialog`: a tick box per channel, Select
all / Select none, "Delete N channels" (danger), then a confirmation box with Cancel as default.
`MainWindow.delete_channels` refuses while TV mode runs. `cleanup.remove_channels` removes the ticked ones
(`builder.remove_channel` + their commercial pool); ticking every channel runs `cleanup.remove_all`, which removes every channel via `builder.remove_channel`
(FS42 `-x` + conf + link folders), then leftover Neon Cable 42 confs, then the per-channel commercial pools
(`fs42/ads/<slug>`, symlinks + json) and empty catalog folders, with a progress dialog. Media, settings,
library caches and runtime media are kept.

**Game controllers in TV mode (20 Nov)** (`tv/gamepad.py`): reads `/dev/input/js*` (joydev; readable by
the logged-in user via uaccess, no packages), non-blocking, polled every 16 ms, rescans every 2 s for
hot-plug. Buttons/axes are identified by evdev code via JSIOCGBTNMAP/JSIOCGAXMAP (falls back to xpad order),
so layouts match across Xbox/PlayStation/8BitDo. Map (`BUTTONS`): A/south OK · B/east Back · X/west Info ·
Y/north previous channel · Start Menu · Back/View/Select "guide" (new action: jump to the guide channel,
again = back) · LB/RB channel down/up · d-pad/left stick channel up/down/left/right with key-like repeat
(0.45 s, then every 0.16 s) · LT/RT volume (only axes resting at -1, so a cheap pad's right stick on Z/RZ is
ignored). Only acts while the TV window is active. `TVWindow._handle(action, key)` is now the single input
path for keys and controllers; `_duplicate` drops the same action from key+pad within 0.15 s (Steam Input
keyboard templates) and `Gamepads._emit` the same action from two pads within 0.12 s (Steam's virtual pad).
PIN pad with a controller: Up/Down picks a digit (shown in a pink circle), Right moves on, Left deletes,
OK confirms (the pending digit counts). Not remappable yet (keymap.json is keyboard only).

**Steam library artwork** (owner asked for it to "just appear", like RetroDECK / Steam ROM Manager):
- Settings → Shortcuts → **Add to Steam** (`steam_shortcut.add_to_steam`): for every Steam account
  (`userdata/<id>`, not 0; roots `~/.steam/steam`, `~/.local/share/Steam`, Flatpak `~/.var/app/com.valvesoftware.Steam/…`)
  adds a shortcut to `config/shortcuts.vdf` (own binary-VDF reader/writer, round-trips Steam's bytes exactly;
  backup `shortcuts.vdf.before-neon-cable-42`; atomic replace): AppName "Neon Cable 42", Exe/StartDir quoted
  `getsome.sh`, LaunchOptions `tv`, appid = crc32(exe+name)|0x80000000, icon = our `_icon.png`. Refuses
  while Steam runs (`/proc/*/comm` steam/steamwebhelper; Steam rewrites shortcuts.vdf on exit). An existing
  shortcut of ours (Exe contains `getsome.sh` or the name matches) is never duplicated; only missing art added.
- **Startup safety net** (`ensure_artwork`, 3 s after the setup window or TV mode opens): any Steam
  shortcut of ours without artwork gets the missing images (only files in `config/grid/`, safe while Steam
  runs, shown after a Steam restart). Never overwrites images the owner set (any of png/jpg/jpeg/webp).
- Art (`steam_art.render`, drawn in code): `<appid>p.png` 600x900 cover, `<appid>.png` 920x430, `_hero`
  1920x620 (no text; Steam overlays the logo), `_logo` transparent, `_icon` (the app's TV icon).
- Limit: Steam never asks an app for art when the owner adds it by hand; the safety net covers that
  case after one launch. A hand-added shortcut keeps its own launch options and icon (we don't edit
  shortcuts.vdf while Steam may be running). `GETSOME_STEAM_ROOT` points the module at a test folder.

## Decisions made (and why)
- **Our own Qt front end over an unmodified FS42 submodule** (owner approved). FS42's player can't layer neon and static over video cleanly. FS42 can still be updated by bumping the submodule; only `getsome/fs42.py` should need changes.
- **Symlink folders per show**, named `Show Title - S01E02.ext`, built from the NFO season and episode numbers. FS42 sorts sequences by path (which would put Season 10 before Season 2) and takes titles from file names. Specials (season 0), extras and trailers are skipped. Folders without NFOs play in natural name order, and the HUD shows the cleaned file name.
- **Display titles come from our NFO data**, not FS42's: FS42 title-cases names ("Bob'S Burgers").
- **Sequence line-up after every build**: FS42 starts new schedules at **midnight**, so a channel built in the evening has already "used up" episodes, and rebuilds would skip ahead. `builder.py` measures which episode airs next and shifts FS42's sequence index, normally in one extra pass.
- **FS42 exits 0 even when a step fails**, so `builder._run` parses its output for "Failed to…" and "Error…".
- **Commercial-free scheduling for now** (`schedule_increment` 0 for back to back, 30 or 60 for timed starts). Timed gaps fall through to `be_right_back_media` (`runtime/intermission.png`) because the channel's `bump_dir` points at `runtime/nobumps/`, which holds only a 3-hour placeholder clip that never fits a gap.
- **Up-next bumpers** are FS42 `end_bump`s pointing at `runtime/upnext/` (10 s jingles). TV mode recognises `upnext_N.mp4` and draws the matching animation.
- **Software video decoding by default** (`hwdec: no`), with "auto-safe" as an option. The black-frame scare during development turned out to come from the sandbox's software GL, not from hwdec.
- **Guide music**: 10 *original* tracks in an RPG synth/metal style. Copyrighted melodies are never reproduced (owner understands). The composer runs as a separate low-priority process with pid-checked locks, writes about 1 MB of `.m4a` per track, and logs to `~/.local/share/getsome/logs/music.log`.
- **Bumper visuals are drawn live** rather than pre-rendered, so they're always accurate, even when you tune in mid-bumper.
- **Fonts**: Monoton and Tilt Neon (SIL OFL), bundled. VCR OSD Mono was avoided because its license isn't open.

- **Time blocks map onto FS42's hourly slots** (`channel_writer.plan` / `make_conf`). Every show folder
  used anywhere on a channel (rotation or blocks) is **one** FS42 tag, so an in-order show keeps a single
  place in its sequence wherever it airs. Block films get their own tag `Movies_<block id>`
  (`fs42._is_movie` matches both). Infomercials are tag `Infomercials`. `week_grid()` is the single
  source for what each hour holds; the GUI draws it, `make_conf` turns it into slots.
- **Sign-off** is FS42's `{"event": "signoff"}` on the first off-air hour after on-air hours; the other
  off-air hours are left empty, so FS42 plays `off_air_video` (`bars_tone.mp4` or `static.mp4`).
- **Line-up with blocks** (`builder.py`): "what airs next" only counts programmes starting in the hours
  where that show runs as a sequence (`_sequence_hours`, read from the conf), looks 8 days ahead so weekly
  blocks are found, and only shows that were already in order keep a place (a shuffled show switched to
  in order starts at its start episode).
- **Upkeep and builds share a pid lock** (`upkeep.schedule_lock`, file `fs42/upkeep.lock`), so the setup
  window and TV mode never run FS42 on the same channel at once. A rebuild of an expired channel
  applies any unbuilt edits too.

## Known issues / risks
- **Untested by the owner**: the audio/subtitle menu on real multi-language files, the hwdec option, the IR remote (key names not yet reported), the movie-channel intermission at real lengths, and the mixed films + shows channel.
- **Untested by the owner (newest, commercials)**: real chapter files, the fade-to-black scan on the
  real library (could take hours the first time), ad-pool variety over a long evening (FS42 sometimes
  repeats an ad within one break), promo artwork from real TMM folders.
- **Untested by the owner (newer)**: keep-awake on real GNOME/KDE (tested only against a mock D-Bus;
  logind could not be tested in the sandbox), the exit menu with the IR remote's back button, the new
  intermission looks on a real TV.
- **Untested by the owner (new)**: time blocks, broadcast hours, sign-off, the static and infomercial
  off-air modes, and schedule upkeep on a real library.
- **Back-to-back channels don't start blocks exactly on the hour**: the programme running at 7:58 finishes
  first, so an 8 PM block may begin at 8:10. Choose "On the hour" start times for punctual blocks.
  Likewise sign-off waits for the current programme to end.
- Blocks are whole hours only (FS42 schedules in hourly slots).
- Broadcast hours are the same every day (no separate weekend hours yet).
- If a schedule expired while the external drive is unplugged, the upkeep rebuild fails (logged) and the
  channel stays off air until the drive is back and the setup window or TV mode is opened again.
- With a small selection, FS42's random pick can repeat a film twice in a row.
- A film in a channel's films **and** in a time block's films is two pools (tags `Movies`, `Movies_<block>`),
  each with its own play count, so it can air from each within a short time (see "Play counts kept through a Build").
- With very short content (under about 15 min), timed channels quantize to 5-minute starts (FS42 `_calc_target_duration`).
- The guide fetches at most 40 programmes per row; fine for real lengths, but cluttered with tiny demo clips.
- Multi-episode files take the first `<episodedetails>` block for their numbering.
- The first library scan of a big external drive takes about a minute (cached afterwards). The library cache is versioned (`CACHE_VERSION = 2`) so new fields trigger a rescan.
- `start_pending` on the in-order Movies pseudo-entry is unused: it always resumes, or starts from the earliest film.
- Build time: roughly 1 minute per channel the first time, mostly FS42 probing files (cached afterwards). The line-up pass adds one more `-x`/`-w` round.
- Dev sandbox only: Xvfb sometimes dies between long jobs (restart it), and llvmpipe randomly renders mpv video black for a whole run (standalone mpv does the same). Neither applies on real hardware.

## Owner feedback
**Session 3 feedback (19 Nov):** in-between bumpers good; trivia, upcoming shows and everything using
their artwork "looks great"; generated product ads "comically bad", leave them for now (they plan to
collect real commercials for the own-ads folder), lean on title cards and artwork transitions instead
(done). Adding to Steam works, but Big Picture launch gave sound and no picture (fix pushed, awaiting test).

**Confirmed working by the owner:** clean-up button, guide preview window, the usage dots in the pickers,
the new-episode check, every-episode rotation, schedule upkeep, update button, exit menu.

**Still open / waiting on:**
- ✅ Steam Big Picture: owner says "flawless". ✅ Restricted channels look good (asked for softer blur
  and lock schedules: done, awaiting their check).
- Artwork cards/transitions on the real library.
- Verdict on the six music styles. Earlier music note: "could be more metal and muddy".
- Whether the app-menu entry now shows in their start menu (Settings used to be taller than the screen,
  hiding the button; fixed, plus a KDE menu refresh). The owner seems to be on **KDE Plasma** ("start
  menu", "Multimedia" folder).
- IR remote: key names never reported; the exit menu listens on Backspace / Back / Esc / Q / Stop.

## Next steps (recommended order)
0. **Confirmed by the owner (11 Dec):** the AppImage, Audiobooks, Music On Demand, the news channels,
   time blocks and the commercials are all tested and working, as are VacuumTube (1) and RetroDECK (98).
   **Voice search** is parked (see "Voice search (parked)"). The owner's idea for channel 1 (subtitles for
   audiobooks) is skipped for now, owner's call. The air-mouse click fix ("Remote OK does nothing") is
   written but held back at the owner's request. Channel 99 is free and has no plan yet.
1. **Owner feedback round** on Steam, PIN lock and artwork cards; tune whatever they flag. Possible
   follow-ups: "Fake product ads" default to None once their own ad folder exists; an artwork intermission
   look for movie channels (poster + fanart); lock badge on restricted rows in the guide.
2. ~~Key remap screen~~: **dropped for now** (owner, 11 Dec: the remote is fine as is).
3. **Add to Steam** (asked for; "might help with the living-room experience"). Two levels:
   * *Already possible by hand*: Steam → Games → "Add a Non-Steam Game to My Library" lists desktop apps,
     and Neon Cable 42 is one once it's in the app menu. Launch options `tv` start straight in TV mode.
   * *A button* (moderate): write an entry into `~/.steam/steam/userdata/<id>/config/shortcuts.vdf`
     (binary VDF; Flatpak Steam lives under `~/.var/app/com.valvesoftware.Steam/`), for every Steam user
     id, **only while Steam is closed** (it rewrites the file on exit). Exe `getsome.sh`, LaunchOptions
     `tv`, generated library art in `userdata/<id>/config/grid/` (capsule, hero, logo, icon: draw them
     in code like the app icon). Plus a recommended **Steam Input** layout mapping the controller to our
     keys (d-pad up/down = channel, A = OK, B = Back, Start = Menu, etc.). Gamepad support directly in
     TV mode (Qt Gamepad / SDL) would be the next step after that.
4. **Commercials follow-ups**: facts ticker on movie-channel intermissions, per-show "no breaks"
   toggle, avoid repeating an ad within one break, more product scripts.
5. ✅ **AppImages: confirmed by the owner (11 Dec).** Once they're happy, they can delete `~/getsome` (the git copy); the data folders stay.

**Long-term goals (owner's wishlist, not scheduled):**
- **Plasma Bigscreen integration** (KDE's TV/10-foot interface; the owner hasn't set it up yet): appear
  as a Bigscreen app with a proper tile, remote/gamepad navigation in the setup window, maybe launching
  straight into TV mode.
- Steam Big Picture / Steam Deck-style living-room polish, building on item 3.

## Shared films air hours apart; deleted films mark "needs build" (1 Jan, owner's request)
Owner: "i have 2 differnt channels playing shrek 2 30 min apart. its a comedy and a animated film so it should be on
both, but not at the same time. also when i delete a movie from my library(in this case it was a bad transfer
artifacting) it should mark as needing a rebuild".
- **Spacing:** the same film on two channels now airs at least **3 hours apart** (end of one showing to the start of
  the other; `fs42.FILM_GAP`). FS42 already has this check (`LiquidSchedule._build_exclusion_index` ->
  `Catalog.find_candidate` skips a file a "sibling" channel plays at an overlapping time), but only for channels
  sharing one `content_dir`, and ours each have `catalog/<channel>`. FS42 stays unmodified: every `-w` (Build,
  the line-up pass, upkeep's extra week) runs through `getsome/fs42_hook/spaced_station42.py`, which wraps that one
  method before running `station_42.py` (runpy) so the index also holds every other channel's films (tag `Movies`
  or `Movies_<block>`), widened by the gap. FS42 then picks the next film by its usual fewest-plays-first order,
  so play counts and the rotation carry on; when every film is blocked FS42 falls back to no index for that slot
  (its own "overlap unavoidable" warning), so a build never fails over it. Films played in order (sequences) and
  TV episodes are not touched. The hook sits in a folder of its own: as a script its folder goes on sys.path, and
  `getsome/fs42.py` would hide FS42's `fs42` package. Existing schedules keep their clashes until one of the
  channels is built again (or gets its next week).
- **Deleted films:** `channel_writer.film_gone(path)`: the file is missing but its folder (or the folder above, when
  the film's own folder went too) is still there. `films_signature` leaves gone films out, so the channel shows
  "needs build"; the build already skipped missing files (`_link_movies`, "N not found, skipped"). The film stays on
  the channel's saved list, so copying it back to the same place flags the channel again and the next build adds it
  back. A film on an unplugged drive is not "gone" (its folders are missing too; `/`, `/mnt`, `/media/<user>`,
  `/run/media/<user>` hold drives, not films), so unplugging a drive flags nothing. Checks are cached 20 s
  (`_GONE_FOR`) because the channel list asks often.
- Tests: `tests/test_shared_films.py` (builds real week schedules with FS42's LiquidSchedule on a throwaway work dir;
  FS42's media module needs ffmpeg-python at import, the test stands in for it).

## A box in On Demand stays "on" on the head PC (1 Jan, owner's request)
Owner: "so when box is in on demand it shows as offline from the head unit. maybe it could be purple or something
instead of red?", then "alright fix it". The head PC's Head-end / Cable box tab showed a box in On Demand with a red
dot ("Off or not connected": not heard from for 75 s). What changed:
- **Check-ins have their own thread** (`cablebox.start_heartbeat`, `HEARTBEAT_S` 30 s, `HEARTBEAT_TIMEOUT` 10 s).
  They used to be a 30 s `QTimer` on TV mode's screen thread plus a one-off worker (5 s timeout, skipped while the
  last one was still going), so a busy screen thread or a slow answer over a Wi-Fi busy with a film could leave
  the head-end hearing nothing for minutes. Now TV mode only notes what's on (`cablebox.set_now_on`, every 5 s via
  `REPORT_MS`, and `report_now()` / `report_in_background` to send at once when it changes); the thread sends it
  every 30 s whatever the screen does, and stops before TV mode says "off" (`stop_heartbeat`). Two failed
  check-ins in a row are logged at info in tv.log ("check-in with the head-end failed …"), and when they come back.
- **A long film counts as "heard from"** (`headend.SEEN_WHILE_STREAMING` 10 s): On Demand plays a film as one long
  file request, which used to count only when it started; now the head-end marks the box seen (and itself busy, so
  its keep-awake holds) every 10 s while the bytes flow. Music and Audiobooks get the same.
- **Purple for the library screens** (`headend_tab.PURPLE`, `LIBRARY_SCREENS`): "In On Demand (from channel 4)",
  "In Music …", "In Audiobooks …". Green stays for channels, red only for a box not heard from in `LIVE_SECONDS`
  (now 95 s, three check-ins). A box heard from lately whose report went stale says plain "On". The tab waits 5 s
  (was 2 s) for the sharing service before showing every box as unknown.
- The exact reason the old check-ins stopped on the owner's box wasn't reproduced in the sandbox (no TV mode or
  Wi-Fi here); the fix covers each way it could happen. If it ever shows red in On Demand again, tv.log on the box
  now says whether the check-ins failed and why.
Tested: `tests/test_box_checkins.py` (check-ins keep going with the screen quiet, report_now, one thread, stopped
stays stopped, an unreachable head-end never stops the thread, a long film keeps the box heard from, purple rows
(PySide6)).

## Promos name the channel, not its number (1 Jan, owner's request)
Owner: "It will say only on channel 7 or coming up on 35. I would rather it say coming up on startrekTV or whatever
iv named the channel". `overlays.channel_words(number)` = the channel's name from setup in capitals, or "CHANNEL 7"
when it has none; TV mode fills the names in from its channel list (`_channel_list` → `set_channel_names`, so a cable
box uses the head-end's names). Used everywhere a card named a channel by number: promos ("COMING UP ON …", "ONLY
ON …" when the show isn't on again in 12 h, which said the station name before), tonight / coming-up lineups, trivia
and on-this-day corners, art spotlights / stills / walls, film "coming up" cards, the UP NEXT bumpers' when line,
the intermission's "departs" line. The station ident keeps its big number and now has the channel's name under it
(as the art ident already did). Long names shrink to fit. The channel apps' own screens (VacuumTube, RetroDECK,
Steam, news) keep "CHANNEL N · name". Nothing is baked in: promos built before this update change too.
Tested: `tests/test_themes.py::test_promos_name_the_channel_not_its_number` (names, fallback, the cards' text).

## Themes (31 Dec, owner's request)
Owner: "what if we added a theme menu. and give it 4 or 5 themes. maybe we should be able to swap them in options on
channel 5 or in the back end settings", then "one should be matrix inspired. maybe a space one, maybe a black and red
one, maybe one called ArloTV. maybe one or two more you think would be cool".
- **Seven themes** (`brand.THEMES`, in menu order): **Neon Cable** (the default, unchanged), **Code Rain** (green
  phosphor on black, falling code behind the guide and setup window; VT323), **Deep Space** (navy-black, ice blue,
  violet nebula, starfield, a ringed planet in place of the setup window's sun; Orbitron + Exo 2), **Blood Moon**
  (black, crimson, bone white; Metal Mania + Oswald), **ArloTV** (hot orange, teal and cream on dark brown, the guide
  header says "ARLOTV · YOUR CHANNEL LINEUP"; Bungee + Righteous), **Gold Club** (XCable's black and gold, Limelight
  + Playfair) and **Toxic** (slime green and purple; Bangers + Oswald). All new fonts SIL OFL, bundled with licences.
- **How it works:** nothing in the drawing code changed colour. `brand.py` was already the one place every colour
  goes through (`brand.QColor`, `restyle()`) for XCable; a theme is now a map function (neon roles by hue: pink =
  main accent, cyan = second accent, violet/navy = darks, yellow = warm, plus greys, greens, reds), two fonts, a
  backdrop motif (`grid` = sun + neon grid, `rain`, `stars`: `tv/backdrops.py`), an optional station name for the
  guide header, and a text-size factor for tall fonts. `overlays.font()` looks the font up from `brand.ACTIVE` each
  time. Gold Club's map is XCable's old function, untouched (a test pins its values).
- **Where you pick it:** Settings → Main → **Look** (name, five colour dots, one line on it; Save asks to restart the
  setup window, closing TV mode if it's open, or it comes on at the next start) and **MENU on the guide** (title now
  GUIDE OPTIONS; THEME row with ◂ ▸ and colour dots, OK switches: banner "SWITCHING TO …", then TV mode restarts on
  the guide through the box-update restart path, `restart_args`). Expiry or BACK forgets an unswitched pick.
  Settings key `theme` (default `neon`); `GETSOME_THEME` overrides it (screenshots, tests).
- **Why a restart:** module constants all over the drawing code hold colours mapped at import, so the theme is read
  once at start (`brand.chosen()`). A live switch would mean rebuilding every constant.
- **Head vs box:** settings are per computer, so each box has its own theme, picked on its own guide. The head-end
  doesn't push it.
- **Kept as they were:** XCable (always Gold Club, no theme row or Look section: "XCable isn't changed unless
  asked"); the app icon and Steam art (`brand.edition_look()`, so they stay recognisable). On Demand's made-up
  posters use the theme's font and colours when they're made (already-made ones stay).
- **The on-screen name follows the theme** (owner, 31 Dec, after seeing the first build: "the program should keep
  the name ofcourse, but instead of neon cable it should say code rain if you pick that one"): `brand.station_name()`
  = the theme's name + " 42" ("Code Rain 42", "Deep Space 42", "Blood Moon 42", "Gold Club 42", "Toxic 42"),
  ArloTV just "ArloTV", Neon Cable and XCable their own. Used by the station ident ("You're watching"), the art
  stings, the guide header, promos' "ONLY ON …"; the teletext page says `brand.station_short()` ("CR42 TEXT"…).
  The program keeps its name (`paths.APP_NAME`): window titles, app menu, Settings, the setup window's logo, the
  AppImage, the printed schedule, the made-up "here on …" promo facts baked into a channel's pool at build time.
- **FS42's slates follow the theme too** (`assets_gen`: good night clip, please stand by, be right back, off air,
  intermission still): made in the theme's "numbers" font and colours; `runtime/.look` holds the theme they were
  made in and only those five are remade when it changes (every start runs `ensure_runtime_assets`). Files are
  made aside and swapped in (`_make`). XCable keeps its old slates. A cable box plays the head-end's slates.
- Small fixes found on the way: four inline stylesheets weren't run through `restyle()` (setup window's "CHANNEL
  SETUP", head-end box rows, schedule legend swatches, build step label), so they showed neon colours in XCable.
- **Tested in the sandbox** (`tests/test_themes.py`, 19 tests; the last two: the on-screen name, slates remade only on a theme change): every theme's fonts and licences bundled, Neon is
  identity and Gold Club equals XCable's old values, each theme keeps backgrounds dark, white text light and dim
  hints readable, the pick from settings / fallback / XCable forced to Gold Club, `edition_look()`, the guide menu's
  THEME row (cycle, pending pick, forgotten on reopen, none in XCable), menu and backdrops paint. Screenshots of the
  guide (with the menu open) and the setup window in each theme. **Not tested:** TV mode itself (no python-mpv in the
  sandbox), so not the restart from the guide on a real PC or box; the AppImage picking up the new fonts.

## Head-end / Cable box tab, box updates and the Settings tidy-up (31 Dec, owner's request)
Owner: "improve the setup menu a little, clean up redundancies and make it more organized … the head unit/cable box
should have its own tab. And in that tab either having head unit or cable box ticked should show different
information, for the head unit you should be able to see each unit attached, maybe what channel they are on and
maybe what version they are running. And a dot that's either green or red. For the cable boxes they should see the
head unit, if it's building or updating." Then: "being able to force a update on the boxes so I don't need to go to
every room in the house".
- **Settings layout (Neon only; XCable keeps its single page, with the new section in the old Home network place):**
  Main (Updates, Starting up, Picture & sound, a "Built-in channels" note, Commercial breaks, Restricted channels),
  Libraries (as before), **Head-end / Cable box** (new), System & fixes (Shortcuts + Steam, Remote control,
  Maintenance = Clean up channels only). The guide / On Demand / VacuumTube / RetroDECK / Steam / news sections are
  still built by `SettingsDialog` (the channel list's special rows show them, and Save saves them unchanged) but no
  longer placed on Main, because since 21 Dec they're edited from the channel list. Rebuild all / Recheck files /
  Mark for deletion were in both Maintenance and under the channel list: now only under the list (XCable keeps both).
  The Main tab went from about 2,450 px tall to about 600.
- **The tab** (`gui/headend_tab.py`, `HeadendSection`; old `add_network_section` removed, pairing dialogs stay in
  `network_dialogs.py`): three radio buttons. Head-end = sharing ticked (`headend.enable`); Cable box = paired
  (`ConnectDialog`; switching from head-end asks first and stops sharing once paired); Just this computer turns
  either off after a question. Refreshes every 5 s, only while showing (the setup window builds hidden copies of
  Settings: those never ask), on a worker thread.
  - Head-end view: this computer's dot + what it's doing, addresses/Tailscale, Keep Wi-Fi awake (as before),
    then one row per paired box: dot (green = heard from in the last 95 s, purple = in On Demand / Music /
    Audiobooks since 1 Jan), "Watching channel N · Name"
    (or setup window open / TV mode closed / off), version compared with this computer, its update state, and
    **Update** / **Forget** (forget is per box now; "Forget cable boxes" is gone). **Update all boxes** below.
  - Cable box view: the head-end's dot (green sharing, amber building / topping up / updating / restarting with
    new channels, red not answering), its version compared with this box, Connect to another head-end, Stop being
    a cable box.
- **How it talks** (`headend.py`): `POST /api/call {"fn": "box_report", "args": [{version, where: tv|setup|off,
  channel, channel_name, screen, update}]}` (token as usual) → `head_status()` = {name, version, activity, doing,
  restarting, channels, up_since}, plus `"update_now": true` once when Settings asked that box to update (only to
  TV mode's reports). `GET /api/boxes` and `POST /api/boxes/update {"ids"}` answer **loopback only** (Settings on
  the head-end; ids are `token_hash`, tokens never leave the service). **Privacy:** box reports live only in the
  service's memory (`HeadEnd._reports`), a report older than 3 min (`REPORT_STALE`) no longer shows a channel,
  "off" and "setup" reports carry none, nothing is logged or written. Any token'd request (files too) counts as
  "heard from", so older boxes still get a dot (version unknown). An older head-end answers "unknown call": the box
  view says "Sharing (update the head-end to see what it's doing)".
- **TV mode on a box** (`tv/app.py`): checks in every 30 s from its own thread (`cablebox.start_heartbeat`, 1 Jan)
  and 4 s after each tune or screen change, and "off" when it closes. `activity.py`: `activity.json` in the data folder
  ({what, detail, since, pid}) written by builds (`builder.build`, "2 of 5"), upkeep (`upkeep.run`) and the updater
  (`updater.apply`); a dead pid counts as idle. No content in it.
- **Box updates, decided behaviour:** the head-end only passes "check now" on; the box runs its own
  `updater.check()` / `apply()` (GitHub Releases + sha256 for AppImages, git pull for a checkout), never a file or
  command from the head-end. It downloads in the background while TV keeps playing, reports each step (checking,
  downloading, installed, already up to date, can't update / failed + why), then restarts TV mode on the same
  channel (`run_tv` → `updater.restart(["tv", "--channel", N])`; a live channel comes back at the live point, a few
  seconds of static). It waits while On Demand, Music, Audiobooks, VacuumTube, Steam or RetroDECK is open. A box
  that's off or not in TV mode picks the ask up when TV mode next starts (asks live in the service's memory, so a
  service restart drops them: press Update again).
- **Tested in the sandbox** (`tests/test_headend_status.py`, 12 tests): activity file (nesting, dead pid); a real
  HeadEnd on a free port with two paired boxes: reports, live status, stale channel dropped, unpaired token refused,
  non-loopback callers refused on both Settings endpoints, update asked → only TV mode's report gets it, once →
  box's update state on its row, forget one box; Settings tabs and that the hidden sections still save; the tab
  showing a box's channel and a red box; the box's update flow (download then restart on the same channel; waits in
  On Demand; "already up to date" doesn't restart). Screenshots of both views in the shared notes folder.
  **Not tested:** real head PC and box, TV mode itself (python-mpv isn't installed in the sandbox), a real
  AppImage self-update from a head-end's request.

## Countdowns never over 10 seconds (30 Dec, owner's request)
Owner: "chanels with commercials can still end up with a 3 or 4 min countdown at the end of a briadcast. Can we fix
that so our countdowns never exceed 10 seconds. In any setup and bring the commercial channels inline with how the
other channels work".

**What changed** (`fill.py`, `tv/app.py`, `channel_writer.write_conf`):
- **Every channel fills its waits**, not only timed channels without breaks. TV mode lays commercials over FS42's
  slate whenever it is longer than `fill.TAIL` (10 s): `intermission.png` (timed channels) and `brb.png` (back-to-back
  channels with breaks), `fill.is_slate`. Channels with breaks use their breaks' own pool (`fs42/ads/<slug>/`);
  `write_conf` now writes `fill.json` there too. Until such a channel is rebuilt it uses the stand-in pool
  (generated product ads + channel IDs from `runtime/ads`), like fill channels built before 21 Dec
  (`fill.fills` / `_is_fill_channel`). No version bump, so nothing is marked "needs build".
- **Waits of 10.x s to 65 s** were intermission only (owner's 65 s from 21 Dec); now `MIN_WAIT = TAIL`, so they get
  commercials too and only waits of 10 s or less are all countdown.
- **The countdown is 2–10 s** (`MIN_TAIL`..`TAIL`): after the greedy fill, `plan` closes the space left before the
  countdown with the shortest clip that ends inside the countdown's seconds; if only the clip just played fits, a
  channel ID (or a one-clip pool) may play again; if every clip is long (an own-commercials-only pool), the shortest
  one is cut off a few seconds into the countdown (the slot's `seconds` is the cut length, the segment ends there).
- **No pool yet** (a box whose head-end was busy, away or older): the empty answer is kept 15 s, not 2 min
  (`FILL_RETRY`), the empty plan is not cached, and a slate shown without commercials asks again every 15 s
  (`fill_retry` timer, `_retry_fill` / `_fill_retry_tick`): once a pool comes back the rest of the wait is commercials.
- The corner countdown ("NEXT Title IN 3:42") and the banner's "Previews" now also show during filled waits on
  channels with breaks; the guide preview fills brb slates too.

**Why commercial channels could show long countdowns:** their waits were left entirely to FS42 (fill.py skipped
them). FS42 fills a break with commercials shorter than what's left and gives the rest to the slate; in test builds
here (half-hour, hour and back-to-back channels with breaks, act breaks, chapters, own commercial folders) every
leftover was under 10 s, so the owner's 3-4 minutes came from a case not reproduced here (an older build, an older
pool, a box). Whatever the cause, the slate is now covered on the TV side.

**Not tested here:** the owner's real channels and box; a real head-end/box pair. TV mode was run here
(Xvfb, libmpv) on a test timed channel and played commercials over a 165 s wait. Tests: `tests/test_fill.py`
(random waits and pools, a long-clips-only pool, one-clip pools, slates, the build writing fill.json).

## Box keeps the episode going (28 Dec, owner's request)

Owner: "on a cable box I'm watching [a show]. The host PC reboots or rebuilds. The cable box should finish the
episode". Before, the box streamed every file and mpv read about 30 s ahead, so the show died half a minute after
the head-end went away. Agreed with the owner: start only after 5 minutes of continuous watching (channel surfing
copies nothing), copy at about 3x the episode's bitrate so the head PC's Wi-Fi isn't flooded, keep it on the
box's drive, delete it when the episode ends, after the episode the head-end decides again (its new line-up, or
the usual no-signal screen while it's still away).

- `getsome/carryover.py` (no Qt): `Carryover.watch(channel, seg)` is called by TV mode's watchdog every 5 s
  (`TVWindow._carry_watch`, cable box only). The clock runs while the same episode file is on the same channel;
  the episode's own commercial breaks don't reset it, another channel or another programme does. After
  `WATCH_AFTER` (300 s) a background thread: (1) saves the schedule from now to the end of the episode's last
  part (`segment_at` walked segment by segment, trailing bumpers after the last part dropped); (2) copies the
  episode's file over `/f/` with HTTP Range (resumes after a break, retries every 10 s), throttled to `SPEED` (3x)
  the bitrate (size / the file length from the schedule), faster up to `MAX_SPEED` (6x) only when 3x wouldn't
  finish 2 minutes before the episode ends; (3) copies the commercials in that stretch (under 200 MB each) at the
  same speed. Needs 1 GB spare on the box's drive (`SPARE`), else copies nothing. Files in
  `data_dir()/cablebox_cache/carryover/`, named per copy (two episodes can share a commercial).
- Once the episode's file is copied the copy is "ready": `cablebox.media()` opens the local file instead of the
  stream, and the box's `fs42.segment_at` answers from the saved schedule until the episode ends, **whatever the
  head-end says** (a rebuild may already have changed its schedule: the owner wants the episode finished). Its
  `programme_at` / `now_and_next` fall back to the saved programme so the banner still shows the title. After the
  episode everything asks the head-end as before. While a ready copy exists, a head-end call that fails isn't
  tried again for 15 s (`cablebox.DOWN_FOR`), so commercial cards etc. don't each hold the picture for the 6 s
  timeout.
- Switching mid-file (`TVWindow._carry_switch`): tried with libmpv 0.37 and a test file, a head-end that goes
  away looks to mpv like the file ending early: the read-ahead stops short of the file's length
  (`demuxer-cache-state` eof with cache-end < duration), then mpv sits at end of file (keep-open) with no error.
  The watchdog spots that (or paused-for-cache / eof-reached) and reloads, which plays the local copy at the
  scheduled position, usually while the ~30 s already read is still playing. A stream error (end-file "error")
  reloads too, once a minute at most. Commercials that weren't copied show static while the head-end is away.
- Clean-up: a copy is deleted `GRACE` (2 min) after its episode ends; an unfinished copy is dropped when the
  viewer moves on; at most 2 finished copies; the folder is emptied when TV mode starts (left from a crash) and
  closes (`cablebox.finish()`).
- Tests: `tests/test_carryover.py` (a fake head-end serving the schedule and Range files: 5-minute rule,
  surfing, commercial breaks, copy + resume, throttle maths, clean-up, a box finishing the episode with the
  head-end down and asking it again after; the TV switch with a fake player, needs PySide6 + libmpv).
- Not tried: a real head-end and box over Wi-Fi, a real reboot, a head PC that vanishes without closing the
  connection (mpv's 10 s network timeout should end the read the same way), the GL TV window itself.

## Episode info maker (25 Dec, owner's request)
Owner: TinyMediaManager split an anime ripped in absolute order (1 to N) into the guide's seasons, renamed part of
it and has no undo; wanted "a NFO creator like TMM in the setup screen that would actually work with anime".
Built on branch `claude/anime-nfo-maker` (not pushed when written).

**What the owner sees** (setup window → Settings → Libraries → TV library → "Episode info maker…",
`gui/nfo_maker_dialog.py`): pick a show from the library (or "Another folder…"); every episode video is listed
(extras, trailers, hidden files left out) by number, with its file date, the info file there now, and the episode
from the list. Numbers come from (a) the file names ("061", "- 061 -", "E061", "Ep.61", "Episode 61", "[061]",
"S01E061"; the show's own name is stripped first so digits in it don't count; S02E05-style names past season 1 are
counted on from the highest episode of the season before them in the same folder, so a show a tagger split into
seasons numbers straight through again (owner, 26 Dec: blank past season 1 before this); a season with no files
stops the counting and later ones stay blank with a tip), (b) rip order: file dates oldest first (a rename doesn't change a file's date, so
this recovers the order after a bad rename), or (c) folder order by name; "first number" for (b)/(c). Any number
can be typed over; a number used twice turns red and those rows aren't written. Specials (S00, OVA…) stay unticked.
"Rename videos…" (owner, 26 Dec: TVmaze had only part of Black Clover and the MyAnimeList lookup timed out on his
PC, so he wanted plain "Show - 001" names for TinyMediaManager's AniDB scraper in absolute order): renames each
numbered video, and its side files with the same name (.nfo, .srt, -thumb.jpg…), to "<Show> - S01E001" (default;
TinyMediaManager read plain "001" as season 0 episode 01 and "101" as S01E01) or the picked style (E001, plain 001;
two digits under 100 episodes) in the folder it
is in, after a list of every old and new name and a press of Rename; refuses if a new name is taken; the names are
saved first (nfo_maker/renames/) and "Undo a rename…" puts them back. Red and blank numbers and specials are skipped.
"Look it up as" starts as the tvshow.nfo title or the folder name without "(Year)"; "Search for the show…" asks
first (confirm box, default No, names the site and says only the typed name is sent), then lists matches to
tick (several = parts joined oldest first); "Get the episode list…" asks again. "Write info files" asks once more
and writes `<video name>.nfo` per ticked video: season 1, the absolute episode number, title, air date, plot,
uniqueid (Kodi style; `media_index._episode_info` reads season/episode/title, so the show plays 1, 2, 3…), plus a
tvshow.nfo only if the show has none. Then Rescan in "Add shows".

**Files and Undo** (`nfo_maker.py`, no Qt, no network): only `.nfo` paths are written (atomic .part + replace).
Before writing, each run copies every .nfo it replaces into `data/nfo_maker/runs/<time>/` with a manifest (written
before the first write). "Undo a write…" lists runs (newest first, last 20 kept): restores replaced files, removes
the ones it made, and skips any file changed since (checked by hash), so a later TinyMediaManager run or a hand
edit is never undone. Undone runs are renamed `-undone` and not offered again.

**The lookup** (`episode_lookup.py`): sources with no account or key: TVmaze (`api.tvmaze.com`, default: English
titles, air dates, plots; regular episodes in order = absolute numbers, specials left out) and MyAnimeList through
Jikan (`api.jikan.moe`, unofficial read-only API: MyAnimeList's own numbering, filler/recap marks shown, no plots;
pages of 100 with a pause, 3 requests a second limit; some long anime are split into one entry per part, hence
joining). AniDB was considered: its API needs a client registered with AniDB and has no title search (only a
daily titles dump), so it can't work out of the box. TheTVDB and TMDB need API keys. Permission model as for actor
lookups: `grant(source, "search"|"episodes")` (only the confirm boxes call it) gives a one-time token for that site
and that kind of request, 2 minutes; every request and redirect is checked against the one host; HTTP 429 waits and
retries twice; Settings → TV library → "Let the episode info maker look up episode lists on the internet"
(`nfo_lookup`, default on) hides the button and makes both refuse; every lookup and refusal goes to
`data/logs/episode_lookup.log` ("Show the lookup log…" next to the button).

**Tests**: `tests/test_nfo_maker.py` (28): name patterns, rip-order recovery after a season-style rename, duplicates,
written NFO read back by `media_index`, write + Undo (videos untouched, changed file skipped), only .nfo written,
no network without a grant (wrong site/kind, used, expired, setting off, other host, redirect), TVmaze and Jikan
parsing (specials out, parts joined, paging), the window (No never goes online; numbering, ticks, write).
**Not tested**: a live lookup (the build sandbox couldn't reach either site; the answers are parsed from their
documented formats), a real library on the owner's drive, the cable box (not involved: setup only).

## On Demand browsing: tabs, finer genres, cast and actor pages (23 Dec, owner's request; released v2026.12.23, owner tested it the same day: genres, cast and lookup "so much better")
**Change (23 Dec, owner):** OK on a Continue watching tile (every tab) now opens the title's page instead of resuming: the Resume button is first and highlighted (one more OK carries on), a show's episode strip sits on that episode, and Cast & info is on the same row. `open_details(..., focus_episode=False)`.
**Fix (23 Dec, owner):** the info page's cast row showed a looked-up portrait only after opening the actor. `OnDemand._cast_photos()` now fills each person's picture from the info files / .actors folder, else the saved lookup (`actors.cached_info`, files only), when the page opens and again when you come BACK from an actor's page.
Owner's asks: Movies and TV tabs each with their own rows and search; finer genres because Action and Adventure
are too wide (hundreds of titles, mostly the same ones) while keeping the existing genre tags; an info panel with
the top-billed cast; actor pages with photos and every other title that actor is in on the service; actor info
local first, and an internet lookup only if it "asks before accessing any internet and can't be used without that
prompt. I don't want a backdoor". Built on branch `claude/ondemand-browse` (not pushed when written).

**What the owner sees (TV mode, On Demand)**
- Tabs HOME · MOVIES · TV SHOWS next to the logo. ▲ on the top row puts the cursor on the tabs (◀▶ switch),
  ▲ again opens search (so "up twice = search" still holds), ▼ / OK back to the rows. Home is the old mix,
  unchanged. Search covers only the tab's kind and now also matches actors, sub-genres and film series.
- Movies / TV shows rows, in order (a row is skipped when the data isn't there): Continue watching, Favourites,
  Recently added, Unwatched (only once something's been watched), Collections (films; tiles per NFO `<set>`
  with 2+ films), the top 8 genres (all of a title's genres now, not the first 3), sub-genre rows (up to 16 with
  `subgenres.MIN_ROW` = 5+ titles), "More genres" (a tile for every sub-genre with 3+), Short films · under 100
  min (films, owner's definition), Family (rating tiers family + pg) and Grown-up (mature), Decades, Studios /
  Networks (NFO `<studio>`, 3+ titles), Your channels (the owner's channels a title is on, 2+).
- Shelf tiles (Collections, More genres, Decades, Studios, Your channels) open a poster grid page (mode "grid").
- Show/film page: new "ⓘ Cast & info" button (and INFO on the remote, also from home and grids) → info page
  (mode "info"): poster, meta, all genres, "Browse in" sub-genres, studio/network, series, channels, plot, and the
  top-billed cast strip (photo or initials, name, role). OK on someone → actor page (mode "actor"): photo, bio if
  one was looked up, and "On your service": every title with that name in its cast (shows' tvshow.nfo cast and
  films' cast; episode guest stars are NOT included, it would mean reading every episode NFO), with roles. OK on
  a title → its page; BACK walks back through actor → info → title (`self.nav` stack of page snapshots).

**Finer genres** (`getsome/subgenres.py`, no Qt, no network): ~50 rules from (1) genre pairs (Action+Comedy →
Action comedies...), (2) NFO `<tag>` / `<keyword(s)>` (TinyMediaManager can write TMDB keywords as tags), (3) whole
words in the plot only when a title has no tags. Anime (genre/tag "anime", or Animation + country Japan) gets
Anime + Shonen/Shojo/Seinen/Josei from tags and is kept out of the cartoon rows. The owner can replace a title's
list in setup: Settings → On Demand → "Sort titles…" (`gui/subgenre_dialog.py`), saved in
`data/ondemand_subgenres.json` (never the media or NFOs); "Back to automatic" undoes it. Changing the rules: bump
`subgenres.VERSION` (part of the catalog key). How well the rules fit the owner's real library is unchecked: it
depends on whether their NFOs carry tags; if they don't, a TinyMediaManager rescrape with keywords-as-tags helps.

**Sports** (owner, 1 Jan: "we need a sports genre in the on demand sections"; `subgenres.VERSION` 2): a title is
Sports when its NFO genre says Sport / Sports / Sports Film / Motorsport (`Rule.genre_match`, whatever its tags say),
or its tags (plot, with no tags) name a sport, as before. Home, Movies and TV shows always get one "Sports" row when
at least one title is Sports (not only at 5+), slotted among the genre rows by size (`OnDemand._with_sports`); raw
"Sport"/"Sports" genre rows are folded into it and it isn't repeated as a sub-genre row or "More genres" tile.
"Sort titles…" can take a title out of Sports. Tests: `tests/test_ondemand_browse.py` (Sports section).

**Catalog** (`ondemand.CATALOG_VERSION` 2, so it rebuilds once): items gain `tags`, `country`, `studio` (films
too), `collection`, `cast` (top 15 by NFO `<order>`: name, role, local `photo`, `photo_url` = an https `<thumb>`
from the NFO, which is never opened by itself), `channels` ([number, name]), `subgenres`, `subgenres_auto`.
The cable box gets all of it with the catalog (no new head-end calls); photos load through `/f/` like posters.

**Actor info and the internet** (`getsome/actors.py`): photos from NFO `<thumb>` files and the media's
`.actors/First_Last.jpg` (Kodi/TinyMediaManager). For someone with no bio saved, the actor page shows
"⇩ Fetch from the internet". OK on it opens a confirm box (default **No**) naming every site it will contact
(en.wikipedia.org page summaries, no account or key; the photo from the NFO's own picture address, or Wikipedia's
picture server). Only "Yes" calls `actors.grant()` (the only caller, `tv/ondemand.py _fetch_actor`), which returns a
one-time token for that actor and those hosts, valid 2 minutes; `actors.fetch()` refuses without it before any
connection, checks the host of every request and redirect against the named sites, and saves the result in
`data/ondemand_actors/` (never asks about that actor again). Every lookup is appended to
`data/logs/actor_fetch.log`. Settings → On Demand: "Show “Fetch from the internet” on actor pages"
(`ondemand_actor_fetch`, default on; the head-end's setting reaches boxes through `info`, and off on either hides
it), "Forget fetched actor info…", "Show the lookup log…". TV mode's picture loader refuses web addresses.
On a cable box the lookup runs on the box (where the owner said yes) and is kept there.

**Tests**: `tests/test_ondemand_browse.py` (19): sub-genre splits, overrides, cast order and photos, actor matching
across titles and name spellings, and no network without the confirm (patched sockets/urlopen; wrong actor,
used or expired token, setting off, unnamed host, redirect). Screens were rendered offscreen at 1920x1080 in both
editions with an invented library (tabs, rows, shelves, grid, info, actor page, confirm box, BACK chain).
**Not tested**: real TV mode with mpv (the sandbox has no libmpv), previews/corner player on the new pages, a
real remote, a real library's NFOs, a live Wikipedia lookup (the build sandbox could not reach it; an unreachable site saves nothing, so the button stays), a cable box.

## Play counts kept through a Build (22 Dec, owner's request)
Owner: a movie channel felt shuffled but one film came back within two days while others in the same
series hadn't played; "play counts maybe should persist, that way new films get the priority".

**How FS42 picks** (read from the code): every shuffled slot takes the films (or episodes) of its tag,
fewest plays first, ties at random (`Catalog.find_candidate` / `_lowest_count`). The first pick in a slot may
run up to 23 hours and getsome sets no min/max length, so length doesn't narrow the pick; sibling-channel
exclusion never applies (each channel has its own `content_dir`). A play is counted when it is
**scheduled** (`update_play_counts` after each `-w`), a week at a time. A schedule starts at midnight on
the build day; upkeep adds a week when under 3 days are left (so 3 to 10 days ahead).

**The bug:** `station_42.py -r` (every Build, and `fs42.rebuild_all`) rewrites the channel's catalog rows
with count 0 (`CatalogAPI.set_entries` deletes, then inserts), so every Build, including upkeep's rebuild of
an expired channel, restarted the rotation and a film that had just played was eligible at once.

**Fix** (`getsome/playcounts.py`, no FS42 change): `builder.build_channel` saves the counts before the
rescan and writes them back after it (matched by tag and real file, so renamed links or a renamed channel
still match); `fs42.rebuild_all` does the same. The plays FS42 counted for the part of the old schedule a
rebuild replaces (blocks from midnight today on, which `-x` deletes and `-w` picks again) are taken off, and
the line-up pass does the same before its own `-x`/`-w` (`playcounts.forget_schedule`). Files new to a
channel start at 0 and come first; every tag keeps its own count (shows' shuffled episodes and the
commercial pools included). Tests: `tests/test_playcounts.py` (uses FS42's own catalog code on a temp DB).

**Still possible:** a film in the channel's films and in a time block's films airs from both pools. If the
owner wants, the block's pick could skip films the channel's own pool played recently (not built).

## Commercials for long waits (21 Dec, owner's request)
Owner: on channels, movie channels included, whose start times are on the hour (or the hour and half hour)
and that have no commercials, play commercials when the wait for the next episode is over 65 seconds, and
keep a countdown to the next episode in the bottom-left corner. (The start-time choices are "On the hour"
and "On the hour & half hour"; there's no quarter-hour choice. The owner mentioned quarter hours: not added.)

**How** (`getsome/fill.py`, TV side in `tv/app.py` `_fill_segment` / `_fill_clips`, corner in
`tv/overlays.py` `paint_countdown`):
- The schedule is unchanged: FS42 still has one intermission slate for the gap. TV mode lays the commercials
  over it live. `fill.plan(gap_start, gap_end, pool, seed)` puts clips back to back from the start of the
  wait and stops when less than `TAIL` (10 s) would be left, so the last 10–12 s are today's intermission
  countdown and the programme starts on time. Waits of `MIN_WAIT` (65 s) or less: intermission only.
  Seeded by the gap's start + channel number, so every TV and box (and tuning away and back) shows the same
  commercial at the same moment. Channel IDs only top up short spaces; a clip doesn't repeat until the rest
  of the pool has played, and never twice in a row.
- Each commercial is a normal `fs42.Segment` (content_type "commercial"), so the existing code draws the
  generated cards and ads over their carrier clips, plays the owner's own clips, and applies the
  commercial volume. `state.countdown` drives the corner for the whole wait, commercials and the tail; it
  steps aside while the INFO banner (same corner) or a side panel shows, and never shows on a locked channel.
- **Which channels**: `fill.qualifies(ch)` = timed start mode and no breaks of its own (`channel_writer.has_ads`
  false; movie channels never have breaks). Timed channels *with* breaks keep FS42's own gap fill.
- **Pool**: the same one channels with breaks use (`ads.link_pool`: show promos, trivia, lineup, poster-wall and
  on-this-day cards, the "Fake product ads" setting's product ads, channel IDs, the owner's own commercial
  folders), linked by `channel_writer.write_conf` into `fs42/ads/<slug>/`, plus `fill.json` (clip names and
  lengths; generated clips from their names, own clips probed once with ffprobe, cached by target + mtime).
  `channel_hash` includes `fill.FILL_VERSION` and the commercial versions for these channels, so **after
  this update every timed channel without breaks shows "needs build" once** (Build all changed). Until it's
  rebuilt, its waits use the generated product ads and channel IDs from `runtime/ads/`.
- **Cable boxes**: head-end call `fill_pool` (no FS42 lock); an older head-end answers "unknown call" and the
  box keeps the intermission screen. Clips stream from the head-end like other commercials.
- **Movie channels**: the "coming up" film cards only showed in waits over 3 minutes before a film; with
  commercials filling the wait they no longer appear (the tail is 10 s). Film trivia and poster-wall cards are
  in the pool. If the owner misses them: keep the last 3 minutes as today's film cards before features.
- **Guide preview** (21 Dec, owner: "fix the preview too"): `_next_preview` picks the channel and
  `_load_preview` loads it; a wait with commercials goes through the same `_fill_lookup` (no side effects;
  `_fill_segment` adds the corner countdown for TV mode) and `fill.at`, so the preview shows the commercial TV
  mode would be playing at that moment. Generated cards and ads are drawn into the preview box
  (`guide._preview` → `paint_bumper` scaled to the box; `_ad_info` builds what `_setup_ad` used to put straight
  into the state). The caption reads "Commercials · Next: <title> in 3:42" live. A commercial that ends before
  the preview moves on loads the next one (`preview_refill` timer). The tail and waits without commercials
  still show "Intermission" and the slate. Works on a box through the head-end's `fill_pool`.
- Tests: `tests/test_fill.py` (no Qt or FS42).

## Schedule tabs: Current / Future / Last (21 Dec, owner's request)
Owner: "a tab you can switch between, the default tab is the current schedule, this should function exactly as
is. The second tab should be a future schedule … erase all the channels, make new ones … build the schedule then
when you're ready export it to the current schedule. Then the future schedule returns to blank", so they can play
with channels "without interrupting my current watching session". Decisions (21 Dec): Export switches **right
away, even mid-show**; Future has **"Copy current schedule"**; a third tab **Last** = the schedule the export
replaced, as a restart point; special channels get **rows in the channel list with their settings on the right**;
**VacuumTube, Steam and RetroDECK stay set on each box**, **On Demand and the live/news channels belong to the
schedule** (were per box) "as long as that won't break the back end".

- **Storage** (`getsome/schedules.py`, `paths.schedule_root/fs42_work_dir/channels_file`): Current stays exactly
  where it was (`fs42/` + `channels.json`), so older copies of the app and the head-end keep working. Future lives
  in `schedules/future/` (own `fs42/` work dir with its own FS42 database, `channels.json`, `specials.json`), Last in
  `schedules/last/`. A blank Future gets copies of Current's generated clips/music and FS42's database (file lengths
  and break points are remembered, so building there doesn't re-read the library); "Copy current" copies the whole
  work dir (`cp --reflink=auto`: instant on btrfs; symlinks stay symlinks, media is never copied or touched).
- **Which schedule** a piece of code works on: `paths.using_schedule(which)` / `set_thread_schedule` (per thread;
  the setup window's thread follows its tab, so `model.load/save`, confs and "needs build" refer to the tab), or
  `GETSOME_SCHEDULE=future` for a whole process. **FS42 runs on one schedule per process** (its cwd):
  `fs42.init` / `run_station42` refuse when the thread's schedule isn't the process's, so Future builds and deletes
  run as child processes (`getsome build --progress NAMES`, `getsome remove-channel NAME` with
  `GETSOME_SCHEDULE=future`; `gui/workers.ScheduleBuildWorker` feeds BuildDialog).
- **Export** (`export_future`, under both schedules' upkeep locks): Future's absolute paths are rewritten to the
  Current folder (`_relocate`: FS42 confs and other JSON, every TEXT column of FS42's database, symlinks; media
  paths never match), built marks recomputed (`_rehash`: the conf hash includes those paths, so nothing shows
  "needs build" afterwards), then folders are renamed: Current → `schedules/last/`, Future → `fs42/`; channels.json
  likewise; Current's specials saved with Last, Future's applied to settings.json; a new blank Future is made.
  Last is never rewritten (it's only played after a restore moves it back). **Restore** (`restore_last`) swaps
  Current and Last the same way, so it can be undone. No lock files are left behind (they move with folders).
- **Following the swap:** TV mode (not on a box) checks every 3 s whether its cwd is still the Current folder
  (`fs42.swapped`: inode check); if not, `fs42.reload()` (chdir + StationManager reload), new line-up, banner "NEW
  SCHEDULE ON THE AIR", re-tune now (On Demand/Music left alone until you leave them). The head-end service's
  signature includes the Current folder's inode, so it restarts in the new one within ~15 s; `info` carries
  `schedule` (that inode) and `specials`; boxes now check the line-up every **30 s** (was 2 min) and re-load the
  current channel when anything changed.
- **Specials on boxes:** `headend._info()["specials"]` = On Demand settings + every `news_*` key
  (`schedules.special_keys()`); `cablebox.shared_settings()` merges them; TV mode builds the live channels from
  them (`newsfeed.enabled(self.settings)`) and passes their links to the news helper (`newsfeed.SHARED_LINKS` →
  `--link KEY=URL`; the helper otherwise reads the box's own settings). An older head-end doesn't send them: the
  box keeps its own (as before). An older box ignores them.
- **Setup window** (`gui/main_window.py`, `gui/schedule_tabs.py`): a tab bar under the header (hidden in XCable,
  which stays as it was). Current: as before. Future: + New channel, Auto-create, Build all changed, Rebuild all,
  **Copy current schedule**, **Erase future schedule…**, **Export to current ▶** (asks to build unbuilt channels
  first; warns if empty); Check for new episodes / Recheck / Print / Mark for deletion are Current-only (they run
  FS42 in-process). Last: the list, a panel with when it was replaced and **Restore**. Settings always opens on
  Current; Watch TV always plays Current. Special-channel rows (cyan numbers): Current lists guide, Music,
  Audiobooks, VacuumTube, Steam, RetroDECK, On Demand and each live channel that's on (one "Live channels · off" row
  if none); Future lists On Demand and the live channels. Their panel is the matching section of a hidden
  SettingsDialog (`SettingsDialog(values=…, store=…)`; "online" was split into vacuumtube / retrodeck / steam /
  news sections, same Settings layout), and Save writes only that section's keys (`schedule_tabs.SECTION_KEYS`):
  to settings.json, or to Future's `specials.json`.
- **Tested in the sandbox** (`tests/test_schedules.py`, 10 tests, no Qt/FS42 needed): paths per schedule, FS42
  refusing another schedule in-process, blank Future, copy → export → restore with conf/database/symlink paths
  checked at every step, media untouched, specials moving with the schedules, built marks carried over, a held
  lock stopping a swap, the swap seen by TV mode, the head-end's specials on a box, links to the news helper.
  **Trial run in the sandbox (21 Dec, demo library, offscreen/Xvfb):** the setup window's tabs and every special row's
  panel (On Demand saved only its own keys), Future blank → Copy current (all "built") → rename + renumber + build
  a channel and build a new one in Future (child process) → On Demand number changed in Future only → delete a built
  Future channel → Current untouched throughout → Export (all "on the air", FS42 lists the new line-up, no database
  cell or conf points into `schedules/`, 75 programmes' files and a commercial channel's 80 segments all exist,
  built marks match) → Last tab → Restore (back as it was, no lock files left). TV mode (Xvfb) noticed an export
  within 3 s ("the schedule was swapped") and re-tuned. The head-end's `info` carries `specials` and `schedule`, and
  its signature changes on export. **Still needs real machines:** the head-end service restarting on the owner's PC,
  a real cable box re-tuning and playing the live channels from the head-end's settings, a big real library (copy
  time on btrfs vs. other file systems).
  A built-in channel whose number one of your channels uses is still listed, saying "not shown: your “X” is on N".
- **Future lists every built-in channel (21 Dec, owner: "in the future tab it does not show 1-3, 5 or 97, 98.
  But it does on the current schedule"):** the guide, Music, Audiobooks, VacuumTube, Steam and RetroDECK rows show
  on Future too, greyed ("same on every schedule", `Special.read_only`), with Current's numbers and settings. Their
  panel shows the settings disabled, no Save, and a "Change it on the Current tab" button that jumps to the same
  row on Current. Nothing is ever written from them (`SpecialPanel._save/_store` refuse), and an export only
  carries On Demand and the live channels (`schedules.special_keys`), so their settings are never changed by it.
  Tests: `tests/test_schedule_tabs.py` (3, need PySide6: same rows on both tabs, read-only rows never saved,
  export leaves box and built-in settings alone); trial run in the setup window on the demo library.
- **Ideas not built:** a brand-new Future channel with an in-order show starts at its start episode (like any new
  channel); only "Copy current" keeps places. Print schedule for Future.

## VacuumTube (channel 1) (1 Dec, owner's request)
Owner's request: "channel 1 could be used to launch into VacuumTube, or if a VacuumTube install is not found it
could download it". VacuumTube (github.com/shy1132/VacuumTube, free, not ours, not bundled) is an Electron app that
shows YouTube's TV ("leanback") interface, made for remotes and controllers. **Owner's decisions (1 Dec):** this
breaks the "offline only" rule for this one channel, and only when the owner presses OK; a "no network" screen on
an offline or air-gapped computer is fine. **AppImage preferred, Flatpak as the fallback.** Everything from the GUI.
It doesn't need to look official, it needs to be stylish (our own neon card, no YouTube logo). **Not in XCable.**

- `getsome/vacuumtube.py`: finding it (our download in `apps/` under the data folder, then `VacuumTube*.AppImage` in
  ~/Applications, ~/Downloads, ~/Desktop, ~/.local/bin, ~; then `vacuumtube` on PATH or /opt/VacuumTube; then the
  Flatpak `rocks.shy.VacuumTube`, user or system), downloading (`releases/latest` from the GitHub API for the asset
  and the sha256 `digest` GitHub publishes; if the API says no, e.g. its 60-an-hour limit, the
  `releases/latest/download/VacuumTube-x86_64.AppImage` link directly, without a checksum), the Flatpak fallback
  (`flatpak remote-add --user --if-not-exists flathub …` then `flatpak install --user --noninteractive`, no password),
  starting it (`--fullscreen`; the environment cleaned of our AppImage's Python/Qt/paths; own process group; output in
  `logs/vacuumtube.log`) and stopping it (the whole group). AppImages need FUSE 2 (libfuse.so.2 and /dev/fuse); without
  it they're started with `APPIMAGE_EXTRACT_AND_RUN=1` (unpack to /tmp each time, slower, otherwise the same).
- `getsome/tv/vacuumchannel.py`: the channel in TV mode (type `getsome_vacuumtube`, setting `vacuumtube_channel`,
  default 1, 0 in XCable). A synthwave card (striped sun, rolling grid, a drawn glowing valve, VACUUM/TUBE in neon)
  with states: intro (an "OK ▶ Open VacuumTube" button like the On Demand channels; ▲▼ keeps surfing. **Owner,
  1 Dec, after the first test: "works great"; a button instead of the first version's countdown bar**),
  not installed (OK downloads), downloading (progress bar), installing the Flatpak, NO NETWORK (OK tries again),
  error (OK tries again, or "install the Flatpak instead" when the AppImage won't run), starting, running.
  While it's open nothing of ours decodes (video stopped, hiss off). When it exits we come back to the front and tune
  to the channel you came from (`_cable_index`; if there's none, the card waits for OK). Exits within 10 s with an
  error = it couldn't start: an AppImage is retried once unpacked, then the Flatpak is offered.
- **Leaving VacuumTube:** its own way out (BACK on YouTube's home screen should offer to exit; untested, VacuumTube's
  README doesn't say), Alt+F4 on the remote's keyboard, or **Select / View on a game controller** (our gamepad reader
  reads /dev/input/js* even when we're not in front, so TV mode closes VacuumTube itself). OK on our "it's on" card
  minimises our window, in case VacuumTube opened behind it.
- TV mode never remembers channel 1 as the last channel (so it never starts straight into VacuumTube).
- Settings → On Demand section → "VacuumTube (YouTube on the TV)": the channel number, where it was found,
  **Download VacuumTube** / **Download the newest VacuumTube**, and **Install the Flatpak instead** (only shown when
  flatpak exists). VacuumTube also updates itself (its own updater, when it closes).
- Tested in the sandbox: finding, downloading (114 MB, the direct link, since the sandbox can't reach GitHub's API),
  the settings, the card in all states (screenshots). **Not tested: VacuumTube actually running** (the sandbox
  wouldn't run it), how its exit behaves, focus on KDE Wayland, and Steam Game Mode (gamescope shows a game's newest
  window, so it should take over the screen).
- Cable box (desktop): works the same, locally (the setting isn't shared from the head-end). Android box: not done
  (it could open SmartTube or the YouTube app with an intent).

## Settings tabs (2 Dec, owner's request)
The Settings window had grown too long. **Neon Cable 42** now has three tabs: **Main** (Updates at the top, Starting
up, Picture & sound, then the channels: guide, On Demand, VacuumTube, News channels, Commercial breaks, Restricted
channels), **Libraries** (TV, movie, music, audiobook and commercial folders, with the Music and Audiobooks channel
options), **System & fixes** (shortcuts and Steam, Home network, Remote control / Fix the OK button, Maintenance).
**XCable keeps its single page in the original order** (owner: XCable isn't changed unless asked). `SettingsDialog`
builds each section into its own block (`sec(key)`) and places the blocks at the end per edition; saving is
unchanged (`_save_settings`, checked: opening and saving changes no setting in either edition). On-screen hints that
point into Settings use `paths.in_settings("Libraries → Music")` (XCable drops the tab name). The dialog reopens on
the last tab used while the setup window stays open.

## Print schedule (2 Dec, owner's request)
Setup window → **Print schedule…** (left column; Neon Cable 42 only, XCable left as it is): pick a day (today,
tomorrow or a date) and this channel or all channels; it saves a PDF (US Letter, one channel per page or more:
time, title, episode code and title or film details, length; off-air stretches as one line) to Documents and opens
it in the PDF viewer. `schedule_pdf.listing()` reads `fs42.programmes` for midnight to midnight (merging a
programme that spans several slots; a note when the schedule isn't built to the end of the day yet), and
`schedule_pdf.write()` draws with Qt's `QPdfWriter` (no new dependency), bundled fonts. Uses `built_name`, so a
renamed channel that isn't rebuilt yet still prints. Tested on the demo channels (their 3-minute test episodes make
long PDFs; real channels come to a page or two per day).

## RetroDECK (channel 98) (9 Dec, owner's request)
Owner: "98 would launch (or install) RetroDECK … select the drive … everything from a remote". Neon Cable 42 only
(XCable stays "true to the original intent as a fallback"). Fedora only from now on (Bazzite dropped). The owner
has an existing RetroDECK folder on a powered USB drive, made on the old Bazzite PC; it is reused, not redone.

**Pieces**
- `getsome/drives.py`: `list_drives()` (lsblk JSON; skips the system's own mounts, swap, squashfs and the like),
  `mount(uuid)` (`udisksctl mount --no-user-interaction`: no password for the logged-in desktop user, mounts at
  `/run/media/<user>/<label>`), `remember(uuid)` / `forget(uuid)` (`settings["auto_mount"]`, filesystem UUIDs),
  `ensure_mounted_in_background()` (called at setup-window start and TV-mode start). Written to be reused for
  **library drives** later (the owner may move the 14 TB library drive to the HTPC and make it the head-end).
- `getsome/retrodeck.py`: Flatpak `net.retrodeck.retrodeck` (`--filesystem=host`). `installed()`, `set_up()`
  (its `.lock` plus a home path), `home_path()` (`rd_home_path` in
  `~/.var/app/net.retrodeck.retrodeck/config/retrodeck/retrodeck.json`, else legacy `retrodeck.cfg` `rdhome=`),
  `find_existing(mountpoint)` (a `retrodeck/` with `roms` or `bios`, at the top or one folder down),
  `ready_drive()` (mounts the remembered drive if the games folder is missing), `install(progress)`
  (`flatpak install --user` from Flathub, % parsed), `launch()` / `stop()`, log `logs/retrodeck.log`.
- `getsome/tv/retrochannel.py`: the channel's screens (built like channel 1): install with progress, first-time
  **drive list** (▲▼ OK BACK; a drive with an existing `retrodeck` folder is starred and listed first; "This
  computer's own drive" last), a set-up card, "no drive" (OK retries), running, quick-fail error. Original neon
  joystick art (no RetroDECK logo).
- Wiring: `RETRO_TYPE` in `tv/app.py` (built-in, an "away" channel like On Demand, never the start channel),
  `settings["retrodeck_channel"]` (98; 0 in XCable), `settings["retrodeck_drive"]` `{uuid, label}`,
  `model.builtin_*`, the main window's built-in note, Settings → Online → "RetroDECK" (channel number, status,
  "Choose the drive again").

**Decision: we never write RetroDECK's own config.** Its first run (zenity pop-ups) asks where its folder goes:
"Internal Storage" (`~/retrodeck`), "SD Card" (lists mounts under `/run/media`, then uses `<mount>/retrodeck`) or
"Custom Location" (a folder; it appends `/retrodeck`). Faking its config would skip its own setup steps and could
break on its updates. So the channel mounts the drive, shows exactly what to choose ("SD Card, then <label>", or
Custom Location when the folder is one level down / not under /run/media; Internal Storage for this computer),
minimises TV mode so the pop-ups aren't hidden, and launches it. When RetroDECK closes after that first run,
`remember_drive_of_home()` reads its `rd_home_path` and remembers that drive for auto-mount.

**Owner's first test (9 Dec):** install worked, RetroDECK found the existing art and settings. Fixed after it: the
install now carries on when you surf away and the channel shows it again when you come back (`installing`); the
install card shows downloaded MB (from /proc/net/dev) and elapsed time every second, because non-terminal Flatpak
prints almost nothing while downloading; TV mode is now always minimised while RetroDECK runs and stops redrawing.
**Open:** games/menus ran very slowly (owner suspects refresh rate; on a GTX 950 the nouveau driver, which can't
raise the card's clocks, is the first suspect) and everything looked zoomed in (the desktop is scaled up so menus
read from the sofa). **Found (owner's GPU check, 9 Dec):** not the driver (proprietary NVIDIA 580xx from RPM Fusion,
loaded; Maxwell's last series). KDE Plasma on Wayland, the TV driven at **3840x2160 @ 30 Hz with scale 2.6**.
30 Hz is the slowness: RetroArch syncs to the display, so 60 Hz games run at half speed (the "vsync bug" the owner
knew). The zoom: RetroDECK runs under XWayland, which KDE gives a 1477x831 screen and stretches 2.6x.
The owner keeps 4K at 260% for the desktop (needed to read setup screens from the sofa; the TV, ~12 years old, has
60 Hz only at 1080p). So **`getsome/display.py`** switches the screen for games: when channel 98 opens RetroDECK,
every screen that is under 50 Hz or scaled goes to 1920x1080 at the rate nearest 60 Hz with scale 1
(`kscreen-doctor -j` to read, `output.<name>.mode.<id> output.<name>.scale.1` to set); quitting RetroDECK, or
surfing away (which closes it), puts back the same size, nearest rate and scale. The "before" is kept in
`~/.config/getsome/display-before-games.json` until restored, and TV mode's start restores it if a crash left
it. KDE Plasma only; with no kscreen-doctor nothing changes. Settings → RetroDECK has the switch
(`retrodeck_game_screen`, on by default). Tested against a fake kscreen-doctor serving the owner's modes;
the real TV's re-sync (a second or two of black each way) is the owner's to check.

**Window, second test (9 Dec):** quitting RetroDECK left the owner on the desktop with the cable's sound playing:
TV mode had minimised itself, and on Wayland a program can't un-minimise its own window (showFullScreen() and
activateWindow() do nothing to a minimised window). Now TV mode `hide()`s itself while RetroDECK is open (the timers
and the process watch keep running) and `retro_returned()` shows it again (a re-shown window is a new toplevel,
which KWin maps and focuses); a minimised one is hidden first. VacuumTube never minimised, so it was fine.

**Hold Select + Start to quit (9 Dec, owner):** no keyboard on the HTPC and the emulators' exit hotkeys not set up
yet, so a stuck game meant restarting the PC. While RetroDECK runs, TV mode still reads the controllers (it ignores
their buttons) and `Gamepads.combo_held()` times Select + Start held together on one pad. At
`settings["retrodeck_quit_hold"]` seconds (6, owner's choice; Settings → Online → RetroDECK, 0 = off; read when TV
mode starts) `retrodeck.close_game()` runs once per hold: the game = every process under RetroDECK's menu
(`es-de`) whose program (`/proc/<pid>/exe`, so launcher scripts count as `bash`) isn't a shell or sandbox part
(`NOT_GAMES`); SIGTERM (like the window's X), SIGKILL after 5 s if the same process is still there. Nothing under the
menu = you're in the menu: RetroDECK closes, back to the cable. Tested with a stand-in process tree and a FIFO
"controller"; not yet on the real HTPC.

**Library drives mount at start too (9 Dec, owner):** the head PC's 14 TB library drive stayed closed after a
restart until opened in the file manager. `drives.remember_library_drives()` adds the drive of every library
folder (TV, movies, music, audiobooks, commercials) to `auto_mount` while it's mounted (after each
`ensure_mounted()` and on Settings save); home-drive folders are skipped. `headend.serve()` (which the autostart
entry runs at login) mounts first, before sharing. Settings → TV library: "Open the drives my library folders are
on…" (`auto_mount_libraries`, on in Neon, off in XCable). The drive must be open once after updating so it's
learnt. udisks via polkit from the autostarted service: works like Dolphin's (user units fall back to the user's
display session); if refused it only logs.

**Controls:** while RetroDECK runs, TV mode ignores game controllers entirely (Select is a game button there,
unlike VacuumTube where Select closes it). Quitting RetroDECK from its own menu returns to the cable.

**Untested (sandbox has no Flatpak, udisks or real drives):** the real install, the zenity first run with the
owner's existing folder, mounting the USB drive without a password at autologin, NVIDIA/GTX 950 performance.
Screens, both editions (XCable has no 98), Settings and the saving of the drive were checked headlessly.
First thing to ask the owner for: the output of the drive check below, run on the HTPC.
```bash
cd ~ && { lsblk -o NAME,SIZE,FSTYPE,LABEL,MOUNTPOINTS; echo "== retrodeck folders"; find /run/media /media /mnt -maxdepth 3 -type d -iname retrodeck 2>/dev/null | while read d; do echo "$d"; ls "$d"; echo "-- roms:"; ls "$d/roms" 2>/dev/null | head -40; done; echo "== installed"; flatpak list --app 2>/dev/null | grep -i retrodeck || echo "RetroDECK not installed"; } > ~/Desktop/nc42-drives.txt 2>&1; echo done
```
(Only reads. Paths in its output contain the user name: never copy them into these notes.)
**Result (9 Dec, owner's HTPC):** system SSD = ext4 /boot + btrfs / and /home (both left out of the list, as
they should be); the games drive is one **btrfs** partition on a USB enclosure, labelled, already mounted under
`/run/media/<user>/<label>`, with `retrodeck/` **at its top** (roms, bios, saves, states, ES-DE…; made by RetroDECK
on the old PC). RetroDECK not installed yet. So the picker stars that drive and the card says "SD Card, then
<label>". Run through `list_drives()` with that exact lsblk layout: only the games drive is offered.
Because btrfs keeps the old PC's user number on every file, `retrodeck.writable()` checks the folder (and
saves/, states/): if this PC's user can't write there, the set-up card warns and Settings → RetroDECK shows a
one-time `sudo chown -R $USER: "<folder>"` fix. (Both PCs' first users are normally user 1000, so likely fine.)

## Steam (channel 97) (9 Dec, owner's request)
Neon only (0 in XCable). `getsome/steamapp.py`: uses the installed `steam` (RPM Fusion) first, else the Flathub
Flatpak `com.valvesoftware.Steam`; if neither, OK installs the Flatpak for the user (`retrodeck.install()` now takes
any app id). Launch: `-gamepadui` (Big Picture), or `steam://open/bigpicture` when Steam is already running.
`tv/steamchannel.py` subclasses channel 98's `RetroChannel` (card, install + download counter, `display.for_games()`
with its own `steam_game_screen` setting, TV mode hidden while it's open, `_app_returned()`); hooks added to
RetroChannel for that: `WORDS`, `SCREEN_KEY`, `_art()`, `_do_install()`, `_ready` / `_returned`.
**Steam doesn't end when Big Picture closes**, and `steam -gamepadui` hands over to a running Steam and exits at once,
so "open" = any `steam` / `steamwebhelper` process of the user (checked once a second); back to the cable when
none is left for 3 s (after a 20 s start grace: its first start updates itself). Ways back: Big Picture's
Power → Exit Steam, or hold Select + Start (`steam -shutdown`). "Exit Big Picture" leaves Steam's desktop window
(TV mode stays hidden until Steam quits: known, told to the owner). Surfing away / TV mode closing leaves Steam
running. Original neon controller art (no Steam logo). Tested with a stand-in Steam only.

**Regular Steam instead of the Flatpak (12 Dec, owner's request: "full fat" Steam).** On the HTPC the Flatpak Steam
refused a library folder on a second drive (btrfs, under `/run/media`: "not a supported location"), even with a
`flatpak override --filesystem` and a restart, and with the sandbox able to write there. So:
- **Channel 97's install is now Fedora's `steam` package**, not the Flatpak. `steamapp.install(progress, asking)`
  runs **`getsome/steam_helper.py install` as root through `pkexec /usr/bin/python3 -I`** (stdlib only, takes no
  other arguments): already installed → done; else if `rpmfusion-nonfree-release` isn't installed and
  `dnf repoquery --available steam` finds nothing, it adds RPM Fusion free + nonfree for `rpm -E %fedora`
  (`https://mirrors.rpmfusion.org/{free,nonfree}/fedora/rpmfusion-*-release-N.noarch.rpm`), then
  `dnf install -y steam`. JSON lines back (`started`, `step`, `progress` with dnf's `[n/N]` as %, `done`, `error`).
  Inside the AppImage the helper is copied to `~/.local/share/getsome/helpers/` first (root can't read another
  user's AppImage mount). TV mode **hides while the password box is up** (`("password", True/False)` through
  `steam_ready`; Wayland could keep the fullscreen TV over it) and comes back when the helper starts or pkexec
  ends. pkexec cancelled (126) / no polkit agent (127) get plain messages. The Flatpak install path for Steam is
  gone; an existing Flatpak Steam still launches when there's no regular one (`command()` prefers `steam`).
- **Settings → System & fixes → Steam (channel 97)** (Neon only, in the Shortcuts block): status line,
  **"Remove Flatpak Steam…"** (confirm; `flatpak kill` + `flatpak uninstall --user|--system --noninteractive`;
  keeps `~/.var/app/com.valvesoftware.Steam`, so games it downloaded are still there; then offers to install the
  regular Steam) and **"Install regular Steam…"** (`gui/steam_dialogs.py: SteamInstallDialog`, same helper,
  won't close mid-install). RetroDECK (98) and VacuumTube (1) are untouched (still Flatpak / AppImage).
- Tested in the sandbox with stand-in rpm/dnf/pkexec/flatpak (fresh, RPM Fusion already there, Steam in another
  repo, half of RPM Fusion there, cancel, no agent, dnf error) and offscreen Qt for the Settings rows and dialog.
  **Not yet tried on a real Fedora:** the polkit box over TV mode on the HTPC, dnf5's real output for the %, and
  the first start of the RPM Steam (it updates itself, then asks to sign in).

## News channels (74–76) (2 Dec, owner's request)
Owner's request: 1–3 special channels "similar to the VacuumTube one" that "pull a live news feed from online and
contain it within that channel", as "its own little sub program so there is no online interaction with the rest of
the program". **Owner's decisions (2 Dec):** Al Jazeera, BBC, a Canadian source; BBC News TV isn't free outside the
UK/US, so **BBC World Service radio** is fine; Canadian = "whatever source we can reliably mirror"; **off by default**;
**not in XCable** ("keep XCable as a pure fallback of the original concept… don't touch it without being asked") and
**not on Android** (revisit later); **unlike VacuumTube it must look like you never leave the app**; the guide shows
each enabled one as live with the source and a glowing graphic.

- **How it stays apart:** `getsome/newsfeed.py` is the only code that goes online, and it never runs inside TV mode
  or the setup window. Tuning in starts `python -m getsome newsfeed KEY --status-fd N` (own session/process group;
  `__main__` hands `newsfeed` over before any Qt/FS42/asset start-up). It finds the stream and runs **ffmpeg
  `-c copy -f mpegts`** into a pipe; TV mode's own mpv plays `fdclose://<read end>` (`MpvWidget.load_stream`), so the
  picture appears in our window with the usual static. Status comes back as JSON lines on a second pipe (setup,
  resolving, connecting, streaming, lost, error + kind). Changing channel kills the group (helper, yt-dlp, ffmpeg).
  If TV mode dies, the pipe breaks and ffmpeg/helper exit with it. Settings' Test / Get-tools buttons run the same
  helper as a subprocess (`gui/workers.NewsWorker`).
- **Feeds** (`newsfeed.FEEDS`, tried in order, the last one that worked first, remembered in
  `apps/newsfeed.json`): 74 **Al Jazeera English** (its own HLS stream, then its YouTube live page); 75 **BBC World
  Service** radio (BBC's media selector `open.live.bbc.co.uk/mediaselector/6/…/vpid/bbc_world_service`, then two
  known Akamai HLS addresses and the old Icecast one); 76 **Global News, then CBC News** (their YouTube `/live`
  pages). Settings keys `news_<aje|bbc|ca>_on` (False) / `news_<key>_channel` (74/75/76). A real channel on the same
  number keeps it (Settings says so). `~/.config/getsome/news_sources.json` can replace a feed's sources
  (`{"aje": [{"label": …, "kind": "url"|"bbc"|"youtube", "target": …}]}`): for a moved stream before an update,
  and for testing.
- **Pasted stream links** (owner's idea, 2 Dec, after Al Jazeera still wouldn't play on their PC while its YouTube
  live video played in the browser): each news channel has an optional link box in Settings (`news_<key>_link`,
  ""). `newsfeed.link_source` turns it into a `Source(mine=True)`: a stream address (`.m3u8`, `.mp3`, …) is played
  as it is, anything else (YouTube, other sites) goes through yt-dlp; `https://` is added if missing. It is always
  tried first (`_ordered`), a cached address from another source is skipped while a link is set (`_cached`), and the
  built-in sources stay as backups. Settings' Test passes the boxes as typed (`--link KEY=URL`, `_LINKS`) and says
  "your link is on the air" or "your link didn't play, so it used the built-in stream". The owner's working Al
  Jazeera YouTube video is also a built-in backup now. YouTube occasionally restarts a 24/7 stream under a new
  address: then the owner pastes the new one.
- **Your own live channels (77, 78)** (owner, 2 Dec, once the pasted Al Jazeera link worked: "first time 4 min,
  then about 8 s like the others"): `newsfeed.CUSTOM` (`my1`, `my2`), built per call by `custom_feed()` from
  Settings (`news_my<n>_on` / `_channel` 77/78 / `_link` / `_name`, "" = "Live Channel 1"/"2"); `all_feeds()` and
  `feed_of()` replace `FEEDS` / `BY_KEY` wherever these must be included (enabled, run, prefetch, Settings). No
  built-in sources: with no link the helper says `nolink` and TV mode shows "NO LINK YET". The guide line is "Live
  from <host>". A link with no picture gets the radio card by itself (`NewsChannel.sound_only`, from mpv's track
  list at playback-restart; "LIVE SOUND", no London clock, which is the BBC's only). Tested here with local video
  and audio-only HLS streams (picture black under llvmpipe as usual; the radio card and banners were right).
- **All of 70–79 live** (owner, 2 Dec: "make it an even 10"): `CUSTOM` has seven (`my1`–`my7`: 77, 78, 79, 70,
  71, 72, 73; `settings.py` adds their keys after DEFAULTS, same numbers). An unnamed one is "Live <number>".
  Settings shows only the ones in use (ticked, or with a link or name; the first always), and "+ Add another live
  channel" reveals the next. A note warns when two ticked live channels share a number.
- **Tools** (`apps/` under the data folder, sha256 from GitHub's asset digest): **yt-dlp** (the ~3 MB zipimport
  build, run with our own Python) downloaded the first time a YouTube source is needed; **deno** only if yt-dlp fails
  and there's no JS runtime (node on PATH is used if present; yt-dlp has needed one for YouTube since 2025.11, with
  `--remote-components ejs:github` for its solver script). After a failure yt-dlp runs `--update` at most every 20 h.
  ffmpeg is the computer's own.
- **TV side** `getsome/tv/newschannel.py` (type `getsome_news`): static + hiss with a "TUNING IN TO …" caption; after
  12 s a "tuning in" card instead; on the picture a glowing LIVE bug top left for 8 s and the banner
  ("● LIVE · source", blurb). BBC is sound only: our own card (drawn transmitter mast with rings, the name in neon,
  LIVE light, London and local time; no logos). Errors in plain words (NO NETWORK, OFF THE AIR, NOT AVAILABLE HERE,
  CAN'T TUNE IN, SIGNAL KEEPS DROPPING) with OK = try now, and quiet retries behind the card (30 s offline, 90 s
  others, longer for geo/not live). A drop while playing re-tunes with static; 4 drops in 5 min = error card.
  `tv/guide.py`: enabled news channels get one glowing block across the grid (ON AIR light, "LIVE · name", blurb).
- **Tested in the sandbox** (no route to the real feeds): the helper and TV mode against a local fake live HLS
  stream (picture and sound-only): tune-in, playing, banner/LIVE bug, the radio card, a broken first source skipped,
  the stream dying mid-play (re-tune, then error card), coming back by itself, unreachable feeds, the guide rows,
  the Settings section. **Not tested: the real Al Jazeera/BBC/Global/CBC streams, yt-dlp/deno on YouTube, geo
  limits.** Sound-only streams need a working audio output: with none (the sandbox) mpv ends at once and the channel
  re-tunes until "signal keeps dropping".
- **Owner's first test (2 Dec evening):** BBC radio and Canada worked but were slow; Al Jazeera showed static ~2 min,
  the tower card ~2 min, then NO NETWORK. Causes and fixes (same day): a source whose server name didn't look up was
  taken as "offline" and stopped the search before the YouTube backup (now: one source failing never stops the next;
  "offline" only when every source's name fails *and* no other feed's server answers); yt-dlp could run 3× 90 s and
  its passing warnings (e.g. IPv6 "Network is unreachable") were read as the error (now 45 s, only ERROR lines
  count); first data 15 s (was 30). Al Jazeera's own stream now gets a browser user agent, Referer and Origin
  (aljazeera.com/live), in case its CDN wants them. Not yet known which of these was the real cause: the owner's
  next test (or `logs/newsfeed.log`) will say.
- **Found ahead of time (owner, 2 Dec: "every 30 min or when next to it"):** `tv/newschannel.Prefetcher` starts
  `newsfeed --prefetch KEYS` (helper process, stream addresses only, no video): 20 s after TV mode opens, every
  30 min, and when you tune to a channel right next to a news channel (again after 10 min). Results are kept in
  `apps/newsfeed.json` ("found") for 45 min (and never past YouTube's own `expire` minus 10 min); tuning in tries
  that address first (falls back to a fresh look-up if it sends nothing). Tested locally: next to 76, its look-up
  finished in ~2.6 s; tuning to it then took ~0.5 s. ffmpeg now starts 2 segments behind live (was 3).
- This means the helper also goes online while TV mode is open (with a news channel ticked), not only while
  you're on one; the owner agreed (2 Dec).
- **Risks:** YouTube changes break yt-dlp until it updates (it self-updates after a failure); a broadcaster can move
  its stream (fix in `FEEDS`, or `news_sources.json` meanwhile); CBC/Global may be Canada-only; YouTube may ask
  "confirm you're not a bot" (shown as CAN'T TUNE IN, retried later). YouTube's terms discourage third-party players
  (personal use; the owner was told).

## Voice search (parked, 1 Dec)
Owner's idea: their remote has a microphone button; speak into On Demand / Music / Audiobooks search. Discussed, then
parked at their request. Plan if picked up: a "voice" action in the keymap for the mic button; record from the
remote's dongle (many air-mouse remotes are a USB microphone plus a key press; some only work with Android TV's own
voice system, which a PC can't use: check with `pactl list short sources` while it's plugged in); offline
speech-to-text (Vosk ~40 MB, can be limited to words in the library's titles; or whisper.cpp tiny/base); the text goes
into the existing search, with fuzzy matching. About one session once the remote is known to work.

## On Demand (28 Nov, built in one session at the owner's request; confirmed working on both PCs)
A Netflix-style way to watch anything in the library folders, on the main PC and on a desktop cable box
(not Android yet). Owner's choices: channel 1 (**moved to 4 on 29 Nov**, see "Music On Demand") is an On Demand "home" channel previewing recent and
part-watched things, OK opens the browser; the BACK menu switches between cable and On Demand.
Releases v2026.11.28 … v2026.11.28.7. No FS42 involvement at all (no schedules, no builds), so it can't
affect the channels.

**Status / owner feedback**: round 1 "looks great on the main PC"; after rounds 2–7 "everything works
perfectly as we designed", on the main PC (Fedora KDE) and the Bazzite cable box. Each round below was
asked for by the owner after trying the previous one. Untested by the owner: XCable's On Demand, very large
libraries' first catalog build / cover making time (no complaints so far).

**The owner's controls** (also on screen as hint lines; remote / keyboard / controller all work):
| Where | Button | Does |
|---|---|---|
| Any channel | BACK → "Switch to On Demand", or tune channel 4 (was 1) then OK | opens On Demand |
| A channel | MENU → ON DEMAND / FAVOURITE rows | that show's page on that episode / add or remove favourite |
| Home | ▲▼◀▶, OK | browse rows; OK = show/film page (Continue watching: resume straight away) |
| Home | rest 3 s on a title | preview in the top-right box; 15 s later it carries on full screen (OK = now) |
| Home, top row | ▲ ▲ | search |
| Home | MENU on a Continue-watching tile | removes it from the row |
| Show page | OK on buttons / season tabs / episodes; MENU | play, resume, first episode, ♥ favourite; MENU = watched/unwatched |
| Search | on-screen keys or the remote's keyboard; ▶ to results; OK | type, pick a result; BACK = keyboard, then out |
| Watching | OK pause · ◀▶ skip (faster when held) · INFO/▲▼ show the bar | |
| Watching | MENU | audio, subtitles, picture, volumes, **CABLE Return to channel N**, ♥ favourite |
| Watching | BACK | keeps playing in the corner while you browse (first BACK hides a "next episode" card) |
| Corner picture | MENU / BACK on home | back to it full screen / stop it |
| On Demand | digits, GUIDE, L, BACK menu "Switch to cable" | back to cable (the channel you came from) |

**Files it keeps** (all in the data folder, per computer): `ondemand_catalog.json` (cache, rebuilt when the
scans or channels change), `ondemand_history.json` (positions, watched, next episode: "Clear viewing
history…" in Settings), `ondemand_favourites.json` (kept by that button), `ondemand_art/` (made-up covers,
backdrops, `episodes/` stills; made on the head-end for boxes), `ondemand_thumbs/` (scaled pictures for quick
browsing, pruned at 4000). Settings keys: `ondemand_channel`, `ondemand_preview_after`,
`ondemand_preview_for`, `ondemand_music_volume`, `ondemand_preview_volume`.

**Known gaps**: settings sliders apply the next time TV mode starts; the catalog only knows what the setup
window's library scan found (new folders need Rescan in "Add shows", as for channels); "added" dates come
from file/folder times (a copied-in old folder may count as new); restricted titles unlock with the same PIN
session as the channels; the Android box has no On Demand.

**How it's built** (newest rounds last):
- **Data** (`getsome/ondemand.py`, no Qt): `catalog()` = every show/film from the setup window's scan caches
  (`library.cached()`, `cached_movies()`) + `tvshow.nfo`/movie NFO plot/year/tagline, `artwork.show_art/
  movie_art`, "added" time (newest mtime/ctime of the show folder + season folders, or the film file), and
  `lock` = restricted channels the title is on (`model.load()`, real paths). Cached in
  `ondemand_catalog.json`, keyed on the mtimes of library.json / movies.json / channels.json
  (`CATALOG_VERSION`). Never scans by itself: an unscanned library gives a `note` ("press Rescan in Add shows").
  `show_detail(folder)` = `media_index.scan_show` + each episode NFO's title/plot/aired/runtime + `-thumb` still.
  `History` (`ondemand_history.json`, per computer; a box keeps its own): position per file (resume from
  45 s on), done at 93 % or with 150 s left, per title last file + next episode; "Continue watching".
  Settings → On Demand → "Clear viewing history…".
- **Screens** (`getsome/tv/ondemand.py`, `OnDemand`, owned by `TVWindow.vod`, painted by `OverlayRenderer`
  before the static): modes `promo` (the channel), `home` (backdrop + rows: Continue watching (16:9 tiles,
  OK opens the title's page with Resume highlighted (since 23 Dec), MENU removes), Recently added, TV shows, Movies, top genres with ≥4 titles, and a
  "Restricted" PIN tile when some are hidden), `details` (buttons Play/Resume/From the first episode or
  Resume/Start over/Mark watched; season tabs; episode strip; MENU toggles watched), `play` (OSD with bar;
  OK pause; Left/Right skip 10 s, then 30 s, then 60 s while pressed repeatedly, one seek 650 ms after the
  last press; MENU = the normal audio/subtitle/picture menu, zoom remembered under the same key as on the
  channels; "next episode" card for the last 25 s, then autoplay; BACK hides the card, then goes to the
  corner picture: see "Keep watching while browsing" below).
  Pictures load in 3 background threads (`Images`; on a box via `cablebox.fetch`), scaled once into
  `data/ondemand_thumbs/` (pruned to 4000 files), 200 MB in memory.
- **Window glue** (`tv/app.py`): `ONDEMAND_TYPE` channel added by `_channel_list` on
  `settings.ondemand_channel` (default 1, 0 = none) only if no real channel has that number (the owner's
  channel keeps it; Settings says so). `tune()` leaves On Demand; `_back_to_cable()` returns to the channel
  you were on (or the first real one). While browsing, the main mpv is stopped (one decoder rule); the promo
  channel plays clips (`start="NN%"`, mpv percent start) at 60 % volume with a static burst between them.
  Digits, GUIDE and L (last channel) leave On Demand. Lock schedule checks pause while in On Demand; time
  there counts as "away" for the silent relock. `ExitMenu.show(on_demand)` swaps BACK TO TV / SWITCH TO ON
  DEMAND for BACK TO ON DEMAND / SWITCH TO CABLE.
- **Cable box**: head-end calls `ondemand_catalog` / `ondemand_show` (outside the FS42 lock; the service warms
  the catalog at start), `info` carries `ondemand_channel`. Files stream through the existing `/f/` route
  (library folders were already allowed). An older head-end answers "unknown call" → the box says to update
  the PC. Android (`HeadEnd.kt`) doesn't use these calls yet.
- Tested in the sandbox (demo library + two fake films, 1280x720): every screen, resume/continue, next-episode
  card + autoplay, restricted title hidden → PIN tile → shown, BACK menu both ways, Settings, a second install
  as cable box through `getsome serve` (catalog, restriction, posters, streaming, positions), XCable colours.
  **Not tested**: a real library's size (catalog build time on the external drive; first run reads every
  tvshow.nfo/movie NFO), real remotes, Bazzite over Wi-Fi.
- **Round 2 (28 Nov, owner: "looks great on the main PC", asked for these)**:
  * Browsing music: the guide's tracks (`assets_gen.guide_playlist`, the Settings choice) on the main mpv at
    `BGM_LEVEL` 14 % of the TV volume in home/details (`OnDemand._bgm_start`); `TVWindow._apply_volume` asks
    `vod.volume_factor()` (promo 60 %, preview 70 %, music 14 %, playing 100 %).
  * Hover preview: resting a few seconds (Settings, default 3) on a home tile plays its next-up episode / film (resume point) in the
    backdrop area: the main mpv with `video-margin-ratio-left/bottom` (a 16:9 box against the right edge, no zoom);
    the home paint leaves that rectangle unpainted. After the preview time (Settings, default 15 s) (or OK) `_promote()` →
    `play(keep=True)`: no reload, margins animate to 0 over 0.6 s, then the show's own zoom. Any other button
    cancels (music comes back); BACK cancels without opening the menu. One decoder throughout.
  * Cable MENU rows "ON DEMAND  Watch “Title”" and "FAVOURITE": `TVWindow._menu_extras` looks the playing
    file up with `ondemand.find_item(path)` (realpath under a show folder / film file; head-end call
    `ondemand_find`, NO_LOCK) in the background; OK opens that show's page on that episode
    (`OnDemand.open_item`). Not offered on locked restricted channels. While playing On Demand, MENU has the
    favourite row.
  * Favourites: `ondemand_favourites.json` (per computer, newest first, kept by "Clear viewing history"),
    a "Favourites" row after Continue watching, and a ♥ button on every show/film page.
  * Made-up covers: titles without a poster (or backdrop) get `ondemand_art/<sha>-poster.jpg` (600x900: a frame
    from 30 % into the film / 2nd episode, darkened lower half, "TV SERIES"/"FEATURE FILM", the title in the
    edition's text font with an accent outline, year) and `-fanart.jpg` (the frame), made with ffmpeg
    `drawtext` (textfile=, expansion=none) in a background thread on whichever computer builds the catalog
    (the head-end for boxes). `catalog()` fills them in on every call (`_with_art`) and reports
    `art_pending`; TV mode re-asks every 20 s while some are pending. `ART_VERSION` remakes them.
- **Search (28 Nov, owner request: "up twice from the top row")**: on the home screen's top row the first Up
  arms it (pill "▲ AGAIN TO SEARCH", 4 s; a "▲▲ SEARCH" pill shows while on the top row), the second opens
  mode `search`: an on-screen keyboard (A–Z, 0–9, SPACE / DELETE / CLEAR; Right from its edge goes to the
  results) and a poster grid of results as you type. Real keyboards (the remote's back, a PC) type straight in
  through `TVWindow.keyPressEvent` → `OnDemand.type_text` before the key map (so L, I, M, Q… are letters
  there); Backspace deletes while there's text, then means BACK. Matching (`_run_search`): accents and
  punctuation ignored, every word must be in the title or genres/year; title-starts > a word starts >
  title contains > genre/year. OK opens the title; BACK from its page returns to the search (`det["back"]`).
- **Episode stills (28 Nov, owner request)**: episodes without a `-thumb` image get a 480 px frame from 35 % in
  (`make_episode_thumb`, `ondemand_art/episodes/<sha>.jpg`, `THUMB_VERSION`). `show_detail()` fills in the ones
  that exist and queues the rest (one background worker, the show being looked at first) and returns
  `thumbs_pending`; the show page asks again every 4 s while any are pending. Show covers stay as they were
  (the owner likes them). Made on the head-end for cable boxes.
- **MENU while watching On Demand (28 Nov, owner request)**: a "CABLE  Return to channel N  Name" row
  (`TVWindow._cable_index()`: the channel you switched from; from the On Demand channel itself, the one before
  it or the first real channel) above the favourite row; saves the position, then `_back_to_cable()`.
- **Preview timings + Settings sliders (28 Nov, owner: "8 s is a long time")**: Settings → On Demand has four
  sliders (`_slider` now takes a formatter): "Preview after" `ondemand_preview_after` (default 3 s, 0 = no
  previews), "Then play it after" `ondemand_preview_for` (15 s of preview, 0 = only OK), "Browsing music"
  `ondemand_music_volume` (14 %, 0 = off), "Preview sound" `ondemand_preview_volume` (70 %). TV mode reads them
  at start (`OnDemand._pref`); `HOVER_S` / `PREVIEW_S` / `BGM_LEVEL` / `PREVIEW_LEVEL` are only fallbacks.
- **Keep watching while browsing (28 Nov, owner request)**: BACK while playing On Demand (`OnDemand._to_mini`)
  keeps `self.p` with `p["mini"]` and goes to the page you came from (show page or home); the picture stays
  in the top-right 16:9 box (`_hero_video()`: margins left = 1 − 0.6·16/9/aspect, bottom 0.4; on the search
  page a small box under the keyboard), full volume, no browsing music, **no hover previews**. MENU anywhere
  (`_unmini`) grows it back to full screen (`grow_from` = current margins). BACK on the home screen
  (`_stop_mini`) stops it and the music returns; it ending in the box also stops it (no autoplay there).
  Playing anything else replaces it; Play on the same file just brings it back. `_tick` now runs
  `_play_tick` whenever `self.p` exists. Previews use the same 16:9 box now: **panscan inside
  video-margin-ratio drew striped garbage under llvmpipe**, so no zoom is used there any more.
- Ideas next (none asked for yet): A–Z jump in long rows (digits currently mean "go to channel"), an
  "On Demand" row in the guide, Android box support (`HeadEnd.kt` would need the `ondemand_*` calls and its
  own screens), sorting/filter options (unwatched only, by year), a per-show "skip intro" offset.

## Music On Demand (29 Nov, built in one session at the owner's request; waiting on their first test)
Owner's request: "the same app [as On Demand] but for music … adding a music library to the back end … interesting
visualizers that we can pick through when the music is playing, like colors and shapes, but also like flying
through space. WMP inspired maybe." And a new default line-up: **5 the guide (they called it "the menu"),
4 On Demand video, 3 Music On Demand, 1 and 2 kept for two more channel ideas** they'll describe later.
No FS42 involvement (no schedules, no builds).

**New line-up** (`settings.py`): defaults `music_channel` 3, `ondemand_channel` 4, `guide_channel` 5, and a
migration (`channel_layout`, `CHANNEL_LAYOUT = 2`): an install still on the old defaults (guide 2, On Demand 1)
moves to 5 / 4 on the next start; numbers the owner changed by hand stay. `model.RESERVED_UP_TO = 5`: new
channels and auto-populate start at 6; `model.builtin_numbers()` / `builtin_name(n)` replace the guide-only
checks in the channel dialogs. **The owner's own channels on 1–5 keep their numbers** (a real channel on a
built-in's number hides it, as before), so Settings → Music shows **"Move my channels up to start at 6…"** when
any channel is on 1–5: every channel moves up by the same amount (order kept, `model.make_room`), then
"Build all changed" (the number is in the FS42 conf; sequences keep their place). Clean up no longer flags a
channel on the guide's number when that number is in 1–5 (the move button handles those).

**The owner's controls** (hint lines on screen too):
| Where | Button | Does |
|---|---|---|
| Any channel | BACK → "Switch to Music", or tune channel 3 then OK | opens Music On Demand (from channel 3 the song carries on) |
| Channel 3 | (just watch) | the library on shuffle, joined mid-song like the radio, visualizer full screen, now-playing bar |
| Home | ▲▼◀▶, OK | rows: Continue listening, Mixes, Recently played, Favourites, Recently added, Albums, Artists, genres |
| Home | rest 3 s on an album/artist | a bit of its most played song (from a third in) plays with the visualizer in the top box, 30 s |
| Home | MENU | ♥ the album/artist (on Continue listening: remove it); ▲▲ on the top row = search |
| Album page | buttons Play / Shuffle / the artist / ♥; ▼ the songs, OK plays from there, MENU ♥ the song | |
| Artist page | Play all / Shuffle / ♥; ▼ their albums | |
| Now Playing | OK pause · ◀▶ previous / next song (◀ first restarts a song past 4 s) · ▲▼ next / previous visualizer · INFO details on/off | |
| Now Playing | MENU | options: visualizer, random changes (every song / minute / never), shuffle, repeat (all / one / off), ♥ song, go to the album, return to cable |
| Now Playing | BACK | keeps playing while you browse (visualizer in the top box; beside the song list on album pages; under the keyboard in search); MENU back to Now Playing; BACK on home stops it |
| Music | digits, GUIDE, L, BACK menu "Switch to cable / On Demand" | leaves Music |

**Files** (data folder, per computer): `music_library.json` (the scan: per file tags + mtime/size, so a rescan only
opens new or changed files), `music_art/` (covers copied out of songs that have no cover file), `music_viz/`
(visualizer data, ~25 kB per song, pruned to 3000), `music_history.json` (plays per song, albums played, the last
queue + place for "Continue listening"; Settings → "Clear listening history…"), `music_favourites.json` (album
"a:", artist "r:" and song "t:" ids). Settings keys: `music_folders`, `music_channel`, `music_visualizer`
("random" or a key), `music_viz_change` (track / minute / never), `music_shuffle`, `music_repeat` (all/one/off);
previews reuse `ondemand_preview_after` / `ondemand_preview_volume`.

**How it's built**:
- **Library** (`getsome/musiclib.py`, no Qt): `scan()` walks `music_folders` (audio extensions in `AUDIO_EXT`),
  reads tags with **mutagen** (already in requirements.txt via FS42, so the AppImage has it) in 6 threads,
  falling back to folder/file names (`Artist/Album/01 - Title`, `Artist - Title`, `CD1`/`Disc 2` folders merged);
  an unplugged drive keeps the old entries. `catalog()` groups songs into albums by folder + album tag (album
  artist from the albumartist tag, else the most common artist, "Various Artists" for mixed folders), artists by
  album artist; covers `cover/folder/front/album…` images in the album folder, else the embedded picture
  (ID3 APIC, FLAC, MP4 covr, Ogg) copied to `music_art/` once (`.none` marker when there's none); artist pictures
  `artist/folder…` in the parent folder; Kodi `album.nfo` review / `artist.nfo` biography when present. TV mode
  never shows the raw cache: it rescans in the background when the last scan is over 6 h old
  (`RESCAN_AFTER`) or never happened; Settings → Music → "Scan music now"; CLI `getsome scan-music`.
- **Visualizer data** (`musiclib.analyze`): ffmpeg decodes to 16 kHz mono (20 s chunks, so long mixes stay small),
  numpy FFT at 25 fps: 24 log bands 40 Hz–7.6 kHz (each normalised against its own and the whole song's range),
  loudness, beats (bass flux over an adaptive threshold), 64-sample waveform; saved as `.npz`. About 0.15 s per
  test song here. Made by one background thread (`tv/musicdemand._Analyzer`), the playing song first, then the
  next one. Until it's ready, `visualizers.Feed` makes up a gentle pulse.
- **Visualizers** (`getsome/tv/visualizers.py`, all original, drawn live): Hyperspace (star streaks, beats are
  jumps), Nebula Drift (fractal gas clouds made once in numpy, flown through), Neon Tunnel (numpy tunnel at
  320x180, rings flash with their band), Sunset Drive (striped sun, the spectrum as mountains, rushing grid),
  Chrome Bars (spectrum, falling peaks, mirror floor), Plasma, Kaleidoscope (8 mirrors, Plus blending), Echo Rings
  (the waveform as a ring with a zoom/rotate feedback buffer). Each paints into any rectangle. `Player`
  switches through black (0.9 s); Random picks another every song (or minute). Colours go through
  `brand` (XCable: gold/oxblood; the LUTs are smoothed after mapping). Raster timings at 1080p here:
  2–10 ms for most, 25–45 ms for Nebula/Sunset/Kaleido in software; on real GL they should be far cheaper.
- **Screens** (`getsome/tv/musicdemand.py`, `MusicDemand`, `TVWindow.mod`, painted by `OverlayRenderer` after
  `vod`): mirrors On Demand's look and code (imports its `Images`, `_Ease`, drawing helpers; search keyboard
  copied). Songs play on the main mpv (one decoder), `audio-display=no` while Music is on so covers inside files
  aren't decoded as video. Playback: one file at a time (`_start_track`), end detected in `_play_tick` (eof /
  last 0.25 s), a song counts as played after half of it or 4 min. The queue (`self.q`) keeps the original order
  for un-shuffling. Missing covers get a made-up neon cover (`_made_cover`, same every time per title).
- **Window glue** (`tv/app.py`): `MUSIC_TYPE` channel from `settings.music_channel`; `BUILTIN_TYPES`;
  `tune()`, `_back_to_cable()`, `_cable_index()` (skips On Demand and Music), BACK menu (`ExitMenu.show(where=
  "cable"|"ondemand"|"music")`, five rows now), keys routed to `mod` before `vod`, volume (`mod.volume_factor`:
  channel 90 %, previews = the On Demand preview volume, music 100 %), restart/end events.
- **Cable box**: head-end call `music_catalog` (NO_LOCK; starts a background rescan on the head-end when due,
  and the service warms it at start), `info` carries `music_channel`, music folders are allowed for `/f/`.
  The box streams songs and covers like On Demand, makes its own visualizer data from the stream (ffmpeg reads
  the `/f/` URL), keeps its own history/favourites, and asks again every 15 s while the head-end's library is
  empty. An older head-end → "Update the head-end computer to use Music". Android: not yet (its guide number
  follows the head-end's `info`, so it shows 5 now).
- Tested in the sandbox (Xvfb 1280x720, mpv with no sound card): a small made-up library (tagged MP3s with a
  cover file / embedded cover, FLAC "various artists", an untagged OGG), every screen, the Music channel, mixes,
  album/artist pages, Now Playing + visualizer switching + options, mini box on every page, search, BACK menu
  in all three directions, Settings → Music + "Move my channels up", head-end catalog call, XCable colours.
  **Not tested**: real speakers (sync of visualizer to sound), a big library's first scan time on the external
  drive, real GPU drawing speed of the visualizers, the cable box over Wi-Fi.
- Ideas next (none asked for yet): gapless playback (mpv playlist with the next song appended), a "Music" row
  in the guide, seeking within a song, playlists the owner makes, lyrics, Android box support.

## Audiobooks (29 Nov, same session, owner's request: "the same thing but for audiobooks on channel 2")
Owner's choices: channel 2; **no visualizer: the cover art** ("they shouldn't use the visualizer. it should be cover
art"). Channel 1 stays free for their last idea. They also asked to "discuss complexity of subtitles" (below).

**Built on Music On Demand**: `tv/bookdemand.py` `BookDemand(MusicDemand)` reuses the rows, pages, search, mini
mode and drawing; `getsome/booklib.py` gives the catalog **in Music's shape** (`albums` = books, `artists` =
authors, `tracks` = files) so those screens work unchanged. To allow that, `MusicDemand` got hooks: `lib`
(the data module; it calls `self.lib.…`, never `musiclib.…`), `TITLE` / `TITLE_COLOR` / `PANEL_TITLE`, `_rows()`,
`_hero_info()`, `_artist_line()`, `_live_art()` (Music: the visualizer; books: the cover), `_box_label()`,
`_progress()`, `_page_hint()`, `_forget_cont()`. Page buttons now shrink to fit one row. **Change Music with
Audiobooks in mind** (and check both). `musiclib.scan_folders()` is the shared scanner (`.m4b` added to
`AUDIO_EXT`). TV glue: `TVWindow.abk`, `BOOK_TYPE`, `self.audio = (mod, abk)` with `_audio_svc()` /
`_audio_active()`; entering one audio service leaves the other; BACK menu has six rows (SWITCH TO AUDIOBOOKS).

**Library** (`booklib.py`): a book = a folder of files (one per chapter; CD1/CD2 merged) or one long file with
chapters inside (ffprobe `-show_chapters` for files over 20 min; else each file is a chapter). Title from the album
tag or folder; author from albumartist/artist or the folder above; narrator from narrator/composer tags,
`reader.txt` or a `metadata.opf` (`role="nrt"`); description from `desc.txt` / `description.txt` / `.opf` /
`book.nfo`; series from Calibre `.opf` meta (a row per series with 2+ books). Book: `chapters`
[{title, file, at, start}], `offsets` (each file's start in the book), `dur`. Files: `book_library.json`,
`book_history.json` ({book id: file, pos, at, dur, t, done}; finished with < 60 s left), `book_favourites.json`.
Settings: `book_folders`, `book_channel` (2), `book_speed`. CLI `getsome scan-books`.

**Controls**: Home rows Continue listening (OK carries straight on; MENU removes), Recently added, Favourites, Books,
Authors, series, genres, Finished. Book page: Resume · N left / Play, Start over, Mark finished, the author, ♥, and
chapters (▶ marks where you are; OK plays from a chapter). **Now Listening**: the cover over a slowly drifting blurred
copy, title, author, narrator, chapter N of M with its bar, time left in the book (at the speed), badges.
OK pause; ◀ back 15 s / ▶ ahead 30 s (quick repeats go 2× then 4× further, one seek 0.6 s after the last press);
▲▼ chapters (▲ first restarts the chapter after 5 s); MENU speed (0.8–2×, saved, applied with mpv `speed`, reset
to 1× whenever Audiobooks isn't playing a book), sleep timer (15–90 min or end of chapter; fades out over 12 s,
pauses, saves), chapters (opens the book page on them), mark finished, return to cable. Place saved every 5 s,
on pause, seeks and leaving; resuming starts 3 s back. End of the last file → "THE END", marked finished.
**Channel 2 is a launch page** (owner's fix request, 29 Nov: "it should ask if we want to launch into audiobooks on
demand and show the last 6 books we have listened to"): "Open Audiobooks On Demand?" with an OK pill, and the last 6
books listened to (`History.recent()`, finished ones too; "Newest books" when nothing was listened to yet) over the
first book's blurred cover, with On Demand's quiet browsing music. OK opens Audiobooks On Demand; ◀▶ (routed by
`TVWindow._handle` to `abk.promo_move`) picks a book and OK carries straight on with it.
**Bug fixed the same day**: adding Audiobooks dropped `self.renderer.mod = self.mod` in `TVWindow.__init__`, so Music
played but drew nothing (black screen). Lesson: after touching TV glue, check **pixels** of every built-in channel
(the sandbox test only checked modes). Previews on home: from your place or past the opening credits, 30 s.
Cable box: `book_catalog` head-end call (as Music), `book_channel` in `info`, book folders allowed for `/f/`; each box
keeps its own places (**no sync between PC and box yet**: an obvious next step for audiobooks).
Tested in the sandbox: a folder book (3 mp3 chapters, cover.jpg, desc.txt, narrator tag) and an .m4b with 3 embedded
chapters and embedded cover; channel, page, playing, skips across chapters, speed, sleep timer menu, mini, the BACK
menu, Settings → Audiobooks. Not tested: real long books (10 h+ m4b seeking), real speakers.

**Subtitles for audiobooks: owner decided "skip subtitles for now" (29 Nov). Don't build unless asked again.**
Options as discussed: (1) a subtitle/lyrics file next to the book
(`.srt` / `.vtt` / `.lrc`) → easy, a few hours: parse it and draw the current line under the cover. Rare for
audiobooks. (2) Make them on the computer with offline speech recognition (whisper.cpp / faster-whisper): no
internet, but a big download (model 75 MB–1.5 GB, plus the program, in the AppImage), and slow on a CPU (a 10 h book
≈ 1–5 h with a small model, in the background, once; GPU faster but AMD/NVIDIA setups differ); then cached `.srt`.
Accuracy good for clear narration, names often wrong. (3) Matching the real book text (an EPUB) to the audio ("forced
alignment") → word-perfect, but needs the ebook and an aligner on top of (2). Recommendation given to the owner:
(1) now if they have files, (2) as an opt-in "Make subtitles for this book" button later.

## Remote "OK does nothing" = air-mouse mode (28 Nov) · ready fix, NOT applied
Owner report: OK stopped working on both PCs (Enter on the remote's keyboard still worked; re-running
Settings → Remote control → "Fix the OK button…" didn't help). Cause: **the remote had been switched into
its air-mouse mode**, where OK sends a *left mouse click* (BTN_LEFT) instead of a key. TV mode hides the
cursor and ignored clicks; the hwdb fix (`remote_helper.py`) only remaps KEY_OK/KEY_SELECT, so it can't
help. Switching air-mouse mode off fixed it. **First thing to ask if OK "stops working" again.**

A safety net was written and tested (right click opened the BACK menu, left click chose in it, in cable
mode and in On Demand) but the owner asked **not to ship it for now**. To apply it, add to `TVWindow` in
`getsome/tv/app.py`, just before the "game controllers" section (`_duplicate` already exists):
```python
    # ------------------------------------------------------------------ mouse clicks
    def mousePressEvent(self, ev):
        """Remotes with an "air mouse" mode send OK as a left mouse click (and some send Back as a right
        click): treat them as the buttons, so OK works whichever mode the remote is in."""
        action = {Qt.LeftButton: "enter", Qt.RightButton: "back", Qt.BackButton: "back",
                  Qt.MiddleButton: "menu"}.get(ev.button())
        if action is None:
            return super().mousePressEvent(ev)
        _log.debug("mouse button as %s", action)
        if self._duplicate(action, "mouse"):
            return
        self._handle(action, 0)
        self.video.update()

    def mouseDoubleClickEvent(self, ev):
        self.mousePressEvent(ev)          # two quick OK presses arrive as a double click
```
Side effect to mention when shipping: a real mouse click in TV mode then also counts as OK / BACK.

## Android cable box: removed (8 Dec, owner's decision)
The owner: "it doesn't work at all", and buffering takes far too long for live cable. `android/`,
`.github/workflows/android.yml` and the release's APKs were removed; the head-end protocol is unchanged
(`guide_rows` etc. still answer). Might come back one day as an On Demand-only app: the last version is in
the git history (the commit before "Remove the Android cable box"). Older notes in this file that mention
Android are history.

## Volume sliders (26 Nov)
TV-mode MENU has two slider rows: **VOLUME** (the TV volume, 0–130, saved as `settings["volume"]`, the
same value as Settings → TV volume and the remote's volume keys, which now also save it) and **ADS**
(`settings["ad_volume"]`, default 50: commercials play at that percent of the TV volume; 0 = silent).
`TVWindow._apply_volume` is the one place that sets mpv's volume: called before each file loads, and
it lowers only FS42 `content_type == "commercial"` (own ads, generated ads, promos and IDs in the
commercial pool), not bumps, cards in intermissions or shows. Also in Settings as "Commercials (% of TV)".

## AppImages (24 Nov)
Two files, one per edition: **NeonCable42-x86_64.AppImage** and **XCable-x86_64.AppImage**, published as
**GitHub Releases** of this repo by `.github/workflows/appimage.yml` (push a tag `vYYYY.MM.DD` or "Run
workflow" in the Actions tab with a version). The release notes are the commit subjects since the previous
tag, and they are the "What's new" list in the AppImage's updater.
- **Build**: `packaging/build_appimage.sh <neon|xcable|both> [out]` on Ubuntu 24.04 (glibc 2.39; Fedora and
  Bazzite are newer). Inside: python-build-standalone 3.13 with every requirement (PySide6-Essentials
  instead of the full PySide6), our code, FS42 (minus docs/tests), ffmpeg/ffprobe and libmpv from Ubuntu
  with the libraries they need (collected through ldd; never glibc, GL/EGL/Vulkan/VA drivers, X11/Wayland,
  PulseAudio/PipeWire/ALSA, D-Bus, udev: see `EXCL` in the script and `packaging/excludelist`).
  `packaging/AppRun` sets `GETSOME_EDITION`, `GETSOME_VERSION` (the tag), `GETSOME_LIBMPV`,
  `GETSOME_FS42_DIR`, `PYTHONNOUSERSITE` and keeps the Steam fixes from `getsome.sh`. About 690 MB
  unpacked, roughly a third of that as an AppImage. Local test without appimagetool:
  `PYTHON_DIR=<relocatable python> packaging/build_appimage.sh neon` then `build/AppDir-neon/AppRun list`.
  The build exports `PYTHONNOUSERSITE=1` so pip can't skip packages already in the build machine's home
  folder (this hid a missing `requests`, which FS42 imports at start-up).
- **In the code**: `paths.APPIMAGE` (set by the AppImage runtime), `paths.launcher_path()` (what menus,
  Steam, autostart run), `paths.launch_cmd()` (start a fresh copy: head-end service, music composer),
  `paths.launch_hint()` (for messages), `paths.version()` (tag, or git HEAD). `getsome/__init__.py` points
  python-mpv at `GETSOME_LIBMPV`. Moving from the git copy is automatic: the app-menu entry and desktop
  shortcut are rewritten on start (`desktop.refresh_if_installed`), the sharing service restarts from the
  AppImage because its version differs (`headend.ensure_current`, which also rewrites the autostart
  entry), and Settings → "Add to Steam" (with Steam closed) re-points the existing shortcut.
- **Updater, AppImage mode** (`updater.py`): reads the repo's releases from the GitHub API, picks the newest
  with this edition's file, downloads it and its `.sha256`, checks the hash, replaces the AppImage in place
  and restarts it. Uses the computer's own certificate list (Fedora keeps it in `/etc/pki`, which the
  bundled OpenSSL doesn't look in), else certifi's. The git checkout keeps the git updater.
- **Offline audit (24 Nov)**: network code exists only in `updater.py` (only when "Check for updates" is
  pressed), `headend.py` (home network, only when sharing is switched on) and `cablebox.py` (only in cable-box
  mode, talking to the head-end). FS42 imports its web server module at start-up (hence `requests`) but only
  runs it with `--server` or no arguments; we always pass arguments. Its TMDB lookups live in that server.
- **Tested here**: AppDirs of both editions: `list`, demo build of three channels through FS42, setup
  window (XCable look and fonts), bundled libmpv decoding frames. TV mode in the sandbox draws black with
  both the git copy and the AppImage (llvmpipe, see Known issues), so the picture on real hardware is the
  owner's test. Not testable here: FUSE mount, Steam launch, Bazzite.

## How to verify quickly (dev)
```bash
Xvfb :99 -screen 0 1280x720x24 &                 # sandbox only
export DISPLAY=:99 GETSOME_DATA_DIR=/tmp/gs XDG_CONFIG_HOME=/tmp/gscfg
python3 -m getsome demo                          # fake library + 3 channels, built
python3 -m getsome list
python3 -m getsome tv --windowed                 # or drive TVWindow from a script and grab frames
python3 -m getsome upkeep                        # top up / rebuild schedules
# time travel for schedule tests (apt install faketime): build "10 days ago", then upkeep today
faketime -f "-10d" python3 -m getsome build "Neon TV"
FAKETIME_DONT_FAKE_MONOTONIC=1 faketime -f "@2026-11-19 03:10:00" python3 -m getsome tv --windowed --channel 7
```
Mock TMM libraries are easy to fake: copy a tiny `ffmpeg -f lavfi testsrc2` clip into `Show (Year)/Season N/Show - SxxEyy.mkv` with `<episodedetails>` NFOs, plus `tvshow.nfo` and `<movie>` NFOs.

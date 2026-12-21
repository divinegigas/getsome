"""GetSome command line.

    getsome                         setup window (or TV mode if "launch into TV" is on)
    getsome setup                   setup window
    getsome tv                      fullscreen TV mode
    getsome demo                    generate a demo library + channels and build them
    getsome scan FOLDER             show what Neon Cable 42 finds in a TV folder
    getsome scan-music              read the music folders (Settings → Music) for Music On Demand
    getsome scan-books              read the audiobook folders (Settings → Audiobooks)
    getsome add-channel N NAME DIR [DIR...] [--sequential]
    getsome remove-channel NAME
    getsome list                    channels and how far their schedules run
    getsome build [NAME...]         rebuild channels (all, or just those named)
    getsome extend                  add another week to every schedule
    getsome upkeep                  top up schedules running short, rebuild ones that ended
    getsome newsfeed --test [KEY…]  check the news channels (74–76) can reach their live streams
    getsome add-to-menu             put Neon Cable 42 in the desktop's app menu (remove-from-menu undoes it)
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import paths


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(level=logging.DEBUG if verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not verbose:
        # FS42 is chatty at INFO
        for noisy in ("fs42", "FluidBuilder", "LiquidIO", "MEDIA", "CatalogAPI", "StationManager", "SEQUENCE"):
            logging.getLogger(noisy).setLevel(logging.WARNING)


def _prepare() -> None:
    from . import assets_gen, fs42

    assets_gen.ensure_runtime_assets()
    fs42.init()


def _build_progress(names: list[str] | None = None) -> int:
    """`build --progress`: what the setup window shows while building a schedule in a child process (the
    Future schedule: GETSOME_SCHEDULE=future). Lines starting @@ are for the window; the rest is the log."""
    from . import builder, model

    def out(line: str) -> None:
        print(line, flush=True)

    chans = model.load()
    todo = chans if not names else [c for c in chans if c.name in set(names)]
    for i, ch in enumerate(todo):
        out(f"@@CHAN\t{i}\t{len(todo)}\t{ch.number} {ch.name}")
        for c, err in builder.build([ch], chans, log=out,
                                    step=lambda s: out("@@STEP\t" + " ".join(s.split()))):
            out(f"@@FAIL\t{c.name}\t{' '.join(err.split())}")
    out("@@DONE")
    return 0


def _build(names: list[str] | None = None, verbose: bool = False) -> int:
    from . import builder, model

    chans = model.load()
    todo = chans if not names else [c for c in chans if c.name.lower() in {n.lower() for n in names}]
    missing = set(n.lower() for n in names or []) - {c.name.lower() for c in todo}
    for m in missing:
        print(f"No channel named {m!r}")
    if not todo:
        print("Nothing to build.")
        return 1
    log = (lambda line: print(line)) if verbose else (lambda line: None if line.startswith("    ") else print(line))
    failures = builder.build(todo, chans, log=log)
    print("Build finished." if not failures else f"Build finished with {len(failures)} failure(s).")
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    raw = sys.argv[1:] if argv is None else argv
    if raw[:1] == ["newsfeed"]:
        # the news channels' online helper (getsome/newsfeed.py): started by TV mode, kept apart from it and
        # light (no Qt, no FS42, no asset checks)
        from . import newsfeed

        return newsfeed.main(raw[1:])
    p = argparse.ArgumentParser(prog="getsome", description="90s cable TV from your media library")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd")

    sub.add_parser("setup", help="setup window")

    tv = sub.add_parser("tv", help="fullscreen TV mode")
    tv.add_argument("--windowed", action="store_true", help="run in a window instead of fullscreen")
    tv.add_argument("--channel", type=int, help="start on this channel number")

    sub.add_parser("demo", help="generate demo media and channels, then build")

    sc = sub.add_parser("scan", help="show what Neon Cable 42 finds in a TV folder (changes nothing)")
    sc.add_argument("folder", type=Path)

    sm = sub.add_parser("scan-movies", help="read the movie folders (like Rescan in Add movies) and say what was "
                                            "found, and what was left out and why")
    sm.add_argument("--find", metavar="WORDS", help="explain what happened to the video files whose names contain "
                                                     "these words (also looks for them outside the movie folders)")

    add = sub.add_parser("add-channel", help="add a 24-hour channel from show folders")
    add.add_argument("number", type=int)
    add.add_argument("name")
    add.add_argument("folders", nargs="+", type=Path)
    add.add_argument("--sequential", action="store_true", help="play each show in order (default: shuffle)")
    add.add_argument("--no-build", action="store_true")

    rm = sub.add_parser("remove-channel", help="delete a channel")
    rm.add_argument("name")

    sub.add_parser("scan-books", help="read the audiobook folders (Settings → Audiobooks)")
    sub.add_parser("scan-music", help="read the music folders (Settings → Music) for Music On Demand")
    sub.add_parser("compose-music", help="compose any missing guide music tracks (runs in the background normally)")

    sub.add_parser("list", help="list channels")
    b = sub.add_parser("build", help="rebuild channels (all, or the ones named)")
    b.add_argument("names", nargs="*", help='channel names, e.g. "Trek" "Toons"')
    b.add_argument("--progress", action="store_true",
                   help="machine-readable progress lines (the setup window's Future tab builds this way)")
    sub.add_parser("extend", help="add a week to every schedule")
    sub.add_parser("add-to-menu", help="add Neon Cable 42 to the desktop app menu (Sound & Video)")
    sub.add_parser("remove-from-menu", help="remove Neon Cable 42 from the desktop app menu")
    sub.add_parser("upkeep", help="extend schedules running short and rebuild any that ended")
    sv = sub.add_parser("serve", help="share this computer's channels with cable boxes on the home network")
    sv.add_argument("--port", type=int, default=None)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    from . import steam

    steam.prepare_qt()          # before any QApplication exists
    _prepare()

    cmd = args.cmd
    if cmd is None:
        from . import settings

        # started from Steam (Big Picture, couch): straight to TV, like "launch straight into TV"
        cmd = "tv" if settings.load().get("launch_into_tv") or steam.from_steam() else "setup"

    if cmd == "setup":
        from .gui.main_window import run_setup

        return run_setup()

    if cmd == "tv":
        from .tv.app import run_tv

        return run_tv(windowed=getattr(args, "windowed", False), start_channel=getattr(args, "channel", None))

    if cmd == "demo":
        from . import demo

        demo.make_demo()
        return _build(verbose=args.verbose)

    if cmd == "scan-books":
        from . import booklib

        if not booklib.folders():
            print(f"No audiobook folders yet: add them in the setup window ({paths.in_settings('Libraries → Audiobooks')}).")
            return 1
        data = booklib.scan(lambda i, n, where: print(f"\r{i}" + (f"/{n}" if n else "") + " files", end="", flush=True))
        cat = booklib.catalog()
        print(f"\n{len(data.get('files') or {})} files, {len(cat['albums'])} books, {len(cat['artists'])} authors")
        return 0
    if cmd == "scan-music":
        from . import musiclib

        if not musiclib.folders():
            print("No music folders yet: add them in the setup window (Settings → Music).")
            return 1
        data = musiclib.scan(lambda i, n, where: print(f"\r{i}" + (f"/{n}" if n else "") + " files", end="", flush=True))
        cat = musiclib.catalog()
        print(f"\n{len(data.get('files') or {})} songs, {len(cat['albums'])} albums, {len(cat['artists'])} artists")
        return 0
    if cmd == "compose-music":
        from . import assets_gen

        rc = assets_gen.compose_all()
        ready = [n for k, n, _p in assets_gen.ready_tracks()]
        print(f"{len(ready)} guide tracks ready: {', '.join(ready)}")
        return rc

    if cmd == "scan-movies":
        return _scan_movies(args.find)

    if cmd == "scan":
        from . import media_index

        shows = media_index.find_shows(args.folder)
        if not shows:
            print(f"No show folders found in {args.folder}")
            return 1
        print(f"{'Show':<44} {'Episodes':>8}  Seasons   Notes")
        for folder in shows:
            sh = media_index.scan_show(folder)
            seasons = sh.seasons
            srange = f"{seasons[0]}-{seasons[-1]}" if len(seasons) > 1 else (str(seasons[0]) if seasons else "-")
            notes = []
            if sh.skipped_specials:
                notes.append(f"{sh.skipped_specials} specials skipped")
            if sh.unnumbered:
                notes.append(f"{sh.unnumbered} without season/episode numbers (played last)")
            if not sh.episodes:
                notes.append("NO EPISODES FOUND")
            print(f"{sh.title[:44]:<44} {len(sh.episodes):>8}  {srange:<9} {', '.join(notes)}")
        return 0

    if cmd == "add-channel":
        from . import channel_writer, model

        chans = model.load()
        ch = model.find(chans, args.name)
        mode = model.SEQUENTIAL if args.sequential else model.SHUFFLE
        shows = []
        for f in args.folders:
            f = f.expanduser().resolve()
            if not f.is_dir():
                print(f"Error: not a folder: {f}")
                return 1
            shows.append(model.ShowRef(folder=str(f)))
        if ch is None:
            ch = model.Channel(number=args.number, name=args.name)
            chans.append(ch)
        ch.number, ch.mode, ch.shows = args.number, mode, shows
        ch.template = "marathon" if args.sequential else "shuffle"
        try:
            channel_writer.check_number(ch, chans)
        except channel_writer.ChannelNumberTaken as e:
            print(f"Error: {e} Pick another number, or remove it first.")
            return 1
        model.save(chans)
        print(f"Saved channel {ch.number} {ch.name} ({len(shows)} shows, {mode})")
        return 0 if args.no_build else _build([ch.name], args.verbose)

    if cmd == "remove-channel":
        from . import builder, model

        chans = model.load()
        ch = model.find(chans, args.name)
        if ch is None:
            print(f"No channel named {args.name!r}")
            return 1
        builder.remove_channel(ch, chans)
        print(f"Removed {ch.name}")
        return 0

    if cmd == "list":
        import datetime as dt

        from . import channel_writer, fs42, model

        chans = model.load()
        if not chans:
            print(f"No channels yet. Run  {paths.launch_hint()}  to open the setup window.")
        numbers = [c.number for c in chans]
        for c in chans:
            end = fs42.schedule_end(c.name) if c.built_hash else None
            state = f"scheduled until {end:%a %d %b %H:%M}" if end else "not built"
            if c.built_hash and (end is None or end < dt.datetime.now()):
                state = "schedule ended (run: getsome upkeep)"
            if c.built_hash and channel_writer.preview_hash(c) != c.built_hash:
                state += " (changed - needs build)"
            dup = "   <- duplicate number" if numbers.count(c.number) > 1 else ""
            print(f"{c.number:>4}  {c.name:<24} {c.mode:<10} {c.content_text:>10}  {state}{dup}")
        return 0

    if cmd == "build":
        if args.progress:
            return _build_progress(args.names or None)
        return _build(args.names or None, args.verbose)

    if cmd in ("add-to-menu", "remove-from-menu"):
        from . import desktop

        if cmd == "add-to-menu":
            print(f"Added to the app menu: {desktop.install()}")
        else:
            desktop.remove()
            print("Removed from the app menu.")
        return 0

    if cmd == "serve":
        from . import headend

        headend.serve(args.port or headend.PORT)
        return 0

    if cmd == "upkeep":
        from . import upkeep

        names = upkeep.run(log=print)
        print(f"Updated: {', '.join(names)}" if names else "All schedules are good for the next few days.")
        return 0

    if cmd == "extend":
        from . import fs42

        return fs42.extend_schedules()

    p.print_help()
    return 2



def _scan_movies(find: str | None) -> int:
    """`scan-movies [--find WORDS]`: the movie rescan, explained (a fallback for the GUI's Rescan)."""
    import os
    import re

    from . import library, media_index

    folders = library.movie_folders()
    if not folders:
        print("No movie folders yet: add them in the setup window (Settings → Movie library folders).")
        return 1
    print("Movie folders:")
    for f in folders:
        print(f"   {f}" + ("" if Path(f).is_dir() else "   <- NOT THERE (drive unplugged?)"))
    movies = library.scan_movie_library()
    left = library.movies_left_out()
    print(f"\nFound {len(movies)} movies (saved: the setup window and On Demand use this scan).")
    problems = [x for x in left if x[1] not in media_index.EXTRA_REASONS]
    if problems:
        print("\nLeft out:")
        for path, why in problems:
            print(f"   {path}\n      {why}")
    if not find:
        return 0

    words = [w for w in re.split(r"[\s._-]+", find.lower()) if w]

    def matches(name: str) -> bool:
        low = re.sub(r"[._-]+", " ", name.lower())
        return all(w in low for w in words)

    taken = {os.path.realpath(m.path): m for m in movies}
    why_left = {os.path.realpath(p): why for p, why in left}
    roots = [os.path.realpath(f).rstrip("/") + "/" for f in folders]
    print(f"\nFiles with \"{find}\" in their name:")
    seen = 0
    places = [Path.home()] + [p for p in (Path("/run/media"), Path("/media"), Path("/mnt")) if p.is_dir()]
    done = set()
    for n, place in enumerate([Path(f) for f in folders] + places):
        for r, dirs, files in os.walk(place, followlinks=False):
            if n >= len(folders):              # outside the movie folders: skip hidden ones (~/.cache…)
                dirs[:] = [d for d in dirs if not d.startswith(".")]
            for f in files:
                p = Path(r) / f
                real = os.path.realpath(p)
                if real in done or not matches(f) or p.suffix.lower() in media_index.SIDE_FILES:
                    continue
                done.add(real)
                seen += 1
                inside = any(real.startswith(rt) for rt in roots)
                if real in taken:
                    m = taken[real]
                    print(f"   OK   {p}\n        listed as “{m.label}”")
                elif not inside:
                    print(f"   --   {p}\n        not inside any movie folder above, so it isn't scanned")
                else:
                    why = why_left.get(real) or next((w for q, w in why_left.items() if real.startswith(q + "/")), "")
                    rel = Path(real[len(next(rt for rt in roots if real.startswith(rt))):])
                    if not why and any(part.startswith(".") for part in rel.parts):
                        why = "hidden (its name, or a folder it's in, starts with a dot)"
                    if not why and p.suffix.lower() not in media_index.VIDEO_EXTS:
                        why = f"not a video type it plays ({p.suffix.lower() or 'no extension'})"
                    print(f"   NO   {p}\n        {why or 'not taken, reason unknown (please report this line)'}")
    if not seen:
        print("   none found in the movie folders, your home folder or plugged-in drives")
    return 0


if __name__ == "__main__":
    sys.exit(main())

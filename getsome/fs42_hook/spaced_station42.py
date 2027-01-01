"""Run FieldStation42's station_42.py with films spaced out across channels (owner, 1 Jan: "i have 2
differnt channels playing shrek 2 30 min apart ... it should be on both, but not at the same time").

    python spaced_station42.py /path/to/station_42.py ARGS...

FS42 already skips a film that a "sibling" channel is playing at an overlapping time
(LiquidSchedule._build_exclusion_index -> Catalog.find_candidate), but it only counts channels that share
one content_dir, and every Neon Cable 42 channel has its own (catalog/<channel>). FS42 stays unmodified:
this runner wraps that one method before station_42.py runs, so the index also holds the films every
other channel has scheduled, each window widened by GETSOME_FILM_GAP_MINUTES on both sides. FS42 then
picks the next film in its usual "fewest plays first" order instead, and when every film is blocked it
falls back to scheduling without the index (its own "overlap unavoidable" warning), so a build never fails
because of this.

Films are told apart by their tag: a channel's films are "Movies", a time block's "Movies_<block>"
(channel_writer.MOVIES_TAG / block_movies_tag). Films played in order (sequences) are never moved: FS42
schedules sequences without the index.

Kept in a folder of its own so that running it as a script puts nothing else on sys.path (getsome/fs42.py
would hide FS42's fs42 package).
"""

import datetime as dt
import logging
import os
import runpy
import sys

MOVIES_TAG = "Movies"


def _is_film(entry) -> bool:
    tag = getattr(entry, "tag", "") or ""
    return tag == MOVIES_TAG or tag.startswith(MOVIES_TAG + "_")


def _install(gap: dt.timedelta) -> None:
    from fs42.liquid_io import LiquidIO
    from fs42.liquid_schedule import LiquidSchedule
    from fs42.station_manager import StationManager

    log = logging.getLogger("getsome.film_spacing")
    fs42_own = LiquidSchedule._build_exclusion_index

    def spaced_index(self, start_time, end_target):
        index = fs42_own(self, start_time, end_target)
        try:
            me = self.conf["network_name"]
            io = LiquidIO()
            added = 0
            for station in StationManager().stations:
                name = station.get("network_name")
                if not name or name == me:
                    continue
                for block in io.query_liquid_blocks(name, str(start_time - gap), str(end_target + gap)):
                    c = block.content
                    if c is None or isinstance(c, list) or not _is_film(c):
                        continue
                    rp = c.realpath or os.path.realpath(c.path)
                    index.setdefault(rp, []).append((block.start_time - gap, block.end_time + gap))
                    added += 1
            if added:
                log.info(f"[{me}] keeping films {gap} away from {added} showing(s) on other channels")
        except Exception as e:     # spacing is a nicety: never let it stop a build
            log.warning(f"film spacing skipped: {e}")
        return index

    LiquidSchedule._build_exclusion_index = spaced_index


def main() -> None:
    station42 = sys.argv[1]
    sys.argv = [station42, *sys.argv[2:]]
    try:
        minutes = float(os.environ.get("GETSOME_FILM_GAP_MINUTES", "0"))
    except ValueError:
        minutes = 0
    if minutes > 0:
        _install(dt.timedelta(minutes=minutes))
    runpy.run_path(station42, run_name="__main__")


if __name__ == "__main__":
    main()

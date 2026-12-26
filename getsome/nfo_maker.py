"""Setup → Settings → TV library → "Episode info maker…": episode .nfo files for shows numbered straight
through (anime ripped 1, 2, 3 … 170), where TinyMediaManager's season-based matching goes wrong.

Owner, 25 Dec: TinyMediaManager split a long anime ripped in absolute order into the guide's seasons and
renamed part of it, with no undo; "if we could have a NFO creator like TMM in the setup screen that would
actually work with anime that would be sick". So:
  * pick a show folder; each video gets a number from its file name (absolute numbering: "061",
    "- 061 -", "E061", "Episode 61", "S01E061"…), or from the order the files were ripped (their dates,
    which a rename doesn't change), or their order by name, then fixed by hand in the table if needed;
  * the episode list comes from episode_lookup.py (only after the owner says yes on a confirm box);
  * nothing is written until the owner presses Write; then each video gets "<same name>.nfo" with season 1
    and its absolute episode number (how Kodi and this app order an anime), title, air date and plot.

This module never goes online and never moves or deletes a video file; it renames videos only through
rename() below, which the window calls after the owner has seen every old and new name and pressed Rename. It only writes .nfo files
next to the videos (and a tvshow.nfo only when the show has none). Every .nfo it would replace is copied to
the app's own data folder first (nfo_maker/runs/), and Undo puts them back (or removes the ones it made),
skipping any file that has been changed since, so a later TinyMediaManager run is never undone by mistake.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from . import media_index, paths

MAX_RUNS = 20            # write runs kept for Undo (oldest dropped)
MODES = ("names", "dates", "folder")
MODE_LABELS = {
    "names": "The numbers in their file names",
    "dates": "The order they were ripped (oldest file first)",
    "folder": "Their order in the folder (by name)",
}


@dataclass
class EpisodeFile:
    path: Path
    rel: str                         # path inside the show folder, for showing
    mtime: float
    name_number: int | None          # absolute number read from the file name
    name_season: int | None = None   # an SxxEyy name with a season other than 1 (not an absolute number)
    name_episode: int | None = None
    special: bool = False            # season 0 / OVA / special in the name: left unticked
    nfo_now: dict = field(default_factory=dict)   # the info file there now: {"title", "season", "episode"}


# ------------------------------------------------------------------ reading numbers from file names

_SXE = re.compile(r"[Ss](\d{1,3})[ ._-]?[Ee](\d{1,4})(?!\d)")
_EXPLICIT = re.compile(r"(?:^|[\s._\-\[(])(?:episode|ep|e|#)[\s._]?(\d{1,4})(?:v\d)?(?![\dp])", re.I)
_DASH = re.compile(r"(?:^|\s)-\s*(\d{1,4})(?:v\d)?(?=$|[\s.\[(])")
_LEADING = re.compile(r"^(\d{1,4})(?:v\d)?(?=$|[\s._\-\])])")
_BRACKET = re.compile(r"\[(\d{1,4})(?:v\d)?\]")
_SPECIAL = re.compile(r"(?:^|[\s._\-\[(])(?:ova|oad|special|sp\d|ncop|nced|creditless|preview|recap film)(?:$|[\s._\-\])\d])", re.I)
# tokens that hold digits but aren't episode numbers
_NOISE = [re.compile(p, re.I) for p in (
    r"\b\d{3,4}[pi]\b", r"\b[xh]\.?26[45]\b", r"\bhevc\b", r"\b\d{1,2}bit\b", r"\b(?:ac3|dts|aac|flac)[\d.]*\b",
    r"\b\d\.\d\b", r"\[[0-9a-f]{8}\]", r"\((?:19|20)\d\d\)", r"\b(?:19|20)\d\d\b", r"\bv\d\b", r"\b(?:dvd|bd|bluray)\b",
    r"\b\d+x\d+\b")]


def _strip_title(stem: str, show_title: str) -> str:
    """Drop the show's own name from the front ("Mobile Suit 00 - 012" -> " - 012"), digits and all."""
    if not show_title:
        return stem
    t = re.sub(r"\s*\((?:19|20)\d\d\)\s*$", "", show_title).strip()
    words = [re.escape(w) for w in re.split(r"[\s._\-:;,!?']+", t) if w]
    if not words:
        return stem
    m = re.match(r"^[\[(]?" + r"[\s._\-:;,!?']*".join(words) + r"[\])]?", stem, re.I)
    return stem[m.end():] if m else stem


def number_from_name(stem: str, show_title: str = "") -> tuple[int | None, int | None, int | None, bool]:
    """(absolute number, season, episode, special) read from a file name without its extension.

    An SxxEyy name counts as absolute only in season 1 (S01E061); in other seasons the number isn't
    absolute, so it's returned as (None, season, episode) for the table to show."""
    rest = _strip_title(stem, show_title)
    m = _SXE.search(rest)
    if m:
        s, e = int(m.group(1)), int(m.group(2))
        if s == 0:
            return None, 0, e, True
        if s == 1:
            return e, None, None, False
        return None, s, e, False
    special = bool(_SPECIAL.search(rest))
    for rx in (_EXPLICIT, _DASH, _LEADING, _BRACKET):
        m = rx.search(rest)
        if m:
            return int(m.group(1)), None, None, special
    clean = rest
    for rx in _NOISE:
        clean = rx.sub(" ", clean)
    nums = re.findall(r"(?<![\d.])(\d{1,4})(?![\d.])", clean)
    if len(nums) == 1:
        return int(nums[0]), None, None, special
    return None, None, None, special


# ------------------------------------------------------------------ the show folder

def _natural(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _tag(xml: str, t: str) -> str:
    m = re.search(rf"<{t}>(.*?)</{t}>", xml, re.S)
    return html.unescape(m.group(1).strip()) if m else ""


def read_nfo(nfo: Path) -> dict:
    try:
        xml = nfo.read_text(errors="replace")
    except OSError:
        return {}
    return {"title": _tag(xml, "title"), "season": _tag(xml, "season"), "episode": _tag(xml, "episode")}


def show_name(folder: Path) -> str:
    """The name to look the show up by: its tvshow.nfo title, else the folder name without "(Year)"."""
    nfo = Path(folder) / "tvshow.nfo"
    if nfo.is_file():
        t = read_nfo(nfo).get("title")
        if t:
            return t
    return re.sub(r"\s*\((?:19|20)\d\d\)\s*$", "", Path(folder).name).strip()


def scan_folder(folder: Path, show_title: str = "") -> list[EpisodeFile]:
    """Every episode video under a show folder (extras, trailers and hidden files left out), by name."""
    folder = Path(folder)
    out: list[EpisodeFile] = []
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in media_index.EXTRA_DIRS]
        for f in files:
            p = Path(root) / f
            if f.startswith(".") or p.suffix.lower() not in media_index.VIDEO_EXTS or media_index.is_extra_name(p.stem):
                continue
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            n, s, e, special = number_from_name(p.stem, show_title)
            nfo = p.with_suffix(".nfo")
            out.append(EpisodeFile(p, str(p.relative_to(folder)), mtime, n, s, e, special,
                                   read_nfo(nfo) if nfo.is_file() else {}))
    out.sort(key=lambda f: _natural(f.rel))
    return out


def number(files: list[EpisodeFile], mode: str, first: int = 1) -> dict[Path, int | None]:
    """The absolute number for each file: from its name, or counting up from `first` in rip order (file
    dates, oldest first) or folder order. Specials are left out of the counting."""
    if mode == "names":
        out = {f.path: (None if f.special else f.name_number) for f in files}
        out.update(season_numbers(files))
        return out
    regular = [f for f in files if not f.special]
    if mode == "dates":
        regular.sort(key=lambda f: (f.mtime, _natural(f.rel)))
    out: dict[Path, int | None] = {f.path: None for f in files}
    for i, f in enumerate(regular):
        out[f.path] = first + i
    return out


def _sxe(f: EpisodeFile) -> tuple[int, int] | None:
    """(season, episode) when the file name is season-style (S01E05, S02E05…), else None."""
    m = _SXE.search(Path(f.rel).stem)
    return (int(m.group(1)), int(m.group(2))) if m else None


def season_numbers(files: list[EpisodeFile]) -> dict[Path, int]:
    """Straight-through numbers for season-style names past season 1 (owner, 26 Dec: after TinyMediaManager
    renamed a show ripped 1-170 into seasons, everything past season 1 came up blank).

    Counted from the folder itself, so it follows whatever split the renamer used: season 2 starts after
    the highest season-1 episode on disk, season 3 after the highest season-2 one, and so on. A season with
    no files at all stops the counting there (its length can't be known), so later seasons stay blank."""
    last: dict[int, int] = {}
    for f in files:
        se = _sxe(f)
        if se and se[0] >= 1 and not f.special:
            last[se[0]] = max(last.get(se[0], 0), se[1])
    if 1 not in last:
        return {}
    offset = {1: 0}
    s = 1
    while s + 1 in last:
        offset[s + 1] = offset[s] + last[s]
        s += 1
    out: dict[Path, int] = {}
    for f in files:
        se = _sxe(f)
        if f.special or not se or se[0] < 2 or se[0] not in offset:
            continue
        out[f.path] = offset[se[0]] + se[1]
    return out


def duplicates(numbers: dict[Path, int | None]) -> set[int]:
    seen: dict[int, int] = {}
    for n in numbers.values():
        if n is not None:
            seen[n] = seen.get(n, 0) + 1
    return {n for n, c in seen.items() if c > 1}


def by_number(episodes: list[dict]) -> dict[int, dict]:
    return {int(e["number"]): e for e in episodes if e.get("number")}


# ------------------------------------------------------------------ writing

def _el(tag: str, value, indent: str = "  ") -> str:
    if value is None or value == "":
        return ""
    return f"{indent}<{tag}>{escape(str(value))}</{tag}>\n"


def episode_xml(ep: dict, num: int, show_title: str) -> str:
    """A Kodi / TinyMediaManager-style episode .nfo: season 1 and the absolute number, so the show plays and
    sorts 1, 2, 3 … (this app reads <season>/<episode> and <title>; Kodi reads the rest too)."""
    title = (ep.get("title") or "").strip() or f"Episode {num}"
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n', "<episodedetails>\n",
             _el("title", title), _el("showtitle", show_title), _el("season", 1), _el("episode", num),
             _el("aired", ep.get("aired") or ""), _el("premiered", ep.get("aired") or ""),
             _el("plot", ep.get("plot") or "")]
    if ep.get("source") and ep.get("source_id") not in (None, ""):
        parts.append(f'  <uniqueid type="{escape(ep["source"])}" default="true">{escape(str(ep["source_id"]))}</uniqueid>\n')
    parts.append("</episodedetails>\n")
    return "".join(parts)


def tvshow_xml(show: dict) -> str:
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>\n', "<tvshow>\n",
             _el("title", show.get("title") or ""), _el("plot", show.get("plot") or ""),
             _el("premiered", show.get("premiered") or ""), _el("year", show.get("year") or ""),
             _el("studio", show.get("studio") or "")]
    for g in show.get("genres") or []:
        parts.append(_el("genre", g))
    if show.get("source") and show.get("id") not in (None, ""):
        parts.append(f'  <uniqueid type="{escape(show["source"])}" default="true">{escape(str(show["id"]))}</uniqueid>\n')
    parts.append("</tvshow>\n")
    return "".join(parts)


def _runs_dir() -> Path:
    return paths.data_dir() / "nfo_maker" / "runs"


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def write(folder: Path, plan: list[tuple[Path, str]]) -> dict:
    """Write each (nfo path, xml). Copies any .nfo it replaces into a new run folder first, so undo_last()
    can put it back. Only .nfo paths are accepted. Returns {"written", "replaced", "errors": [(path, msg)]}."""
    folder = Path(folder)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run = _runs_dir() / stamp
    i = 1
    while run.exists():
        i += 1
        run = _runs_dir() / f"{stamp}-{i}"
    run.mkdir(parents=True)
    entries, errors = [], []
    for n, (nfo, xml) in enumerate(plan):
        nfo = Path(nfo)
        if nfo.suffix.lower() != ".nfo":
            errors.append((str(nfo), "not an .nfo file, left alone"))
            continue
        backup = None
        if nfo.exists():
            backup = f"{n:05d}.nfo"
            try:
                shutil.copy2(nfo, run / backup)
            except OSError as e:
                errors.append((str(nfo), f"couldn't keep a copy, so it was left as it is ({e})"))
                continue
        entries.append({"nfo": str(nfo), "backup": backup, "sha": _sha(xml.encode("utf-8"))})
    manifest = {"folder": str(folder), "at": time.time(), "files": entries}
    (run / "manifest.json").write_text(json.dumps(manifest, indent=1))     # before any write: undo always works
    xmls = {str(Path(p)): x for p, x in plan}
    written = replaced = 0
    done = []
    for ent in entries:
        nfo = Path(ent["nfo"])
        tmp = nfo.with_name(f".{nfo.name}.part")
        try:
            tmp.write_bytes(xmls[str(nfo)].encode("utf-8"))
            tmp.replace(nfo)
            written += 1
            replaced += 1 if ent["backup"] else 0
            done.append(ent)
        except OSError as e:
            errors.append((str(nfo), str(e)))
            try:
                tmp.unlink()
            except OSError:
                pass
    manifest["files"] = done
    (run / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if not done:
        shutil.rmtree(run, ignore_errors=True)
    _trim_runs()
    return {"written": written, "replaced": replaced, "errors": errors}


def _trim_runs() -> None:
    runs = sorted(d for d in _runs_dir().iterdir() if d.is_dir()) if _runs_dir().is_dir() else []
    for d in runs[:-MAX_RUNS]:
        shutil.rmtree(d, ignore_errors=True)


def runs() -> list[dict]:
    """Write runs that can still be undone, newest first: {"dir", "folder", "at", "count"}."""
    out = []
    if not _runs_dir().is_dir():
        return out
    for d in sorted(_runs_dir().iterdir(), reverse=True):
        if not d.is_dir() or d.name.endswith("-undone"):
            continue
        try:
            m = json.loads((d / "manifest.json").read_text())
        except (OSError, ValueError):
            continue
        out.append({"dir": str(d), "folder": m.get("folder", ""), "at": m.get("at", 0), "count": len(m.get("files", []))})
    return out


def undo(run_dir: str | Path) -> dict:
    """Put back what one write run replaced, and remove the .nfo files it made. A file that was changed
    since (by TinyMediaManager or by hand) is left alone and listed in "skipped"."""
    run = Path(run_dir)
    m = json.loads((run / "manifest.json").read_text())
    restored = removed = 0
    skipped, errors = [], []
    for ent in m.get("files", []):
        nfo = Path(ent["nfo"])
        try:
            now = nfo.read_bytes()
        except FileNotFoundError:
            now = None
        except OSError as e:
            errors.append((str(nfo), str(e)))
            continue
        if now is not None and _sha(now) != ent["sha"]:
            skipped.append(str(nfo))
            continue
        try:
            if ent.get("backup"):
                shutil.copy2(run / ent["backup"], nfo)
                restored += 1
            elif now is not None:
                nfo.unlink()
                removed += 1
        except OSError as e:
            errors.append((str(nfo), str(e)))
    run.rename(run.with_name(run.name + "-undone"))
    return {"restored": restored, "removed": removed, "skipped": skipped, "errors": errors}


# ------------------------------------------------------------------ renaming to straight-through numbers
#
# Owner, 26 Dec: TVmaze had only part of a long anime and the MyAnimeList lookup timed out, so "the rename is
# the best way … like show name episode number" — rename the videos to "<Show> - S01E001.mkv" … so
# TinyMediaManager's AniDB scraper in absolute order can match them. Only on the owner's press of Rename after
# seeing every old and new name; each video's own side files (same name: .nfo, .srt, -thumb.jpg…) move with
# it; nothing is deleted or moved to another folder; Undo puts every old name back.

_BAD_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_show_name(title: str) -> str:
    t = _BAD_CHARS.sub(" ", title or "").strip(" .")
    return re.sub(r"\s+", " ", t) or "Episode"


# Owner, 26 Dec: TinyMediaManager read "Show - 001" as season 0 episode 01 and "Show - 101" as season 1 episode
# 01, so the name style is a pick, with season-1 numbering (S01E001, which it and this app read as absolute) first.
RENAME_SCHEMES = ("sxe", "e", "plain")
RENAME_LABELS = {
    "sxe": "Show - S01E001  (TinyMediaManager / Kodi, absolute order)",
    "e": "Show - E001",
    "plain": "Show - 001  (some tools read 101 as season 1 episode 1)",
}


def rename_stem(show: str, n: int, width: int, scheme: str = "sxe") -> str:
    if scheme == "plain":
        return f"{show} - {n:0{max(3, width)}d}"
    if scheme == "e":
        return f"{show} - E{n:0{max(2, width)}d}"
    return f"{show} - S01E{n:0{max(2, width)}d}"


def rename_plan(files: list[EpisodeFile], numbers: dict[Path, int | None], show_title: str,
                scheme: str = "sxe") -> list[tuple[Path, Path]]:
    """(old, new) for every numbered, non-special video whose name isn't already right, plus its side files.
    Numbers used twice are left out. Same folder only. scheme: one of RENAME_SCHEMES."""
    dups = duplicates(numbers)
    nums = [n for f in files if (n := numbers.get(f.path)) is not None and not f.special and n not in dups]
    width = len(str(max(nums))) if nums else 1
    show = safe_show_name(show_title)
    out: list[tuple[Path, Path]] = []
    for f in files:
        n = numbers.get(f.path)
        if n is None or f.special or n in dups:
            continue
        new_stem = rename_stem(show, n, width, scheme)
        old_stem = f.path.stem
        if old_stem == new_stem:
            continue
        out.append((f.path, f.path.with_name(new_stem + f.path.suffix)))
        try:
            siblings = list(f.path.parent.iterdir())
        except OSError:
            siblings = []
        for s in siblings:
            if s == f.path or not s.is_file() or s.suffix.lower() in media_index.VIDEO_EXTS:
                continue
            if s.name.startswith(old_stem + ".") or s.name.startswith(old_stem + "-"):
                out.append((s, s.with_name(new_stem + s.name[len(old_stem):])))
    return out


def _renames_dir() -> Path:
    return paths.data_dir() / "nfo_maker" / "renames"


def rename_problems(plan: list[tuple[Path, Path]]) -> list[str]:
    """Why the plan can't run as it is (a new name taken by a file that isn't being renamed, two files to one
    name), or [] when it's safe."""
    olds = {Path(o) for o, _n in plan}
    seen: set[Path] = set()
    out = []
    for o, n in plan:
        n = Path(n)
        if n in seen:
            out.append(f"two files would both be named {n.name}")
        seen.add(n)
        if n.exists() and n not in olds:
            out.append(f"{n.name} is already there")
    return out


def rename(folder: Path, plan: list[tuple[Path, Path]]) -> dict:
    """Rename every (old, new) in two steps (through hidden temporary names, so swaps work). The list of
    names is saved before anything moves, so Undo always works. {"renamed", "errors": [(path, msg)]}."""
    problems = rename_problems(plan)
    if problems:
        return {"renamed": 0, "errors": [("", p) for p in problems]}
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run = _renames_dir() / stamp
    i = 1
    while run.exists():
        i += 1
        run = _renames_dir() / f"{stamp}-{i}"
    run.mkdir(parents=True)
    entries = [{"old": str(o), "new": str(n)} for o, n in plan]
    manifest = {"folder": str(folder), "at": time.time(), "files": entries}
    (run / "manifest.json").write_text(json.dumps(manifest, indent=1))
    errors, moved = [], []
    for k, ent in enumerate(entries):
        o = Path(ent["old"])
        tmp = o.with_name(f".rename-{stamp}-{k:05d}{o.suffix}")
        try:
            o.rename(tmp)
            ent["tmp"] = str(tmp)
            moved.append(ent)
        except OSError as e:
            errors.append((str(o), str(e)))
    done = []
    for ent in moved:
        tmp, n = Path(ent["tmp"]), Path(ent["new"])
        try:
            if n.exists():
                raise OSError(f"{n.name} appeared while renaming")
            tmp.rename(n)
            done.append({"old": ent["old"], "new": ent["new"]})
        except OSError as e:
            errors.append((ent["old"], str(e)))
            try:
                tmp.rename(ent["old"])
            except OSError:
                pass
    manifest["files"] = done
    (run / "manifest.json").write_text(json.dumps(manifest, indent=1))
    if not done:
        shutil.rmtree(run, ignore_errors=True)
    return {"renamed": len(done), "errors": errors}


def rename_runs() -> list[dict]:
    out = []
    if not _renames_dir().is_dir():
        return out
    for d in sorted(_renames_dir().iterdir(), reverse=True):
        if not d.is_dir() or d.name.endswith("-undone"):
            continue
        try:
            m = json.loads((d / "manifest.json").read_text())
        except (OSError, ValueError):
            continue
        out.append({"dir": str(d), "folder": m.get("folder", ""), "at": m.get("at", 0), "count": len(m.get("files", []))})
    return out


def rename_undo(run_dir: str | Path) -> dict:
    """Give every file of one rename run its old name back. A file that's gone, or whose old name is taken
    again, is left as it is and listed in "skipped"."""
    run = Path(run_dir)
    m = json.loads((run / "manifest.json").read_text())
    restored, skipped, errors = 0, [], []
    for ent in reversed(m.get("files", [])):
        o, n = Path(ent["old"]), Path(ent["new"])
        if not n.exists() or o.exists():
            skipped.append(str(n))
            continue
        try:
            n.rename(o)
            restored += 1
        except OSError as e:
            errors.append((str(n), str(e)))
    run.rename(run.with_name(run.name + "-undone"))
    return {"restored": restored, "skipped": skipped, "errors": errors}

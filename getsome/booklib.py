"""Audiobooks: the audiobook library (folders of books), to listen to whenever you like.

Data only (no Qt); the screens are in tv/bookdemand.py (built on Music On Demand's screens).

  scan()             reads every audio file in the audiobook folders (Settings → Audiobooks), like the
                     music scan (musiclib.scan_folders: tags, else folder and file names), plus the narrator
                     (composer / narrator tag) and, for long single-file books (.m4b and friends), their
                     chapters (ffprobe). Kept in book_library.json; only new or changed files are read again.
  catalog()          books and authors as plain dicts (JSON-safe, for a cable box). A book is a folder of
                     files (one per chapter, CD1/CD2 folders merged) or one file with chapters inside. Its
                     author is the album artist / artist tag, else the folder above the book. Descriptions
                     from desc.txt / description.txt / a Calibre or Audiobookshelf metadata.opf / book.nfo;
                     narrators also from reader.txt. Covers as for music (cover.jpg / folder.jpg, else the
                     picture inside the files, copied to music_art/).
                     Shape (so Music On Demand's screens work unchanged): "albums" are the books, "artists"
                     the authors, "tracks" the files.
  History            where you are in each book (file + position), finished books, last listened
                     (book_history.json, per computer).
  favourites         books and authors marked ♥ (book_favourites.json).

Nothing is ever written next to the books.
"""

from __future__ import annotations

import collections
import json
import logging
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable

from . import musiclib, paths, settings

_log = logging.getLogger("getsome.books")

SCAN_VERSION = 1
CHAPTERS_FROM = 20 * 60        # files longer than this are asked for chapters inside them
DONE_LEFT = 60                 # a book counts as finished with less than this many seconds left
NEW_DAYS = 21


def folders() -> list[str]:
    return [f for f in settings.load().get("book_folders", []) if f]


def _scan_file() -> Path:
    return paths.data_dir() / "book_library.json"


# ------------------------------------------------------------------ reading files

def _chapters(path: Path) -> list[list]:
    """[[start seconds, title], ...] stored inside the file (m4b, mka, some mp3s)."""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=60).stdout
        chs = json.loads(out or "{}").get("chapters") or []
    except Exception as e:
        _log.debug("chapters %s: %s", path, e)
        return []
    res = []
    for i, c in enumerate(chs):
        try:
            start = float(c.get("start_time") or 0)
        except (TypeError, ValueError):
            continue
        title = ((c.get("tags") or {}).get("title") or "").strip() or f"Chapter {i + 1}"
        res.append([round(start, 2), title])
    return res if len(res) > 1 else []


def read_file(path: Path, root: Path) -> dict:
    rec = musiclib.read_tags(path, root)
    narrator = ""
    try:
        import mutagen

        f = mutagen.File(str(path), easy=True)
        if f is not None and f.tags:
            narrator = musiclib._first(f.tags, "narrator", "composer", "performer")
    except Exception:
        pass
    if narrator and narrator == rec.get("artist"):
        narrator = ""
    rec["narrator"] = narrator
    rec["chapters"] = _chapters(path) if (rec.get("dur") or 0) > CHAPTERS_FROM else []
    return rec


# ------------------------------------------------------------------ the catalog

def _text(folder: str, *names: str) -> str:
    for n in names:
        p = Path(folder) / n
        if p.is_file():
            try:
                return re.sub(r"\s+", " ", p.read_text(errors="replace")).strip()[:4000]
            except OSError:
                pass
    return ""


def _opf(folder: str) -> dict:
    """Title, author, narrator, description, series from a metadata.opf (Calibre / Audiobookshelf)."""
    try:
        opf = next((f for f in Path(folder).iterdir() if f.suffix.lower() == ".opf"), None)
    except OSError:
        return {}
    if opf is None:
        return {}
    try:
        xml = opf.read_text(errors="replace")
    except OSError:
        return {}
    from .ondemand import _tag

    out = {"title": _tag(xml, "dc:title"), "description": _tag(xml, "dc:description")}
    m = re.search(r"<dc:creator[^>]*role=\"aut\"[^>]*>(.*?)</dc:creator>", xml, re.S) or \
        re.search(r"<dc:creator[^>]*>(.*?)</dc:creator>", xml, re.S)
    if m:
        out["author"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    m = re.search(r"<dc:contributor[^>]*role=\"nrt\"[^>]*>(.*?)</dc:contributor>", xml, re.S)
    if m:
        out["narrator"] = re.sub(r"<[^>]+>", "", m.group(1)).strip()
    m = re.search(r'name="calibre:series"\s+content="([^"]+)"', xml)
    if m:
        out["series"] = m.group(1)
    m = re.search(r'name="calibre:series_index"\s+content="([^"]+)"', xml)
    if m:
        out["series_n"] = m.group(1)
    return {k: v for k, v in out.items() if v}


def _build(data: dict) -> dict:
    cat = musiclib._build(data)
    files = data.get("files") or {}
    by_id = {t["id"]: t for t in cat["tracks"]}
    authors = {a["id"]: a for a in cat["artists"]}
    for b in cat["albums"]:
        recs = [files.get(by_id[t]["path"]) or {} for t in b["tracks"]]
        folder = b["folder"]
        opf = _opf(folder)
        b["title"] = opf.get("title") or b["title"]
        if opf.get("author") and b["artist"] in ("Unknown artist", "Various Artists"):
            b["artist"] = opf["author"]
        narr = collections.Counter(r.get("narrator") for r in recs if r.get("narrator")).most_common(1)
        b["narrator"] = opf.get("narrator") or _text(folder, "reader.txt", "narrator.txt") or (narr[0][0] if narr else "")
        b["description"] = (opf.get("description") or _text(folder, "desc.txt", "description.txt", "summary.txt")
                            or musiclib._nfo(folder, "book.nfo", "plot", "description") or b.get("review", ""))
        b["review"] = b["description"]
        b["series"] = opf.get("series", "")
        b["series_n"] = opf.get("series_n", "")
        # chapters across the whole book: [{title, file (index), at (seconds in that file), start (in the book)}]
        chapters, offset = [], 0.0
        for i, (tid, r) in enumerate(zip(b["tracks"], recs)):
            t = by_id[tid]
            inner = r.get("chapters") or []
            if inner:
                for at, title in inner:
                    chapters.append({"title": title, "file": i, "at": at, "start": round(offset + at, 2)})
            else:
                chapters.append({"title": t["title"], "file": i, "at": 0.0, "start": round(offset, 2)})
            offset += t.get("dur") or 0
        b["chapters"] = chapters
        b["offsets"] = [round(sum((by_id[x].get("dur") or 0) for x in b["tracks"][:i]), 2) for i in range(len(b["tracks"]))]
        b["dur"] = round(offset)
    # authors: books regrouped after .opf corrections
    by_author: dict[str, dict] = {}
    for b in cat["albums"]:
        rid = "r:" + musiclib._sha(b["artist"].lower())
        b["artist_id"] = rid
        old = authors.get(rid) or {}
        a = by_author.setdefault(rid, {"id": rid, "name": b["artist"], "albums": [], "image": old.get("image", ""),
                                       "bio": old.get("bio", ""), "genres": [], "tracks": 0})
        a["albums"].append(b["id"])
        a["tracks"] += 1                     # (books, for the author line)
    cat["artists"] = sorted(by_author.values(), key=lambda a: musiclib._sort_key(a["name"]))
    cat["albums"].sort(key=lambda b: musiclib._sort_key(b["title"]))
    return cat


def _after(data: dict) -> None:
    global _memo
    musiclib._find_art(data)
    _memo = None


def scan(progress: Callable[[int, int, str], None] | None = None) -> dict:
    return musiclib.scan_folders(folders(), _scan_file(), SCAN_VERSION, read_file, _after, progress)


def scanned_at() -> float:
    d = musiclib._load_scan(_scan_file(), SCAN_VERSION)
    return float(d.get("scanned_at", 0)) if d.get("folders") == folders() else 0.0


def needs_scan() -> bool:
    return bool(folders()) and time.time() - scanned_at() > musiclib.RESCAN_AFTER


_memo: tuple | None = None
_cat_lock = threading.Lock()


def catalog() -> dict:
    global _memo
    with _cat_lock:
        p = _scan_file()
        try:
            stamp = (p.stat().st_mtime_ns, tuple(folders()))
        except OSError:
            stamp = None
        if _memo and _memo[0] == stamp and stamp is not None:
            return _memo[1]
        data = musiclib._load_scan(p, SCAN_VERSION)
        note = ""
        if not folders():
            note = (f"Add your audiobook folders in setup ({paths.in_settings('Libraries → Audiobooks')}) to fill this "
                    "channel.")
        elif not data or data.get("folders") != folders():
            note = "Reading your audiobook folders for the first time…"
            data = {}
        cat = _build(data) if data else {"tracks": [], "albums": [], "artists": []}
        cat["note"] = note if not cat["tracks"] else ""
        if data and not cat["tracks"] and not note:
            cat["note"] = "No audiobooks were found in the audiobook folders."
        cat["scanned_at"] = float(data.get("scanned_at", 0)) if data else 0.0
        if stamp is not None:
            _memo = (stamp, cat)
        return cat


def is_new(book: dict, now: float | None = None) -> bool:
    return (now or time.time()) - float(book.get("added") or 0) < NEW_DAYS * 86400


def length(sec: float) -> str:
    m = int(round((sec or 0) / 60))
    return f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min"


def album_line(book: dict) -> str:
    """Author · narrator · length · year (Music On Demand's screens call it for albums)."""
    bits = [book.get("artist", "")]
    if book.get("narrator"):
        bits.append(f"read by {book['narrator']}")
    if book.get("dur"):
        bits.append(length(book["dur"]))
    if book.get("series"):
        bits.append(book["series"] + (f" #{book['series_n']}" if book.get("series_n") else ""))
    elif book.get("year"):
        bits.append(str(book["year"]))
    return "  ·  ".join(b for b in bits if b)


# ------------------------------------------------------------------ favourites

def _fav_file() -> Path:
    return paths.data_dir() / "book_favourites.json"


def favourites() -> list[str]:
    try:
        return [str(x) for x in json.loads(_fav_file().read_text()).get("ids", [])]
    except (OSError, ValueError, AttributeError):
        return []


def is_favourite(item_id: str) -> bool:
    return item_id in favourites()


def set_favourite(item_id: str, on: bool) -> None:
    ids = [i for i in favourites() if i != item_id]
    if on:
        ids.insert(0, item_id)
    try:
        paths.ensure_dirs()
        _fav_file().write_text(json.dumps({"ids": ids}))
    except OSError as e:
        _log.warning("couldn't save audiobook favourites: %s", e)


# ------------------------------------------------------------------ where you are in each book

def _history_file() -> Path:
    return paths.data_dir() / "book_history.json"


class History:
    """{book id: {file, pos, at (seconds into the whole book), dur, t, done}}, on this computer only."""

    def __init__(self):
        self.books: dict[str, dict] = {}
        self.hidden: list[str] = []
        self.session: dict = {}               # (Music's screens look for it; unused here)
        try:
            data = json.loads(_history_file().read_text())
            self.books = dict(data.get("books") or {})
            self.hidden = list(data.get("hidden") or [])
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            paths.ensure_dirs()
            tmp = _history_file().with_suffix(".part")
            tmp.write_text(json.dumps({"version": 1, "books": self.books, "hidden": self.hidden}))
            tmp.replace(_history_file())
        except OSError as e:
            _log.warning("couldn't save audiobook history: %s", e)

    def place(self, book_id: str) -> tuple[int, float]:
        """(file index, seconds into it) to carry on from; the start for new or finished books."""
        b = self.books.get(book_id) or {}
        if b.get("done"):
            return 0, 0.0
        return int(b.get("file") or 0), float(b.get("pos") or 0)

    def at(self, book_id: str) -> float:
        return float((self.books.get(book_id) or {}).get("at") or 0)

    def done(self, book_id: str) -> bool:
        return bool((self.books.get(book_id) or {}).get("done"))

    def started(self, book_id: str) -> bool:
        return book_id in self.books and not self.done(book_id) and self.at(book_id) > 5

    def update(self, book_id: str, file: int, pos: float, at: float, dur: float) -> None:
        b = self.books.setdefault(book_id, {})
        b.update(file=int(file), pos=round(float(pos), 1), at=round(float(at), 1), dur=round(float(dur or 0)),
                 t=time.time())
        if dur and at >= dur - DONE_LEFT:
            b["done"] = True
        elif at > 5:
            b["done"] = False
        if book_id in self.hidden:
            self.hidden.remove(book_id)

    def set_done(self, book_id: str, done: bool, dur: float = 0) -> None:
        b = self.books.setdefault(book_id, {})
        b.update(done=done, t=time.time())
        if not done:
            b.update(file=0, pos=0.0, at=0.0)
        elif dur:
            b["at"] = dur
        self.save()

    def hide(self, book_id: str) -> None:
        if book_id not in self.hidden:
            self.hidden.append(book_id)
        self.save()

    def in_progress(self) -> list[str]:
        """Books you're part-way through, most recent first (not hidden)."""
        return [k for k, v in sorted(self.books.items(), key=lambda kv: -kv[1].get("t", 0))
                if not v.get("done") and (v.get("at") or 0) > 5 and k not in self.hidden]

    def recent(self) -> list[str]:
        """Every book listened to, the most recent first (finished ones too)."""
        return [k for k, _v in sorted(self.books.items(), key=lambda kv: -kv[1].get("t", 0))]

    def finished(self) -> list[str]:
        return [k for k, v in sorted(self.books.items(), key=lambda kv: -kv[1].get("t", 0)) if v.get("done")]


def clear_history() -> None:
    try:
        _history_file().unlink()
    except OSError:
        pass

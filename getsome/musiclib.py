"""Music On Demand: the music library (folders of albums), to browse and play whenever you like.

Data only (no Qt); the screens are in tv/musicdemand.py, the visualizers in tv/visualizers.py.

  scan()             reads every audio file in the music folders (Settings → Music folders): its tags
                     (title, artist, album, track number, year, genre, length, via mutagen), falling back
                     to the folder names (Artist/Album/01 - Title.mp3). Only new or changed files are read
                     again, so a rescan of a big library is quick. Kept in music_library.json.
  catalog()          albums, artists and tracks as plain dicts (JSON-safe, so a head-end can send them
                     to a cable box), with cover art: cover.jpg / folder.jpg / front.jpg next to the
                     album, else the picture inside the first track (copied to music_art/), else none
                     (TV mode draws a made-up neon cover). Artist pictures: artist.jpg / folder.jpg in
                     the artist's folder.
  History            plays per track and album, and the last thing playing (queue + place), for
                     "Continue listening" and "Recently played" (music_history.json, per computer).
  favourites         albums, artists and tracks marked ♥ (music_favourites.json, per computer).
  analyze(path)      what the visualizers dance to: 24 frequency bands, loudness, beats and a
                     snippet of the waveform, 25 times a second (music_viz/, made in the background
                     the first time a track plays, with ffmpeg + numpy).

Nothing is ever written next to the music.
"""

from __future__ import annotations

import collections
import hashlib
import json
import logging
import os
import re
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from . import paths, settings

_log = logging.getLogger("getsome.music")

SCAN_VERSION = 1              # music_library.json layout / what a scan reads
ANALYSIS_VERSION = 1          # music_viz/ layout
AUDIO_EXT = {".mp3", ".flac", ".m4a", ".m4b", ".aac", ".ogg", ".oga", ".opus", ".wav", ".wma", ".alac", ".aiff",
             ".aif", ".ape", ".wv", ".mka", ".mpc"}
COVER_NAMES = ("cover", "folder", "front", "album", "albumart", "albumartlarge", "albumartsmall", "thumb")
ARTIST_NAMES = ("artist", "folder", "poster", "thumb")
IMG_EXT = (".jpg", ".jpeg", ".png", ".webp")
DISC_DIR = re.compile(r"^(cd|disc|disk|side)\s*[-_.]?\s*\w{1,3}$", re.I)
NEW_DAYS = 14
RESCAN_AFTER = 6 * 3600       # TV mode rescans in the background when the last scan is older than this


def folders() -> list[str]:
    return [f for f in settings.load().get("music_folders", []) if f]


def _scan_file() -> Path:
    return paths.data_dir() / "music_library.json"


def _art_dir() -> Path:
    return paths.data_dir() / "music_art"


def _sha(text: str, n: int = 12) -> str:
    return hashlib.sha1(text.encode("utf-8", "surrogateescape")).hexdigest()[:n]


# ------------------------------------------------------------------ reading tags

def _first(tags, *keys) -> str:
    for k in keys:
        try:
            v = tags.get(k)
        except Exception:
            v = None
        if v:
            v = v[0] if isinstance(v, (list, tuple)) else v
            v = str(v).strip()
            if v:
                return v
    return ""


def _num(text: str) -> int:
    m = re.match(r"\s*(\d+)", text or "")
    return int(m.group(1)) if m else 0


def _from_name(path: Path, root: Path) -> dict:
    """What the folders and file name say: Artist/Album/01 - Title.ext (or 01. Title, Artist - Title)."""
    stem = path.stem
    rel = path.parent.relative_to(root).parts if path.parent != root else ()
    parts = [p for p in rel if not DISC_DIR.match(p)]
    info = {"title": stem, "artist": "", "album": "", "n": 0, "disc": 0}
    m = re.match(r"^\s*(?:(\d)[-.])?(\d{1,3})\s*[-._)]+\s*(.+)$", stem)
    if m:
        info["disc"] = int(m.group(1) or 0)
        info["n"] = int(m.group(2))
        stem = m.group(3)
        info["title"] = stem
    m = re.match(r"^(.+?)\s+-\s+(.+)$", stem)
    if m and len(parts) < 2:
        info["artist"], info["title"] = m.group(1).strip(), m.group(2).strip()
    if parts:
        info["album"] = parts[-1]
        if len(parts) >= 2:
            info["artist"] = parts[-2]
    am = re.match(r"^(.+?)\s+-\s+(.+)$", info["album"])        # "Artist - Album" folders
    if am and not info["artist"]:
        info["artist"], info["album"] = am.group(1).strip(), am.group(2).strip()
    info["album"] = re.sub(r"\s*[\(\[]\d{4}[\)\]]\s*$", "", info["album"]).strip() or info["album"]
    for d in path.parent.parts[::-1]:
        if DISC_DIR.match(d):
            dm = re.search(r"(\d+)", d)
            if dm and not info["disc"]:
                info["disc"] = int(dm.group(1))
            break
    return info


def read_tags(path: Path, root: Path) -> dict:
    """One file's details: tags where there are some, the folder and file names otherwise."""
    info = _from_name(path, root)
    rec = {"title": info["title"], "artist": info["artist"], "albumartist": "", "album": info["album"],
           "n": info["n"], "disc": info["disc"], "year": 0, "genres": [], "dur": 0.0, "art": False}
    try:
        import mutagen

        f = mutagen.File(str(path), easy=True)
    except Exception as e:
        _log.debug("tags %s: %s", path, e)
        f = None
    if f is not None:
        tags = f.tags or {}
        rec["title"] = _first(tags, "title") or rec["title"]
        rec["artist"] = _first(tags, "artist", "performer", "albumartist") or rec["artist"]
        rec["albumartist"] = _first(tags, "albumartist", "album artist", "album_artist")
        rec["album"] = _first(tags, "album") or rec["album"]
        rec["n"] = _num(_first(tags, "tracknumber", "track")) or rec["n"]
        rec["disc"] = _num(_first(tags, "discnumber", "disc")) or rec["disc"]
        y = _num(_first(tags, "date", "originaldate", "year"))
        rec["year"] = y if 1000 < y < 2200 else 0
        g = []
        try:
            for v in tags.get("genre") or []:
                g += [x.strip() for x in re.split(r"[;/|,]", str(v)) if x.strip()]
        except Exception:
            pass
        rec["genres"] = list(dict.fromkeys(g))[:4]
        try:
            rec["dur"] = round(float(f.info.length or 0), 2)
        except Exception:
            pass
    if not rec["dur"]:
        rec["dur"] = _probe_length(path)
    return rec


def _probe_length(path: Path) -> float:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                              str(path)], capture_output=True, text=True, timeout=20).stdout
        return round(float(out.strip() or 0), 2)
    except Exception:
        return 0.0


def embedded_picture(path: str) -> bytes:
    """The cover picture stored inside an audio file (ID3, FLAC, MP4, Ogg), or b""."""
    try:
        import mutagen

        f = mutagen.File(path)
    except Exception:
        return b""
    if f is None:
        return b""
    try:
        pics = getattr(f, "pictures", None)               # FLAC
        if pics:
            front = [p for p in pics if getattr(p, "type", 0) == 3]
            return (front or pics)[0].data
        tags = f.tags
        if tags is None:
            return b""
        if hasattr(tags, "getall"):                        # ID3
            apic = tags.getall("APIC")
            if apic:
                front = [a for a in apic if getattr(a, "type", 0) == 3]
                return (front or apic)[0].data
        covr = tags.get("covr") if hasattr(tags, "get") else None   # MP4
        if covr:
            return bytes(covr[0])
        mbp = tags.get("metadata_block_picture") if hasattr(tags, "get") else None   # Ogg
        if mbp:
            import base64
            from mutagen.flac import Picture

            return Picture(base64.b64decode(mbp[0])).data
    except Exception as e:
        _log.debug("embedded picture %s: %s", path, e)
    return b""


# ------------------------------------------------------------------ scanning

_scan_lock = threading.Lock()


def _walk(root: Path):
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for fn in filenames:
            if fn.startswith("."):
                continue
            if os.path.splitext(fn)[1].lower() in AUDIO_EXT:
                yield Path(dirpath) / fn


def _load_scan(store: Path | None = None, version: int = SCAN_VERSION) -> dict:
    try:
        data = json.loads((store or _scan_file()).read_text())
        if data.get("version") == version:
            return data
    except (OSError, ValueError):
        pass
    return {}


def scanned_at() -> float:
    d = _load_scan()
    return float(d.get("scanned_at", 0)) if d.get("folders") == folders() else 0.0


def scan(progress: Callable[[int, int, str], None] | None = None) -> dict:
    """Read the music folders (only new or changed files are opened). Returns the scan data."""
    return scan_folders(folders(), _scan_file(), SCAN_VERSION, read_tags, _find_art, progress)


def scan_folders(roots: list[str], store: Path, version: int, reader, after,
                 progress: Callable[[int, int, str], None] | None = None) -> dict:
    """The scan behind Music and Audiobooks: reader(file, root) -> dict for each new or changed audio file,
    saved in store; after(data) runs once it's saved (covers)."""
    with _scan_lock:
        old = _load_scan(store, version).get("files") or {}
        files: dict[str, dict] = {}
        todo: list[tuple[Path, Path, os.stat_result]] = []
        found = 0
        for root in roots:
            rp = Path(root)
            if not rp.is_dir():
                _log.warning("music folder not found (drive unplugged?): %s", root)
                for k, v in old.items():           # keep what we knew so an unplugged drive empties nothing
                    if k.startswith(root.rstrip("/") + "/"):
                        files[k] = v
                continue
            for f in _walk(rp):
                found += 1
                if progress and found % 200 == 0:
                    progress(found, 0, f.parent.name)
                try:
                    st = f.stat()
                except OSError:
                    continue
                key = str(f)
                o = old.get(key)
                if o and o.get("m") == st.st_mtime_ns and o.get("s") == st.st_size:
                    files[key] = o
                else:
                    todo.append((f, rp, st))
        total = len(todo)
        done = [0]
        lock = threading.Lock()

        def one(job):
            f, rp, st = job
            try:
                rec = reader(f, rp)
            except Exception as e:
                _log.warning("music: skipped %s: %s", f, e)
                rec = None
            if rec is not None:
                rec.update(m=st.st_mtime_ns, s=st.st_size, c=int(max(st.st_mtime, st.st_ctime)), root=str(rp))
            with lock:
                done[0] += 1
                if progress and (done[0] % 25 == 0 or done[0] == total):
                    progress(done[0], total, f.parent.name)
            return str(f), rec

        if todo:
            with ThreadPoolExecutor(max_workers=6) as ex:
                for key, rec in ex.map(one, todo):
                    if rec is not None:
                        files[key] = rec
        data = {"version": version, "folders": roots, "scanned_at": time.time(), "files": files}
        try:
            paths.ensure_dirs()
            tmp = store.with_suffix(".part")
            tmp.write_text(json.dumps(data))
            tmp.replace(store)
        except OSError as e:
            _log.warning("couldn't save the scan %s: %s", store.name, e)
        _log.info("%s: %d files (%d read) in %d folders", store.name, len(files), total, len(roots))
        after(data)
        return data


# ------------------------------------------------------------------ cover art

def _pick_image(folder: Path, names: tuple) -> str:
    try:
        imgs = [f for f in folder.iterdir() if f.suffix.lower() in IMG_EXT and f.is_file()]
    except OSError:
        return ""
    by_stem = {f.stem.lower(): f for f in imgs}
    for n in names:
        if n in by_stem:
            return str(by_stem[n])
    for f in imgs:
        s = f.stem.lower()
        if any(s.startswith(n) for n in names) and "back" not in s:
            return str(f)
    return ""


def _art_file(album_id: str) -> Path:
    return _art_dir() / f"{album_id.replace(':', '_')}.jpg"


def _find_art(data: dict) -> None:
    """Copy each album's embedded cover (when it has no picture file) into music_art/, once."""
    cat = _build(data)
    todo = [a for a in cat["albums"] if not a["art"] and not _art_file(a["id"]).exists()
            and not _art_file(a["id"]).with_suffix(".none").exists()]
    if not todo:
        return
    try:
        _art_dir().mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    by_id = {t["id"]: t for t in cat["tracks"]}
    for a in todo:
        pic = b""
        for tid in a["tracks"][:3]:
            pic = embedded_picture(by_id[tid]["path"])
            if pic:
                break
        try:
            if pic:
                _art_file(a["id"]).write_bytes(pic)        # Qt reads PNGs named .jpg just fine
            else:
                _art_file(a["id"]).with_suffix(".none").write_bytes(b"")
        except OSError:
            pass
    global _memo
    _memo = None


# ------------------------------------------------------------------ the catalog

def _album_folder(path: str) -> str:
    d = os.path.dirname(path)
    if DISC_DIR.match(os.path.basename(d)):
        d = os.path.dirname(d)
    return d


def _nfo(folder: str, name: str, *tags: str) -> str:
    p = Path(folder) / name
    if not p.exists():
        return ""
    from .ondemand import _read, _tag

    xml = _read(p)
    for t in tags:
        v = _tag(xml, t)
        if v:
            return v
    return ""


def _build(data: dict) -> dict:
    files = data.get("files") or {}
    roots = [r.rstrip("/") for r in data.get("folders") or []]
    groups: dict[tuple, list] = collections.defaultdict(list)
    for path, r in files.items():
        folder = _album_folder(path)
        groups[(folder, (r.get("album") or "").lower())].append((path, r))
    tracks, albums = [], []
    artists: dict[str, dict] = {}
    for (folder, _alb), members in groups.items():
        members.sort(key=lambda pr: (pr[1].get("disc") or 0, pr[1].get("n") or 0, os.path.basename(pr[0]).lower()))
        recs = [r for _p, r in members]
        aa = collections.Counter(r.get("albumartist") for r in recs if r.get("albumartist")).most_common(1)
        tag_artists = collections.Counter(r.get("artist") for r in recs if r.get("artist"))
        if aa:
            album_artist = aa[0][0]
        elif len(tag_artists) > 2 and tag_artists.most_common(1)[0][1] < len(recs) * 0.5:
            album_artist = "Various Artists"
        elif tag_artists:
            album_artist = tag_artists.most_common(1)[0][0]
        else:
            album_artist = "Unknown artist"
        is_root = folder.rstrip("/") in roots
        title = recs[0].get("album") or ("Loose tracks" if is_root else os.path.basename(folder))
        aid = "a:" + _sha(f"{folder}|{title.lower()}")
        genres = [g for g, _n in collections.Counter(g for r in recs for g in r.get("genres") or []).most_common(3)]
        years = [r["year"] for r in recs if r.get("year")]
        art = _pick_image(Path(folder), COVER_NAMES) if not is_root else ""
        if not art and _art_file(aid).exists():
            art = str(_art_file(aid))
        tids = []
        for path, r in members:
            tid = "t:" + _sha(path)
            tids.append(tid)
            tracks.append({"id": tid, "path": path, "title": r.get("title") or os.path.basename(path),
                           "artist": r.get("artist") or album_artist, "album": aid, "n": r.get("n") or 0,
                           "disc": r.get("disc") or 0, "dur": r.get("dur") or 0, "year": r.get("year") or 0,
                           "genres": r.get("genres") or genres})
        rid = "r:" + _sha(album_artist.lower())
        parent = os.path.dirname(folder)
        album = {"id": aid, "title": title, "artist": album_artist, "artist_id": rid,
                 "year": min(years) if years else 0, "genres": genres, "tracks": tids, "art": art,
                 "folder": folder, "added": max((r.get("c") or 0) for r in recs),
                 "dur": round(sum(r.get("dur") or 0 for r in recs)),
                 "discs": len({r.get("disc") or 0 for r in recs}),
                 "review": _nfo(folder, "album.nfo", "review", "description", "plot") if not is_root else ""}
        albums.append(album)
        ar = artists.setdefault(rid, {"id": rid, "name": album_artist, "albums": [], "image": "", "bio": "",
                                      "genres": collections.Counter(), "tracks": 0})
        ar["albums"].append(aid)
        ar["tracks"] += len(tids)
        ar["genres"].update(genres)
        if not ar["image"] and parent.rstrip("/") not in roots and not is_root and album_artist != "Various Artists":
            ar["image"] = _pick_image(Path(parent), ARTIST_NAMES)
            if not ar["bio"]:
                ar["bio"] = _nfo(parent, "artist.nfo", "biography", "plot")
    for ar in artists.values():
        ar["genres"] = [g for g, _n in ar["genres"].most_common(3)]
    albums.sort(key=lambda a: (_sort_key(a["artist"]), a["year"] or 9999, _sort_key(a["title"])))
    return {"tracks": tracks, "albums": albums, "artists": sorted(artists.values(), key=lambda a: _sort_key(a["name"]))}


def _sort_key(text: str):
    t = re.sub(r"^(the|a|an)\s+", "", text or "", flags=re.I).lower()
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", t)]


_memo: tuple | None = None
_cat_lock = threading.Lock()


def catalog() -> dict:
    """{"albums", "artists", "tracks", "note", "scanned_at"}: the music library as the last scan saw it.
    Never scans by itself (TV mode and the setup window ask for scan())."""
    global _memo
    with _cat_lock:
        p = _scan_file()
        try:
            stamp = (p.stat().st_mtime_ns, tuple(folders()))
        except OSError:
            stamp = None
        if _memo and _memo[0] == stamp and stamp is not None:
            return _memo[1]
        data = _load_scan()
        note = ""
        if not folders():
            note = (f"Add your music folders in setup ({paths.in_settings('Libraries → Music')}) to fill Music On "
                    "Demand.")
        elif not data or data.get("folders") != folders():
            note = "Reading your music folders for the first time…"
            data = {}
        cat = _build(data) if data else {"tracks": [], "albums": [], "artists": []}
        cat["note"] = note if not cat["tracks"] else ""
        if data and not cat["tracks"] and not note:
            cat["note"] = "No music files were found in the music folders."
        cat["scanned_at"] = float(data.get("scanned_at", 0)) if data else 0.0
        if stamp is not None:
            _memo = (stamp, cat)
        return cat


def needs_scan() -> bool:
    return bool(folders()) and time.time() - scanned_at() > RESCAN_AFTER


def is_new(album: dict, now: float | None = None) -> bool:
    return (now or time.time()) - float(album.get("added") or 0) < NEW_DAYS * 86400


def album_line(album: dict) -> str:
    bits = [album.get("artist", "")]
    if album.get("year"):
        bits.append(str(album["year"]))
    n = len(album.get("tracks") or [])
    bits.append(f"{n} track" + ("s" if n != 1 else ""))
    if album.get("dur"):
        m = int(album["dur"] // 60)
        bits.append(f"{m // 60}h {m % 60:02d}m" if m >= 60 else f"{m} min")
    bits += album.get("genres", [])[:2]
    return "  ·  ".join(b for b in bits if b)


# ------------------------------------------------------------------ favourites

def _fav_file() -> Path:
    return paths.data_dir() / "music_favourites.json"


def favourites() -> list[str]:
    """Album ("a:"), artist ("r:") and track ("t:") ids, newest first."""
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
        _log.warning("couldn't save music favourites: %s", e)


# ------------------------------------------------------------------ listening history

def _history_file() -> Path:
    return paths.data_dir() / "music_history.json"


class History:
    """Plays per track and album, and the last queue (with its place), on this computer only."""

    def __init__(self):
        self.plays: dict[str, list] = {}      # track id -> [count, last time]
        self.albums: dict[str, float] = {}    # album id -> last played
        self.session: dict = {}               # {title, kind, src, queue: [track ids], i, pos, t, shuffle}
        try:
            data = json.loads(_history_file().read_text())
            self.plays = dict(data.get("plays") or {})
            self.albums = dict(data.get("albums") or {})
            self.session = dict(data.get("session") or {})
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            paths.ensure_dirs()
            tmp = _history_file().with_suffix(".part")
            tmp.write_text(json.dumps({"version": 1, "plays": self.plays, "albums": self.albums,
                                       "session": self.session}))
            tmp.replace(_history_file())
        except OSError as e:
            _log.warning("couldn't save music history: %s", e)

    def played(self, track: dict) -> None:
        """A track counted as played (half of it, or 4 minutes)."""
        rec = self.plays.get(track["id"]) or [0, 0]
        self.plays[track["id"]] = [int(rec[0]) + 1, time.time()]
        self.albums[track["album"]] = time.time()

    def count(self, track_id: str) -> int:
        return int((self.plays.get(track_id) or [0])[0])

    def recent_albums(self) -> list[str]:
        return [a for a, _t in sorted(self.albums.items(), key=lambda kv: -kv[1])]

    def most_played(self, n: int = 50) -> list[str]:
        return [t for t, _r in sorted(self.plays.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))[:n]]

    def remember(self, title: str, kind: str, src: str, queue: list[str], i: int, pos: float,
                 shuffle: bool) -> None:
        self.session = {"title": title, "kind": kind, "src": src, "queue": queue[:2000], "i": i,
                        "pos": round(float(pos or 0), 1), "t": time.time(), "shuffle": shuffle}

    def forget_session(self) -> None:
        self.session = {}
        self.save()


def clear_history() -> None:
    try:
        _history_file().unlink()
    except OSError:
        pass


# ------------------------------------------------------------------ visualizer data

FPS = 25                      # analysis frames per second
SR = 16000                    # analysis sample rate
BANDS = 24
WAVE = 64                     # waveform samples kept per frame
N_FFT = 1024


def _viz_file(path: str) -> Path:
    try:
        st = os.stat(path)
        stamp = f"{st.st_mtime_ns}|{st.st_size}"
    except OSError:
        stamp = ""                            # a cable box's URL: the path is the key
    return paths.data_dir() / "music_viz" / f"{_sha(f'{path}|{stamp}|{ANALYSIS_VERSION}', 20)}.npz"


def analysis_cached(path: str) -> bool:
    return _viz_file(path).exists()


def load_analysis(path: str):
    """The saved analysis of a track, or None: dict of numpy arrays bands (n, 24) 0..1, level (n),
    beat (n) 0..1, wave (n, 64) -1..1."""
    import numpy as np

    f = _viz_file(path)
    try:
        with np.load(f) as z:
            return {"bands": z["bands"].astype(np.float32) / 255.0, "level": z["level"].astype(np.float32) / 255.0,
                    "beat": z["beat"].astype(np.float32) / 255.0, "wave": z["wave"].astype(np.float32) / 127.0}
    except Exception:
        return None


def analyze(path: str, source: str | None = None) -> bool:
    """Decode the track (quickly, small and mono) and save what the visualizers need.
    source: what ffmpeg reads (a cable box passes the head-end's URL); path is the cache key."""
    import numpy as np

    out = _viz_file(path)
    if out.exists():
        return True
    try:
        proc = subprocess.Popen(["ffmpeg", "-nostdin", "-v", "error", "-i", source or path, "-vn", "-ac", "1",
                                 "-ar", str(SR), "-f", "s16le", "-"], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
    except OSError as e:
        _log.warning("music analysis needs ffmpeg: %s", e)
        return False
    hop = SR // FPS
    win = np.hanning(N_FFT).astype(np.float32)
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    edges = np.geomspace(40, 7600, BANDS + 1)
    idx = [np.where((freqs >= edges[i]) & (freqs < edges[i + 1]))[0] for i in range(BANDS)]
    idx = [ix if len(ix) else np.array([np.argmin(abs(freqs - edges[i]))]) for i, ix in enumerate(idx)]
    bands, level, waves = [], [], []
    buf = np.zeros(0, dtype=np.float32)
    try:
        while True:
            chunk = proc.stdout.read(SR * 2 * 20)          # 20 s at a time: long mixes stay small
            if chunk:
                buf = np.concatenate([buf, np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype="<i2").astype(np.float32) / 32768])
            n = (len(buf) - N_FFT) // hop + 1 if len(buf) >= N_FFT else 0
            if n > 0:
                st = np.lib.stride_tricks.as_strided(buf, shape=(n, N_FFT), strides=(buf.strides[0] * hop, buf.strides[0]))
                spec = np.abs(np.fft.rfft(st * win, axis=1)) ** 2
                bands.append(np.stack([spec[:, ix].mean(axis=1) for ix in idx], axis=1))
                level.append(np.sqrt((st[:, N_FFT // 4: N_FFT // 4 + hop] ** 2).mean(axis=1)))
                take = np.linspace(0, N_FFT - 1, WAVE).astype(int)
                waves.append(st[:, take].copy())
                buf = buf[n * hop:]
            if not chunk:
                break
        proc.wait(timeout=30)
    except Exception as e:
        _log.warning("music analysis of %s failed: %s", os.path.basename(path), e)
        proc.kill()
        return False
    if not bands:
        return False
    b = np.concatenate(bands)
    db = 10 * np.log10(b + 1e-10)
    lo = np.percentile(db, 8, axis=0)
    hi = np.percentile(db, 99.5, axis=0)
    glo, ghi = np.percentile(db, 8), np.percentile(db, 99.7)
    # each band against its own range (so every bar moves) and against the whole (so loud bands stand out)
    own = np.clip((db - lo) / np.maximum(hi - lo, 6), 0, 1)
    whole = np.clip((db - glo) / max(ghi - glo, 6), 0, 1)
    bands_n = (own * 0.6 + whole * 0.4) ** 1.3
    lv = np.concatenate(level)
    lv = np.clip(lv / max(np.percentile(lv, 99.5), 1e-4), 0, 1)
    low = bands_n[:, :5].mean(axis=1)
    flux = np.maximum(0, np.diff(low, prepend=low[:1]))
    thresh = np.convolve(flux, np.ones(FPS) / FPS, mode="same") * 1.6 + 0.02
    beat = np.clip((flux - thresh) * 6, 0, 1)
    wave = np.concatenate(waves)
    peak = max(np.percentile(np.abs(wave), 99.8), 1e-3)
    wave = np.clip(wave / peak, -1, 1)
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(out.stem + ".part.npz")
        np.savez_compressed(tmp, bands=(bands_n * 255).astype(np.uint8), level=(lv * 255).astype(np.uint8),
                            beat=(beat * 255).astype(np.uint8), wave=(wave * 127).astype(np.int8))
        tmp.replace(out)
        _prune_viz()
    except OSError as e:
        _log.warning("couldn't save music analysis: %s", e)
        return False
    return True


def _prune_viz(keep: int = 3000) -> None:
    try:
        files = sorted((paths.data_dir() / "music_viz").glob("*.npz"), key=lambda f: f.stat().st_atime)
        for f in files[:-keep]:
            f.unlink()
    except OSError:
        pass

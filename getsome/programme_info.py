"""Details about what a channel is showing, for TV mode's info panel (Left arrow): episode title,
synopsis, air date, cast, director and writers from the owner's TinyMediaManager NFO files, and the
file's picture and sound (480i, 720p, codecs...) from ffprobe.

It reads the files, so on a cable box the head-end answers it (`programme_details` call); the box
only draws. Results are cached per file for the life of the process.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .ads import _actor_names, _read, _unesc, _xml_tag

_log = logging.getLogger("getsome.programme_info")
_cache: dict[str, dict] = {}
_lock = threading.Lock()


def details(path: str) -> dict:
    """{"kind": "episode"|"movie"|"other", "show", "title", "code", "plot", "aired", "year", "runtime",
    "rating", "genres", "studio", "director", "writers", "cast": [{"name", "role"}], "cast_label",
    "tech": {...}} with only the fields that were found."""
    if not path:
        return {}
    with _lock:
        if path in _cache:
            return _cache[path]
    from . import fs42

    real = os.path.realpath(path)
    try:
        out = _movie(real) if fs42._is_movie(path) else _episode(real)
    except Exception as e:          # an odd NFO must never take the panel down
        _log.info("details for %s: %s", os.path.basename(real), e)
        out = {"kind": "other"}
    if not out.get("title") and not out.get("show"):
        code, title = fs42.episode_info(path)
        out.setdefault("code", code)
        out["title"] = title
    out["tech"] = tech(real)
    with _lock:
        _cache[path] = out
    return out


# ------------------------------------------------------------------ NFO files

def _cast(xml: str, limit: int = 12) -> list[dict]:
    out = []
    for block in re.findall(r"<actor>(.*?)</actor>", xml, re.S | re.I):
        name, role = _xml_tag(block, "name"), _xml_tag(block, "role")
        if name and all(c["name"] != name for c in out):
            out.append({"name": name, "role": role if len(role) < 60 else ""})
        if len(out) >= limit:
            break
    return out


def _all(xml: str, t: str, limit: int = 4) -> list[str]:
    out = []
    for m in re.findall(rf"<{t}[^>]*>\s*(.*?)\s*</{t}>", xml, re.S | re.I):
        v = _unesc(re.sub(r"\s+", " ", m).strip())
        if v and v not in out:
            out.append(v)
    return out[:limit]


def _minutes(xml: str) -> int:
    try:
        return int(float(_xml_tag(xml, "runtime") or 0))
    except ValueError:
        return 0


def _tvshow_nfo(real: str) -> Path | None:
    d = Path(real).parent
    for folder in (d, d.parent, d.parent.parent):     # Show/Season N/file, or Show/file
        if (folder / "tvshow.nfo").exists():
            return folder / "tvshow.nfo"
    return None


def _episode(real: str) -> dict:
    from . import fs42

    ep = _read(Path(os.path.splitext(real)[0] + ".nfo"))
    show_nfo = _tvshow_nfo(real)
    show = _read(show_nfo) if show_nfo else ""
    code, title = fs42.episode_info(real)
    out: dict = {"kind": "episode" if (ep or show or code) else "other"}
    out["show"] = _xml_tag(show, "title") or (show_nfo.parent.name if show_nfo else "")
    out["show"] = re.sub(r"\s*\(\d{4}\)$", "", out["show"])
    out["title"] = _xml_tag(ep, "title") or title
    out["code"] = code
    out["plot"] = _xml_tag(ep, "plot") or _xml_tag(ep, "outline")
    out["aired"] = _xml_tag(ep, "aired") or _xml_tag(ep, "premiered")
    out["runtime"] = _minutes(ep) or _minutes(show)
    out["rating"] = _xml_tag(show, "mpaa") or _xml_tag(show, "certification")
    out["genres"] = _all(show, "genre", 3)
    out["studio"] = _xml_tag(show, "studio")
    out["director"] = ", ".join(_all(ep, "director", 2))
    out["writers"] = ", ".join(_all(ep, "credits", 3))
    cast = _cast(ep)                 # this episode's cast (TinyMediaManager puts the guest stars here)
    if cast:
        out["cast"], out["cast_label"] = cast, "CAST"
    elif show:
        out["cast"], out["cast_label"] = _cast(show, 8), "STARRING"
    if not out["plot"] and show:     # no episode synopsis: the show's own, so the panel isn't empty
        out["show_plot"] = _xml_tag(show, "plot")
    return {k: v for k, v in out.items() if v}


def _movie(real: str) -> dict:
    from . import media_index

    nfo = media_index._movie_nfo(Path(real))
    xml = _read(nfo) if nfo else ""
    mv = media_index.read_movie(Path(real))
    out: dict = {"kind": "movie", "title": mv.title, "year": mv.year or "", "rating": mv.rating,
                 "runtime": mv.runtime or 0, "genres": (mv.genres or [])[:3],
                 "plot": _xml_tag(xml, "plot") or _xml_tag(xml, "outline"), "tagline": _xml_tag(xml, "tagline"),
                 "studio": ", ".join(_all(xml, "studio", 2)), "director": ", ".join(_all(xml, "director", 2)),
                 "writers": ", ".join(_all(xml, "credits", 3))}
    cast = _cast(xml)
    if cast:
        out["cast"], out["cast_label"] = cast, "CAST"
    elif xml:
        names = _actor_names(xml)[:10]
        if names:
            out["cast"], out["cast_label"] = [{"name": n, "role": ""} for n in names], "CAST"
    return {k: v for k, v in out.items() if v}


# ------------------------------------------------------------------ the file itself

def _res_label(w: int, h: int, interlaced: bool) -> str:
    """"480i", "720p", "1080p"... from the frame size (a 1920x800 film is still 1080p)."""
    lines = max(h, round(w * 9 / 16)) if w and h else h
    for std in (240, 360, 480, 576, 720, 1080, 1440, 2160, 4320):
        if lines <= std * 1.07:
            break
    return f"{std}{'i' if interlaced else 'p'}"


def _quality(std: int) -> str:
    return "SD" if std < 720 else "HD" if std < 1080 else "Full HD" if std < 1440 else "QHD" if std < 2160 else "4K UHD"


def _rate(s: str) -> float:
    try:
        a, b = (s or "0/1").split("/")
        return float(a) / float(b) if float(b) else 0.0
    except ValueError:
        return 0.0


_CODECS = {"h264": "H.264", "hevc": "H.265 / HEVC", "mpeg2video": "MPEG-2", "mpeg4": "MPEG-4", "av1": "AV1",
           "vp9": "VP9", "vc1": "VC-1", "msmpeg4v3": "DivX", "wmv3": "WMV", "aac": "AAC", "ac3": "Dolby Digital",
           "eac3": "Dolby Digital Plus", "dts": "DTS", "truehd": "Dolby TrueHD", "mp3": "MP3", "flac": "FLAC",
           "opus": "Opus", "vorbis": "Vorbis", "mp2": "MPEG audio", "pcm_s16le": "PCM"}
_LAYOUTS = {1: "mono", 2: "stereo", 6: "5.1", 8: "7.1"}


def tech(real: str) -> dict:
    """{"res": "480i", "quality": "SD", "size": "720×480", "codec", "fps", "hdr", "audio", "container",
    "mb"}: what's in the file, or {} without ffprobe."""
    exe = shutil.which("ffprobe")
    if not exe:
        return {}
    try:
        r = subprocess.run([exe, "-v", "error", "-show_streams", "-show_format", "-of", "json", real],
                           capture_output=True, text=True, timeout=20)
        data = json.loads(r.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        _log.info("ffprobe %s: %s", os.path.basename(real), e)
        return {}
    streams = data.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"
              and not (s.get("disposition") or {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    out: dict = {}
    if v:
        w, h = int(v.get("width") or 0), int(v.get("height") or 0)
        interlaced = (v.get("field_order") or "") in ("tt", "bb", "tb", "bt")
        out["res"] = _res_label(w, h, interlaced)
        out["quality"] = _quality(int(re.sub(r"\D", "", out["res"]) or 0))
        out["size"] = f"{w}×{h}"
        dar = v.get("display_aspect_ratio") or ""
        if dar and dar not in ("0:1", "N/A"):
            out["aspect"] = dar
        out["codec"] = _CODECS.get(v.get("codec_name", ""), (v.get("codec_name") or "").upper())
        fps = _rate(v.get("avg_frame_rate")) or _rate(v.get("r_frame_rate"))
        if fps:
            out["fps"] = f"{fps:.3f}".rstrip("0").rstrip(".")
        if (v.get("color_transfer") or "") in ("smpte2084", "arib-std-b67"):
            out["hdr"] = "HDR"
    if a:
        ch = int(a.get("channels") or 0)
        bits = [_CODECS.get(a.get("codec_name", ""), (a.get("codec_name") or "").upper()),
                _LAYOUTS.get(ch, f"{ch} channels" if ch else "")]
        lang = (a.get("tags") or {}).get("language", "")
        if lang and lang != "und":
            bits.append(lang.upper())
        out["audio"] = "  ·  ".join(b for b in bits if b)
        n_audio = sum(1 for s in streams if s.get("codec_type") == "audio")
        if n_audio > 1:
            out["audio_tracks"] = n_audio
    subs = sum(1 for s in streams if s.get("codec_type") == "subtitle")
    if subs:
        out["subs"] = subs
    fmt = data.get("format") or {}
    ext = os.path.splitext(real)[1].lstrip(".").upper()
    if ext:
        out["container"] = ext
    try:
        out["mb"] = round(int(fmt.get("size") or 0) / 1_048_576)
        kbps = int(fmt.get("bit_rate") or 0) // 1000
        if kbps:
            out["kbps"] = kbps
    except ValueError:
        pass
    return out

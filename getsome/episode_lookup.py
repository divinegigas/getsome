"""The episode info maker's lookup: a show's episode list, numbered straight through (1, 2, 3 … 170).

The internet only on the owner's say-so, every time (owner, 23 Dec, about the actor lookup, and the same for
this one: "asks before accessing any internet and can't be used without that prompt. I don't want a backdoor"):
  * nothing here runs while scanning, at startup, during a Build or upkeep. Only search() and episodes() open
    connections, and each needs a one-time permission from grant(). The setup window calls grant() in one
    place: right after the owner presses Yes on a confirm box (default No) that names the site and what is
    sent (the show name they typed, or the show they picked);
  * a permission is for one site and one search or one episode list, works once, and runs out after 2 minutes;
  * every request and redirect is checked against that site; nothing else is contacted;
  * Settings → TV library → untick "Look up episode lists on the internet" hides the button and both refuse;
  * every lookup is written to logs/episode_lookup.log (when, which site, what was asked, what came back).

Sources (no account or key needed for either):
  * TVmaze (api.tvmaze.com): English titles, air dates and plots. Its regular episodes, in order, are the
    absolute numbering; specials are left out.
  * MyAnimeList through Jikan (api.jikan.moe, an unofficial read-only MyAnimeList API): episode titles in
    MyAnimeList's own (absolute) numbering, filler and recap marks, no plots. MyAnimeList splits some long
    shows into parts (one entry per part), so several picked entries are joined in order.
"""

from __future__ import annotations

import html
import json
import logging
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass

from . import paths

_log = logging.getLogger("getsome.episode_lookup")

GRANT_SECONDS = 120
MAX_JSON = 8 << 20
MAX_PAGES = 30              # Jikan: 100 episodes a page, so up to 3000 episodes


@dataclass(frozen=True)
class Source:
    key: str
    name: str
    host: str
    about: str


SOURCES = {
    "tvmaze": Source("tvmaze", "TVmaze", "api.tvmaze.com",
                     "free, no account; English titles, air dates and plots"),
    "mal": Source("mal", "MyAnimeList (through Jikan)", "api.jikan.moe",
                  "free, no account; anime titles in MyAnimeList's numbering, no plots"),
}


class NotAllowed(PermissionError):
    pass


def lookup_allowed() -> bool:
    """Settings → TV library → "Look up episode lists on the internet" (on unless the owner unticks it)."""
    from . import settings

    try:
        return bool(settings.load().get("nfo_lookup", True))
    except Exception:
        return False


# ------------------------------------------------------------------ permission: grant() is the only key

_grants: dict[str, dict] = {}
_lock = threading.Lock()


def grant(source: str, what: str) -> str:
    """Called only by the setup window's confirm box, after the owner pressed Yes on a message that named
    the site. what = "search" or "episodes". Returns a one-time permission."""
    token = secrets.token_hex(16)
    with _lock:
        _grants[token] = {"source": source, "what": what, "t": time.monotonic()}
    return token


def _take(token: str, source: str, what: str) -> Source:
    try:
        return _check(token, source, what)
    except NotAllowed as e:                 # refused before any connection; still listed in the log
        src = SOURCES.get(source) or Source(source, source, str(source), "")
        _log_lookup(src, what, f"stopped: {e}")
        raise


def _check(token: str, source: str, what: str) -> Source:
    with _lock:
        g = _grants.pop(token or "", None)
    if g is None:
        raise NotAllowed("no permission from the owner for this lookup")
    if g["source"] != source or g["what"] != what:
        raise NotAllowed("the permission was for something else")
    if time.monotonic() - g["t"] > GRANT_SECONDS:
        raise NotAllowed("the permission ran out; ask again")
    if not lookup_allowed():
        raise NotAllowed("looking up episode lists is turned off in Settings")
    if source not in SOURCES:
        raise NotAllowed("unknown site")
    return SOURCES[source]


def _log_lookup(src: Source, what: str, result: str) -> None:
    try:
        d = paths.data_dir() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "episode_lookup.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {src.host}  {what}  {result}\n")
    except OSError:
        pass


def _get_json(url: str, host: str):
    """One HTTPS GET to the one host the owner allowed. The only network code in this module."""
    import urllib.request

    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() != host:
        raise NotAllowed(f"{parts.hostname or url} wasn't named in the confirm box")
    req = urllib.request.Request(url, headers={"User-Agent": f"{paths.APP_NAME.replace(' ', '')}/1 (personal media app)",
                                               "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                final = urllib.parse.urlsplit(r.geturl())
                if (final.hostname or "").lower() != host:
                    raise NotAllowed(f"redirected to {final.hostname}, which wasn't named")
                body = r.read(MAX_JSON + 1)
            if len(body) > MAX_JSON:
                raise ValueError("the answer was too big")
            return json.loads(body.decode("utf-8", "replace"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:       # both sites ask for a pause when asked too fast
                time.sleep(2 + 2 * attempt)
                continue
            raise


def _text(s) -> str:
    """Plain text from TVmaze's little HTML summaries."""
    s = re.sub(r"<br\s*/?>", "\n", s or "", flags=re.I)
    s = re.sub(r"</p>\s*<p>", "\n\n", s, flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", s)).strip()


def _year(date: str | None):
    return int(date[:4]) if date and date[:4].isdigit() else None


# ------------------------------------------------------------------ search

def search(token: str, source: str, query: str) -> list[dict]:
    """Shows matching `query` on that site: [{"id", "title", "year", "episodes", "kind", "plot", "genres",
    "premiered", "studio", "source"}], best match first."""
    src = _take(token, source, "search")
    q = urllib.parse.quote((query or "").strip())
    try:
        if source == "tvmaze":
            data = _get_json(f"https://{src.host}/search/shows?q={q}", src.host)
            out = []
            for hit in data or []:
                sh = hit.get("show") or {}
                net = (sh.get("network") or sh.get("webChannel") or {}).get("name") or ""
                out.append({"id": sh.get("id"), "title": sh.get("name") or "", "year": _year(sh.get("premiered")),
                            "episodes": None, "kind": sh.get("type") or "", "plot": _text(sh.get("summary")),
                            "genres": list(sh.get("genres") or []), "premiered": sh.get("premiered") or "",
                            "studio": net, "source": "tvmaze"})
        else:
            data = _get_json(f"https://{src.host}/v4/anime?q={q}&limit=20", src.host)
            out = []
            for a in (data or {}).get("data") or []:
                start = ((a.get("aired") or {}).get("from") or "")[:10]
                out.append({"id": a.get("mal_id"), "title": a.get("title_english") or a.get("title") or "",
                            "year": a.get("year") or _year(start), "episodes": a.get("episodes"),
                            "kind": a.get("type") or "", "plot": (a.get("synopsis") or "").strip(),
                            "genres": [g.get("name") for g in a.get("genres") or [] if g.get("name")],
                            "premiered": start, "studio": ", ".join(s.get("name") for s in a.get("studios") or []
                                                                    if s.get("name")),
                            "source": "mal"})
        _log_lookup(src, f'search "{query}"', f"{len(out)} found")
        return out
    except NotAllowed as e:
        _log_lookup(src, f'search "{query}"', f"stopped: {e}")
        raise
    except Exception as e:
        _log_lookup(src, f'search "{query}"', f"failed: {e}")
        raise


# ------------------------------------------------------------------ episode lists

def _tvmaze_episodes(src: Source, show_id) -> list[dict]:
    data = _get_json(f"https://{src.host}/shows/{int(show_id)}/episodes", src.host)
    eps = [e for e in data or [] if (e.get("type") or "regular") == "regular" and e.get("number") is not None]
    eps.sort(key=lambda e: (e.get("season") or 0, e.get("number") or 0))
    return [{"title": e.get("name") or "", "aired": e.get("airdate") or "", "plot": _text(e.get("summary")),
             "filler": False, "recap": False, "source": "tvmaze", "source_id": e.get("id"),
             "guide": f"S{e.get('season') or 0:02d}E{e.get('number') or 0:02d}"} for e in eps]


def _mal_episodes(src: Source, anime_id) -> list[dict]:
    out, page = [], 1
    while page <= MAX_PAGES:
        if page > 1:
            time.sleep(0.6)                  # Jikan asks for no more than 3 requests a second
        data = _get_json(f"https://{src.host}/v4/anime/{int(anime_id)}/episodes?page={page}", src.host) or {}
        for e in data.get("data") or []:
            out.append({"title": e.get("title") or e.get("title_romanji") or "",
                        "aired": (e.get("aired") or "")[:10], "plot": "",
                        "filler": bool(e.get("filler")), "recap": bool(e.get("recap")),
                        "source": "mal", "source_id": f"{int(anime_id)}/{e.get('mal_id')}",
                        "_n": e.get("mal_id") or 0})
        if not (data.get("pagination") or {}).get("has_next_page"):
            break
        page += 1
    out.sort(key=lambda e: e.pop("_n"))
    return out


def episodes(token: str, source: str, show_ids: list) -> list[dict]:
    """The episode lists of the picked shows, joined in the order given (for a show the site splits into
    parts) and numbered straight through from 1: [{"number", "title", "aired", "plot", "filler", "recap",
    "source", "source_id", "part"}]."""
    src = _take(token, source, "episodes")
    what = "episodes of " + ", ".join(str(i) for i in show_ids)
    try:
        out: list[dict] = []
        for part, sid in enumerate(show_ids, 1):
            if part > 1:
                time.sleep(0.6)
            eps = _tvmaze_episodes(src, sid) if source == "tvmaze" else _mal_episodes(src, sid)
            for e in eps:
                e["part"] = part
                out.append(e)
        for i, e in enumerate(out, 1):
            e["number"] = i
        _log_lookup(src, what, f"{len(out)} episodes")
        return out
    except NotAllowed as e:
        _log_lookup(src, what, f"stopped: {e}")
        raise
    except Exception as e:
        _log_lookup(src, what, f"failed: {e}")
        raise

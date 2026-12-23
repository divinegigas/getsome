"""Actor pages for On Demand: who's in what on this library, with their photo and a short bio.

Local first, always:
  * the cast and roles come from the owner's NFO files (<actor><name>/<role>/<thumb>), read when the
    On Demand catalog is built (ondemand.py), top billed first;
  * photos come from the media's own ".actors" folders (Kodi / TinyMediaManager write
    "<show or film folder>/.actors/First_Last.jpg") or an NFO <thumb> that is a file on disk.

The internet only on the owner's say-so, every time (owner, 23 Dec: "a scraper that asks before accessing
any internet and can't be used without that prompt. I don't want a backdoor"):
  * nothing here opens a connection while reading, browsing, building the catalog, at startup, during a
    Build or upkeep. Only fetch() does, and fetch() only runs with a one-time permission that grant()
    hands out; TV mode calls grant() from one place: the confirm box after the owner presses OK on
    "Fetch from the internet" on an actor's page, which names every site it will contact first;
  * a permission is for one actor and those named sites only, works once, and runs out after 2 minutes;
  * an NFO <thumb> that is a web address is never opened on its own: it's one of the sites the confirm
    box names;
  * Settings → On Demand → "Fetch from the internet button" off hides the button, and fetch() refuses;
  * what was fetched is kept (ondemand_actors/), so that actor is never asked about again, and every
    fetch is written to logs/actor_fetch.log (when, who, which sites, what came back).
The source is Wikipedia's public page summaries (no account or key); the photo is the NFO's own picture
address when it has one, else Wikipedia's.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
from pathlib import Path

from . import paths

_log = logging.getLogger("getsome.actors")

WIKI_HOST = "en.wikipedia.org"
WIKI_IMG_HOST = "upload.wikimedia.org"
GRANT_SECONDS = 120
MAX_IMAGE = 5 << 20
TOP_BILLED = 15            # cast kept per title in the catalog


def key(name: str) -> str:
    """Names match across titles however they're written: "Johnny Depp", "johnny  depp", "Jöhnny Depp."."""
    t = unicodedata.normalize("NFKD", name or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


def is_web(path: str) -> bool:
    return bool(re.match(r"^[a-z][a-z0-9+.-]*://", (path or "").strip(), re.I))


# ------------------------------------------------------------------ reading the NFO cast (no network)

def _unesc(s: str) -> str:
    return (s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
            .replace("&quot;", '"').replace("&apos;", "'").replace("&#39;", "'"))


def _tag(block: str, t: str) -> str:
    m = re.search(rf"<{t}(?:\s[^>]*)?>\s*(.*?)\s*</{t}>", block, re.S | re.I)
    return _unesc(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", m.group(1))).strip()) if m else ""


def cast_from_nfo(xml: str, folder: str, limit: int = TOP_BILLED) -> list[dict]:
    """[{"name", "role", "photo" (a local file, or ""), "photo_url" (a web address from the NFO, or "")}],
    top billed first (<order> when the NFO has it, else the order written). Never opens a web address."""
    rows = []
    for i, block in enumerate(re.findall(r"<actor>(.*?)</actor>", xml or "", re.S | re.I)):
        name = _tag(block, "name")
        if not name or any(key(r["name"]) == key(name) for r in rows):
            continue
        order = _tag(block, "order")
        thumb = _tag(block, "thumb")
        role = _tag(block, "role")
        rows.append({"name": name, "role": role if len(role) < 70 else "",
                     "order": int(order) if order.isdigit() else 10_000 + i, "thumb": thumb})
    rows.sort(key=lambda r: r["order"])
    out = []
    for r in rows[:limit]:
        photo, url = "", ""
        if r["thumb"] and is_web(r["thumb"]):
            url = r["thumb"] if r["thumb"].lower().startswith("https://") else ""
        elif r["thumb"]:
            p = Path(r["thumb"]) if os.path.isabs(r["thumb"]) else Path(folder) / r["thumb"]
            photo = str(p) if p.is_file() else ""
        photo = photo or local_photo(r["name"], folder)
        out.append({"name": r["name"], "role": r["role"], "photo": photo, "photo_url": url})
    return out


def local_photo(name: str, folder: str) -> str:
    """Kodi / TinyMediaManager actor pictures next to the media: <folder>/.actors/First_Last.jpg."""
    if not folder:
        return ""
    d = Path(folder) / ".actors"
    if not d.is_dir():
        return ""
    stems = {name.replace(" ", "_"), name.replace(" ", "_").replace(".", ""), name, name.replace(" ", "")}
    for stem in stems:
        for ext in (".jpg", ".jpeg", ".png", ".webp", ".tbn"):
            f = d / (stem + ext)
            if f.is_file():
                return str(f)
    want = key(name)
    try:
        for f in d.iterdir():
            if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".tbn") and key(f.stem.replace("_", " ")) == want:
                return str(f)
    except OSError:
        pass
    return ""


# ------------------------------------------------------------------ actor pages (no network)

def index(items: list[dict]) -> dict[str, dict]:
    """key -> {"name", "titles": [{"id", "role", "billing"}], "photo", "photo_url"} over the whole catalog."""
    out: dict[str, dict] = {}
    for it in items:
        for billing, c in enumerate(it.get("cast") or []):
            k = key(c.get("name", ""))
            if not k:
                continue
            a = out.setdefault(k, {"name": c["name"], "titles": [], "photo": "", "photo_url": ""})
            if all(t["id"] != it["id"] for t in a["titles"]):
                a["titles"].append({"id": it["id"], "role": c.get("role", ""), "billing": billing})
            if not a["photo"] and c.get("photo"):
                a["photo"] = c["photo"]
            if not a["photo_url"] and c.get("photo_url"):
                a["photo_url"] = c["photo_url"]
    return out


def page(name: str, items: list[dict]) -> dict:
    """Everything for one actor's page: {"name", "photo", "photo_url", "bio", "fetched", "titles": [...],
    "sites": [...] (what "Fetch from the internet" would contact), "can_fetch"}. Titles: the actor's
    top-billed ones first, then by year."""
    k = key(name)
    a = index(items).get(k) or {"name": name, "titles": [], "photo": "", "photo_url": ""}
    by_id = {i["id"]: i for i in items}
    titles = [t for t in a["titles"] if t["id"] in by_id]
    titles.sort(key=lambda t: (t["billing"] > 3, -(by_id[t["id"]].get("year") or 0)))
    cached = cached_info(name)
    # a photo from the cast was checked where the catalog was made (the head-end, for a cable box)
    photo = a["photo"] or cached.get("photo", "")
    out = {"name": a["name"], "titles": titles, "photo": photo,
           "photo_url": a["photo_url"], "bio": cached.get("bio", ""), "description": cached.get("description", ""),
           "fetched": bool(cached)}
    out["sites"] = sites_for(out) if not out["fetched"] else []
    out["can_fetch"] = bool(out["sites"]) and fetch_allowed()
    return out


def sites_for(pg: dict) -> list[str]:
    """The web sites a fetch for this actor would contact, in the order they'd be asked."""
    sites = [WIKI_HOST]
    url = pg.get("photo_url") or ""
    if not pg.get("photo"):
        host = urllib.parse.urlsplit(url).hostname if url else ""
        sites.append(host or WIKI_IMG_HOST)
    return sites


def fetch_allowed() -> bool:
    """Settings → On Demand → "Fetch from the internet button". On a cable box it has to be on both
    there and on the head-end."""
    from . import cablebox, settings

    try:
        if not settings.load().get("ondemand_actor_fetch", True):
            return False
        if cablebox.active() and cablebox.shared_settings().get("ondemand_actor_fetch") is False:
            return False
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ the cache of what was fetched

def _cache_dir() -> Path:
    return paths.data_dir() / "ondemand_actors"


def _cache_base(name: str) -> Path:
    return _cache_dir() / hashlib.sha1(key(name).encode()).hexdigest()[:20]


def cached_info(name: str) -> dict:
    """What an earlier, confirmed fetch saved for this actor ({} if never fetched)."""
    try:
        data = json.loads(_cache_base(name).with_suffix(".json").read_text())
    except (OSError, ValueError):
        return {}
    photo = _cache_base(name).with_suffix(".jpg")
    if photo.is_file():
        data["photo"] = str(photo)
    return data


def forget_all() -> int:
    """Settings: "Forget fetched actor info". Returns how many actors were removed."""
    n = 0
    try:
        for f in _cache_dir().iterdir():
            if f.suffix == ".json":
                n += 1
            f.unlink()
    except OSError:
        pass
    return n


# ------------------------------------------------------------------ the one way onto the internet

_grants: dict[str, dict] = {}
_grant_lock = threading.Lock()


def grant(name: str, sites: list[str]) -> str:
    """Called only by the confirm box in TV mode, after the owner pressed OK on a message that named
    these sites. Returns a one-time permission for fetch()."""
    token = secrets.token_hex(16)
    with _grant_lock:
        _grants[token] = {"key": key(name), "sites": [s.lower() for s in sites], "t": time.monotonic()}
    return token


class NotAllowed(PermissionError):
    pass


def _take(token: str, name: str) -> dict:
    with _grant_lock:
        g = _grants.pop(token or "", None)
    if g is None:
        raise NotAllowed("no permission from the owner for this fetch")
    if g["key"] != key(name):
        raise NotAllowed("the permission was for another actor")
    if time.monotonic() - g["t"] > GRANT_SECONDS:
        raise NotAllowed("the permission ran out; ask again")
    return g


def _log_fetch(name: str, sites: list[str], result: str) -> None:
    try:
        d = paths.data_dir() / "logs"
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "actor_fetch.log", "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {name}  sites: {', '.join(sites) or '-'}  {result}\n")
    except OSError:
        pass


def _get(url: str, allowed_hosts: list[str], limit: int) -> bytes:
    """One HTTPS GET to a host the owner allowed. The only network code in this module."""
    import urllib.request

    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() not in allowed_hosts:
        raise NotAllowed(f"{parts.hostname or url} wasn't named in the confirm box")
    req = urllib.request.Request(url, headers={"User-Agent": f"{paths.APP_NAME.replace(' ', '')}/1 (personal media app)",
                                               "Accept": "application/json, image/*"})
    with urllib.request.urlopen(req, timeout=12) as r:
        final = urllib.parse.urlsplit(r.geturl())
        if (final.hostname or "").lower() not in allowed_hosts:
            raise NotAllowed(f"redirected to {final.hostname}, which wasn't named")
        return r.read(limit + 1)


_ACTORISH = ("actor", "actress", "comedian", "voice", "filmmaker", "director", "singer", "musician",
             "presenter", "host", "performer", "entertainer", "model", "wrestler", "dancer", "rapper", "writer")


def _wiki_summary(name: str, hosts: list[str]) -> dict:
    """{} when Wikipedia answered but has no page for this actor; raises when it couldn't be reached at all
    (so nothing is saved and the page can offer the lookup again)."""
    answered, last_err = False, None
    for title in (name, f"{name} (actor)", f"{name} (actress)"):
        url = f"https://{WIKI_HOST}/api/rest_v1/page/summary/" + urllib.parse.quote(title.replace(" ", "_"), safe="")
        try:
            data = json.loads(_get(url, hosts, 1 << 20).decode("utf-8", "replace"))
            answered = True
        except NotAllowed:
            raise
        except urllib.error.HTTPError as e:     # 404: no page by that title, which is an answer
            answered = answered or e.code == 404
            last_err = e
            continue
        except Exception as e:
            _log.info("wikipedia %s: %s", title, e)
            last_err = e
            continue
        if data.get("type") == "disambiguation":
            continue
        desc = (data.get("description") or "").lower()
        if desc and not any(w in desc for w in _ACTORISH):
            continue
        return data
    if not answered and last_err is not None:
        raise last_err
    return {}


def _is_image(b: bytes) -> bool:
    return b[:3] == b"\xff\xd8\xff" or b[:8] == b"\x89PNG\r\n\x1a\n" or (b[:4] == b"RIFF" and b[8:12] == b"WEBP")


def fetch(name: str, token: str, photo_url: str = "") -> dict:
    """Look one actor up on the internet. Needs a token from grant() (the owner's OK on the confirm box)
    for this actor; contacts only the sites that box named. Saves the result and returns cached_info()."""
    g = _take(token, name)                 # raises before any connection when not allowed
    if not fetch_allowed():
        raise NotAllowed("fetching is turned off in Settings")
    hosts = g["sites"]
    _cache_dir().mkdir(parents=True, exist_ok=True)
    try:
        data = _wiki_summary(name, hosts) if WIKI_HOST in hosts else {}
        info = {"name": name, "bio": (data.get("extract") or "").strip(),
                "description": (data.get("description") or "").strip(), "fetched_at": time.time(),
                "sites": hosts}
        img_url = photo_url if photo_url and is_web(photo_url) else ((data.get("originalimage") or {}).get("source")
                                                                    or (data.get("thumbnail") or {}).get("source") or "")
        got_photo = False
        if img_url and (urllib.parse.urlsplit(img_url).hostname or "").lower() in hosts:
            try:
                b = _get(img_url, hosts, MAX_IMAGE)
                if len(b) <= MAX_IMAGE and _is_image(b):
                    tmp = _cache_base(name).with_suffix(".part")
                    tmp.write_bytes(b)
                    tmp.replace(_cache_base(name).with_suffix(".jpg"))
                    got_photo = True
            except NotAllowed:
                raise
            except Exception as e:
                _log.info("photo for %s: %s", name, e)
        tmp = _cache_base(name).with_suffix(".jsonpart")
        tmp.write_text(json.dumps(info))
        tmp.replace(_cache_base(name).with_suffix(".json"))
        _log_fetch(name, hosts, f"bio {'yes' if info['bio'] else 'no'}, photo {'yes' if got_photo else 'no'}")
    except NotAllowed as e:
        _log_fetch(name, hosts, f"stopped: {e}")
        raise
    except Exception as e:
        _log_fetch(name, hosts, f"failed: {e}")
        raise
    return cached_info(name)

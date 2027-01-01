"""On Demand browsing: finer genres (getsome/subgenres.py), cast and actor pages (getsome/actors.py),
the catalog fields they need (getsome/ondemand.py), and the rule that nothing goes online without the
owner's OK on the confirm box. No Qt, no network. Titles and names here are invented.
Run: python3 -m pytest tests"""

from __future__ import annotations

import io
import json
import socket
import sys
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from getsome import actors, subgenres  # noqa: E402


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("GETSOME_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    return tmp_path


@pytest.fixture()
def no_network(monkeypatch):
    """Any attempt to go online fails the test."""
    calls = []

    def boom(*a, **k):
        calls.append(a)
        raise AssertionError(f"went online: {a!r}")
    monkeypatch.setattr(urllib.request, "urlopen", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    return calls


def item(iid="m:/x", kind="movie", genres=(), tags=(), plot="", **kw):
    return {"id": iid, "kind": kind, "title": iid, "genres": list(genres), "tags": list(tags), "plot": plot, **kw}


# ------------------------------------------------------------------ sub-genres

def test_treasure_hunt_and_one_man_army_split_the_action_row():
    raiders = item("m:/temple", genres=["Action", "Adventure"], tags=["archaeologist", "treasure hunt", "nazi"])
    commando = item("m:/iron", genres=["Action", "Adventure", "Thriller"], tags=["mercenary", "one man army"])
    a, b = subgenres.classify(raiders), subgenres.classify(commando)
    assert "Treasure hunts" in a and "One-man army" not in a
    assert "One-man army" in b and "Treasure hunts" not in b


def test_anime_splits_by_subject_and_audience():
    fight = item("s:/ball", kind="show", genres=["Animation", "Action & Adventure", "Sci-Fi & Fantasy"],
                 tags=["martial arts", "shounen", "anime"])
    food = item("s:/kitchen", kind="show", genres=["Animation", "Comedy"], tags=["cooking", "shounen", "anime"])
    a, b = subgenres.classify(fight), subgenres.classify(food)
    assert {"Anime", "Shonen anime", "Martial arts"} <= set(a) and "Food and cooking" not in a
    assert {"Anime", "Shonen anime", "Food and cooking"} <= set(b) and "Martial arts" not in b
    assert "Grown-up animation" not in b          # anime has its own rows, not the cartoon ones


def test_anime_from_japan_without_tags():
    show = item("s:/x", kind="show", genres=["Animation"], country=["Japan"], plot="A chef enters a culinary school.")
    assert {"Anime", "Food and cooking"} <= set(subgenres.classify(show))


def test_genre_pairs():
    assert "Action comedies" in subgenres.classify(item(genres=["Action", "Comedy"]))
    assert "Romantic comedies" in subgenres.classify(item(genres=["Comedy", "Romance"]))
    assert "Family animation" in subgenres.classify(item(genres=["Animation", "Family"]))
    assert "Sci-fi action" in subgenres.classify(item(genres=["Action", "Sci-Fi"]))
    assert "War films" in subgenres.classify(item(genres=["War", "Drama"]))
    assert "War films" not in subgenres.classify(item(kind="show", genres=["War & Politics"]))
    assert "Sitcoms" in subgenres.classify(item(kind="show", genres=["Comedy"]))


def test_plot_words_only_when_no_tags():
    by_plot = item(genres=["Action"], plot="A retired commando must rescue his kidnapped daughter.")
    assert "One-man army" in subgenres.classify(by_plot)
    tagged = item(genres=["Action"], tags=["family"], plot="A retired commando must rescue his daughter.")
    assert "One-man army" not in subgenres.classify(tagged)      # tags win; the plot isn't guessed at


def test_whole_words_only():
    # "spy" inside "spyglass" or "cop" inside "copper" mustn't count
    assert "Spies and secret agents" not in subgenres.classify(item(plot="An old spyglass and a copper kettle."))
    assert "Spies and secret agents" in subgenres.classify(item(plot="A spy is sent to Berlin."))


def test_owner_override_replaces_automatic(env):
    items = [item("m:/a", genres=["Action", "Comedy"]), item("m:/b", genres=["Action", "Comedy"])]
    subgenres.set_override("m:/a", ["Heists and cons"])
    subgenres.apply(items)
    assert items[0]["subgenres"] == ["Heists and cons"]
    assert "Action comedies" in items[0]["subgenres_auto"]
    assert "Action comedies" in items[1]["subgenres"]
    subgenres.set_override("m:/a", None)
    subgenres.apply(items)
    assert "Action comedies" in items[0]["subgenres"]
    assert subgenres.overrides() == {}


def test_every_rule_has_a_unique_name():
    assert len(set(subgenres.NAMES)) == len(subgenres.NAMES)


# ------------------------------------------------------------------ cast and actor pages

NFO = """<movie><title>T</title>
<actor><name>Second Person</name><role>Sidekick</role><order>1</order>
  <thumb>https://images.example.org/p/second.jpg</thumb></actor>
<actor><name>Lead Star</name><role>Captain</role><order>0</order><thumb>http://plain.example.org/a.jpg</thumb></actor>
<actor><name>Lead Star</name><role>Dupe</role></actor>
<actor><name>Third &amp; Co</name><role>Guard</role></actor>
</movie>"""


def test_cast_top_billed_first_and_never_online(tmp_path, no_network):
    folder = tmp_path / "Film (2001)"
    (folder / ".actors").mkdir(parents=True)
    (folder / ".actors" / "Third_&_Co.jpg").write_bytes(b"\xff\xd8\xff" + b"0" * 10)
    cast = actors.cast_from_nfo(NFO, str(folder))
    assert [c["name"] for c in cast] == ["Lead Star", "Second Person", "Third & Co"]
    assert cast[0]["role"] == "Captain"
    assert cast[0]["photo_url"] == ""                              # plain http is never offered
    assert cast[1]["photo_url"] == "https://images.example.org/p/second.jpg"
    assert cast[2]["photo"].endswith("Third_&_Co.jpg")            # the .actors folder
    assert no_network == []


def test_actor_page_finds_every_title_by_name(env, no_network):
    items = [
        {"id": "m:/a", "kind": "movie", "title": "Sea Film", "year": 2003,
         "cast": [{"name": "Lead Star", "role": "Captain", "photo": "", "photo_url": ""}]},
        {"id": "m:/b", "kind": "movie", "title": "Rum Film", "year": 2011,
         "cast": [{"name": "Other", "role": "", "photo": "", "photo_url": ""},
                  {"name": "lead  STAR", "role": "Writer", "photo": "/p/lead.jpg", "photo_url": ""}]},
        {"id": "s:/c", "kind": "show", "title": "A Show", "year": 1990,
         "cast": [{"name": "Lead Star.", "role": "Guest", "photo": "", "photo_url": ""}]},
        {"id": "m:/d", "kind": "movie", "title": "Unrelated", "year": 2000,
         "cast": [{"name": "Lead Stars", "role": "", "photo": "", "photo_url": ""}]},
    ]
    pg = actors.page("Lead Star", items)
    assert {t["id"] for t in pg["titles"]} == {"m:/a", "m:/b", "s:/c"}
    assert pg["photo"] == "/p/lead.jpg"
    assert pg["fetched"] is False
    assert no_network == []


def test_sites_are_named_before_any_fetch(env):
    pg = {"photo": "", "photo_url": "https://images.example.org/p/x.jpg"}
    assert actors.sites_for(pg) == [actors.WIKI_HOST, "images.example.org"]
    assert actors.sites_for({"photo": "", "photo_url": ""}) == [actors.WIKI_HOST, actors.WIKI_IMG_HOST]
    assert actors.sites_for({"photo": "/local.jpg", "photo_url": "https://x/y.jpg"}) == [actors.WIKI_HOST]


# ------------------------------------------------------------------ no internet without the OK

def test_fetch_without_permission_never_connects(env, no_network):
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", "")
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", "made-up-token")
    assert no_network == []
    log = Path(env / "data" / "logs" / "actor_fetch.log")
    assert not log.exists()


def test_permission_is_for_one_actor_once(env, no_network):
    tok = actors.grant("Someone Else", [actors.WIKI_HOST])
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", tok)
    with pytest.raises(actors.NotAllowed):            # and it's used up even after the wrong try
        actors.fetch("Someone Else", tok)
    assert no_network == []


def test_permission_runs_out(env, no_network, monkeypatch):
    tok = actors.grant("Lead Star", [actors.WIKI_HOST])
    real = actors.time.monotonic
    monkeypatch.setattr(actors.time, "monotonic", lambda: real() + actors.GRANT_SECONDS + 1)
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", tok)
    assert no_network == []


def test_setting_off_refuses_even_with_permission(env, no_network):
    from getsome import settings

    s = settings.load()
    s["ondemand_actor_fetch"] = False
    settings.save(s)
    tok = actors.grant("Lead Star", [actors.WIKI_HOST])
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", tok)
    assert no_network == []


class _Resp(io.BytesIO):
    def __init__(self, url, data):
        super().__init__(data)
        self._url = url

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_confirmed_fetch_contacts_only_named_sites_then_never_again(env, monkeypatch):
    seen = []
    jpeg = b"\xff\xd8\xff\xe0" + b"x" * 100

    def fake_open(req, timeout=0):
        url = req.full_url
        seen.append(url)
        if "wikipedia" in url:
            return _Resp(url, json.dumps({"type": "standard", "description": "American actor",
                                          "extract": "An actor of stage and screen.",
                                          "thumbnail": {"source": "https://elsewhere.example.com/x.jpg"}}).encode())
        return _Resp(url, jpeg)
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    url = "https://images.example.org/p/lead.jpg"
    sites = actors.sites_for({"photo": "", "photo_url": url})
    tok = actors.grant("Lead Star", sites)
    info = actors.fetch("Lead Star", tok, photo_url=url)
    assert {u.split("/")[2] for u in seen} == set(sites)            # never elsewhere.example.com
    assert info["bio"].startswith("An actor")
    assert Path(info["photo"]).read_bytes() == jpeg
    log = (env / "data" / "logs" / "actor_fetch.log").read_text()
    assert "Lead Star" in log and "en.wikipedia.org" in log
    # cached: the page no longer offers a fetch for this actor
    items = [{"id": "m:/a", "kind": "movie", "title": "A", "year": 1,
              "cast": [{"name": "Lead Star", "role": "", "photo": "", "photo_url": url}]}]
    pg = actors.page("Lead Star", items)
    assert pg["fetched"] and pg["sites"] == [] and not pg["can_fetch"]
    assert pg["bio"].startswith("An actor")


def test_redirect_to_an_unnamed_site_is_refused(env, monkeypatch):
    def fake_open(req, timeout=0):
        return _Resp("https://evil.example.net/page", b"{}")
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    tok = actors.grant("Lead Star", [actors.WIKI_HOST])
    with pytest.raises(actors.NotAllowed):
        actors.fetch("Lead Star", tok)
    assert "stopped" in (env / "data" / "logs" / "actor_fetch.log").read_text()


# ------------------------------------------------------------------ the catalog

def test_catalog_reads_tags_collection_cast_channels_without_going_online(env, no_network, monkeypatch):
    from getsome import library, model, ondemand

    lib = env / "lib"
    film = lib / "Movies" / "Sea Film (2003)"
    film.mkdir(parents=True)
    (film / "Sea Film (2003).mkv").write_bytes(b"0")
    (film / "Sea Film (2003).nfo").write_text(
        "<movie><title>Sea Film</title><year>2003</year><runtime>95</runtime><genre>Action</genre>"
        "<genre>Adventure</genre><genre>Fantasy</genre><genre>Comedy</genre><studio>Big Studio</studio>"
        "<set><name>Sea Film Collection</name><overview>x</overview></set><tag>pirate</tag><tag>treasure</tag>"
        "<country>United States of America</country><plot>Pirates.</plot>"
        "<actor><name>Lead Star</name><role>Captain</role><thumb>https://images.example.org/a.jpg</thumb></actor>"
        "</movie>")
    show = lib / "TV" / "A Show (1990)"
    (show / "Season 1").mkdir(parents=True)
    (show / "Season 1" / "A Show S01E01.mkv").write_bytes(b"0")
    (show / "tvshow.nfo").write_text("<tvshow><title>A Show</title><genre>Animation</genre><genre>Comedy</genre>"
                                     "<tag>cooking</tag><tag>anime</tag><studio>A Network</studio>"
                                     "<actor><name>Lead Star</name><role>Voice</role></actor></tvshow>")
    monkeypatch.setattr(library, "cached", lambda: [library.LibShow(str(show), "A Show", 1, [1], genres=["Animation", "Comedy"])])
    monkeypatch.setattr(library, "cached_movies", lambda: [library.LibMovie(
        str(film / "Sea Film (2003).mkv"), "Sea Film", 2003, ["Action", "Adventure", "Fantasy", "Comedy"], "PG-13", 95)])
    monkeypatch.setattr(library, "folders", lambda: [str(lib / "TV")])
    monkeypatch.setattr(library, "movie_folders", lambda: [str(lib / "Movies")])
    ch = model.Channel(number=7, name="Seven")
    ch.movies = [str(film / "Sea Film (2003).mkv")]
    monkeypatch.setattr(model, "load", lambda: [ch])
    monkeypatch.setattr(ondemand, "_start_art", lambda todo: None)
    cat = ondemand.catalog()
    by = {i["kind"]: i for i in cat["items"]}
    m, s = by["movie"], by["show"]
    assert m["collection"] == "Sea Film Collection"
    assert m["studio"] == "Big Studio"
    assert m["tags"] == ["pirate", "treasure"]
    assert m["genres"] == ["Action", "Adventure", "Fantasy", "Comedy"]      # all of them, not the first 3
    assert m["channels"] == [[7, "Seven"]]
    assert m["cast"][0]["name"] == "Lead Star" and m["cast"][0]["photo_url"].startswith("https://")
    assert {"Pirates and swashbucklers", "Treasure hunts", "Action comedies"} <= set(m["subgenres"])
    assert {"Anime", "Food and cooking"} <= set(s["subgenres"])
    assert s["studio"] == "A Network"
    assert {t["id"] for t in actors.page("Lead Star", cat["items"])["titles"]} == {m["id"], s["id"]}
    assert no_network == []


def test_unreachable_site_saves_nothing_so_it_can_ask_again(env, monkeypatch):
    def fake_open(req, timeout=0):
        raise OSError("network is unreachable")
    monkeypatch.setattr(urllib.request, "urlopen", fake_open)
    tok = actors.grant("Lead Star", [actors.WIKI_HOST, actors.WIKI_IMG_HOST])
    with pytest.raises(OSError):
        actors.fetch("Lead Star", tok)
    assert actors.cached_info("Lead Star") == {}
    assert "failed" in (env / "data" / "logs" / "actor_fetch.log").read_text()


# ------------------------------------------------------------------ Sports (owner, 1 Jan)

def test_sport_genre_alone_makes_a_sports_title():
    # TVDB/IMDb write "Sport", others "Sports"; the tags may say nothing about a sport
    game = item("s:/game", kind="show", genres=["Sport"], tags=["live broadcast"])
    doc = item("m:/doc", genres=["Documentary", "Sports"])
    film = item("m:/film", genres=["Drama"], tags=["ice hockey", "underdog"])
    plot = item("m:/plot", genres=["Drama"], plot="A washed-up boxer gets one last shot at the championship.")
    other = item("m:/other", genres=["Drama"], tags=["family"])
    for it in (game, doc, film, plot):
        assert subgenres.SPORTS in subgenres.classify(it), it["id"]
    assert subgenres.SPORTS not in subgenres.classify(other)
    assert "Documentaries" in subgenres.classify(doc)


def test_raw_sport_genre_names_fold_into_sports():
    for g in ("Sport", "Sports", "sports film", "Sports Drama", "Motorsport"):
        assert subgenres.is_sport_genre(g), g
    for g in ("Drama", "Action", "Sci-Fi & Fantasy", ""):
        assert not subgenres.is_sport_genre(g), g


def _rows_helper():
    pytest.importorskip("PySide6")
    from getsome.tv.ondemand import OnDemand

    class Stub:
        _posters = staticmethod(OnDemand._posters)
        _shelf = staticmethod(OnDemand._shelf)
        _with_sports = OnDemand._with_sports
        _home_rows = OnDemand._home_rows
        _kind_rows = OnDemand._kind_rows
        _unwatched = OnDemand._unwatched

        def __init__(self):
            self.history = type("H", (), {"files": {}, "items": {}})()

        def _continue_rows(self, items, kind=""):
            return []

    return Stub()


def _catalog():
    items = [item(f"m:/drama{n}", genres=["Drama"], tags=["family"]) for n in range(6)]
    items += [item("m:/boxing", genres=["Drama", "Sport"], tags=["boxing"]),
              item("s:/league", kind="show", genres=["Sports"])]
    for i in items:
        i["path"] = i["id"][2:]
    subgenres.apply(items)
    return items


def test_sports_is_its_own_row_on_every_page(env):
    od = _rows_helper()
    items = _catalog()
    for rows in (od._home_rows(items), od._kind_rows(items, "movie"), od._kind_rows(items, "show")):
        titles = [r["title"] for r in rows]
        assert titles.count("Sports") == 1, titles
        assert "Sport" not in titles
    home = {r["title"]: r for r in od._home_rows(items)}
    assert {e["item"]["id"] for e in home["Sports"]["entries"]} == {"m:/boxing", "s:/league"}
    films = {r["title"]: r for r in od._kind_rows(items, "movie")}
    assert [e["item"]["id"] for e in films["Sports"]["entries"]] == ["m:/boxing"]
    # bigger genre rows stay above the small Sports row
    titles = [r["title"] for r in od._home_rows(items)]
    assert titles.index("Drama") < titles.index("Sports")


def test_no_sports_row_without_sports_titles(env):
    od = _rows_helper()
    items = [item(f"m:/drama{n}", genres=["Drama"]) for n in range(6)]
    subgenres.apply(items)
    assert "Sports" not in [r["title"] for r in od._home_rows(items)]


def test_owner_can_take_a_title_out_of_sports(env):
    od = _rows_helper()
    items = _catalog()
    subgenres.set_override("m:/boxing", ["Romantic dramas"])
    subgenres.apply(items)
    films = [r["title"] for r in od._kind_rows(items, "movie")]
    assert "Sports" not in films

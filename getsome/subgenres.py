"""Finer genres for browsing On Demand ("sub-genres"), so a 300-film Action row splits into rows like
Treasure hunts, One-man army, Action comedies or Martial arts.

The owner's genre tags stay as they are; these are only extra rows. Each title gets them from, in order:

  1. pairs of its genres        Action + Comedy -> Action comedies, Animation + Family -> Family animation
  2. its tags / keywords         TinyMediaManager can save TMDB keywords as <tag> in the NFO:
                                 "treasure hunt" -> Treasure hunts, "mercenary" -> One-man army
  3. telling words in its plot   only for titles with no tags at all ("archaeologist", "chef", "heist")

Anime also gets its audience (Shonen, Shojo, Seinen, Josei) when its tags say so.
The owner can replace a title's list by hand in the setup window (Settings → On Demand → Sort titles…);
those choices are saved in our own data folder (ondemand_subgenres.json), never in the media or NFO files.

No Qt, no network: classify(item) is a pure function of the catalog item, so it's easy to test.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

VERSION = 2           # bump when the rules change (part of the On Demand catalog key); 2: Sports from the genre
MIN_ROW = 5           # a sub-genre gets its own row of posters on the home screen with this many titles...
MIN_SHELF = 3         # ...and a tile in "More genres" with this many


def norm(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", t).split())


# genre names as TMDB/TVDB/TinyMediaManager write them -> the plain words the rules use
_GENRE_ALIASES = {
    "sci fi": ["science fiction"], "scifi": ["science fiction"], "science fiction": ["science fiction"],
    "sci fi fantasy": ["science fiction", "fantasy"], "sci fi and fantasy": ["science fiction", "fantasy"],
    "action adventure": ["action", "adventure"], "action and adventure": ["action", "adventure"],
    "war politics": ["war", "politics"], "war and politics": ["war", "politics"],
    "kids": ["kids", "family"], "children": ["kids", "family"], "musical": ["music", "musical"],
    "suspense": ["thriller"], "martial arts": ["martial arts", "action"], "anime": ["anime", "animation"],
    "animated": ["animation"], "sitcom": ["comedy", "sitcom"], "biography": ["biography", "history"],
    "film noir": ["crime", "film noir"], "superhero": ["superhero", "action"], "sport": ["sport"],
    "sports": ["sport"], "sports film": ["sport"], "sports drama": ["sport", "drama"],
    "sports documentary": ["sport", "documentary"], "motorsport": ["sport"], "motorsports": ["sport"],
    "reality tv": ["reality"], "talk show": ["talk"], "game show": ["game show"],
}


def genre_words(genres) -> set[str]:
    out: set[str] = set()
    for g in genres or []:
        n = norm(g)
        if not n:
            continue
        out.update(_GENRE_ALIASES.get(n, [n]))
    return out


@dataclass(frozen=True)
class Rule:
    name: str
    all_genres: tuple = ()          # every one of these genres
    any_genres: tuple = ()          # at least one of these genres
    words: tuple = ()               # a tag/keyword (or, with no tags, the plot) holding one of these phrases
    plot_words: tuple = ()          # stricter phrases for the plot fallback (default: words)
    no_genres: tuple = ()           # none of these genres
    genre_match: tuple = ()         # a title with one of these genres counts whatever its tags or plot say
    kind: str = ""                  # "movie" / "show" / "" for both
    anime: bool | None = None       # True: anime only; False: not anime


R = Rule
RULES: tuple[Rule, ...] = (
    # --- from pairs of genres
    R("Action comedies", all_genres=("action", "comedy"), no_genres=("animation",)),
    R("Sci-fi action", all_genres=("action", "science fiction")),
    R("Fantasy adventures", all_genres=("adventure", "fantasy")),
    R("War films", any_genres=("war",), kind="movie"),
    R("War and military TV", any_genres=("war",), kind="show"),
    R("Crime thrillers", all_genres=("crime", "thriller")),
    R("Crime comedies", all_genres=("crime", "comedy")),
    R("Romantic comedies", all_genres=("romance", "comedy")),
    R("Romantic dramas", all_genres=("romance", "drama"), no_genres=("comedy",)),
    R("Horror comedies", all_genres=("horror", "comedy")),
    R("Sci-fi horror", all_genres=("horror", "science fiction")),
    R("Family animation", all_genres=("animation", "family"), anime=False),
    R("Grown-up animation", all_genres=("animation", "comedy"), no_genres=("family", "kids"), anime=False),
    R("Historical dramas", all_genres=("history", "drama")),
    R("Psychological thrillers", all_genres=("thriller",), words=("psychological thriller", "psychological",
                                                                     "paranoia", "obsession", "gaslighting")),
    R("Music and musicals", any_genres=("music", "musical")),
    R("Westerns", any_genres=("western",)),
    R("Documentaries", any_genres=("documentary",), no_genres=("crime",)),
    R("True crime", all_genres=("documentary", "crime")),
    R("Sitcoms", all_genres=("comedy",), no_genres=("animation", "drama", "reality", "talk", "documentary"),
      kind="show"),
    R("Kids' TV", any_genres=("kids",), kind="show"),
    R("Reality TV", any_genres=("reality", "game show"), kind="show"),
    # --- from tags and keywords (or the plot when a title has none)
    R("Treasure hunts", words=("treasure hunt", "treasure", "archaeologist", "archaeology", "archeologist",
                               "lost city", "ancient artifact", "artifact", "tomb raider", "relic", "expedition"),
      plot_words=("treasure", "archaeologist", "archeologist", "archaeology", "lost city", "ancient artifact",
                  "relic")),
    R("One-man army", any_genres=("action", "thriller", "war"),
      words=("one man army", "mercenary", "commando", "special forces", "rescue mission", "vigilante",
             "ex soldier", "former soldier", "revenge", "bodyguard", "hitman", "assassin"),
      plot_words=("commando", "mercenary", "special forces", "ex soldier", "former soldier", "vigilante",
                  "bodyguard", "hitman", "assassin", "one man army", "retired", "revenge")),
    R("Martial arts", words=("martial arts", "kung fu", "karate", "ninja", "samurai", "fighting tournament",
                             "martial arts tournament", "wuxia", "boxer", "mixed martial arts"),
      plot_words=("martial arts", "martial artist", "kung fu", "karate", "ninja", "samurai", "tournament")),
    R("Heists and cons", words=("heist", "bank robbery", "robbery", "con artist", "con man", "thief", "swindle",
                                "burglar", "art theft"),
      plot_words=("heist", "robbery", "con artist", "con man", "thieves", "burglar", "swindle")),
    R("Spies and secret agents", words=("spy", "espionage", "secret agent", "cia", "mi6", "kgb", "double agent",
                                        "undercover agent"),
      plot_words=("spy", "espionage", "secret agent", "cia", "mi6", "kgb", "double agent")),
    R("Superheroes", words=("superhero", "super hero", "based on comic", "superhuman", "super powers",
                            "superpower", "marvel cinematic universe", "dc extended universe", "mutant"),
      plot_words=("superhero", "superpowers", "super powers", "superhuman", "mutant")),
    R("Space adventures", words=("outer space", "space travel", "spaceship", "space station", "spacecraft",
                                 "astronaut", "space opera", "starship", "galaxy", "alien planet", "space"),
      plot_words=("outer space", "spaceship", "space station", "starship", "astronaut", "galaxy", "planet")),
    R("Time travel", words=("time travel", "time machine", "time loop", "time paradox"),
      plot_words=("time travel", "time machine", "time loop", "back in time")),
    R("Dystopias and apocalypse", words=("dystopia", "post apocalyptic", "post apocalypse", "apocalypse",
                                         "end of the world", "totalitarian"),
      plot_words=("dystopia", "post apocalyptic", "apocalypse", "end of the world")),
    R("Zombies", words=("zombie", "zombies", "undead", "zombie apocalypse"), plot_words=("zombie", "zombies")),
    R("Vampires and werewolves", words=("vampire", "vampires", "werewolf", "werewolves", "lycanthrope"),
      plot_words=("vampire", "vampires", "werewolf", "werewolves")),
    R("Haunted and supernatural", any_genres=("horror", "thriller", "mystery", "fantasy", "drama"),
      words=("ghost", "haunted house", "haunting", "demon", "demonic possession", "possession", "exorcism",
             "poltergeist", "supernatural", "witch", "curse"),
      plot_words=("ghost", "haunted", "demon", "possessed", "exorcist", "poltergeist", "witch", "curse")),
    R("Slashers and serial killers", any_genres=("horror", "thriller", "crime"),
      words=("slasher", "serial killer", "masked killer", "killing spree"),
      plot_words=("serial killer", "masked killer", "slasher")),
    R("Monsters and creatures", words=("monster", "giant monster", "kaiju", "dinosaur", "creature", "sea monster",
                                       "giant animal", "shark attack"),
      plot_words=("monster", "kaiju", "dinosaur", "dinosaurs", "creature")),
    R("Pirates and swashbucklers", words=("pirate", "pirates", "swashbuckler", "sword fight", "high seas",
                                          "sea captain"),
      plot_words=("pirate", "pirates", "swashbuckling", "high seas")),
    R("Sword and sorcery", any_genres=("fantasy", "adventure", "action", "animation"),
      words=("sword and sorcery", "magic", "wizard", "sorcerer", "dragon", "dragons", "knight", "medieval",
             "elves", "quest"),
      plot_words=("wizard", "sorcerer", "dragon", "dragons", "knight", "magic", "sorcery", "kingdom")),
    R("Disaster films", words=("disaster", "natural disaster", "earthquake", "tsunami", "volcano", "tornado",
                               "meteor", "asteroid"),
      plot_words=("earthquake", "tsunami", "volcano", "tornado", "asteroid", "meteor"), kind="movie"),
    R("Robots and mecha", words=("robot", "robots", "mecha", "giant robot", "android", "cyborg",
                                 "artificial intelligence", "a i"),
      plot_words=("robot", "robots", "mecha", "android", "cyborg", "artificial intelligence")),
    R("Sports", genre_match=("sport",), words=("sport", "sports", "football", "boxing", "baseball", "basketball", "ice hockey", "hockey",
                       "soccer", "racing", "car racing", "wrestling", "volleyball", "tennis", "golf"),
      plot_words=("football", "boxing", "baseball", "basketball", "hockey", "soccer", "racing", "wrestling",
                  "volleyball", "championship")),
    R("Food and cooking", words=("cooking", "food", "chef", "restaurant", "cooking competition", "culinary",
                                 "baking", "cuisine", "gourmet"),
      plot_words=("chef", "cooking", "culinary", "restaurant", "cuisine", "baking", "kitchen")),
    R("Coming of age", words=("coming of age", "high school", "teenager", "teen", "growing up", "first love",
                              "school life"),
      plot_words=("coming of age", "high school", "teenager", "teenagers", "growing up")),
    R("Road trips", words=("road trip", "road movie", "cross country"), plot_words=("road trip", "cross country")),
    R("Cops and detectives", any_genres=("crime", "action", "mystery", "comedy", "drama", "thriller"),
      words=("buddy cop", "police detective", "detective", "police", "cop", "investigation", "whodunit",
             "private detective", "murder investigation"),
      plot_words=("detective", "police officer", "cop", "cops", "investigator", "sleuth")),
    R("Courtrooms and lawyers", words=("lawyer", "courtroom", "trial", "attorney", "legal drama", "law firm"),
      plot_words=("lawyer", "attorney", "courtroom", "trial", "law firm")),
    R("Christmas and holidays", words=("christmas", "holiday", "santa claus", "christmas eve", "thanksgiving",
                                       "halloween", "new year s eve"),
      plot_words=("christmas", "santa", "holiday season", "thanksgiving")),
    R("Slice of life", words=("slice of life", "iyashikei", "everyday life", "daily life"),
      plot_words=("slice of life", "everyday life", "daily life")),
    R("Gangsters and mob", words=("gangster", "mafia", "mob", "organized crime", "yakuza", "cartel", "drug lord"),
      plot_words=("gangster", "mafia", "mob boss", "yakuza", "cartel", "drug lord")),
    R("Survival", words=("survival", "stranded", "wilderness", "shipwreck", "plane crash", "desert island"),
      plot_words=("survive", "survival", "stranded", "wilderness", "shipwrecked")),
    # --- anime (and its audience, from tags)
    R("Anime", anime=True),
    R("Shonen anime", words=("shounen", "shonen"), anime=True, plot_words=("\x00",)),
    R("Shojo anime", words=("shoujo", "shojo"), anime=True, plot_words=("\x00",)),
    R("Seinen anime", words=("seinen",), anime=True, plot_words=("\x00",)),
    R("Josei anime", words=("josei",), anime=True, plot_words=("\x00",)),
    R("Isekai", words=("isekai", "transported to another world", "reincarnation", "another world"),
      anime=True, plot_words=("another world", "reincarnated")),
)

NAMES: tuple[str, ...] = tuple(r.name for r in RULES)

# Sports always gets its own section in On Demand (owner, 1 Jan), even with one title: every title whose
# genre says Sport or Sports (TMM/TVDB/IMDb spellings) plus those whose tags or plot are about a sport.
SPORTS = "Sports"


def is_sport_genre(genre: str) -> bool:
    """True for a raw genre tag like "Sport", "Sports" or "Sports Film": those titles are in the one Sports
    section, so On Demand doesn't add a second row under the raw name."""
    return _GENRE_ALIASES.get(norm(genre)) is not None and "sport" in _GENRE_ALIASES[norm(genre)]


def is_anime(item: dict) -> bool:
    g = genre_words(item.get("genres"))
    if "anime" in g:
        return True
    tags = {norm(t) for t in item.get("tags") or []}
    if tags & {"anime", "based on manga", "manga", "shounen", "shonen", "shoujo", "shojo", "seinen", "josei"}:
        return True
    country = norm(" ".join(item.get("country") or []) if isinstance(item.get("country"), list)
                   else item.get("country") or "")
    return "animation" in g and ("japan" in country or country == "jp")


def _phrase_in(text: str, phrases) -> bool:
    for ph in phrases:
        if ph and re.search(rf"(?<![a-z0-9]){re.escape(ph)}(?![a-z0-9])", text):
            return True
    return False


def classify(item: dict) -> list[str]:
    """The automatic sub-genres of one catalog item (dict with kind, genres, tags, plot, country...),
    in RULES order."""
    g = genre_words(item.get("genres"))
    tags = [norm(t) for t in item.get("tags") or [] if norm(t)]
    tag_text = " | ".join(tags)
    plot = norm((item.get("plot") or "") + " " + (item.get("tagline") or "")) if not tags else ""
    anime = is_anime(item)
    kind = item.get("kind", "")
    out = []
    for r in RULES:
        if r.kind and r.kind != kind:
            continue
        if r.anime is not None and r.anime != anime:
            continue
        if r.all_genres and not all(x in g for x in r.all_genres):
            continue
        if r.any_genres and not any(x in g for x in r.any_genres):
            continue
        if r.no_genres and any(x in g for x in r.no_genres):
            continue
        if r.genre_match and any(x in g for x in r.genre_match):
            out.append(r.name)
            continue
        if r.words:
            if tags:
                if not _phrase_in(tag_text, r.words):
                    continue
            elif not plot or not _phrase_in(plot, r.plot_words or r.words):
                continue
        out.append(r.name)
    return out


# ------------------------------------------------------------------ the owner's own choices

def _overrides_file() -> Path:
    from . import paths

    return paths.data_dir() / "ondemand_subgenres.json"


def overrides() -> dict[str, list[str]]:
    """item id -> the sub-genres the owner chose for it in the setup window (replacing the automatic ones)."""
    try:
        data = json.loads(_overrides_file().read_text())
        return {str(k): [str(x) for x in v] for k, v in (data.get("titles") or {}).items() if isinstance(v, list)}
    except (OSError, ValueError, AttributeError):
        return {}


def set_override(item_id: str, names: list[str] | None) -> None:
    """Save the owner's choice for one title; None goes back to automatic."""
    from . import paths

    data = overrides()
    if names is None:
        data.pop(item_id, None)
    else:
        data[item_id] = [n for n in names if n]
    paths.ensure_dirs()
    tmp = _overrides_file().with_suffix(".part")
    tmp.write_text(json.dumps({"version": 1, "titles": data}, indent=1))
    tmp.replace(_overrides_file())


def overrides_stamp() -> float:
    try:
        return _overrides_file().stat().st_mtime
    except OSError:
        return 0.0


def apply(items: list[dict]) -> None:
    """Fill in item["subgenres"] (and "subgenres_auto") for every catalog item, in place."""
    ov = overrides()
    for it in items:
        auto = classify(it)
        it["subgenres_auto"] = auto
        it["subgenres"] = list(ov[it["id"]]) if it["id"] in ov else auto


def counts(items: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for it in items:
        for s in it.get("subgenres") or []:
            out[s] = out.get(s, 0) + 1
    return out

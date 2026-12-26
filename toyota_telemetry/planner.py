"""Road trips to what the driver has not seen: reading the request, then planning the days.

``understand`` reads free text in Italian, English or Romanian with a keyword table and the
names in the guide. ``plan`` turns that and the explicit fields into up to three routes.

A route is one ordered tour that starts and ends at the same hub, cut into days. Keeping a
single tour is what prevents zigzags: a stop is only ever inserted where it lengthens the
whole drive least, and the cut into days, with the night at the hub nearest the last stop,
is then solved exactly for that order. Everything is deterministic: ties go to the lower id.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, NamedTuple
from urllib.parse import urlencode

from toyota_telemetry.derive import haversine_m
from toyota_telemetry.explore import CAMP_NIGHT_KM, CATEGORIES, TENT_MONTHS, Guide, State, is_seen

DAYS = (0.5, 1, 2, 3, 4, 5, 6, 7)
DEFAULT_DAYS = 2.0
ROUTES = 3


class UnknownId(LookupError):
    """A hub, county or place id that is not in the guide."""


# ---- reading the request

# Whole words after ``fold`` (lower case, no diacritics), all three languages together. An
# English plural in -s is understood by itself; Italian and Romanian plurals are listed.
KEYWORDS = {
    "castle": "castello castelli castel castele castelul castelele castle palazzo palazzi palat palate palatul palatele palace"
              " conac conacul conace manor mansion chateau",
    "fortress": "fortezza fortezze rocca rocche cittadella cittadelle citadel fortress fortresses fort fortified fortificata fortificate"
                " fortificato fortificati cetate cetati cetatea cetatile bastione bastioni bastion fortificatie fortificatii",
    "church": "chiesa chiese monastero monasteri convento conventi abbazia cattedrale cattedrali duomo sinagoga church churches monastery"
              " monasteries cathedral abbey synagogue biserica biserici bisericile manastire manastiri manastirea manastirile catedrala"
              " catedrale",
    "town": "citta cittadina cittadine town city cities oras orase orasul orasele centro+storico old+town centru+vechi centrul+vechi",
    "village": "villaggio villaggi village borgo borghi paesino paesini countryside rural campagna sat sate satul satele satului",
    "museum": "museo musei museum gallery galleries galleria gallerie muzeu muzee muzeul muzeele galerie arte art arta mostra expozitie",
    "nature": "natura nature natural naturale naturali parco parchi park parc parcul parcuri foresta foreste forest bosco boschi padure"
              " paduri padurea montagna montagne monte monti mountain munte munti muntele muntii paesaggio paesaggi landscape scenery"
              " peisaj peisaje wildlife animali animale animals canyon gola gole gorge chei cheile valle valli valley valea delta outdoors all+aperto aer+liber",
    "water": "lago laghi lake lac lacuri lacul lacurile cascata cascate waterfall cascada cascade cascadele fiume fiumi river rau rauri"
             " raul raurile acqua water apa danubio danube dunare dunarea",
    "cave": "grotta grotte caverna caverne cave cavern pestera pesteri pesterile",
    "hike": "trekking hike hiking trail sentiero sentieri escursione escursioni camminare camminata camminate passeggiata passeggiate walk"
            " walking drumetie drumetii traseu trasee plimbare plimbari",
    "drive": "strada+panoramica strade+panoramiche scenic+drive scenic+road mountain+road mountain+pass drum+panoramic drumuri+panoramice"
             " guidare drive driving condus sofat",
    "beach": "spiaggia spiagge mare beach beaches sea seaside litoral litoralul plaja plaje plajele mar+nero marea+neagra black+sea"
             " black+sea+coast la+costa",
    "mine": "miniera miniere mine mina minele salina saline salinele salt+mine",
    "food": "cibo mangiare cucina food eat eating restaurant ristorante ristoranti mancare mananc mancam gastronomia gastronomie vino vini"
            " wine winery wineries vin vinuri crama crame cantina cantine birra beer bere formaggio formaggi cheese branza degustazione"
            " degustare tasting",
    "spa": "terme terma termale termali thermal spa baths hot+spring termal bai baile wellness relax relaxing relaxare rilassarmi"
           " rilassarsi rilassarci",
    "history": "storia storico storica storici storiche history historic historical istorie istoria istoric istorica istorice medievale"
               " medievali medieval medievala guerra war razboi rovine ruins ruine ruinele romano dacian dacians daci dacii dacic"
               " archeologia archeologico archaeology arheologie monumento monumenti monument monumente comunismo comunism communism",
    "quirky": "strano strana strani strane curioso curiosa curiosi curiose curiosita insolito insolita insoliti insolite bizzarro bizzarra"
              " strange weird quirky unusual odd bizarre offbeat funny mysterious misterioso misteriosa misterios ciudat ciudata ciudate"
              " ciudati neobisnuit neobisnuita neobisnuite inedit",
    "story": "storie stories racconto racconti povestea povesti povestile bella+storia belle+storie great+story good+story o+poveste"
             " aneddoto aneddoti anecdote anecdotes",
    "tent": "tenda tende campeggio campeggi campeggiare camping campsite campsites campground tent tents cort corturi cortul campare campez",
    "curve": "curve curva tornanti tornante serpentine serpentina curbe viraje viraj twisty bends bendy hairpin hairpins curvy switchbacks"
             " strade+divertenti strada+divertente divertirsi+alla+guida fun+to+drive fun+roads",
    "view": "panorama panorami panoramico panoramica panoramici panoramiche panoramic belvedere viewpoint viewpoints lookout view views"
            " veduta vedute bella+vista belle+viste con+vista vista+bella priveliste privelisti privelistea",
}
# Words that look like a keyword or a place and are not one here.
NOT_KEYWORDS = "satu+mare baia+mare of+mine sat+and+sun sat+sun piccola+storia all+alba l+alba cel+mai+mare cea+mai+mare city+break"
# Romanian "mare" is also "big", after the noun: "un castel mare".
ROMANIAN_NOUNS = {"castel", "cetate", "biserica", "manastire", "oras", "sat", "muzeu", "parc", "padure", "munte", "lac", "cascada",
                  "rau", "pestera", "traseu", "plaja", "salina", "mai", "foarte", "prea"}
# More precise than a category: words to look for in the (English) stories.
CONCEPTS = {
    "waterfall": "cascata cascate cascada cascade cascadele waterfall", "salt": "salina saline salinele salt sare",
    "wine": "vino vini vin vinuri crama crame cantina cantine wine winery wineries", "dracula": "dracula vampiro vampiri vampir vampire",
    "train": "treno treni train tren trenul trenuri mocanita ferrovia railway", "gold": "oro aur gold", "unesco": "unesco",
    "bear": "orso orsi bear urs ursi ursul", "ghost": "fantasma fantasmi ghost fantoma fantome stafii", "saxon": "sassoni sassone saxon sasi sasesc",
    "wooden": "legno lemn wooden", "painted": "dipinti dipinte dipinta pictate pictata painted", "volcano": "vulcano vulcani volcano vulcan vulcanii",
    "communist": "comunismo comunism communism communist comunista ceausescu", "roman": "romano romane roman romans", "legend": "leggenda leggende legend legenda legende",
    "canyon": "canyon gola gole gorge chei cheile", "bird": "uccelli bird pasari pelicani pelican",
}
_STOPWORDS = """
 a ad ai al alla alle allo anche andare anno area bella belle belli bello bene casa che chi ci come con cosa cose cui da dal dalla dei del della delle
 di dove due e ed fare fuori giorni giorno giro gita ho i il in interessante interessanti io la le lo locale ma mai mi mio molto nel nella non nuove
 nuovi nuovo o per piccola piccolo piu poco posti posto qualche qualcosa quale questo questa roba se senza si solo sono stare su tra turistici tutto
 un una uno vacanza vado vai vedere viaggio viaggiato visitare visitato vicino visto visti voglio vorrei zona zone paese
 about after also and any anything are around away back beautiful been before best but can close could country day days door enjoy explore far fast
 find for from get give good great have home hour hours house interesting into just kind less like little local long look looking lots love made make many
 more most much near never new nice not old one only our over part people place places please really road route see short show small some something
 start stay stop stops story stories take than that the their them then there they thing things this time today tomorrow tour tourist tourists town
 travel trip trips two very visit visiting want well what when where which with without work world would year years you your
 acolo aici am ar are as ca care ceva cu cum daca de departe din doar doi doua drum eu excursie fi frumos frumoasa frumoase foarte iar imi interesant
 interesante inspre langa loc locuri masina merg mergem mers mult multe nu noi noua nou o ori pe pentru plec prin sa sau si spre sunt unde unei unui
 vad vedem vizita vizitat vizitez vreau zi zile zona
"""
STOPWORDS = set(_STOPWORDS.split())

NEGATIONS = {"no", "niente", "senza", "nessun", "nessuna", "nessuno", "without", "fara", "evita", "evitare", "avoid", "except", "tranne", "basta"}
SOFT_NEGATIONS = {"non", "nu", "don", "not"}  # only with a verb of wanting: "non voglio", but "non ho mai visto il mare"
WANTING = {"voglio", "vogliamo", "want", "vreau", "vrem", "like", "piacciono", "piace", "plac", "place"}
JOINERS = {"o", "or", "nor", "ne", "sau", "nici", "e", "and", "si"}
NEAR = {"near", "vicino", "around", "dintorni", "vicinanze", "langa", "aproape", "imprejurimi", "imprejurimile", "close"}
LEAVING = {"plecare", "plecand", "plec", "plecam", "pornind", "pornire", "partendo", "partenza", "leaving", "starting"}
NEAR_KM = 100

ALIASES = {"bucarest": "bucuresti", "bucharest": "bucuresti", "costanza": "constanta", "temesvar": "timisoara", "kronstadt": "brasov",
           "hermannstadt": "sibiu", "klausenburg": "cluj"}
REGIONS = {
    "transilvania transylvania ardeal": "alba bistrita-nasaud brasov cluj covasna harghita hunedoara mures salaj sibiu",
    "bucovina bukovina": "suceava",
    "moldova moldavia": "bacau botosani galati iasi neamt suceava vaslui vrancea",
    "dobrogea dobrugia dobruja": "constanta tulcea",
    "oltenia": "dolj gorj mehedinti olt valcea",
    "banat": "caras-severin timis",
    "muntenia valacchia wallachia": "arges braila buzau calarasi dambovita giurgiu ialomita prahova teleorman",
    "crisana": "arad bihor",
}

NUMBER = {w: i for i, words in enumerate(("un uno una one a an o unu", "due two doi doua", "tre three trei", "quattro four patru",
                                          "cinque five cinci", "sei six sase", "sette seven sapte"), 1) for w in words.split()}
_N = r"(\d+|" + "|".join(sorted(NUMBER, key=lambda w: (-len(w), w))) + ")"
DURATIONS: list[tuple[str, Any]] = [  # first match wins, most specific first; a function gets the number read
    (_N + r" (?:h|ora|ore|hours?|min|minuti|minute|minutes) (?:(?:di|of|de|in|by|cu) )?(?:guida|auto|macchina|drive|driving|car|condus|mers|masina)", None),
    (r"mezza giornata|mezzo giorno|half(?: a)? day|jumatate de zi|pomeriggio|afternoon|dupa amiaza|mattinata|una mattina|a morning|o dimineata", 0.5),
    (r"weekend lungo|lungo weekend|long weekend|weekend prelungit|ponte di tre giorni", 3),
    (r"weekend|week end|fine settimana|sfarsit(?:ul)? de saptamana|sat and sun|sat sun", 2),
    (_N + r" (?:notti|notte|nights?|nopti|noapte)", lambda n: n + 1),
    (_N + r" (?:giorni|giorno|giornate|giornata|days?|zile|zi)", lambda n: n),
    (r"(?:una|one|a|o) (?:settimana|week|saptamana)", 7),
    (r"day trip|in giornata|gita di un giorno|full day|giornata intera|toata ziua|all day|whole day", 1),
]


def fold(text: str) -> str:
    """Lower case without diacritics, so that Brașov, Braşov and brasov are one word."""
    return "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()


def _words(text: str) -> tuple[str, ...]:
    return tuple(re.findall(r"[^\W_]+", fold(text)))


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _table(entries: dict[str, str]) -> dict[tuple[str, ...], list[str]]:
    out: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for name, words in entries.items():
        for w in words.split():
            out[tuple(w.split("+"))].append(name)
    return dict(out)


KEYWORD_AT = _table(KEYWORDS)
CONCEPT_AT = _table(CONCEPTS)
NEUTRAL = set(_table({"": NOT_KEYWORDS}))


@dataclass
class Request:
    """What the text asked for. ``named`` are places called by name or town, ``words`` are looked
    up in the stories, ``area`` are the counties to stay in."""

    categories: list[str] = field(default_factory=list)
    unwanted: list[str] = field(default_factory=list)
    county: str | None = None
    area: list[str] = field(default_factory=list)
    terms: list[str] = field(default_factory=list)
    named: list[str] = field(default_factory=list)
    asked: list[tuple[str, tuple[str, ...]]] = field(default_factory=list)  # each name as written, with its places
    words: list[str] = field(default_factory=list)
    days: float | None = None
    origin: str | None = None  # hub id, from "partendo da Cluj"

    @property
    def empty(self) -> bool:
        return not (self.categories or self.unwanted or self.area or self.terms or self.days or self.origin)

    def as_json(self) -> dict[str, Any]:
        days = int(self.days) if self.days and self.days >= 1 else self.days
        return {"categories": self.categories, "county": self.county, "terms": self.terms, "days": days}


class Target(NamedTuple):
    county: str | None = None
    hub: str | None = None
    region: tuple[str, ...] = ()
    pois: tuple[str, ...] = ()


def _gazetteer(guide: Guide) -> dict[tuple[str, ...], Target]:
    """Every name in the guide, folded, with what it stands for."""
    out: dict[tuple[str, ...], Target] = {}
    pois: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for p in guide.pois:
        en, ro = _words(p["name"]), _words(p["name_local"])
        # A word shared by the English and the local name is a proper noun: "Bran Castle", "Castelul Bran".
        proper = {(w,) for w in set(en) & set(ro) if len(w) > 3 and not w.isdigit()}
        for name in {en, ro, _words(p["town"])} | proper:
            pois[name].append(p["id"])
    for name, ids in pois.items():
        ordinary = all((w,) in KEYWORD_AT or (w,) in CONCEPT_AT or w in STOPWORDS or len(w) < 3 for w in name)
        if name and not ordinary and (len(name) > 1 or len(ids) <= 8):
            out[name] = Target(pois=tuple(sorted(ids)))
    for names, codes in REGIONS.items():
        inside = tuple(c for c in codes.split() if c in guide.county)
        if inside:
            out.update({(n,): Target(region=inside) for n in names.split()})
    for h in guide.hubs:
        name = _words(h["name"])
        out[name] = Target(h["county"], h["id"], pois=out.get(name, Target()).pois)
    for c in guide.counties:
        name = _words(c.name)
        hub = out.get(name, Target()).hub or next((h["id"] for h in guide.hubs if h["county"] == c.code), None)
        out[name] = Target(c.code, hub, pois=out.get(name, Target()).pois)
    for alias, name in ALIASES.items():
        if (name,) in out:
            out.setdefault((alias,), out[(name,)])
    return out


def understand(text: str | None, guide: Guide, start: str | None = None) -> Request:
    """Read free text. Longer names are matched first and their words are then used up, so that
    "Satu Mare" is a county and leaves no "mare" behind to be taken for the sea."""
    req = Request()
    spelled = re.findall(r"[^\W_]+", text or "")
    words = [fold(w) for w in spelled]
    if not words:
        return req
    used = [False] * len(words)
    _read_duration(req, words, used)

    places = _gazetteer(guide)
    longest = max(map(len, [*places, *KEYWORD_AT, *NEUTRAL]))
    found: list[tuple[int, int, tuple[str, ...]]] = []  # start, end, name as listed
    for size in range(min(longest, len(words)), 0, -1):
        for i in range(len(words) - size + 1):
            if any(used[i:i + size]):
                continue
            name = _listed(tuple(words[i:i + size]), places)
            if name is None or (name == ("mare",) and i and words[i - 1] in ROMANIAN_NOUNS):
                continue
            used[i:i + size] = [True] * size
            if name not in NEUTRAL or name in places:
                found.append((i, i + size, name))

    refused_until = -1  # end of the last refused keyword, for "niente chiese o musei"
    for i, j, name in sorted(found):
        if name in KEYWORD_AT:
            refused = _refused(words, i) or (refused_until >= 0 and all(w in JOINERS for w in words[refused_until:i]))
            refused_until = j if refused else -1
            _add(req.unwanted if refused else req.categories, KEYWORD_AT[name])
            if not refused and name in CONCEPT_AT:
                _add(req.words, CONCEPT_AT[name])
        else:
            _read_place(req, guide, places[name], words, i, " ".join(spelled[i:j]), start)
    req.categories = [c for c in req.categories if c not in req.unwanted]
    _read_story_words(req, guide, words, spelled, used)
    return req


def _add(to: list[str], new: Iterable[str]) -> None:
    to += [x for x in dict.fromkeys(new) if x not in to]


def _listed(name: tuple[str, ...], places: dict[tuple[str, ...], Target]) -> tuple[str, ...] | None:
    """The table entry for these words: as they are, in the singular, or without the Romanian
    article of a place name ("Sibiului"). Never a part of a word."""
    if name in NEUTRAL or name in KEYWORD_AT or name in places:
        return name
    last = name[-1]
    if (*name[:-1], _singular(last)) in KEYWORD_AT:
        return *name[:-1], _singular(last)
    for article in ("ului", "ul"):
        if last.endswith(article) and (*name[:-1], last.removesuffix(article)) in places:
            return *name[:-1], last.removesuffix(article)
    return None


def _refused(words: list[str], i: int) -> bool:
    """Is the keyword at i something the user does not want?"""
    if any(w in NEGATIONS for w in words[max(0, i - 2):i]):
        return True
    before = words[max(0, i - 5):i]
    return any(w in SOFT_NEGATIONS and any(v in WANTING for v in before[k + 1:]) for k, w in enumerate(before))


def _read_duration(req: Request, words: list[str], used: list[bool]) -> None:
    line = " ".join(words)
    for pattern, value in DURATIONS:
        m = re.search(rf"\b(?:{pattern})\b", line)
        if not m or any(used[i] for i in range(line[:m.start()].count(" "), line[:m.end()].count(" ") + 1)):
            continue
        for i in range(line[:m.start()].count(" "), line[:m.end()].count(" ") + 1):
            used[i] = True
        if value is None:  # "two hours of driving" is not the length of the trip
            continue
        if callable(value):
            n = m.group(1)
            value = value(int(n) if n.isdigit() else NUMBER[n])
        if value > 0:
            req.days = float(min(value, 7))
            return


def _read_place(req: Request, guide: Guide, t: Target, words: list[str], i: int, spelled: str, start: str | None) -> None:
    before = words[max(0, i - 3):i]
    from_here = t.hub is not None and t.hub == start
    leaving = before and (before[-1] in ("from", "da", "dal", "dalla") or any(w in LEAVING for w in before)
                          or (before[-1] == "din" and from_here))
    if leaving and (t.hub or t.county):
        req.origin = req.origin or t.hub
        return
    _add(req.terms, [spelled])
    near = any(w in NEAR for w in before)
    if t.region:
        _add(req.area, t.region)
    elif t.county and near:
        centre = guide.hub[t.hub] if t.hub else None
        _add(req.area, [h["county"] for h in guide.hubs if centre and
                        haversine_m(centre["lat"], centre["lon"], h["lat"], h["lon"]) <= NEAR_KM * 1000] or [t.county])
    elif t.county:
        req.county = req.county or t.county
        _add(req.area, [t.county])
    else:
        _add(req.named, t.pois)
        req.asked.append((spelled, t.pois))


def _read_story_words(req: Request, guide: Guide, words: list[str], spelled: list[str], used: list[bool]) -> None:
    """Whatever is left may still be in a story: "Dracula", "treno". A word found in many of them
    says nothing about any, so it is ignored."""
    texts = _story_words(guide)
    rare = max(3, len(texts) // 8)
    for w, original, taken in zip(words, spelled, used, strict=True):
        if taken or w in STOPWORDS or len(w) < 3:
            continue
        for word in CONCEPT_AT.get((w,)) or CONCEPT_AT.get((_singular(w),)) or ([_singular(w)] if len(w) > 3 else []):
            if 0 < sum(word in t for t in texts.values()) <= (len(texts) if (w,) in CONCEPT_AT else rare):
                _add(req.words, [word])
                _add(req.terms, [original])


def _story_words(guide: Guide) -> dict[str, set[str]]:
    return {p["id"]: {_singular(w) for w in _words(f"{p['name']} {p['name_local']} {p['story']}")} for p in guide.pois}


# ---- planning

DAY_MIN = 600  # driving plus visiting
HALF_DAY_MIN = 300
STOPS_PER_DAY = 4  # a Google Maps link opened on a phone takes three waypoints and a destination

# One point is worth ten minutes at the wheel. The rest is in the same unit.
PER_DRIVE_MIN = 0.1
MUST = {1: 6.0, 2: 20.0, 3: 40.0}
COUNTY_NOVELTY = {"new": 1.35, "crossed": 1.15, "stopped": 1.0}
POI_NOVELTY = {"new": 1.0, "passed": 0.85, "stopped": 0.6, "seen": 0.6}
STOP_EFFORT = 4.0  # parking, tickets, getting everyone back in the car
NEW_COUNTY = 10.0  # once per county entered for the first time
OFF_TOPIC = 0.3  # a stop that is not what was asked for, or not where
ON_TOPIC = 1.3
ASKED_FOR = 15.0  # flat, so that a small castle beats a famous lake when castles were the request
STORY_MATCH = 30.0
NAMED = 100.0
CATEGORY_COVERED = 25.0  # once per requested category
SAME_AGAIN = 5.0  # the third church in a row, when churches were not the request
EMPTY_DAY = 40.0
UNUSED_DAY = 25.0
SLEEP_AT_START = 15.0
OVERRUN = 5.0  # per minute over a limit: allowed while building, never in the result


class Day(NamedTuple):
    start: str
    stops: tuple[str, ...]
    end: str


class Planner:
    """One request over one guide: values, driving times and the search."""

    def __init__(self, view: State, req: Request, *, start: str, days: float, month: int, categories: list[str], area: list[str],
                 include_seen: bool, max_drive_h: float | None, avoid: list[str]) -> None:
        self.view, self.req, self.start = view, req, start
        self.roads = view.guide.roads
        self.month, self.area, self.categories = month, area, categories
        self.half = days < 1
        self.n_days = 1 if self.half else int(days)
        self.budget = HALF_DAY_MIN if self.half else DAY_MIN
        self.max_drive = min(self.budget, max_drive_h * 60) if max_drive_h else self.budget
        self.poi = {p["id"]: p for p in view.pois if p["id"] in self.roads.index}
        self.hubs = [h["id"] for h in view.guide.hubs if h["id"] in self.roads.index]
        self._texts = _story_words(view.guide) if req.words else {}
        self._days: dict[tuple[str, tuple[str, ...], str], tuple[float, bool]] = {}
        self._nights: dict[str, float] = {}
        self._cuts: dict[tuple[str, ...], tuple[float, tuple[int, ...]]] = {}

        self.named = [i for i in req.named if i in self.poi]
        # Asked only for Bran Castle: the alternatives should at least be castles.
        self.similar = [] if categories or req.words else sorted({c for i in self.named for c in self.poi[i]["categories"]} - {"tent"})
        wanted = [p for p in self.poi.values() if p["id"] not in avoid and not
                  (set(p["categories"]) & set(req.unwanted) - {*categories, "tent"} and p["id"] not in self.named)]
        self.already_seen = [p for p in wanted if is_seen(p) and not p["again"] and not include_seen]
        unseen = [p for p in wanted if include_seen or p["again"] or not is_seen(p)]
        self.too_cold = "tent" in categories and month not in TENT_MONTHS
        self.off_season = [p for p in unseen if month not in p["months"]]
        self.open = [] if self.too_cold else sorted(p["id"] for p in unseen if month in p["months"])
        self.value = {i: self._value(self.poi[i]) for i in self.open}
        self.traits = {i: self._traits(self.poi[i]) for i in self.open}
        self.night = {i: min(self.hubs, key=lambda h: (self.roads.minutes(i, h), h)) for i in self.open}

    # -- what a stop is worth

    @property
    def has_topic(self) -> bool:
        return bool(self.categories or self.req.words or self.named)

    def on_topic(self, p: dict[str, Any]) -> bool:
        return (p["id"] in self.named or bool(set(p["categories"]) & {*self.categories, *self.similar}) or self._in_story(p) > 0)

    def in_area(self, p: dict[str, Any]) -> bool:
        return not self.area or p["county"] in self.area

    def asked_for(self, p: dict[str, Any]) -> bool:
        """Is this one of the places the request was about? False for all when it was open."""
        return bool(self.has_topic or self.area) and self.in_area(p) and (not self.has_topic or self.on_topic(p))

    def by_worth(self, stops: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(stops, key=lambda p: (not self.asked_for(p), -self.value[p["id"]], p["id"]))

    def _in_story(self, p: dict[str, Any]) -> int:
        return sum(w in self._texts[p["id"]] for w in self.req.words) if self._texts else 0

    def _value(self, p: dict[str, Any]) -> float:
        v = MUST[p["must"]] * COUNTY_NOVELTY[self.view.county_status[p["county"]]] * (1.0 if p["again"] else POI_NOVELTY[p["status"]])
        if self.has_topic:
            v = v * ON_TOPIC + STORY_MATCH * self._in_story(p) if self.on_topic(p) else v * OFF_TOPIC
        if not self.in_area(p):
            v *= OFF_TOPIC
        elif self.asked_for(p):
            v += ASKED_FOR
        return v + (NAMED if p["id"] in self.named else 0)

    def _traits(self, p: dict[str, Any]) -> tuple[float, str | None, frozenset[str], str | None]:
        """What the value of a set depends on: own value, county if it is a new one, requested
        categories it covers, and its kind when that kind was not requested."""
        new = p["county"] if self.view.county_status[p["county"]] == "new" and self.in_area(p) else None
        kind = p["categories"][0]
        return self.value[p["id"]], new, frozenset(p["categories"]) & set(self.categories), None if kind in self.categories else kind

    def worth(self, stops: Iterable[str]) -> float:
        """Value of a set of stops: the sum, plus what only the set can tell."""
        return self.gains(stops, ())[0]

    def gains(self, stops: Iterable[str], extra: Iterable[str]) -> tuple[float, dict[str, float]]:
        """Value of the stops, and how much each of ``extra`` would add on its own."""
        total, counties, covered, kinds = 0.0, set(), set(), defaultdict(int)

        def added(i: str) -> float:
            value, county, wanted, kind = self.traits[i]
            return (value - STOP_EFFORT + (NEW_COUNTY if county and county not in counties else 0)
                    + CATEGORY_COVERED * len(wanted - covered) - (SAME_AGAIN if kind and kinds[kind] >= 2 else 0))

        for i in stops:
            total += added(i)
            _, county, wanted, kind = self.traits[i]
            counties.add(county)
            covered |= wanted
            kinds[kind] += 1
        return total, {i: added(i) for i in extra}

    # -- what a day costs

    def drive_min(self, day: Day) -> int:
        m = self.roads.time
        return sum([m[a][b] for a, b in itertools.pairwise((day.start, *day.stops, day.end))])

    def visit_min(self, stops: Iterable[str]) -> int:
        return sum(self.poi[i]["visit_min"] for i in stops)

    def day_cost(self, day: Day | tuple[str, tuple[str, ...], str]) -> tuple[float, bool]:
        """Cost of a day, and whether it breaks a limit."""
        if day not in self._days:
            day = Day(*day)
            drive, visit = self.drive_min(day), self.visit_min(day.stops)
            over = max(0, drive + visit - self.budget) + max(0, drive - self.max_drive)
            cost = PER_DRIVE_MIN * drive + OVERRUN * over
            cost += 0.1 * max(0, drive + visit - 0.8 * self.budget)  # a full day is possible, a calmer one is better
            cost += 0.15 * max(0, drive - max(1.5 * visit, 120))  # mostly driving
            cost += 0.15 * max(0, drive - 300)  # tiring whatever is at the end of it
            cost += 0 if day.stops else EMPTY_DAY
            self._days[day] = (cost, over > 0)
        return self._days[day]

    def split(self, tour: tuple[str, ...]) -> tuple[float, list[Day]]:
        """The cheapest way to cut a tour into at most ``n_days`` days.

        Where a day ends decides where the night is spent, so the state is just (days used,
        stops done). A day without stops is possible only to reach a far area or to come back
        from it, and costs a lot.
        """
        cost, cuts = self._cut(tour)
        days, here, i = [], self.start, 0
        for j in cuts[:-1]:
            days.append(Day(here, tour[i:j], self.night[tour[max(j - 1, 0)]]))
            here, i = days[-1].end, j
        return cost, [*days, Day(here, tour[i:], self.start)]

    def cost(self, tour: tuple[str, ...]) -> float:
        return self._cut(tour)[0]

    def _cut(self, tour: tuple[str, ...]) -> tuple[float, tuple[int, ...]]:
        """Cost of the best split and how many stops are done at the end of each day."""
        if tour in self._cuts:
            return self._cuts[tour]
        n = len(tour)
        hubs = [self.night[tour[0]], *(self.night[i] for i in tour)]  # where the night is after j stops
        go = {(0, 0): self._day_and_night(self.start, tour, 0, 0, hubs[0])}  # from i stops done to j
        back = {}
        for i in range(n + 1):
            here = hubs[i] if i else self.start
            if n - i <= STOPS_PER_DAY:
                back[i] = self.day_cost((here, tour[i:], self.start))[0]
            for j in range(i + 1, min(n, i + STOPS_PER_DAY) + 1) if self.n_days > 1 else ():
                go[i, j] = self._day_and_night(here, tour, i, j, hubs[j])

        best: dict[int, tuple[float, tuple[int, ...]]] = {0: (0.0, ())}
        result: tuple[float, tuple[int, ...]] = (float("inf"), ())
        for used in range(1, self.n_days + 1):
            for i, (cost, cuts) in best.items():
                if i in back:
                    # still at 0 after a day spent driving to the first area: leave from there
                    home = self.day_cost((hubs[0], tour, self.start))[0] if cuts and i == 0 else back[i]
                    total = cost + home + UNUSED_DAY * (self.n_days - used)
                    if total < result[0] - 1e-9:
                        result = (total, (*cuts, n))
            after: dict[int, tuple[float, tuple[int, ...]]] = {}
            for i, (cost, cuts) in best.items() if used < self.n_days else ():
                for j in range(i + 1 if cuts else 0, min(n, i + STOPS_PER_DAY) + 1):
                    if n - j > STOPS_PER_DAY * (self.n_days - used):
                        continue  # too many stops left for the days left
                    step = self._day_and_night(hubs[0], tour, 0, j, hubs[j]) if cuts and i == 0 else go[i, j]
                    if j not in after or cost + step < after[j][0] - 1e-9:
                        after[j] = (cost + step, (*cuts, j))
            best = after
        self._cuts[tour] = result
        return result

    def _day_and_night(self, here: str, tour: tuple[str, ...], i: int, j: int, hub: str) -> float:
        if hub not in self._nights:
            self._nights[hub] = SLEEP_AT_START if self.roads.minutes(hub, self.start) < 30 else 0.0
        return self.day_cost((here, tour[i:j], hub))[0] + self._nights[hub]

    def fits(self, days: list[Day]) -> bool:
        return bool(days) and not any(self.day_cost(d)[1] for d in days)

    # -- the search

    def detour(self, tour: tuple[str, ...], i: str) -> list[tuple[int, int]]:
        """Extra minutes for inserting stop i at each position, cheapest first."""
        path = (self.start, *tour, self.start)
        m = self.roads.time
        to = m[i]
        return sorted([(m[a][i] + to[b] - m[a][b], k) for k, (a, b) in enumerate(itertools.pairwise(path))])

    def fill(self, tour: tuple[str, ...], pool: list[str]) -> tuple[tuple[str, ...], float]:
        """Insert stops from the pool, best value for the time they take first, until none helps."""
        score = self.worth(tour) - self.cost(tour)
        pool = [i for i in pool if i not in tour]
        tries = 6 if self.n_days <= 3 else 3
        while pool and len(tour) < STOPS_PER_DAY * self.n_days:
            worth, gains = self.gains(tour, pool)
            ranked = []
            for i in pool:
                extra, _ = (spots := self.detour(tour, i))[0]
                gain = gains[i] - PER_DRIVE_MIN * extra
                ranked.append((-gain / (extra + self.poi[i]["visit_min"] + 20), i, spots[:2]))
            best: tuple[float, float, tuple[str, ...], str] | None = None
            useful = 0
            for _, i, spots in sorted(ranked):
                options = [(*tour[:k], i, *tour[k:]) for _, k in spots]
                s, option = max(((worth + gains[i] - self.cost(t), t) for t in options), key=lambda x: x[0])
                if s <= score + 1e-6:
                    pool.remove(i)  # it only gets harder as the days fill up
                    continue
                rate = (s - score) / (spots[0][0] + self.poi[i]["visit_min"] + 20)
                if best is None or rate > best[0] + 1e-9:
                    best = (rate, s, option, i)
                useful += 1
                if useful == tries:
                    break
            if best is None:
                break
            _, score, tour, taken = best
            pool.remove(taken)
        return tour, score

    def untangle(self, tour: tuple[str, ...]) -> tuple[str, ...]:
        """Reverse a stretch or move a stop as long as that makes the days cheaper."""
        cost = self.cost(tour)
        n = len(tour)
        better = True
        while better:
            better = False
            options = [(*tour[:i], *tour[i:j][::-1], *tour[j:]) for i in range(n) for j in range(i + 2, n + 1)]
            for i, k in itertools.permutations(range(n), 2):
                rest = (*tour[:i], *tour[i + 1:])
                options.append((*rest[:k], tour[i], *rest[k:]))
            length = self._length(tour)
            for t in options:
                if self._length(t) <= length + 30 and (c := self.cost(t)) < cost - 1e-6:
                    tour, cost, better = t, c, True
                    break
        return tour

    def _length(self, tour: tuple[str, ...]) -> int:
        return self.drive_min(Day(self.start, tour, self.start))

    def build(self, seed: str, pool: list[str]) -> tuple[float, tuple[str, ...], list[str]] | None:
        """A good tour around one place with its score and the stops considered, or None when it
        cannot be done in the time."""
        m = self.roads.minutes
        direct = m(self.start, seed)
        reach = 45 + 45 * self.n_days
        around = [(min(m(seed, i), m(self.start, i) + m(i, seed) - direct), i) for i in pool]  # near it, or on the way
        near = [i for d, i in sorted(around, key=lambda x: (0.3 * x[0] - self.value[x[1]], x[1])) if d <= reach][:60]
        tour, score = self.fill((seed,), near)
        tour = self.untangle(tour)
        score = self.worth(tour) - self.cost(tour)
        return (score, tour, near) if self.fits(self.split(tour)[1]) else None

    def refine(self, score: float, tour: tuple[str, ...], near: list[str]) -> tuple[float, list[Day]]:
        """Take each stop out once and refill: undoes an early choice that blocked a better pair.
        The most valuable stop stays, it is what the trip is about."""
        keep = max(tour, key=lambda i: (self.value[i], i))
        for i in tour if self.n_days <= 3 else ():
            if i == keep or i not in tour:
                continue
            other, s = self.fill(tuple(x for x in tour if x != i), near)
            if s > score + 1e-6:
                tour = self.untangle(other)
                score = self.worth(tour) - self.cost(tour)
        return score, self._reorder(self.split(tour)[1])

    def _reorder(self, days: list[Day]) -> list[Day]:
        """Exact order inside each day, given which stops it has."""
        best: dict[str, tuple[float, list[Day]]] = {self.start: (0.0, [])}
        for k, day in enumerate(days):
            after: dict[str, tuple[float, list[Day]]] = {}
            for here, (cost, done) in best.items():
                for stops in itertools.permutations(day.stops):
                    last = k == len(days) - 1
                    end = self.start if last else self.night[stops[-1]] if stops else day.end
                    new = Day(here, stops, end)
                    total = cost + (self.day_cost(new)[0] if last else self._day_and_night(here, stops, 0, len(stops), end))
                    if end not in after or total < after[end][0] - 1e-9:
                        after[end] = (total, [*done, new])
            best = after
        found = best[self.start][1]
        return found if self.fits(found) else days

    def seeds(self, pool: list[str], count: int) -> list[str]:
        """The most promising places to build a trip around, in different areas."""
        m = self.roads.minutes
        reach = 60 + 20 * self.n_days
        whole = self.budget * self.n_days
        ranked = []
        for i in pool:
            p = self.poi[i]
            back = 2 * m(self.start, i)
            if (self.has_topic and not self.on_topic(p)) or not self.in_area(p) or back + p["visit_min"] > whole:
                continue
            around = sorted((self.value[j] * (1 - m(i, j) / reach) for j in pool if j != i and m(i, j) < reach), reverse=True)
            score = self.value[i] + 0.6 * sum(around[:STOPS_PER_DAY * self.n_days - 1])
            score -= PER_DRIVE_MIN * back + 0.3 * max(0, back - 0.5 * whole)
            ranked.append((-score, i))
        out: list[str] = []
        for _, i in sorted(ranked):
            if all(m(i, j) > 40 for j in out):
                out.append(i)
        return out[:count]

    def routes(self, count: int = ROUTES) -> list[tuple[float, list[Day]]]:
        """Up to ``count`` trips, each kept clear of the areas of the ones before it. Inside a
        fixed county there may be only one area, so there it is enough to share no stop."""
        apart = 15 if self.half else 35 if self.n_days == 1 else 50
        out: list[tuple[float, list[Day]]] = []
        taken: list[str] = []
        for _ in range(count):
            for gap in (apart, 0) if self.area else (apart, apart // 2):
                pool = [i for i in self.open if all(i != j and self.roads.minutes(j, i) > gap for j in taken)]
                built = [b for s in self.seeds(pool, 4 if self.n_days <= 3 else 3) if (b := self.build(s, pool))]
                if out:  # an alternative has to be worth the drive
                    built = [b for b in built if b[0] > 0]
                if built:
                    break
            else:
                break
            best = self.refine(*max(built, key=lambda b: b[0]))
            out.append(best)
            taken += [i for d in best[1] for i in d.stops]
        return sorted(out, key=lambda b: -b[0])


# ---- the answer


def plan(view: State | None, *, days: float | None = None, start: str | None = None, text: str | None = None,
         categories: list[str] | None = None, county: str | None = None, month: int | None = None, include_seen: bool = False,
         max_drive_h: float | None = None, avoid: list[str] | None = None, most: int = ROUTES) -> dict[str, Any]:
    """Up to ``most`` trips for this request. A field given explicitly wins over the text."""
    if view is None:
        return _nothing(Request(), "No guide covers the area where this car drives.")
    guide = view.guide
    if start is not None and start not in guide.hub:
        raise UnknownId("unknown start")
    if county is not None and county not in guide.county:
        raise UnknownId("unknown county")
    if any(i not in guide.poi for i in avoid or ()):
        raise UnknownId("unknown place in avoid")

    home = view.start["id"] if view.start else None
    req = understand(text, guide, start or home)
    origin = start or req.origin or home
    if origin is None:
        return _nothing(req, "Choose a town to start from: no home place is known yet.")
    if origin not in guide.roads.index:
        return _nothing(req, f"The guide has no roads from {guide.hub[origin]['name']}. Choose another start.")

    options = {"start": origin, "month": month or date.today().month, "categories": list(dict.fromkeys(categories or req.categories)),
               "area": [county] if county else req.area, "include_seen": include_seen, "max_drive_h": max_drive_h, "avoid": avoid or []}
    length = days or req.days or DEFAULT_DAYS
    planner = Planner(view, req, days=length, **options)
    found = planner.routes(most)
    if not found:
        return _nothing(req, _why_nothing(planner, view, req, length, options))
    general = _general_warnings(planner, req, text, days)
    return {"understood": req.as_json(), "routes": [_route(planner, trip, general) for _, trip in found], "message": None}


def _nothing(req: Request, message: str) -> dict[str, Any]:
    return {"understood": req.as_json(), "routes": [], "message": message}


def _why_nothing(planner: Planner, view: State, req: Request, length: float, options: dict[str, Any]) -> str:
    """Say what stands in the way, checking a longer trip before advising one."""
    if planner.too_cold:
        return (f"Too cold for a tent in {_month(planner.month)}: campsites are suggested from {_months(TENT_MONTHS)}."
                " Choose another month in More options, or take “Campsites nearby” off.")
    def asked(pois: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        return [p for p in pois if planner.in_area(p) and (not planner.has_topic or planner.on_topic(p))]

    what = _join([CATEGORIES[c].lower() for c in planner.categories]) or "places"
    where = f" in {_join([view.guide.county[c].name for c in planner.area[:3]])}" if planner.area else ""
    if asked(planner.poi[i] for i in planner.open):
        if options["max_drive_h"] and Planner(view, req, days=length, **{**options, "max_drive_h": None}).routes(1):
            return f"No {what}{where} within {options['max_drive_h']:g} h of driving a day. Raise the driving limit."
        for more in DAYS:
            if more > length and Planner(view, req, days=more, **options).routes(1):
                return (f"Not enough time for {what}{where} from {view.guide.hub[planner.start]['name']} in {_days(length)}."
                        f" Try {_days(more)}, or a closer start.")
        return f"No {what}{where} can be reached from {view.guide.hub[planner.start]['name']} in up to a week."
    closed = asked(planner.off_season)
    if closed:
        months = sorted({m for p in closed for m in p["months"]})
        return f"Out of season in {_month(planner.month)}: {what}{where} are best in {_months(months)}. Choose another month."
    if asked(planner.already_seen):
        return f"You have already seen all the {what}{where} in the guide. Include places already seen, or widen the search."
    return f"The guide has no {what}{where} left to suggest. Remove a filter or choose another county."


def _general_warnings(planner: Planner, req: Request, text: str | None, days: float | None) -> list[str]:
    """What the user should know about any of the routes."""
    out = []
    if (text or "").strip() and req.empty:
        out.append(f'Nothing in "{text.strip()[:60]}" matched the guide, so these are general suggestions.')
    if days and req.days and days != req.days:
        out.append(f"The text says {_days(req.days)}, the trip is planned for {_days(days)} as selected.")
    if req.unwanted and (left_out := [c for c in req.unwanted if c not in planner.categories]):
        out.append(f"Left out as asked: {_join([CATEGORIES[c].lower() for c in left_out])}.")
    for i in planner.named[:3]:
        p = planner.poi[i]
        if p in planner.off_season:
            out.append(_closed(planner, p))
        elif p in planner.already_seen:
            out.append(f"{p['name']} is left out because you have already been there. Include places already seen to add it.")
    return out


def _closed(planner: Planner, p: dict[str, Any]) -> str:
    reason = p["closure"].rstrip(".") if p["closure"] else f"best in {_months(p['months'])}"
    return f"{p['name']} is left out in {_month(planner.month)}: {reason[0].lower() + reason[1:]}."


def _route_warnings(planner: Planner, days: list[Day]) -> list[str]:
    out = []
    stops = [planner.poi[i] for d in days for i in d.stops]
    if len(days) < planner.n_days:
        out.append(f"Enough for {_days(len(days))}, not {_days(planner.n_days)}: there is little else to see nearby.")
    for n, d in enumerate(days, 1):
        drive, visit = planner.drive_min(d), planner.visit_min(d.stops)
        if not d.stops:
            out.append(f"Day {n} is only driving, {_hours(drive)}.")
        elif drive > max(2 * visit, 240):
            out.append(f"Day {n} has {_hours(drive)} of driving for {_hours(visit)} of visits.")
    here = {p["id"] for p in stops}
    missing = [name for name, ids in planner.req.asked if here.isdisjoint(ids) and not set(planner.open).isdisjoint(ids)]
    if missing:
        out.append(f"{_join(missing)} {'is' if len(missing) == 1 else 'are'} not on this route.")
    absent = [c for c in planner.categories if not any(c in p["categories"] for p in stops)]
    if absent:
        out.append(f"Nothing for {_join([CATEGORIES[c].lower() for c in absent])} on this route.")
    close = [p for p in planner.off_season if p["id"] not in planner.named and planner.in_area(p)
             and (p["must"] == 3 or (planner.has_topic and planner.on_topic(p)))
             and any(planner.roads.minutes(s["id"], p["id"]) <= 45 for s in stops)]
    out += [_closed(planner, p) for p in sorted(close, key=lambda p: (-p["must"], p["id"]))[:2]]
    return out


def _route(planner: Planner, days: list[Day], general: list[str]) -> dict[str, Any]:
    guide, status = planner.view.guide, planner.view.county_status
    stops = [planner.poi[i] for d in days for i in d.stops]
    by_worth = planner.by_worth(stops)
    counties = list(dict.fromkeys(p["county"] for p in stops))
    top = by_worth[0]
    worth = {c: sum(planner.value[p["id"]] for p in stops if p["county"] == c) for c in counties}
    main = sorted(sorted(counties, key=lambda c: (c != top["county"], -worth[c], c))[:2], key=counties.index)
    new = [guide.county[c].name for c in counties if status[c] == "new"]
    out_days = [_day(planner, n, d, last=n == len(days)) for n, d in enumerate(days, 1)]
    drive = sum(d["drive_min"] for d in out_days)
    return {
        "id": f"{top['id']}-{len(days)}d{'-half' if planner.half else ''}",
        "title": f"{_join([guide.county[c].name for c in main])}, with {top['name']}",
        "why": _why(planner, by_worth, counties, new, drive / len(days)),
        "new_counties": new,
        "total_km": sum(d["km"] for d in out_days),
        "total_drive_min": drive,
        "total_visit_min": sum(d["visit_min"] for d in out_days),
        "days": out_days,
        "warnings": general + _route_warnings(planner, days),
    }


def _why(planner: Planner, by_worth: list[dict[str, Any]], counties: list[str], new: list[str], drive_a_day: float) -> str:
    guide, status = planner.view.guide, planner.view.county_status
    crossed = [guide.county[c].name for c in counties if status[c] == "crossed"]
    new_first = [n for n in dict.fromkeys(guide.county[p["county"]].name for p in by_worth) if n in new]
    if new:
        lead = "Your first time in " + (_join(new) if len(new) <= 4 else f"{len(new)} counties, among them {_join(new_first[:3])}")
    elif crossed:
        lead = f"A first stop in {_join(crossed)}, where you have only driven through"
    else:
        lead = f"More to see in {_join([guide.county[c].name for c in counties])}, which you already know"
    names = [p["name"] for p in by_worth]
    more = f" and {len(names) - 2} more {'stop' if len(names) == 3 else 'stops'}" if len(names) > 2 else ""
    listed = ", ".join(names[:2]) + more if more else " and ".join(names)
    per_day = "" if planner.n_days == 1 else " a day"
    return f"{lead}: {listed}, with about {_hours(drive_a_day)} of driving{per_day}."


def _day(planner: Planner, number: int, d: Day, *, last: bool) -> dict[str, Any]:
    roads, where = planner.roads, {**planner.view.guide.hub, **planner.poi}
    clock, legs, stops = 0, [], []
    for a, b in itertools.pairwise((d.start, *d.stops, d.end)):
        line = roads.line(a, b) or [[where[a]["lon"], where[a]["lat"]], [where[b]["lon"], where[b]["lat"]]]
        legs.append({"from_id": a, "to_id": b, "km": roads.km(a, b), "min": roads.minutes(a, b), "line": line})
        clock += roads.minutes(a, b)
        if len(stops) < len(d.stops):
            stops.append({"order": len(stops) + 1, "poi": planner.poi[b], "arrive_after_min": clock})
            clock += planner.poi[b]["visit_min"]
    return {
        "day": number,
        "from": {k: where[d.start][k] for k in ("id", "name", "lat", "lon")},
        "to": {k: where[d.end][k] for k in ("id", "name", "lat", "lon")},
        "overnight": None if last else where[d.end]["name"],
        "camps": [] if last or planner.month not in TENT_MONTHS else _camps(planner, [where[i] for i in (*d.stops[-1:], d.end)]),
        "drive_min": planner.drive_min(d), "visit_min": planner.visit_min(d.stops), "km": sum(leg["km"] for leg in legs),
        "legs": legs, "stops": stops, "gmaps_url": _maps_url([where[i] for i in d.stops] or [where[d.end]]),
    }


def _camps(planner: Planner, places: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Campsites for the night, near the last stop of the day or near the town where it ends."""
    best: dict[tuple[str, float], dict[str, Any]] = {}
    for c in sorted((c for p in places for c in planner.view.guide.camps_near(p, CAMP_NIGHT_KM)), key=lambda c: (c["km"], c["name"])):
        best.setdefault((c["name"], c["lat"]), c)
    return list(best.values())[:3]


def _maps_url(points: list[dict[str, Any]]) -> str:
    """Directions through the day's stops, ending at the last one. No origin: the phone uses its
    own position, and nothing about the driver is in the link."""
    *via, end = [f"{p['lat']:.5f},{p['lon']:.5f}" for p in points]
    query = {"api": 1, "destination": end, **({"waypoints": "|".join(via)} if via else {})}
    return "https://www.google.com/maps/dir/?" + urlencode(query)


# ---- wording

MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}" if names else ""


def _month(m: int) -> str:
    return MONTHS[m - 1]


def _months(months: Iterable[int]) -> str:
    """[5, 6, 7, 11] as "May to July and November", joining December to January."""
    have = sorted(set(months))
    if len(have) == 12:
        return "any month"
    runs = []
    for m in have:
        if (m - 2) % 12 + 1 not in have:
            end = m
            while end % 12 + 1 in have:
                end = end % 12 + 1
            runs.append(_month(m) if end == m else f"{_month(m)} to {_month(end)}")
    return _join(runs)


def _days(n: float) -> str:
    return "half a day" if n < 1 else "1 day" if n == 1 else f"{n:g} days"


def _hours(minutes: float) -> str:
    h, m = divmod(round(minutes / 5) * 5, 60)
    return f"{h} h {m:02d}" if h and m else f"{h} h" if h else f"{m} min"

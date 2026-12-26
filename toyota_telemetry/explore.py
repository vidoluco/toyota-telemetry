"""Where in the country the car has been, and what is still there to see.

A guide is three files in ``guides/``: ``ro.json`` (hubs and places worth a stop),
``ro_counties.geojson`` and ``ro_roads.json`` (driving times between all of them, computed
once from public coordinates). Nothing here needs the network. The guide in use is the one
whose counties hold the owner's trips, so a driver elsewhere simply gets no guide.

What the trips say is a guess, so a mark made by hand always wins over it. Marks live in
``explore_marks``, apart from the trip tables, and survive a reload.
"""

from __future__ import annotations

import heapq
import itertools
import json
import math
import os
import sqlite3
import threading
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from functools import cached_property
from pathlib import Path
from typing import Any

from toyota_telemetry import places
from toyota_telemetry.derive import haversine_m

GUIDES_DIR = Path(os.environ.get("TOYOTA_TELEMETRY_GUIDES") or Path(__file__).parent / "guides")

STOPPED_M = 1500.0  # a trip ended this close to a place: you were there
PASSED_M = 3000.0  # a route came this close: you drove past it
CELL_DEG = 0.045  # explored grid, about 5 km
CROSSED_MIN_SPOTS = 3  # distinct 500 m squares inside a county, so clipping a corner does not count
BORDER_SLACK_M = 1500.0  # county outlines are simplified, so a stop on the coast can fall just outside

# Cold GPS: the first points of a trip can be a false tangle, kilometres from the car, that
# ends in one long jump to the real position. Real driving also has gaps of about a
# kilometre, but not this long this early.
JUMP_M = 1500.0
JUMP_WITHIN_M = 8000.0

M_PER_DEG = 111_195.0
UNREACHABLE = 10**6
HOME_NAMES = {"home", "casa", "acasa", "acasă"}

CATEGORIES = {
    "castle": "Castles", "fortress": "Fortresses", "church": "Churches", "town": "Towns", "village": "Villages",
    "museum": "Museums", "nature": "Nature", "water": "Lakes and rivers", "cave": "Caves", "hike": "Hikes",
    "drive": "Scenic drives", "beach": "Beaches", "mine": "Mines", "food": "Food and wine", "spa": "Spas",
    "history": "History", "quirky": "Quirky", "story": "Great stories", "view": "Viewpoints",
    "tent": "Campsites nearby", "curve": "Twisty roads",
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS explore_marks (
  country TEXT, kind TEXT, id TEXT, seen INTEGER, ts TEXT, PRIMARY KEY (country, kind, id));
CREATE TABLE IF NOT EXISTS explore_home (
  one INTEGER PRIMARY KEY CHECK (one = 1), country TEXT NOT NULL, hub TEXT NOT NULL);
"""

TENT_MONTHS = (5, 6, 7, 8, 9)  # nights are too cold for an ordinary tent in the others
CAMP_KM = 15  # a place this close to a campsite counts as "Campsites nearby"
CAMP_NIGHT_KM = 30  # how far from the night's town a campsite may be

Ring = list[tuple[float, float]]  # lon, lat


def ensure_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)


# ---- the guide


class Roads:
    """Driving times between every hub and place, and the road drawn between near neighbours."""

    def __init__(self, data: dict[str, Any]) -> None:
        self.index: dict[str, int] = {n: i for i, n in enumerate(data["nodes"])}
        # by id, because the planner asks hundreds of thousands of times
        self.time = {a: {b: UNREACHABLE if v is None else v for b, v in zip(data["nodes"], row, strict=True)}
                     for a, row in zip(data["nodes"], data["minutes"], strict=True)}
        self._km = data["km"]
        self._edges: dict[str, str] = data["edges"]
        self._next: dict[str, list[tuple[str, int, str, bool]]] = defaultdict(list)
        self._lines: dict[tuple[str, str], list[list[float]] | None] = {}
        for key in sorted(self._edges):
            a, _, b = key.partition("|")
            if a in self.index and b in self.index:
                self._next[a].append((b, self.minutes(a, b), key, False))
                self._next[b].append((a, self.minutes(b, a), key, True))

    def minutes(self, a: str, b: str) -> int:
        return self.time[a][b]

    def km(self, a: str, b: str) -> int:
        return self._km[self.index[a]][self.index[b]] or 0

    def line(self, a: str, b: str) -> list[list[float]] | None:
        """The road from a to b as [lon, lat] points, or None when no edges connect them."""
        if (a, b) not in self._lines:
            self._lines[a, b] = self._trace(a, b)
        return self._lines[a, b]

    def _trace(self, a: str, b: str) -> list[list[float]] | None:
        steps = self._shortest(a, b)
        if not steps:
            return None
        out: list[list[float]] = []
        for key, backwards in steps:
            pts = [[lon, lat] for lat, lon in decode_polyline(self._edges[key])]
            if backwards:
                pts.reverse()
            out += pts[1:] if out and pts and out[-1] == pts[0] else pts
        return out

    def _shortest(self, a: str, b: str) -> list[tuple[str, bool]]:
        """Edges of the quickest way from a to b (Dijkstra). A direct edge is used as it is."""
        for key, backwards in ((f"{a}|{b}", False), (f"{b}|{a}", True)):
            if key in self._edges:
                return [(key, backwards)]
        best = {a: 0}
        came: dict[str, tuple[str, str, bool]] = {}
        queue = [(0, a)]
        while queue:
            d, n = heapq.heappop(queue)
            if n == b:
                break
            if d > best[n]:
                continue
            for m, w, key, backwards in self._next.get(n, ()):
                if d + w < best.get(m, UNREACHABLE):
                    best[m] = d + w
                    came[m] = (n, key, backwards)
                    heapq.heappush(queue, (d + w, m))
        steps = []
        n = b
        while n in came:
            n, key, backwards = came[n]
            steps.append((key, backwards))
        return steps[::-1]


def decode_polyline(text: str) -> list[tuple[float, float]]:
    """Google encoded polyline, precision 5, to (lat, lon) points."""
    out: list[tuple[float, float]] = []
    values = [0, 0]
    axis = shift = acc = 0
    for ch in text:
        b = ord(ch) - 63
        acc |= (b & 31) << shift
        shift += 5
        if b < 32:
            values[axis] += ~(acc >> 1) if acc & 1 else acc >> 1
            acc = shift = 0
            axis ^= 1
            if axis == 0:
                out.append((values[0] / 1e5, values[1] / 1e5))
    return out


@dataclass
class County:
    code: str
    name: str
    polygons: list[list[Ring]]  # each polygon is its outline, then its holes
    geometry: dict[str, Any]

    @cached_property
    def bbox(self) -> tuple[float, float, float, float]:
        pts = [p for poly in self.polygons for p in poly[0]]
        return min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)

    def contains(self, lat: float, lon: float) -> bool:
        x0, y0, x1, y1 = self.bbox
        if not (x0 <= lon <= x1 and y0 <= lat <= y1):
            return False
        # even-odd over every ring, so a hole takes its area back out
        return sum(_inside(lon, lat, ring) for poly in self.polygons for ring in poly) % 2 == 1

    def distance_m(self, lat: float, lon: float) -> float:
        k = math.cos(math.radians(lat))
        return min(_segment_deg((a[0] - lon) * k, a[1] - lat, (b[0] - lon) * k, b[1] - lat)
                   for poly in self.polygons for ring in poly for a, b in itertools.pairwise(ring)) * M_PER_DEG


def _inside(x: float, y: float, ring: Ring) -> bool:
    hit = False
    for (ax, ay), (bx, by) in itertools.pairwise(ring):
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
    return hit


def _segment_deg(ax: float, ay: float, bx: float, by: float) -> float:
    """Distance from the origin to the segment a-b."""
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    t = max(0.0, min(1.0, -(ax * dx + ay * dy) / n)) if n else 0.0
    return math.hypot(ax + t * dx, ay + t * dy)


@dataclass
class Guide:
    code: str
    name: str
    hubs: list[dict[str, Any]]
    pois: list[dict[str, Any]]
    counties: list[County]
    roads: Roads
    camps: list[dict[str, Any]] = field(default_factory=list)
    hub: dict[str, dict[str, Any]] = field(init=False)
    poi: dict[str, dict[str, Any]] = field(init=False)
    county: dict[str, County] = field(init=False)

    def __post_init__(self) -> None:
        self.hub = {h["id"]: h for h in self.hubs}
        for i, p in enumerate(self.pois):
            if near := self.camps_near(p, CAMP_KM):
                self.pois[i] = {**p, "categories": [*p["categories"], "tent"], "camps": near}
        self.poi = {p["id"]: p for p in self.pois}
        self.county = {c.code: c for c in self.counties}

    def camps_near(self, place: dict[str, Any], km: float, most: int = 3) -> list[dict[str, Any]]:
        """The nearest campsites, with the distance as the crow flies and what it is measured from."""
        found = [{**c, "km": round(haversine_m(place["lat"], place["lon"], c["lat"], c["lon"]) / 1000, 1), "near": place["name"]} for c in self.camps]
        return sorted((c for c in found if c["km"] <= km), key=lambda c: (c["km"], c["name"]))[:most]

    def county_at(self, lat: float, lon: float) -> str | None:
        """Smallest box first: a city county drawn inside another one must win over it."""
        return next((c.code for c in self._by_size if c.contains(lat, lon)), None)

    def county_of_stop(self, lat: float, lon: float) -> str | None:
        """As ``county_at``, but forgiving about the simplified outline."""
        code = self.county_at(lat, lon)
        if code:
            return code
        slack = BORDER_SLACK_M / M_PER_DEG * 2
        near = [(c.distance_m(lat, lon), c.code) for c in self.counties
                if c.bbox[0] - slack <= lon <= c.bbox[2] + slack and c.bbox[1] - slack <= lat <= c.bbox[3] + slack]
        return min(near)[1] if near and min(near)[0] <= BORDER_SLACK_M else None

    @cached_property
    def _by_size(self) -> list[County]:
        return sorted(self.counties, key=lambda c: ((c.bbox[2] - c.bbox[0]) * (c.bbox[3] - c.bbox[1]), c.code))

    @cached_property
    def lon_step(self) -> float:
        """Cell width in degrees that makes cells roughly square at this latitude."""
        mid = sum(c.bbox[1] + c.bbox[3] for c in self.counties) / (2 * len(self.counties))
        return CELL_DEG / math.cos(math.radians(mid))

    def cell(self, lat: float, lon: float) -> tuple[int, int]:
        return math.floor(lat / CELL_DEG), math.floor(lon / self.lon_step)

    @cached_property
    def cells(self) -> dict[tuple[int, int], str]:
        """County of every grid cell in the country, by cell centre."""
        x0, y0 = min(c.bbox[0] for c in self.counties), min(c.bbox[1] for c in self.counties)
        x1, y1 = max(c.bbox[2] for c in self.counties), max(c.bbox[3] for c in self.counties)
        (i0, j0), (i1, j1) = self.cell(y0, x0), self.cell(y1, x1)
        out = {}
        for i, j in itertools.product(range(i0, i1 + 1), range(j0, j1 + 1)):
            code = self.county_at((i + 0.5) * CELL_DEG, (j + 0.5) * self.lon_step)
            if code:
                out[i, j] = code
        return out


_lock = threading.Lock()  # guards both caches: handlers run in threads
_guides: dict[tuple[Any, ...], list[Guide]] = {}
_coverage: dict[tuple[Any, ...], Coverage] = {}


def _stamp(directory: Path) -> tuple[Any, ...]:
    files = sorted(directory.glob("*json")) if directory.is_dir() else []
    return (str(directory), *((f.name, f.stat().st_mtime_ns, f.stat().st_size) for f in files))


def load_guides(directory: Path | None = None) -> list[Guide]:
    """Every complete guide in the directory. One with a missing or unreadable file is skipped:
    the page then says there is no guide, which is true, instead of failing."""
    directory = directory or GUIDES_DIR
    stamp = _stamp(directory)
    if stamp not in _guides:
        _guides.clear()
        _guides[stamp] = [g for f in sorted(directory.glob("[a-z][a-z].json")) if (g := _read_guide(f))]
    return _guides[stamp]


def _read_guide(path: Path) -> Guide | None:
    try:
        main = json.loads(path.read_text(encoding="utf-8"))
        shapes = json.loads(path.with_name(f"{path.stem}_counties.geojson").read_text(encoding="utf-8"))
        roads = json.loads(path.with_name(f"{path.stem}_roads.json").read_text(encoding="utf-8"))
        counties = [_county(f) for f in shapes["features"]]
        return Guide(main["country"], main["name"], main["hubs"], main["pois"], counties, Roads(roads), _read_camps(path))
    except (OSError, ValueError, KeyError, TypeError, IndexError):
        return None


def _read_camps(path: Path) -> list[dict[str, Any]]:
    """Campsites are an extra: a guide without them still works."""
    try:
        camps = json.loads(path.with_name(f"{path.stem}_camps.json").read_text(encoding="utf-8"))["camps"]
        return [{"name": c["name"], "lat": float(c["lat"]), "lon": float(c["lon"]), "website": c.get("website")} for c in camps]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _county(feature: dict[str, Any]) -> County:
    g = feature["geometry"]
    polygons = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
    return County(feature["properties"]["code"], feature["properties"]["name"],
                  [[[(p[0], p[1]) for p in ring] for ring in poly] for poly in polygons], g)


# ---- what the trips say


@dataclass
class Coverage:
    """Everything that depends on trips and guide only, so it can be kept between requests."""

    guide: Guide | None
    history_since: str | None = None
    counties_stopped: set[str] = field(default_factory=set)
    counties_crossed: set[str] = field(default_factory=set)
    pois_stopped: set[str] = field(default_factory=set)
    pois_passed: set[str] = field(default_factory=set)
    cells: set[tuple[int, int]] = field(default_factory=set)


def coverage(conn: sqlite3.Connection) -> Coverage:
    """Coverage for this database, computed again only when trips or guide files change. The
    point total is in the key because a sync can fill in the route of a trip already stored."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    trips = tuple(conn.execute("SELECT COUNT(*), MIN(start_ts), MAX(start_ts), SUM(n_points), SUM(length_m) FROM trips").fetchone())
    home = chosen_home(conn)
    key = (path, trips, _stamp(GUIDES_DIR), home and home[0].code)
    with _lock:
        if key not in _coverage:
            if len(_coverage) >= 4:
                _coverage.clear()
            _coverage[key] = _compute(conn, load_guides(), home[0] if home else None)
        return _coverage[key]


def _compute(conn: sqlite3.Connection, guides: list[Guide], chosen: Guide | None = None) -> Coverage:
    """``chosen`` is the guide of the town the driver says they live in: it wins over the trips."""
    ends = [(r["end_lat"], r["end_lon"]) for r in
            conn.execute("SELECT end_lat, end_lon FROM trips WHERE end_lat IS NOT NULL AND end_lon IS NOT NULL")]
    if chosen:
        guide, counties = chosen, {c for lat, lon in ends if (c := chosen.county_of_stop(lat, lon))}
    else:
        guide, counties = _pick_guide(guides, ends)
    if guide is None:
        return Coverage(None)
    first = conn.execute("SELECT MIN(start_ts) FROM trips").fetchone()[0]
    out = Coverage(guide, history_since=datetime.fromisoformat(first).astimezone().date().isoformat() if first else None, counties_stopped=counties)

    spots: dict[tuple[int, int], tuple[float, float]] = {}  # one real point per 100 m or so
    for route in _routes(conn):
        for lat, lon in trusted_points(route):
            spots.setdefault((int(lat * 1000), int(lon * 700)), (lat, lon))
    seen_in: dict[str, int] = defaultdict(int)
    county_of: dict[tuple[int, int], str | None] = {}
    for lat, lon in spots.values():
        square = (int(lat * 200), int(lon * 140))
        if square not in county_of:
            county_of[square] = code = guide.county_at(lat, lon)
            if code:
                seen_in[code] += 1
        if county_of[square]:
            out.cells.add(guide.cell(lat, lon))
    out.counties_crossed = {c for c, n in seen_in.items() if n >= CROSSED_MIN_SPOTS}
    out.pois_stopped = _near(guide, ends, STOPPED_M)
    out.pois_passed = _near(guide, spots.values(), PASSED_M)
    return out


def _pick_guide(guides: list[Guide], ends: list[tuple[float, float]]) -> tuple[Guide | None, set[str]]:
    """The guide holding most of the places the trips ended at, if that is at least half of
    them: a holiday abroad does not make that country the owner's."""
    best: tuple[int, Guide | None, set[str]] = (0, None, set())
    for g in guides:
        codes = [c for lat, lon in ends if (c := g.county_of_stop(lat, lon))]
        if len(codes) > best[0] and len(codes) * 2 >= len(ends):
            best = (len(codes), g, set(codes))
    return best[1], best[2]


def _routes(conn: sqlite3.Connection) -> Iterator[list[tuple[float, float]]]:
    rows = conn.execute("SELECT trip_id, lat, lon FROM route_points WHERE lat IS NOT NULL AND lon IS NOT NULL ORDER BY trip_id, idx")
    for _, group in itertools.groupby(rows, key=lambda r: r[0]):
        yield [(r[1], r[2]) for r in group]


def trusted_points(route: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """The points of a route that were really driven.

    Everything before the last early jump is a cold-start tangle and goes. Later, a point with
    a big gap on both sides has nothing to back it up. Gaps are never filled in: nobody knows
    which road was taken across one.
    """
    if len(route) < 2:
        return []
    k = math.cos(math.radians(route[0][0]))
    gaps = [math.hypot(b[0] - a[0], (b[1] - a[1]) * k) * M_PER_DEG for a, b in itertools.pairwise(route)]
    start, driven = 0, 0.0
    for i, gap in enumerate(gaps):
        if driven > JUMP_WITHIN_M:
            break
        if gap >= JUMP_M:
            start = i + 1
        else:
            driven += gap
    solid = [False, *(g < JUMP_M for g in gaps[start:]), False]
    return [p for i, p in enumerate(route[start:]) if solid[i] or solid[i + 1]]


def _near(guide: Guide, points: Iterable[tuple[float, float]], radius_m: float) -> set[str]:
    """Ids of the places within ``radius_m`` of any point. Points are looked up by grid cell,
    whose side is longer than any radius used here."""
    by_cell: dict[tuple[int, int], list[tuple[float, float]]] = defaultdict(list)
    for lat, lon in points:
        by_cell[guide.cell(lat, lon)].append((lat, lon))
    out = set()
    for p in guide.pois:
        i, j = guide.cell(p["lat"], p["lon"])
        around = itertools.chain.from_iterable(by_cell.get((i + di, j + dj), ()) for di in (-1, 0, 1) for dj in (-1, 0, 1))
        if any(haversine_m(lat, lon, p["lat"], p["lon"]) <= radius_m for lat, lon in around):
            out.add(p["id"])
    return out


# ---- marks made by hand


def _marks(conn: sqlite3.Connection, guide: Guide, kind: str) -> dict[str, bool]:
    ensure_schema(conn)
    return {r["id"]: bool(r["seen"]) for r in
            conn.execute("SELECT id, seen FROM explore_marks WHERE country = ? AND kind = ?", (guide.code, kind))}


def _set_mark(conn: sqlite3.Connection, guide: Guide, kind: str, id_: str, seen: bool | None) -> None:
    ensure_schema(conn)
    if seen is None:
        conn.execute("DELETE FROM explore_marks WHERE country = ? AND kind = ? AND id = ?", (guide.code, kind, id_))
    else:
        conn.execute("INSERT OR REPLACE INTO explore_marks VALUES (?,?,?,?,?)",
                     (guide.code, kind, id_, int(seen), datetime.now().astimezone().isoformat()))
    conn.commit()


def mark_poi(conn: sqlite3.Connection, poi_id: str, seen: bool | None) -> dict[str, Any] | None:
    """Mark a place seen or not seen, or clear the mark. Returns it with its status, None if unknown."""
    guide = coverage(conn).guide
    if guide is None or poi_id not in guide.poi:
        return None
    _set_mark(conn, guide, "poi", poi_id, seen)
    view = state(conn)
    return next(p for p in view.pois if p["id"] == poi_id) if view else None


def mark_again(conn: sqlite3.Connection, poi_id: str, again: bool) -> dict[str, Any] | None:
    """Keep suggesting a place although it was seen: worth going back, say with somebody who was not there."""
    guide = coverage(conn).guide
    if guide is None or poi_id not in guide.poi:
        return None
    _set_mark(conn, guide, "again", poi_id, True if again else None)
    view = state(conn)
    return next(p for p in view.pois if p["id"] == poi_id) if view else None


def mark_county(conn: sqlite3.Connection, code: str, seen: bool | None) -> dict[str, Any] | None:
    guide = coverage(conn).guide
    if guide is None or code not in guide.county:
        return None
    _set_mark(conn, guide, "county", code, seen)
    view = state(conn)
    return {"code": code, "status": view.county_status[code], "marked": code in view.counties_marked} if view else None


# ---- trips and marks together


@dataclass
class State:
    """The guide as this driver sees it now. ``pois`` are copies carrying ``status`` and ``marked``."""

    guide: Guide
    coverage: Coverage
    pois: list[dict[str, Any]]
    county_status: dict[str, str]
    counties_marked: set[str]
    start: dict[str, Any] | None


def state(conn: sqlite3.Connection) -> State | None:
    """None when no guide covers the trips. Marks and Home are read every time, never cached."""
    cov = coverage(conn)
    guide = cov.guide
    if guide is None:
        return None
    marks = _marks(conn, guide, "poi")
    again = _marks(conn, guide, "again")
    marked = {c for c, seen in _marks(conn, guide, "county").items() if seen}
    status = {c.code: "stopped" if c.code in marked or c.code in cov.counties_stopped
              else "crossed" if c.code in cov.counties_crossed else "new" for c in guide.counties}
    pois = [{**p, "status": _poi_status(p, cov, marks.get(p["id"]), p["county"] in marked), "marked": marks.get(p["id"]),
             "again": p["id"] in again}
            for p in guide.pois]
    return State(guide, cov, pois, status, marked, _start_hub(conn, guide))


def _poi_status(p: dict[str, Any], cov: Coverage, mark: bool | None, county_marked: bool) -> str:
    if mark or (mark is None and county_marked):
        return "seen"
    if mark is None and p["id"] in cov.pois_stopped:
        return "stopped"
    return "passed" if p["id"] in cov.pois_passed or p["id"] in cov.pois_stopped else "new"


def chosen_home(conn: sqlite3.Connection) -> tuple[Guide, dict[str, Any]] | None:
    """The guide and town picked by hand as home. A town no longer in any guide counts as no choice."""
    ensure_schema(conn)
    row = conn.execute("SELECT country, hub FROM explore_home").fetchone()
    guide = next((g for g in load_guides() if row and g.code == row["country"]), None)
    hub = guide.hub.get(row["hub"]) if guide else None
    return (guide, hub) if guide and hub else None


def set_home(conn: sqlite3.Connection, hub_id: str | None) -> bool:
    """Remember where the driver lives; None goes back to guessing it from the trips. False when unknown."""
    ensure_schema(conn)
    if hub_id is None:
        conn.execute("DELETE FROM explore_home")
    else:
        guide = next((g for g in load_guides() if hub_id in g.hub), None)
        if guide is None:
            return False
        conn.execute("INSERT OR REPLACE INTO explore_home VALUES (1, ?, ?)", (guide.code, hub_id))
    conn.commit()
    return True


def home_choices() -> list[dict[str, str]]:
    return [{"id": h["id"], "name": h["name"], "country": g.name} for g in load_guides() for h in sorted(g.hubs, key=lambda h: h["name"])]


def _start_hub(conn: sqlite3.Connection, guide: Guide) -> dict[str, Any] | None:
    """The town chosen by hand, or else the hub nearest Home. Home itself never leaves this function."""
    chosen = chosen_home(conn)
    if chosen and chosen[0].code == guide.code:
        return chosen[1]
    places.ensure_schema(conn)
    rows = conn.execute("SELECT lat, lon, name, auto_name FROM places ORDER BY visits DESC, id").fetchall()
    home = next((r for r in rows if (r["name"] or "").strip().lower() in HOME_NAMES), None) \
        or next((r for r in rows if r["auto_name"] == "Home"), None)
    if home is None or not guide.hubs:
        return None
    return min(guide.hubs, key=lambda h: (haversine_m(home["lat"], home["lon"], h["lat"], h["lon"]), h["id"]))


def is_seen(p: dict[str, Any]) -> bool:
    return p["status"] in ("seen", "stopped")


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """The whole Explore page: coverage figures, county map, explored cells and places."""
    view = state(conn)
    if view is None:
        return {"available": False, "country": None, "history_since": None, "start": None, "hubs": [], "categories": [],
                "home_choices": home_choices(),
                "coverage": {"counties_total": 0, "counties_stopped": 0, "counties_crossed": 0, "area_pct": 0.0,
                             "pois_total": 0, "pois_seen": 0},
                "counties": _collection([]), "explored": _collection([]), "pois": []}
    guide, cov = view.guide, view.coverage
    total, driven = _count(guide.cells.values()), _count(guide.cells[c] for c in cov.cells if c in guide.cells)
    listed, seen = _count(p["county"] for p in view.pois), _count(p["county"] for p in view.pois if is_seen(p))
    per_category = _count(c for p in view.pois for c in p["categories"])
    statuses = list(view.county_status.values())
    return {
        "available": True,
        "country": {"code": guide.code, "name": guide.name},
        "history_since": cov.history_since,
        "start": {"hub_id": view.start["id"], "name": view.start["name"], "chosen": chosen_home(conn) is not None} if view.start else None,
        "home_choices": home_choices(),
        "hubs": [{k: h[k] for k in ("id", "name", "county", "lat", "lon")} for h in guide.hubs],
        "categories": [{"id": c, "label": label, "count": per_category[c]} for c, label in CATEGORIES.items() if per_category.get(c)],
        "coverage": {
            "counties_total": len(statuses), "counties_stopped": statuses.count("stopped"), "counties_crossed": statuses.count("crossed"),
            "area_pct": _pct(sum(driven.values()), sum(total.values())),
            "pois_total": len(view.pois), "pois_seen": sum(seen.values()),
        },
        "counties": _collection([
            {"type": "Feature", "geometry": c.geometry,
             "properties": {"code": c.code, "name": c.name, "status": view.county_status[c.code],
                            "explored_pct": _pct(driven.get(c.code, 0), total.get(c.code, 0)),
                            "pois": listed.get(c.code, 0), "pois_seen": seen.get(c.code, 0),
                            "marked": c.code in view.counties_marked}}
            for c in guide.counties]),
        "explored": _collection([
            {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": rings}, "properties": {}}
            for rings in outline_cells(cov.cells, CELL_DEG, guide.lon_step)]),
        "pois": view.pois,
    }


def _collection(features: list[dict[str, Any]]) -> dict[str, Any]:
    return {"type": "FeatureCollection", "features": features}


def _count(values: Iterable[str]) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for v in values:
        out[v] += 1
    return dict(out)


def _pct(part: int, whole: int) -> float:
    return round(100 * part / whole, 1) if whole else 0.0


def outline_cells(cells: set[tuple[int, int]], lat_step: float, lon_step: float) -> list[list[list[list[float]]]]:
    """Merge touching cells into polygons (outline first, then holes), so that a translucent
    fill shows no seams between neighbours.

    Each cell contributes its four sides counter-clockwise; a side shared by two cells appears
    in both directions and cancels. What is left are the borders, joined end to end.
    """
    out = []
    todo = set(cells)
    while todo:
        first = min(todo)
        todo.remove(first)
        group, queue = {first}, [first]
        while queue:
            i, j = queue.pop()
            for n in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if n in todo:
                    todo.remove(n)
                    group.add(n)
                    queue.append(n)
        rings = sorted(_borders(group), key=_twice_area, reverse=True)
        out.append([[[round(x * lon_step, 5), round(y * lat_step, 5)] for x, y in ring] for ring in rings])
    return out


def _borders(group: set[tuple[int, int]]) -> list[list[tuple[int, int]]]:
    sides: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
    for y, x in sorted(group):
        for (dy, dx), a, b in (((-1, 0), (x, y), (x + 1, y)), ((0, 1), (x + 1, y), (x + 1, y + 1)),
                               ((1, 0), (x + 1, y + 1), (x, y + 1)), ((0, -1), (x, y + 1), (x, y))):
            if (y + dy, x + dx) not in group:
                sides[a].append(b)
    rings = []
    while sides:
        start = min(sides)
        ring, at, heading = [start], start, (1, 0)
        while True:
            options = sides[at]
            left = (at[0] - heading[1], at[1] + heading[0])  # where two cells meet at a corner only, stay on this one
            to = left if left in options else options[0]
            options.remove(to)
            if not options:
                del sides[at]
            step = (to[0] - at[0], to[1] - at[1])
            if step == heading and len(ring) > 1:
                ring[-1] = to
            else:
                ring.append(to)
            at, heading = to, step
            if at == start:
                break
        rings.append(ring)
    return rings


def _twice_area(ring: list[tuple[int, int]]) -> int:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in itertools.pairwise(ring))

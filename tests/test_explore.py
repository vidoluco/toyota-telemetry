"""Coverage, marks and the Explore API, on an invented country drawn far from any real trip.

Six square counties of 0.6 degrees, in two rows, with their south-west corner at (10, 20):

    delta    epsilon  zeta
    alpha    beta     gamma
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from toyota_telemetry import explore, places, store
from toyota_telemetry.api import app
from toyota_telemetry.derive import haversine_m

SIDE = 0.6
NAMES = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]
CORNER = {n.lower(): (10 + SIDE * (i // 3), 20 + SIDE * (i % 3)) for i, n in enumerate(NAMES)}


def at(county: str, dlat: float = 0.3, dlon: float = 0.3) -> tuple[float, float]:
    lat, lon = CORNER[county]
    return lat + dlat, lon + dlon


def poi(id_: str, county: str, dlat: float = 0.3, dlon: float = 0.3, **over) -> dict:
    lat, lon = at(county, dlat, dlon)
    return {"id": id_, "name": id_.replace("-", " ").title(), "name_local": id_.replace("-", " ").title(), "county": county,
            "town": "Nowhere", "lat": lat, "lon": lon, "categories": ["nature"], "story": "A quiet place with little to say.",
            "tip": "Go early.", "visit_min": 60, "months": list(range(1, 13)), "closure": None, "must": 2,
            "wikidata": None, "sources": ["https://example.org"], **over}


def encode(points: list[tuple[float, float]]) -> str:
    """Google polyline encoder, the reverse of the one under test."""
    out, last = "", (0, 0)
    for lat, lon in points:
        now = (round(lat * 1e5), round(lon * 1e5))
        for v in (now[0] - last[0], now[1] - last[1]):
            v = ~(v << 1) if v < 0 else v << 1
            while v >= 32:
                out += chr((32 | (v & 31)) + 63)
                v >>= 5
            out += chr(v + 63)
        last = now
    return out


def roads_for(nodes: list[dict], neighbours: int = 4) -> dict:
    """Straight roads at 60 km/h, 30% longer than the crow flies, drawn between near neighbours."""
    km = [[round(haversine_m(a["lat"], a["lon"], b["lat"], b["lon"]) * 1.3 / 1000) for b in nodes] for a in nodes]
    edges = {}
    for i, row in enumerate(km):
        for j in sorted(range(len(nodes)), key=lambda j: (row[j], j))[:neighbours + 1]:
            a, b = nodes[i], nodes[j]
            if i != j and f"{b['id']}|{a['id']}" not in edges:
                edges[f"{a['id']}|{b['id']}"] = encode([(a["lat"], a["lon"]), (b["lat"], b["lon"])])
    return {"nodes": [n["id"] for n in nodes], "minutes": km, "km": km, "edges": edges}


def write_guide(folder: Path, pois: list[dict], hubs: list[dict] | None = None, shapes: list[dict] | None = None,
                neighbours: int = 4) -> Path:
    folder.mkdir(exist_ok=True)
    if hubs is None:
        hubs = [{"id": f"hub-{n.lower()}", "name": f"{n} City", "county": n.lower(), "lat": at(n.lower())[0], "lon": at(n.lower())[1]}
                for n in NAMES]
    if shapes is None:
        shapes = []
        for n in NAMES:
            y, x = CORNER[n.lower()]
            ring = [[x, y], [x + SIDE, y], [x + SIDE, y + SIDE], [x, y + SIDE], [x, y]]
            shapes.append({"type": "Feature", "properties": {"code": n.lower(), "name": n}, "geometry": {"type": "Polygon", "coordinates": [ring]}})
    (folder / "tl.json").write_text(json.dumps({"country": "TL", "name": "Testland", "hubs": hubs, "pois": pois}))
    (folder / "tl_counties.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": shapes}))
    (folder / "tl_roads.json").write_text(json.dumps(roads_for(hubs + pois, neighbours)))
    return folder


def add_trip(conn: sqlite3.Connection, id_: str, route: list[tuple[float, float]], day: int = 1, start=None, end=None) -> None:
    start, end = start or route[0], end or route[-1]
    ts = datetime(2026, 5, day, 9, 0).astimezone()
    store.load_trip(conn, {
        "id": id_, "category": 0,
        "summary": {"length": 1000, "duration": 1500, "startLat": start[0], "startLon": start[1], "startTs": ts.isoformat(),
                    "endLat": end[0], "endLon": end[1], "endTs": (ts + timedelta(minutes=25)).isoformat()},
        "route": [{"lat": lat, "lon": lon, "mode": 1} for lat, lon in route],
    }, elevation=None)
    conn.commit()


def road(a: tuple[float, float], b: tuple[float, float], step_m: float = 400) -> list[tuple[float, float]]:
    n = max(2, int(haversine_m(*a, *b) / step_m))
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


HOME = at("alpha")
POIS = [
    poi("home-park", "alpha", 0.305, 0.3, categories=["nature", "quirky"]),
    poi("roadside-castle", "beta", 0.32, 0.3, categories=["castle"]),          # 2.2 km north of the road
    poi("far-lake", "beta", 0.5, 0.3, categories=["water"]),
    poi("gamma-mine", "gamma", 0.305, 0.3, categories=["mine"]),
    poi("delta-cave", "delta", 0.3, 0.3, categories=["cave"]),
]


@pytest.fixture
def guides(tmp_path, monkeypatch) -> Path:
    folder = write_guide(tmp_path / "guides", POIS)
    monkeypatch.setattr(explore, "GUIDES_DIR", folder)
    return folder


@pytest.fixture
def conn(tmp_path, monkeypatch, guides) -> sqlite3.Connection:
    """Three errands at home, then a drive from alpha straight through beta to gamma."""
    path = tmp_path / "explore.db"
    monkeypatch.setattr(store, "DB_PATH", path)
    c = store.connect(path)
    for i in range(3):
        add_trip(c, f"errand{i}", road(HOME, (HOME[0] - 0.03, HOME[1])) + road((HOME[0] - 0.03, HOME[1]), HOME), day=i + 1)
    add_trip(c, "east", road(HOME, at("gamma")), day=9)
    places.cluster_places(c)
    return c


@pytest.fixture
def client(conn) -> TestClient:
    return TestClient(app, client=("127.0.0.1", 50000))


def status(conn: sqlite3.Connection) -> dict[str, str]:
    return {p["id"]: p["status"] for p in explore.state(conn).pois}


# ---- coverage


def test_county_and_place_status(conn):
    counties = explore.state(conn).county_status
    assert counties == {"alpha": "stopped", "beta": "crossed", "gamma": "stopped", "delta": "new", "epsilon": "new", "zeta": "new"}
    assert status(conn) == {"home-park": "stopped", "roadside-castle": "passed", "far-lake": "new", "gamma-mine": "stopped", "delta-cave": "new"}


def test_overview_figures(conn):
    o = explore.overview(conn)
    assert o["available"] is True and o["country"] == {"code": "TL", "name": "Testland"}
    assert o["history_since"] == "2026-05-01"
    assert o["start"] == {"hub_id": "hub-alpha", "name": "Alpha City", "chosen": False}
    c = o["coverage"]
    assert (c["counties_total"], c["counties_stopped"], c["counties_crossed"], c["pois_total"], c["pois_seen"]) == (6, 2, 1, 5, 2)
    assert 0 < c["area_pct"] < 15
    pct = {f["properties"]["code"]: f["properties"]["explored_pct"] for f in o["counties"]["features"]}
    assert pct["beta"] > 0 and pct["zeta"] == 0
    assert {"id": "castle", "label": "Castles", "count": 1} in o["categories"]


def test_home_position_never_leaves(conn):
    places.rename_place(conn, 1, "Casa")
    o = explore.overview(conn)
    del o["pois"], o["hubs"]
    assert "casa" not in json.dumps(o).lower()
    assert set(o["start"]) == {"hub_id", "name", "chosen"}


def test_a_place_the_user_calls_home_moves_the_start_at_once(conn):
    gamma = conn.execute("SELECT id FROM places ORDER BY ABS(lon - ?) LIMIT 1", (at("gamma")[1],)).fetchone()[0]
    assert explore.overview(conn)["start"]["hub_id"] == "hub-alpha"
    places.rename_place(conn, gamma, "home")
    assert explore.overview(conn)["start"]["hub_id"] == "hub-gamma"


def test_cold_start_tangle_counts_for_nothing(conn):
    """A false tangle around the delta cave, a 3 km jump back, then a real drive elsewhere."""
    cave = at("delta")
    tangle = [(cave[0] + 0.001 * (i % 3), cave[1] + 0.001 * (i % 2)) for i in range(20)]
    real = road((cave[0] - 0.035, cave[1]), (cave[0] - 0.2, cave[1]))
    before = explore.coverage(conn)
    assert "delta-cave" not in before.pois_passed
    add_trip(conn, "tangle", tangle + real, day=12, start=cave)
    after = explore.coverage(conn)
    assert status(conn)["delta-cave"] == "new"
    assert "delta" in after.counties_stopped  # the real end still counts
    # the same points reached without a jump do count: the filter is about the jump
    add_trip(conn, "visit", road(real[0], cave), day=13)
    assert status(conn)["delta-cave"] == "stopped"


def test_a_false_start_point_is_not_a_stop(conn):
    add_trip(conn, "false-start", road((at("beta", 0.45)[0], at("beta")[1]), at("beta", 0.40)), day=14, start=at("beta", 0.5))
    assert status(conn)["far-lake"] != "stopped"


def test_gaps_are_not_filled_in(conn):
    west, east = road(at("delta", 0.1, 0.05), at("delta", 0.1, 0.1)), road(at("epsilon", 0.1, 0.5), at("epsilon", 0.1, 0.55))
    long_approach = road(at("delta", 0.1, 0.05), at("delta", 0.1, 0.2)) + west[::-1]
    pts = explore.trusted_points(long_approach + east)
    assert set(pts) <= set(long_approach + east)
    lone = explore.trusted_points([*long_approach, at("epsilon"), *east])
    assert at("epsilon") not in lone and east[-1] in lone


def test_real_driving_with_one_kilometre_gaps_is_kept():
    route = road((10, 20), (10.5, 20), step_m=1100)
    assert explore.trusted_points(route) == route


def test_clipping_a_corner_is_not_a_crossing(conn):
    add_trip(conn, "corner", road(at("alpha", 0.55, 0.1), at("alpha", 0.602, 0.1)) + road(at("alpha", 0.602, 0.1), at("alpha", 0.5, 0.1)), day=15)
    assert explore.state(conn).county_status["delta"] == "new"


def test_a_stop_just_off_the_coast_belongs_to_the_county(conn):
    guide = explore.coverage(conn).guide
    assert guide.county_of_stop(10.3, 19.99) == "alpha"
    assert guide.county_of_stop(10.3, 19.9) is None


def test_a_city_county_inside_another_wins(tmp_path, monkeypatch):
    outer = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]]
    inner = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6], [0.4, 0.4]]
    shapes = [{"type": "Feature", "properties": {"code": c, "name": c}, "geometry": {"type": "Polygon", "coordinates": [r]}}
              for c, r in (("around", outer), ("city", inner))]
    folder = write_guide(tmp_path / "g", [], hubs=[], shapes=shapes)
    guide = explore.load_guides(folder)[0]
    assert guide.county_at(0.5, 0.5) == "city" and guide.county_at(0.1, 0.1) == "around"


def test_explored_cells_merge_into_outlines_with_holes():
    ring = {(i, j) for i in range(3) for j in range(3)} - {(1, 1)}
    polys = explore.outline_cells(ring | {(9, 9)}, 1.0, 1.0)
    assert len(polys) == 2 and len(polys[0]) == 2 and len(polys[1]) == 1
    assert polys[0][0] == [[0, 0], [3, 0], [3, 3], [0, 3], [0, 0]]
    assert sorted(map(tuple, polys[0][1][:-1])) == [(1, 1), (1, 2), (2, 1), (2, 2)]
    corner = explore.outline_cells({(0, 0), (1, 1)}, 1.0, 1.0)  # touching at a corner: two polygons
    assert [len(p[0]) for p in corner] == [5, 5]


# ---- cache


def test_coverage_is_reused_until_the_trips_change(conn, monkeypatch):
    first = explore.coverage(conn)
    assert explore.coverage(conn) is first
    add_trip(conn, "north", road(HOME, at("delta")), day=20)
    assert explore.coverage(conn) is not first and status(conn)["delta-cave"] == "stopped"


def test_a_route_filled_in_later_is_noticed(conn):
    a, b = at("epsilon", 0.1, 0.1), at("epsilon", 0.4, 0.1)
    add_trip(conn, "late", [a], day=2, end=HOME)
    assert explore.state(conn).county_status["epsilon"] == "new"
    add_trip(conn, "late", road(a, b), day=2, end=HOME)
    assert explore.state(conn).county_status["epsilon"] == "crossed"


# ---- marks


def test_a_mark_wins_both_ways_and_clears(client):
    def one(id_):
        return next(p for p in client.get("/api/explore").json()["pois"] if p["id"] == id_)

    r = client.put("/api/explore/pois/far-lake", json={"seen": True}).json()
    assert (r["id"], r["status"], r["marked"]) == ("far-lake", "seen", True) and r["story"]
    assert one("far-lake")["status"] == "seen"
    r = client.put("/api/explore/pois/gamma-mine", json={"seen": False}).json()
    assert (r["status"], r["marked"]) == ("passed", False)
    assert one("gamma-mine")["status"] == "passed"
    assert client.put("/api/explore/pois/far-lake", json={"seen": None}).json()["status"] == "new"
    assert client.put("/api/explore/pois/gamma-mine", json={"seen": None}).json()["status"] == "stopped"
    assert one("gamma-mine")["marked"] is None


def test_marking_a_county_marks_its_places_except_those_denied(client):
    client.put("/api/explore/pois/far-lake", json={"seen": False})
    assert client.put("/api/explore/counties/beta", json={"seen": True}).json() == {"code": "beta", "status": "stopped", "marked": True}
    o = client.get("/api/explore").json()
    st = {p["id"]: p["status"] for p in o["pois"]}
    assert st["roadside-castle"] == "seen" and st["far-lake"] == "new"
    beta = next(f["properties"] for f in o["counties"]["features"] if f["properties"]["code"] == "beta")
    assert beta["marked"] is True and beta["pois_seen"] == 1
    assert client.put("/api/explore/counties/beta", json={"seen": None}).json() == {"code": "beta", "status": "crossed", "marked": False}


def test_marks_survive_a_reload(conn, tmp_path):
    explore.mark_poi(conn, "far-lake", True)
    (tmp_path / "raw" / "trips").mkdir(parents=True)
    store.load_raw(conn, tmp_path / "raw", online=False)
    assert status(store.connect(store.DB_PATH))["far-lake"] == "seen"


# ---- API edges


def test_unknown_ids_and_bad_bodies(client):
    assert client.put("/api/explore/pois/nope", json={"seen": True}).status_code == 404
    assert client.put("/api/explore/counties/nope", json={"seen": True}).status_code == 404
    assert client.put("/api/explore/pois/far-lake", json={}).status_code == 422
    assert client.put("/api/explore/pois/far-lake", json={"seen": "maybe"}).status_code == 422
    assert client.put("/api/explore/counties/beta", json={"seen": False}).status_code == 422


@pytest.mark.parametrize("missing", ["tl.json", "tl_roads.json", "tl_counties.geojson"])
def test_an_incomplete_guide_is_no_guide(client, guides, missing):
    assert client.get("/api/explore").json()["available"] is True
    (guides / missing).unlink()
    r = client.get("/api/explore")
    assert r.status_code == 200
    o = r.json()
    assert o["available"] is False and o["country"] is None and o["pois"] == [] and o["counties"]["features"] == []
    assert client.put("/api/explore/pois/far-lake", json={"seen": True}).status_code == 404


def test_a_broken_guide_file_is_no_guide(client, guides):
    (guides / "tl.json").write_text("{ half")
    assert client.get("/api/explore").json()["available"] is False


def test_trips_elsewhere_get_no_guide(client, conn):
    for i in range(8):
        add_trip(conn, f"abroad{i}", road((45.1885, 5.7245), (45.2, 5.73)), day=20)
    assert client.get("/api/explore").json()["available"] is False


def test_an_empty_database_gets_no_guide(client, conn):
    conn.executescript("DELETE FROM trips; DELETE FROM route_points; DELETE FROM places")
    assert client.get("/api/explore").json()["available"] is False


def test_the_town_chosen_as_home_is_the_start(client):
    before = client.get("/api/explore").json()
    town = next(h for h in before["hubs"] if h["id"] != before["start"]["hub_id"])
    after = client.put("/api/explore/home", json={"hub_id": town["id"]}).json()
    assert after["start"] == {"hub_id": town["id"], "name": town["name"], "chosen": True}
    assert after["coverage"] == before["coverage"]
    assert client.put("/api/explore/home", json={"hub_id": None}).json()["start"] == before["start"]
    assert client.put("/api/explore/home", json={"hub_id": "hub-nowhere"}).status_code == 404


def test_a_chosen_home_works_before_the_first_trip(client, conn):
    conn.executescript("DELETE FROM trips; DELETE FROM route_points; DELETE FROM places")
    empty = client.get("/api/explore").json()
    assert empty["available"] is False and empty["home_choices"]
    o = client.put("/api/explore/home", json={"hub_id": empty["home_choices"][0]["id"]}).json()
    assert o["available"] is True and o["history_since"] is None and o["coverage"]["pois_seen"] == 0
    assert client.post("/api/explore/plan", json={"days": 2}).json()["routes"]


def test_the_shipped_places_are_complete():
    folder = Path(explore.__file__).parent / "guides"
    guide = json.loads((folder / "ro.json").read_text(encoding="utf-8"))
    counties = {f["properties"]["code"] for f in json.loads((folder / "ro_counties.geojson").read_text(encoding="utf-8"))["features"]}
    ids = [p["id"] for p in guide["pois"]]
    assert len(ids) == len(set(ids))
    assert {p["county"] for p in guide["pois"]} == {h["county"] for h in guide["hubs"]} == counties
    for p in guide["pois"]:
        assert set(p["categories"]) <= set(explore.CATEGORIES) and p["sources"] and 40 <= len(p["story"].split()) <= 90, p["id"]


def test_the_shipped_county_file_fits_the_reader():
    shapes = json.loads((Path(explore.__file__).parent / "guides" / "ro_counties.geojson").read_text())
    counties = [explore._county(f) for f in shapes["features"]]
    assert len({c.code for c in counties}) == 42
    guide = explore.Guide("RO", "Romania", [], [], counties, explore.Roads({"nodes": [], "minutes": [], "km": [], "edges": {}}))
    # town centres, public knowledge
    assert guide.county_at(44.4325, 26.1039) == "bucuresti"
    assert guide.county_at(45.6427, 25.5887) == "brasov"
    assert guide.county_at(48.8566, 2.3522) is None

"""Reading a request in three languages and planning trips, on the invented country of test_explore."""

import json
import os
import subprocess
import sys
from itertools import pairwise, permutations
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_explore import CORNER, SIDE, add_trip, at, encode, poi, road, write_guide

from toyota_telemetry import explore, places, planner, store
from toyota_telemetry.api import app

ALL_YEAR = list(range(1, 13))

# ---- text: real public names on invented positions

COUNTY_NAMES = [("satu-mare", "Satu Mare"), ("maramures", "Maramureș"), ("brasov", "Brașov"), ("constanta", "Constanța"),
                ("cluj", "Cluj"), ("bucuresti", "București")]
HUB_NAMES = {"satu-mare": "Satu Mare", "maramures": "Baia Mare", "brasov": "Brașov", "constanta": "Constanța", "cluj": "Cluj-Napoca",
             "bucuresti": "București"}
SLOTS = dict(zip([c for c, _ in COUNTY_NAMES], CORNER.values(), strict=True))


def named_poi(id_: str, county: str, name: str, local: str, town: str, categories: list[str], story: str = "Nothing much.") -> dict:
    lat, lon = SLOTS[county]
    return {**poi(id_, "alpha"), "county": county, "lat": lat + 0.3, "lon": lon + 0.3, "name": name, "name_local": local, "town": town,
            "categories": categories, "story": story}


@pytest.fixture(scope="module")
def names(tmp_path_factory) -> explore.Guide:
    hubs = [{"id": f"hub-{c}", "name": HUB_NAMES[c], "county": c, "lat": SLOTS[c][0] + 0.3, "lon": SLOTS[c][1] + 0.3} for c, _ in COUNTY_NAMES]
    shapes = [{"type": "Feature", "properties": {"code": c, "name": n}, "geometry": {"type": "Polygon", "coordinates": [[
        [SLOTS[c][1], SLOTS[c][0]], [SLOTS[c][1] + SIDE, SLOTS[c][0]], [SLOTS[c][1] + SIDE, SLOTS[c][0] + SIDE], [SLOTS[c][1], SLOTS[c][0]]]]}}
        for c, n in COUNTY_NAMES]
    pois = [
        named_poi("bran-castle", "brasov", "Bran Castle", "Castelul Bran", "Bran", ["castle"], "Sold as the home of Dracula."),
        named_poi("branesti-lake", "bucuresti", "Brănești Lake", "Lacul Brănești", "Brănești", ["water"]),
        named_poi("merry-cemetery", "maramures", "Merry Cemetery", "Cimitirul Vesel", "Săpânța", ["quirky"], "Painted crosses tell jokes."),
        named_poi("steam-train", "maramures", "Mocănița", "Mocănița", "Vișeu de Sus", ["quirky"], "A steam train up the valley."),
        named_poi("black-church", "brasov", "Black Church", "Biserica Neagră", "Brașov", ["church"]),
    ]
    return explore.load_guides(write_guide(tmp_path_factory.mktemp("names"), pois, hubs, shapes))[0]


ONE_WORD_PER_CATEGORY = {
    "castle": ("castelli", "castles", "castele"), "fortress": ("fortezza", "citadel", "cetăți"), "church": ("chiese", "monasteries", "mănăstiri"),
    "town": ("città", "old town", "orașe"), "village": ("borghi", "villages", "sate"), "museum": ("musei", "museums", "muzee"),
    "nature": ("montagna", "forests", "pădure"), "water": ("laghi", "lakes", "lacuri"), "cave": ("grotte", "caves", "peșteri"),
    "hike": ("sentieri", "hiking", "drumeție"), "drive": ("strada panoramica", "scenic drives", "drum panoramic"),
    "beach": ("spiaggia", "beaches", "plajă"), "mine": ("miniere", "salt mines", "saline"), "food": ("vino", "wineries", "mâncare"),
    "spa": ("terme", "hot springs", "băi termale"), "history": ("storico", "ruins", "istorie"), "quirky": ("strano", "weird", "ciudat"),
    "story": ("bella storia", "stories", "povești"),
    "view": ("belle viste", "viewpoints", "priveliști"), "tent": ("in tenda", "camping", "cort"),
    "curve": ("belle curve", "hairpins", "serpentine"),
}


def test_every_category_is_understood_in_three_languages(names):
    assert set(ONE_WORD_PER_CATEGORY) == set(explore.CATEGORIES)
    for category, words in ONE_WORD_PER_CATEGORY.items():
        for w in words:
            for text in (w, w.upper(), f"xx {w}, yy"):
                assert planner.understand(text, names).categories == [category], text


@pytest.mark.parametrize(("text", "days"), [
    ("un weekend", 2), ("due giorni", 2), ("two days", 2), ("3 zile", 3), ("mezza giornata", 0.5), ("half a day", 0.5), ("o jumătate de zi", 0.5),
    ("un weekend lungo", 3), ("una settimana", 7), ("a week", 7), ("o săptămână", 7), ("tre notti", 4), ("o zi", 1), ("day trip", 1),
    ("2-3 days", 3), ("10 giorni", 7), ("castelli", None), ("questa settimana", None), ("max 2 ore di guida", None), ("sei un castello", None),
])
def test_durations(names, text, days):
    assert planner.understand(text, names).days == days


@pytest.mark.parametrize("text", ["Satu Mare", "satu mare", "la Baia Mare", "BAIA MARE", "un castel mare", "cel mai mare castel"])
def test_mare_that_is_not_the_sea(names, text):
    assert "beach" not in planner.understand(text, names).categories


@pytest.mark.parametrize("text", ["mare", "voglio andare al mare", "la mare", "Marea Neagră", "non ho mai visto il mare", "Satu Mare e poi il mare"])
def test_the_sea(names, text):
    assert planner.understand(text, names).categories == ["beach"]


def test_counties_towns_and_names(names):
    def read(text):
        return planner.understand(text, names)

    assert read("two days in Maramureș").county == "maramures" and read("in maramures").county == "maramures"
    assert read("castelele Brașovului").county == "brasov"
    assert read("Baia Mare").county == "maramures"
    assert read("Bran").named == ["bran-castle"] and read("Bran").terms == ["Bran"]
    assert read("Brănești").named == ["branesti-lake"] and read("branesti").named == ["branesti-lake"]
    assert read("branding").empty and read("Bra").empty
    assert read("Sapanta").named == ["merry-cemetery"]
    assert read("Biserica Neagră").named == ["black-church"]
    assert read("Transylvania").area == ["brasov", "cluj"] and read("Transylvania").county is None


def test_where_the_trip_leaves_from_is_not_where_it_goes(names):
    for text in ("da Bucarest", "from Bucharest", "plecare din București"):
        r = planner.understand(text, names)
        assert (r.county, r.area, r.origin) == (None, [], "hub-bucuresti"), text
    assert planner.understand("castele din Brașov", names, start="hub-bucuresti").county == "brasov"
    assert planner.understand("din București", names, start="hub-bucuresti").county is None


def test_story_words(names):
    assert planner.understand("il castello di dracula", names).words == ["dracula"]
    assert planner.understand("un viaggio in treno", names).words == ["train"]
    assert planner.understand("voglio vedere qualcosa di bello", names).empty
    assert planner.understand("zxcv", names).empty and planner.understand("", names).empty and planner.understand(None, names).empty


@pytest.mark.parametrize("text", ["niente chiese", "senza chiese o musei", "no churches", "fără biserici", "non voglio vedere chiese"])
def test_refusals(names, text):
    r = planner.understand(text, names)
    assert "church" in r.unwanted and r.categories == []


# ---- routes

HOME = at("alpha")
PLAN_POIS = [
    poi("home-garden", "alpha", 0.305, 0.305, must=1),
    poi("old-mill", "alpha", 0.5, 0.35, must=2, categories=["quirky"]),
    poi("river-bend", "alpha", 0.1, 0.4, must=2, categories=["water"]),
    poi("beta-castle", "beta", 0.3, 0.2, must=3, categories=["castle"], story="A count and his ghost."),
    poi("beta-church", "beta", 0.35, 0.3, must=2, categories=["church"]),
    poi("beta-mine", "beta", 0.2, 0.4, must=2, categories=["mine"]),
    poi("gamma-castle", "gamma", 0.3, 0.3, must=3, categories=["castle"]),
    poi("gamma-lake", "gamma", 0.45, 0.4, must=2, categories=["water"]),
    poi("gamma-beach", "gamma", 0.1, 0.5, must=2, categories=["beach"], months=[6, 7, 8]),
    poi("delta-cave", "delta", 0.3, 0.3, must=3, categories=["cave"]),
    poi("delta-pass", "delta", 0.4, 0.2, must=3, categories=["drive"], months=[7, 8, 9, 10], closure="Road closed roughly November to June"),
    poi("delta-village", "delta", 0.2, 0.4, must=2, categories=["village"]),
    poi("epsilon-spa", "epsilon", 0.3, 0.3, must=2, categories=["spa"]),
    poi("epsilon-fort", "epsilon", 0.2, 0.2, must=2, categories=["fortress"]),
    poi("zeta-winery", "zeta", 0.3, 0.3, must=2, categories=["food"]),
    poi("zeta-ruins", "zeta", 0.4, 0.4, must=2, categories=["history"]),
]


@pytest.fixture
def conn(tmp_path, monkeypatch):
    """Home in alpha, the garden next door already visited, everything else new."""
    monkeypatch.setattr(explore, "GUIDES_DIR", write_guide(tmp_path / "guides", PLAN_POIS))
    monkeypatch.setattr(store, "DB_PATH", tmp_path / "plan.db")
    c = store.connect(store.DB_PATH)
    for i in range(3):
        add_trip(c, f"t{i}", road((HOME[0] - 0.05, HOME[1]), HOME), day=i + 1)
    places.cluster_places(c)
    return c


@pytest.fixture
def plan(conn):
    return lambda **kw: planner.plan(explore.state(conn), **{"month": 5, "days": 1, **kw})


@pytest.fixture
def client(conn) -> TestClient:
    return TestClient(app, client=("127.0.0.1", 50000))


def stops(route: dict) -> list[str]:
    return [s["poi"]["id"] for d in route["days"] for s in d["stops"]]


def all_stops(answer: dict) -> set[str]:
    return {i for r in answer["routes"] for i in stops(r)}


@pytest.mark.parametrize("days", planner.DAYS)
@pytest.mark.parametrize("month", [8, 12])
def test_what_every_route_must_respect(plan, days, month):
    answer = plan(days=days, month=month)
    assert answer["routes"] and answer["message"] is None
    assert len({r["id"] for r in answer["routes"]}) == len(answer["routes"]) <= 3
    used: list[str] = []
    for r in answer["routes"]:
        assert 1 <= len(r["days"]) <= max(1, days)
        assert r["days"][0]["from"]["id"] == r["days"][-1]["to"]["id"] == "hub-alpha"
        for d, following in pairwise([*r["days"], None]):
            assert d["drive_min"] + d["visit_min"] <= (300 if days == 0.5 else 600)
            assert len(d["stops"]) <= 4
            path = [d["from"]["id"], *(s["poi"]["id"] for s in d["stops"]), d["to"]["id"]]
            assert [(x["from_id"], x["to_id"]) for x in d["legs"]] == list(pairwise(path))
            assert sum(x["min"] for x in d["legs"]) == d["drive_min"] and sum(x["km"] for x in d["legs"]) == d["km"]
            for x, y in pairwise(d["legs"]):
                assert x["line"][-1] == pytest.approx(y["line"][0], abs=1e-4)
            clock = 0
            for leg, s in zip(d["legs"], d["stops"], strict=False):
                clock += leg["min"]
                assert s["arrive_after_min"] == clock
                clock += s["poi"]["visit_min"]
            if following:
                assert d["overnight"] == d["to"]["name"] and following["from"] == d["to"]
            else:
                assert d["overnight"] is None
        assert r["total_drive_min"] == sum(d["drive_min"] for d in r["days"])
        assert all(month in s["poi"]["months"] for d in r["days"] for s in d["stops"])
        used += stops(r)
    assert len(used) == len(set(used))  # nothing twice, in a route or across them


def test_visited_places_are_left_out_unless_asked(plan):
    assert "home-garden" not in all_stops(plan(days=0.5))
    assert "home-garden" in all_stops(plan(days=0.5, include_seen=True))


def test_a_mark_changes_the_plan_both_ways(conn, plan):
    assert "beta-castle" in all_stops(plan())
    explore.mark_poi(conn, "beta-castle", True)
    assert "beta-castle" not in all_stops(plan())
    explore.mark_poi(conn, "beta-castle", None)
    assert "beta-castle" in all_stops(plan())
    assert "home-garden" not in all_stops(plan(days=0.5))
    explore.mark_poi(conn, "home-garden", False)
    assert "home-garden" in all_stops(plan(days=0.5))


def test_a_new_county_beats_a_crossed_one(conn, plan):
    """Beta and delta offer the same; once beta has been driven through, delta comes first."""
    twin = {"avoid": [p["id"] for p in PLAN_POIS if p["id"] not in ("beta-church", "delta-village")]}

    def values():
        return planner.Planner(explore.state(conn), planner.Request(), start="hub-alpha", days=1, month=5, categories=[], area=[],
                               include_seen=False, max_drive_h=None, avoid=[]).value

    assert values()["beta-church"] == values()["delta-village"]
    add_trip(conn, "through", road(at("beta", 0.55, 0.05), at("beta", 0.55, 0.55)) + road(at("beta", 0.55, 0.55), at("zeta", 0.05, 0.05)), day=9)
    after = values()
    assert after["beta-church"] < after["delta-village"]
    assert all_stops(plan(**twin)) == {"beta-church", "delta-village"}
    assert "delta-village" in stops(plan(**twin)["routes"][0])


def test_a_closed_road_is_left_out_and_said(plan):
    december = plan(days=1, month=12, categories=["cave"])
    assert "delta-pass" not in all_stops(december)
    caves = next(r for r in december["routes"] if "delta-cave" in stops(r))
    assert any("Delta Pass" in w and "December" in w and "closed roughly November to June" in w for w in caves["warnings"])
    august = plan(days=1, month=8, categories=["cave"])
    assert "delta-pass" in all_stops(august)
    assert not any("Delta Pass" in w for r in august["routes"] for w in r["warnings"])


def test_a_topic_out_of_season_names_the_good_months(plan):
    answer = plan(days=3, month=12, text="mare")
    assert answer["routes"] == [] and "December" in answer["message"] and "June to August" in answer["message"]
    assert "gamma-beach" in stops(plan(days=3, month=7, text="mare")["routes"][0])


def test_every_route_has_what_was_asked(plan):
    castles = plan(days=2, text="voglio vedere un castello")
    assert castles["understood"]["categories"] == ["castle"]
    assert {"beta-castle", "gamma-castle"} <= all_stops(castles)
    for r in castles["routes"]:  # an area without a castle is not offered instead
        assert any(i.endswith("castle") for i in stops(r))
        assert "Castle" in r["title"]


def test_a_place_called_by_name_is_on_the_first_route(plan):
    answer = plan(days=2, text="Zeta Winery")
    assert "zeta-winery" in stops(answer["routes"][0])
    assert all("Zeta Winery is not on this route." in r["warnings"] for r in answer["routes"][1:])


def test_a_county_holds_every_route(plan):
    for asked in ({"county": "gamma"}, {"text": "gamma"}):
        answer = plan(days=2, **asked)
        assert answer["routes"]
        assert all(any(i.startswith("gamma") for i in stops(r)) for r in answer["routes"])


def test_a_county_too_far_says_how_long_it_takes(plan):
    answer = plan(days=0.5, county="zeta")
    assert answer["routes"] == [] and "Zeta" in answer["message"] and "Try 1 day" in answer["message"]
    assert plan(days=1, county="zeta")["routes"]


def test_explicit_fields_win_over_the_text(plan):
    answer = plan(days=1, categories=["cave"], county="delta", text="due giorni, castelli in Gamma")
    assert answer["understood"] == {"categories": ["castle"], "county": "gamma", "terms": ["Gamma"], "days": 2}
    first = answer["routes"][0]
    assert "delta-cave" in stops(first) and len(first["days"]) == 1
    assert any("2 days" in w and "1 day" in w for w in first["warnings"])


def test_text_that_means_nothing_is_said(plan):
    answer = plan(text="qwerty zxcv")
    assert answer["routes"] and all(any('"qwerty zxcv"' in w for w in r["warnings"]) for r in answer["routes"])
    assert not any("qwerty" in w for r in plan()["routes"] for w in r["warnings"])


def test_refused_categories_are_left_out(plan):
    answer = plan(days=3, text="niente chiese")
    assert "beta-church" not in all_stops(answer) and "beta-church" in all_stops(plan(days=3))
    assert "Left out as asked: churches." in answer["routes"][0]["warnings"]


def test_driving_limit(plan):
    free = plan(days=1)
    assert max(r["total_drive_min"] for r in free["routes"]) > 90
    near = plan(days=1, max_drive_h=1.5)
    assert near["routes"] and all(d["drive_min"] <= 90 for r in near["routes"] for d in r["days"])
    none = plan(days=1, max_drive_h=0.1, county="gamma")
    assert none["routes"] == [] and "driving limit" in none["message"]


def test_alternatives_are_in_different_areas(plan):
    routes = plan(days=1)["routes"]
    assert len(routes) == 3
    tops = [r["days"][0]["stops"][0]["poi"]["county"] for r in routes]
    assert len({frozenset(s["poi"]["county"] for d in r["days"] for s in d["stops"]) for r in routes}) == 3, tops


def test_stops_are_in_the_best_order(plan, conn):
    """No other order of the same stops drives less, with the return to the start counted."""
    roads = explore.state(conn).guide.roads
    for days in (0.5, 1):
        for r in plan(days=days)["routes"]:
            order = tuple(stops(r))
            def length(t):
                return sum(roads.minutes(a, b) for a, b in pairwise(("hub-alpha", *t, "hub-alpha")))
            assert length(order) == min(map(length, permutations(order)))


def test_nights_are_at_the_hub_nearest_the_last_stop(plan, conn):
    guide = explore.state(conn).guide
    for r in plan(days=4)["routes"]:
        for d in r["days"][:-1]:
            last = d["stops"][-1]["poi"]["id"] if d["stops"] else r["days"][1]["stops"][0]["poi"]["id"]
            assert guide.roads.minutes(last, d["to"]["id"]) == min(guide.roads.minutes(last, h["id"]) for h in guide.hubs)


def test_wording_comes_from_the_data(plan):
    r = plan(days=1, county="delta", month=8)["routes"][0]
    assert "Delta" in r["title"] and r["new_counties"] == ["Delta"]
    assert r["why"].startswith("Your first time in Delta: ") and r["why"].count(". ") == 0


def test_map_link_has_no_origin_and_few_waypoints(plan):
    for r in plan(days=3)["routes"]:
        for d in r["days"]:
            url = d["gmaps_url"]
            assert url.startswith("https://www.google.com/maps/dir/?api=1&destination=") and "origin" not in url
            assert url.count("%7C") <= 2
            last = d["stops"][-1]["poi"] if d["stops"] else d["to"]
            assert f"destination={last['lat']:.5f}%2C{last['lon']:.5f}" in url


# ---- roads


def test_a_leg_without_an_edge_follows_the_others():
    a, b, c = (10.0, 20.0), (10.1, 20.1), (10.2, 20.0)
    roads = explore.Roads({"nodes": ["a", "b", "c", "lone"], "minutes": [[0, 10, 30, None], [10, 0, 10, 99], [30, 10, 0, 99], [99, 99, 99, 0]],
                           "km": [[0, 1, 2, None]] * 4, "edges": {"a|b": encode([a, (10.05, 20.02), b]), "c|b": encode([c, b])}})
    assert roads.line("a", "c") == [[20.0, 10.0], [20.02, 10.05], [20.1, 10.1], [20.0, 10.2]]
    assert roads.line("c", "a") == roads.line("a", "c")[::-1]
    assert roads.line("a", "lone") is None and roads.km("a", "lone") == 0
    assert roads.minutes("a", "lone") >= 10**5


def test_a_place_the_roads_do_not_know_is_skipped(conn, tmp_path, plan):
    path = tmp_path / "guides" / "tl.json"
    data = json.loads(path.read_text())
    data["pois"].append(poi("brand-new", "beta", 0.3, 0.25, must=3))
    path.write_text(json.dumps(data))
    assert any(p["id"] == "brand-new" for p in explore.state(conn).pois)
    assert "brand-new" not in all_stops(plan())


# ---- API


def test_plan_over_http(client):
    r = client.post("/api/explore/plan", json={"days": 2, "text": "castelli", "month": 5})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"understood", "routes", "message"} and body["understood"]["categories"] == ["castle"]
    assert set(body["routes"][0]) == {"id", "title", "why", "new_counties", "total_km", "total_drive_min", "total_visit_min", "days", "warnings", "fuel"}
    assert body["routes"][0]["days"][0]["stops"][0]["poi"]["status"] in ("new", "passed")
    assert len(client.post("/api/explore/plan", json={"text": "tre giorni", "month": 5}).json()["routes"][0]["days"]) == 3


@pytest.mark.parametrize("body", [
    {"days": 8}, {"days": 1.5}, {"days": 0}, {"days": "x"}, {"days": 1, "month": 13}, {"days": 1, "month": 0}, {"days": 1, "categories": ["nope"]},
    {"days": 1, "max_drive_h": 0}, {"days": 1, "max_drive_h": -2}, {"days": 1, "include_seen": "perhaps"}, {"days": 1, "text": "x" * 501},
])
def test_bad_input_is_422(client, body):
    assert client.post("/api/explore/plan", json=body).status_code == 422


@pytest.mark.parametrize("body", [{"start": "hub-nope"}, {"county": "nope"}, {"avoid": ["nope"]}])
def test_unknown_ids_are_404(client, body):
    assert client.post("/api/explore/plan", json={"days": 1, **body}).status_code == 404


def test_no_guide_and_no_home_say_so(client, conn, tmp_path):
    conn.execute("DELETE FROM places")
    conn.commit()
    r = client.post("/api/explore/plan", json={"days": 1}).json()
    assert r["routes"] == [] and "start" in r["message"]
    assert client.post("/api/explore/plan", json={"days": 1, "start": "hub-beta"}).json()["routes"]
    (tmp_path / "guides" / "tl_roads.json").unlink()
    r = client.post("/api/explore/plan", json={"days": 1})
    assert r.status_code == 200 and r.json()["routes"] == [] and r.json()["message"]


def test_the_same_request_gives_the_same_answer(conn, tmp_path):
    code = ("import json; from toyota_telemetry import explore, planner, store;"
            "print(json.dumps(planner.plan(explore.state(store.connect()), days=3, month=8, text='castelli o laghi')))")
    seen = {subprocess.run([sys.executable, "-c", code], check=True, capture_output=True, text=True, cwd=Path(__file__).parent.parent,
                           env={**os.environ, "PYTHONHASHSEED": seed, "TOYOTA_TELEMETRY_DB": str(store.DB_PATH),
                                "TOYOTA_TELEMETRY_GUIDES": str(tmp_path / "guides")}).stdout for seed in ("1", "2", "3")}
    assert len(seen) == 1 and "beta-castle" in seen.pop()

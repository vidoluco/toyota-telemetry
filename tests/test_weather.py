from datetime import date

import httpx
import pytest

from toyota_telemetry import explore, planner, store, weather


@pytest.fixture
def view(tmp_path, monkeypatch):
    monkeypatch.setenv("TOYOTA_TELEMETRY_WEATHER", "on")
    weather._kept.clear()
    conn = store.connect(tmp_path / "t.db")
    explore.set_home(conn, "hub-bucuresti")
    yield explore.state(conn)
    weather._kept.clear()


def answer(guide, rainy=()):
    days = [f"2027-07-{d:02d}" for d in range(1, 17)]
    return [{"daily": {"time": days, "weather_code": [61 if p["id"] in rainy else 0] * 16, "temperature_2m_max": [24.4] * 16,
                       "temperature_2m_min": [11.6] * 16, "precipitation_sum": [9.0 if p["id"] in rainy else 0.0] * 16,
                       "precipitation_probability_max": [80 if p["id"] in rainy else 5] * 16}} for p in guide.pois]


def trips(view):
    return planner.plan(view, days=2, month=7, most=6)["routes"]


def test_the_coming_saturday():
    assert weather.next_saturday(date(2026, 12, 25)) == date(2026, 12, 26)
    assert weather.next_saturday(date(2026, 12, 26)) == date(2027, 1, 2)


def test_a_wet_trip_makes_room_for_dry_ones(view, monkeypatch):
    best = trips(view)[0]
    wet = {s["poi"]["id"] for d in best["days"] for s in d["stops"]}
    asked = []
    monkeypatch.setattr(weather, "_ask", lambda guide: asked.append(1) or answer(guide, wet))
    shown = weather.add(trips(view), view.guide, date(2027, 7, 1), 7, 3)
    assert len(shown) == 3 and best["id"] not in [r["id"] for r in shown]
    assert shown[0]["days"][0]["weather"] == {"date": "2027-07-03", "text": "sunny", "wet": False, "rain_pct": 5, "t_min": 12, "t_max": 24}
    weather.add(trips(view), view.guide, date(2027, 7, 1), None, 3)
    assert len(asked) == 1  # kept for a few hours


def test_the_request_is_the_same_whatever_the_trip(view, monkeypatch):
    sent = []

    def get(url, params, timeout):
        sent.append(params)
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", get)
    shown = weather.add(trips(view), view.guide, date(2027, 7, 1), 7, 3)
    assert len(shown) == 3 and all(d["weather"] is None for r in shown for d in r["days"])
    assert sent[0]["latitude"].count(",") == len(view.guide.pois) - 1


def test_no_forecast_for_another_month(view, monkeypatch):
    monkeypatch.setattr(weather, "_ask", lambda guide: pytest.fail("no need to ask"))
    assert weather.add(trips(view), view.guide, date(2026, 12, 26), 7, 3)[0]["days"][0]["weather"] is None

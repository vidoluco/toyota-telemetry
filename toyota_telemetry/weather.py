"""Weekend forecast for the places of a guide, from Open-Meteo (CC BY 4.0, free for private use).

The request always asks for every place of the guide, the same list for every driver, so it says
nothing about where this car has been, lives or is going. ``TOYOTA_TELEMETRY_WEATHER=off`` stops it.
"""

from __future__ import annotations

import os
import threading
import time
from datetime import date, timedelta
from typing import Any

import httpx

from toyota_telemetry.explore import Guide

URL = "https://api.open-meteo.com/v1/forecast"
FIELDS = ("weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_sum", "precipitation_probability_max")
FORECAST_DAYS = 16
KEEP_S = 3 * 3600
RETRY_S = 5 * 60
SNOW = {71, 73, 75, 77, 85, 86}
STORM = {95, 96, 97, 99}

_kept: dict[str, tuple[float, dict[str, dict[str, dict[str, Any]]]]] = {}
_lock = threading.Lock()


def next_saturday(today: date) -> date:
    """The coming Saturday. On a Saturday, the one after: that day is already going."""
    return today + timedelta(days=(5 - today.weekday()) % 7 or 7)


def forecast(guide: Guide) -> dict[str, dict[str, dict[str, Any]]]:
    """Place id to date to that day's numbers. Empty when switched off or out of reach: the trips still work."""
    if os.environ.get("TOYOTA_TELEMETRY_WEATHER", "").lower() == "off":
        return {}
    with _lock:
        until, data = _kept.get(guide.code, (0.0, {}))
        if time.monotonic() >= until:
            try:
                data, keep = _read(guide, _ask(guide)), KEEP_S
            except (httpx.HTTPError, ValueError, KeyError, TypeError):
                data, keep = {}, RETRY_S
            _kept[guide.code] = (time.monotonic() + keep, data)
        return data


def _ask(guide: Guide) -> Any:
    params = {"latitude": ",".join(f"{p['lat']:.2f}" for p in guide.pois), "longitude": ",".join(f"{p['lon']:.2f}" for p in guide.pois),
              "daily": ",".join(FIELDS), "timezone": "auto", "forecast_days": FORECAST_DAYS}
    res = httpx.get(URL, params=params, timeout=8)
    res.raise_for_status()
    return res.json()


def _read(guide: Guide, answer: Any) -> dict[str, dict[str, dict[str, Any]]]:
    places = answer if isinstance(answer, list) else [answer]
    return {p["id"]: {day: {f: a["daily"][f][i] for f in FIELDS} for i, day in enumerate(a["daily"]["time"])}
            for p, a in zip(guide.pois, places, strict=True)}


def add(routes: list[dict[str, Any]], guide: Guide, today: date, month: int | None, most: int) -> list[dict[str, Any]]:
    """Write the forecast on each day, for a start next Saturday, and put the driest trips first.
    With another month chosen there is no forecast to speak of, so the trips stay as they were."""
    start = next_saturday(today)
    data = forecast(guide) if month in (None, start.month) else {}
    for r in routes:
        for d in r["days"]:
            d["weather"] = _day(data, [s["poi"]["id"] for s in d["stops"]], start + timedelta(days=d["day"] - 1))
    if data:
        routes = sorted(routes, key=lambda r: sum(bool(d["weather"] and d["weather"]["wet"]) for d in r["days"]))
    return routes[:most]


def _day(data: dict[str, dict[str, dict[str, Any]]], ids: list[str], day: date) -> dict[str, Any] | None:
    """The worst of the day's stops, because that is the one to pack for."""
    seen = [w for i in ids if (w := data.get(i, {}).get(day.isoformat())) and None not in (w["temperature_2m_min"], w["temperature_2m_max"], w["weather_code"])]
    if not seen:
        return None
    worst = max(seen, key=lambda w: (_wet(w), w["precipitation_sum"] or 0, w["weather_code"]))
    wet = _wet(worst)
    return {"date": day.isoformat(), "text": _text(worst, wet), "wet": wet, "rain_pct": worst["precipitation_probability_max"],
            "t_min": round(min(w["temperature_2m_min"] for w in seen)), "t_max": round(max(w["temperature_2m_max"] for w in seen))}


def _wet(w: dict[str, Any]) -> bool:
    mm, chance = w["precipitation_sum"] or 0, w["precipitation_probability_max"]
    return mm >= 5 or (mm >= 1 and (chance is None or chance >= 40))


def _text(w: dict[str, Any], wet: bool) -> str:
    code = w["weather_code"]
    if wet:
        return "snow" if code in SNOW else "thunderstorms" if code in STORM else "rain"
    if (w["precipitation_sum"] or 0) >= 0.5:
        return "a little snow" if code in SNOW else "a few drops"
    return "sunny" if code <= 1 else "some cloud" if code == 2 else "fog" if code in (45, 48) else "cloudy"

"""List the campsites of a bundled guide: ``uv run python scripts/build_camps.py ro``.

Run by a maintainer now and then, never by the dashboard. It asks the public Overpass server for the
campsites of the country in OpenStreetMap and keeps those a car can reach and a tent may use, in
``guides/<code>_camps.json``. The data is (c) OpenStreetMap contributors, under the ODbL.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

import httpx

GUIDES = Path(__file__).resolve().parent.parent / "toyota_telemetry" / "guides"
OVERPASS = "https://overpass-api.de/api/interpreter"
QUERY = '[out:json][timeout:90];area["ISO3166-1"="{code}"][admin_level=2]->.a;nwr["tourism"="camp_site"](area.a);out center tags;'


GENERIC = re.compile(r"(camp|camping|campare|zona campare|teren de camping|cabanas?|glamping)", re.I)
# Informal pitches, school camps, caravan plots, closed sites: not where to send somebody with a tent.
NO = re.compile(r"desfiin|interzis|wild|\bfree\b|temporar|neamenajat|loc (de )?(cort|camp|\d)|tab[aă]r|rulot|caravan|camper\b|offroad|închiriat|inchiriat|pescuit|pna\b", re.I)


def usable(tags: dict[str, str]) -> bool:
    """A named campsite open to anybody, with a sign that it takes tents, and not a pitch in the wild reached on foot."""
    name = tags.get("name", "").strip()
    return (len(name) > 2 and not GENERIC.fullmatch(name) and not NO.search(name)
            and (tags.get("tents") == "yes" or bool(re.search(r"camping|kemp|camp site|campsite", name, re.I)))
            and tags.get("tents") != "no" and tags.get("access", "yes") in ("yes", "customers", "permissive")
            and tags.get("backcountry") != "yes" and tags.get("group_only") != "yes" and "scout" not in tags
            and not any(k.startswith(("disused", "abandoned")) for k in tags))


def camps(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[tuple[str, float, float], dict[str, Any]] = {}
    for e in elements:
        tags, at = e.get("tags", {}), e.get("center", e)
        if not usable(tags) or "lat" not in at:
            continue
        site = tags.get("website") or tags.get("contact:website") or ""
        # the same place drawn as a point and as an area counts once
        key = (tags["name"].strip().lower(), round(at["lat"], 2), round(at["lon"], 2))
        out.setdefault(key, {"name": " ".join(tags["name"].split()).strip(" -"), "lat": round(at["lat"], 5), "lon": round(at["lon"], 5),
                             "website": site if site.startswith(("https://", "http://")) else None})
    return sorted(out.values(), key=lambda c: (c["name"], c["lat"]))


def main(code: str) -> None:
    res = httpx.post(OVERPASS, data={"data": QUERY.format(code=code.upper())}, timeout=120, headers={"User-Agent": "toyota-telemetry-guide-build/1.0"})
    res.raise_for_status()
    found = camps(res.json()["elements"])
    if not found:
        raise SystemExit("Overpass returned no campsites, nothing written")
    path = GUIDES / f"{code}_camps.json"
    path.write_text(json.dumps({"source": "OpenStreetMap contributors, ODbL", "camps": found}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(found)} campsites in {path}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ro")

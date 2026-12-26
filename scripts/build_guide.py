"""Build the road network of a bundled guide: ``uv run python scripts/build_guide.py ro``.

Run by a maintainer when places change, never by the dashboard. It asks the public OSRM demo
server for driving times between the places in ``guides/<code>.json``, all of them public
coordinates, and stores times, distances and the road shape between near neighbours in
``guides/<code>_roads.json``. The dashboard then plans trips offline and nobody's home or
trips ever reach a routing service. One request at a time, at most one per second.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import httpx

GUIDES = Path(__file__).resolve().parent.parent / "toyota_telemetry" / "guides"
OSRM = "https://router.project-osrm.org"
TABLE_BLOCK = 50  # sources plus destinations stay within the demo server's 100 coordinates
NEIGHBOURS = 7
CHAIN = 24  # legs per route request
SIMPLIFY_DEG = 0.0012  # about 100 m, plenty for a country map


class Osrm:
    def __init__(self) -> None:
        self.http = httpx.Client(timeout=60, headers={"User-Agent": "toyota-telemetry-guide-build/1.0"})
        self.last = 0.0

    def get(self, path: str, **params: str) -> dict[str, Any] | None:
        """The answer, or None when the server says this very request cannot be done."""
        for attempt in range(5):
            time.sleep(max(0.0, self.last + 1.05 - time.monotonic()))
            self.last = time.monotonic()
            try:
                res = self.http.get(f"{OSRM}{path}", params=params)
                if res.status_code == 200:
                    return res.json()
                if res.status_code == 400:
                    print(f"HTTP 400 {res.json().get('code')}", file=sys.stderr)
                    return None
                print(f"HTTP {res.status_code}, retrying", file=sys.stderr)
            except httpx.TransportError as e:
                print(f"{type(e).__name__}, retrying", file=sys.stderr)
            time.sleep(3 * (attempt + 1))
        raise SystemExit(f"OSRM kept failing on {path[:80]}")


def coords(nodes: list[dict[str, Any]]) -> str:
    return ";".join(f"{n['lon']:.5f},{n['lat']:.5f}" for n in nodes)


def table(osrm: Osrm, nodes: list[dict[str, Any]]) -> tuple[list[list[int]], list[list[int]]]:
    n = len(nodes)
    minutes = [[0] * n for _ in range(n)]
    km = [[0] * n for _ in range(n)]
    blocks = [range(i, min(i + TABLE_BLOCK, n)) for i in range(0, n, TABLE_BLOCK)]
    for a in blocks:
        for b in blocks:
            res = osrm.get(f"/table/v1/driving/{coords([nodes[i] for i in a] + [nodes[j] for j in b])}",
                           sources=";".join(map(str, range(len(a)))),
                           destinations=";".join(str(len(a) + j) for j in range(len(b))),
                           annotations="duration,distance")
            if res is None:
                raise SystemExit("OSRM refused a table request")
            for i, durations, distances in zip(a, res["durations"], res["distances"], strict=True):
                for j, seconds, metres in zip(b, durations, distances, strict=True):
                    if seconds is None:
                        raise SystemExit(f"no road between {nodes[i]['id']} and {nodes[j]['id']}")
                    minutes[i][j], km[i][j] = round(seconds / 60), round(metres / 1000)
    return minutes, km


def neighbour_pairs(minutes: list[list[int]]) -> set[tuple[int, int]]:
    """Each place with its nearest ones, plus the cheapest links that join separate groups."""
    n = len(minutes)
    pairs = {(min(i, j), max(i, j)) for i in range(n)
             for j in sorted((j for j in range(n) if j != i), key=lambda j: minutes[i][j])[:NEIGHBOURS]}
    root = list(range(n))

    def find(i: int) -> int:
        while root[i] != i:
            i = root[i]
        return i

    for i, j in pairs:
        root[find(i)] = find(j)
    for _, i, j in sorted((minutes[i][j], i, j) for i in range(n) for j in range(i + 1, n)):
        if find(i) != find(j):
            root[find(i)] = find(j)
            pairs.add((i, j))
    return pairs


def chains(pairs: set[tuple[int, int]]) -> list[list[int]]:
    """Cover every pair with walks of at most CHAIN legs, so one request returns many roads."""
    todo: dict[int, set[int]] = {}
    for i, j in pairs:
        todo.setdefault(i, set()).add(j)
        todo.setdefault(j, set()).add(i)
    walks = []
    while any(todo.values()):
        at = min((i for i in todo if todo[i]), key=lambda i: (len(todo[i]) % 2 == 0, i))
        walk = [at]
        while todo[at] and len(walk) <= CHAIN:
            nxt = min(todo[at])
            todo[at].discard(nxt)
            todo[nxt].discard(at)
            walk.append(nxt)
            at = nxt
        walks.append(walk)
    return walks


def simplify(line: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    """Douglas-Peucker without recursion."""
    keep = {0, len(line) - 1}
    stack = [(0, len(line) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = line[a], line[b]
        dx, dy = bx - ax, by - ay
        length2 = dx * dx + dy * dy
        worst, at = eps, -1
        for i in range(a + 1, b):
            px, py = line[i]
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2)) if length2 else 0.0
            d = ((px - ax - t * dx) ** 2 + (py - ay - t * dy) ** 2) ** 0.5
            if d > worst:
                worst, at = d, i
        if at >= 0:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [line[i] for i in sorted(keep)]


def encode(line: list[tuple[float, float]]) -> str:
    """Google encoded polyline, precision 5, from (lat, lon) pairs."""
    out, last = [], (0, 0)
    for lat, lon in line:
        now = (round(lat * 1e5), round(lon * 1e5))
        for delta in (now[0] - last[0], now[1] - last[1]):
            v = ~(delta << 1) if delta < 0 else delta << 1
            while v >= 0x20:
                out.append(chr((0x20 | (v & 0x1F)) + 63))
                v >>= 5
            out.append(chr(v + 63))
        last = now
    return "".join(out)


def roads(osrm: Osrm, nodes: list[dict[str, Any]], pairs: set[tuple[int, int]]) -> dict[str, str]:
    edges: dict[str, str] = {}
    todo = chains(pairs)
    while todo:
        walk = todo.pop()
        res = osrm.get(f"/route/v1/driving/{coords([nodes[i] for i in walk])}",
                       steps="true", geometries="geojson", overview="false")
        if res is None:
            # One stop on a closed-off lane spoils the whole walk: halve it until only that leg is left.
            if len(walk) > 2:
                middle = len(walk) // 2
                todo += [walk[:middle + 1], walk[middle:]]
            else:
                a, b = nodes[walk[0]], nodes[walk[1]]
                print(f"no road drawn between {a['id']} and {b['id']}: straight line", file=sys.stderr)
                edges[f"{a['id']}|{b['id']}"] = encode([(a["lat"], a["lon"]), (b["lat"], b["lon"])])
            continue
        for i, j, leg in zip(walk, walk[1:], res["routes"][0]["legs"], strict=False):
            line = [(lat, lon) for step in leg["steps"] for lon, lat in step["geometry"]["coordinates"]]
            edges[f"{nodes[i]['id']}|{nodes[j]['id']}"] = encode(simplify(line, SIMPLIFY_DEG))
    return edges


def main(code: str) -> None:
    guide = json.loads((GUIDES / f"{code}.json").read_text())
    nodes = guide["hubs"] + guide["pois"]
    osrm = Osrm()
    minutes, km = table(osrm, nodes)
    pairs = neighbour_pairs(minutes)
    edges = roads(osrm, nodes, pairs)
    if len(edges) != len(pairs):
        raise SystemExit(f"{len(edges)} roads for {len(pairs)} pairs")
    out = GUIDES / f"{code}_roads.json"
    out.write_text(json.dumps({"nodes": [n["id"] for n in nodes], "minutes": minutes, "km": km, "edges": edges},
                              separators=(",", ":")) + "\n")
    print(f"{len(nodes)} places, {len(edges)} roads, {out.stat().st_size // 1024} KB in {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ro")

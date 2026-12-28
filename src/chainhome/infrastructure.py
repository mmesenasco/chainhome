"""Fixed things at sea and on the coast, and how far a point is from them."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np

# Pictures drawn by TeleGeography are schematic: never say how far a cable is from them.
SCHEMATIC = {"cable"}
_memory: dict[str, Any] = {"stamp": None, "items": []}


def simplify(line: list[list[float]], tolerance: float) -> list[list[float]]:
    """Fewer points for the same shape (Douglas-Peucker), four decimals each."""
    points = np.array([p[:2] for p in line], float)
    keep, todo = {0, len(points) - 1}, [(0, len(points) - 1)]
    while todo:
        a, b = todo.pop()
        if b - a < 2:
            continue
        (dx, dy), rest = points[b] - points[a], points[a + 1:b] - points[a]
        length = math.hypot(dx, dy)
        far = (np.abs(rest[:, 0] * dy - rest[:, 1] * dx) / length if length
               else np.hypot(rest[:, 0], rest[:, 1]))
        i = int(far.argmax())
        if far[i] > tolerance:
            keep.add(a + 1 + i)
            todo += [(a, a + 1 + i), (a + 1 + i, b)]
    return [[round(float(x), 4), round(float(y), 4)] for x, y in points[sorted(keep)]]


def lines(geometry: dict[str, Any]) -> list[list[list[float]]]:
    """Every line or ring of a shape; a point is a line of one."""
    kind, c = geometry["type"], geometry["coordinates"]
    if kind == "Point":
        return [[c]]
    if kind == "LineString":
        return [c]
    return c if kind in ("MultiLineString", "Polygon") else [ring for part in c for ring in part]


def load(path: Path) -> list[tuple[tuple[float, ...], list[np.ndarray], dict[str, Any], bool]]:
    if not path.is_file():
        return []
    stamp = (str(path), path.stat().st_mtime_ns)
    if _memory["stamp"] != stamp:
        items = []
        for f in json.loads(path.read_bytes())["features"]:
            shapes = [np.array(x, float) for x in lines(f["geometry"])]
            every = np.concatenate(shapes)
            box = (*every.min(0), *every.max(0))
            items.append((box, shapes, f["properties"], f["geometry"]["type"].endswith("Polygon")))
        _memory.update(stamp=stamp, items=items)
    return _memory["items"]


def _distance(shape: np.ndarray, lat: float, lon: float) -> float:
    scale = np.array([111.32 * math.cos(math.radians(lat)), 110.57])
    p = (shape - [lon, lat]) * scale
    if len(p) == 1:
        return float(np.hypot(*p[0]))
    a, d = p[:-1], np.diff(p, axis=0)
    t = np.clip(-(a * d).sum(1) / np.maximum((d * d).sum(1), 1e-12), 0, 1)[:, None]
    return float(np.hypot(*(a + t * d).T).min())


def contains(rings: list[np.ndarray], lat: float, lon: float) -> bool:
    """Even-odd rule over all the rings, so holes work."""
    odd = False
    for r in rings:
        x1, y1, x2, y2 = r[:-1, 0], r[:-1, 1], r[1:, 0], r[1:, 1]
        cross = (y1 > lat) != (y2 > lat)
        with np.errstate(divide="ignore", invalid="ignore"):
            at = x1 + (lat - y1) / (y2 - y1) * (x2 - x1)
        odd ^= bool((cross & (lon < at)).sum() % 2)
    return odd


def near(path: Path, lat: float, lon: float, km: float) -> list[dict[str, Any]]:
    """What is within some kilometres, nearest first; 0 inside an area."""
    d_lat, d_lon = km / 110, km / (111 * max(math.cos(math.radians(lat)), 0.05))
    found: dict[tuple, dict[str, Any]] = {}
    for (west, south, east, north), shapes, properties, area in load(path):
        if not (west - d_lon <= lon <= east + d_lon and south - d_lat <= lat <= north + d_lat):
            continue
        away = 0.0 if area and contains(shapes, lat, lon) else min(
            _distance(s, lat, lon) for s in shapes)
        key = (properties["kind"], properties.get("id") or properties["name"])
        if away <= km and (key not in found or away < found[key]["km"]):
            found[key] = properties | {"km": round(away, 1),
                                       "schematic": properties["kind"] in SCHEMATIC}
    return sorted(found.values(), key=lambda x: x["km"])

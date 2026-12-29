"""Where the smoke of a fire would go in the next hours, carried by the forecast wind.

The wind is that of the ICON-2I model, ten metres above the ground, one field an hour. Real smoke
rises, and higher up the wind is often stronger and turned: the band widens with distance to say
so. It tells where to look, not how much smoke arrives, nor that something is really burning.
"""

from __future__ import annotations

import bisect
import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from .config import Config
from .db import Database
from .geo import distance_km

HOURS = 6
STEP = 600  # seconds
REACH = 150  # km from home
RECENT = 12 * 3600  # a fire seen before this may well be out
WIDEN = 0.25  # half of the width, for each kilometre travelled: about 14 degrees a side
NARROW = 0.4  # km, at the fire
STILL = 10  # km in all the hours: less than this, and the smoke stays where it is
DEGREE = 111.2  # km


class Field:
    """The wind at any place and moment that the stored files cover."""

    def __init__(self, folder: Path, grid: dict[str, Any]) -> None:
        self.folder, self.grid = folder, grid
        self.hours = sorted(int(p.stem) for p in folder.glob("*.bin") if p.stem.isdigit())
        self.read: dict[int, np.ndarray] = {}

    def hour(self, ts: int) -> np.ndarray:
        if ts not in self.read:
            g = self.grid
            self.read[ts] = np.frombuffer((self.folder / f"{ts}.bin").read_bytes(), np.int8
                                          ).reshape(2, g["rows"], g["cols"])
        return self.read[ts]

    def at(self, lat: float, lon: float, ts: float) -> tuple[float, float] | None:
        """Metres a second towards east and north, or None outside the field."""
        g, i = self.grid, bisect.bisect_right(self.hours, ts)
        if i == 0 or (i == len(self.hours) and ts > self.hours[-1]):
            return None
        before, after = self.hours[i - 1], self.hours[min(i, len(self.hours) - 1)]
        if after - before > 3 * 3600:
            return None
        y, x = (lat - g["south"]) / g["tall"], (lon - g["west"]) / g["broad"]
        row, col = math.floor(y), math.floor(x)
        if not (0 <= row < g["rows"] - 1 and 0 <= col < g["cols"] - 1):
            return None
        fy, fx = y - row, x - col
        weights = np.array([[(1 - fy) * (1 - fx), (1 - fy) * fx], [fy * (1 - fx), fy * fx]])
        late = (ts - before) / (after - before) if after > before else 0.0
        u, v = (sum(share * float((self.hour(t)[k, row:row + 2, col:col + 2] * weights).sum())
                    for t, share in ((before, 1 - late), (after, late)) if share) * g["unit"]
                for k in (0, 1))
        return u, v


def field(db: Database, config: Config) -> Field | None:
    grid = json.loads(db.get_state("wind.grid") or "null")
    found = Field(config.data_dir / "wind", grid) if grid else None
    return found if found and found.hours else None


def trace(wind: Field, lat: float, lon: float, ts: float) -> list[tuple[float, float, float]]:
    """(lat, lon, km travelled) every ten minutes; it ends where the forecast does."""
    out, gone = [(lat, lon, 0.0)], 0.0
    for i in range(HOURS * 3600 // STEP):
        blow = wind.at(lat, lon, ts + i * STEP)
        if blow is None:
            break
        east, north = (x * STEP / 1000 for x in blow)
        lat += north / DEGREE
        lon += east / (DEGREE * math.cos(math.radians(lat)))
        gone += math.hypot(east, north)
        out.append((lat, lon, gone))
    return out


def half(gone: float) -> float:
    return NARROW + WIDEN * gone


def band(path: list[tuple[float, float, float]]) -> list[list[float]]:
    """The ring of the area that the smoke may touch, [lon, lat]."""
    left, right = [], []
    turn = 0.0
    for i, (lat, lon, gone) in enumerate(path):
        a, b = path[max(0, i - 1)], path[min(len(path) - 1, i + 1)]
        east = (b[1] - a[1]) * math.cos(math.radians(lat))
        north = b[0] - a[0]
        if math.hypot(east, north) > 1e-6:
            turn = math.atan2(east, north)
        wide = half(gone) / DEGREE
        dx, dy = wide * math.cos(turn), -wide * math.sin(turn)
        flat = math.cos(math.radians(lat))
        right.append([round(lon + dx / flat, 4), round(lat + dy, 4)])
        left.append([round(lon - dx / flat, 4), round(lat - dy, 4)])
    # A round end: the last half circle, from the right side to the left.
    lat, lon, gone = path[-1]
    wide, flat = half(gone) / DEGREE, math.cos(math.radians(lat))
    end = [[round(lon + wide * math.sin(turn + math.radians(a)) / flat, 4),
            round(lat + wide * math.cos(turn + math.radians(a)), 4)] for a in range(75, -90, -15)]
    return [*right, *end, *left[::-1], right[0]]


def arrives(path: list[tuple[float, float, float]], lat: float, lon: float) -> int | None:
    """After how many minutes the band touches a place."""
    for i, (y, x, gone) in enumerate(path):
        if distance_km(y, x, lat, lon) <= half(gone):
            return i * STEP // 60
    return None


def plumes(db: Database, config: Config, now: int) -> dict[str, Any]:
    """For each new heat source of the last hours near home, the smoke that leaves it now."""
    wind = field(db, config)
    out: list[dict[str, Any]] = []
    rows = [] if wind is None else db.rows(
        "SELECT entity, ts, lat, lon, data FROM snapshot WHERE source='fires' AND ts>=?",
        (now - RECENT,))
    near = sorted(((distance_km(config.lat, config.lon, r["lat"], r["lon"]), r["entity"], r,
                    json.loads(r["data"])) for r in rows), key=lambda x: x[:2])
    for km, _, r, data in [x for x in near if x[0] <= REACH and not x[3].get("familiar")][:12]:
        path = trace(wind, r["lat"], r["lon"], now)
        if len(path) < 7:  # less than an hour of wind
            continue
        hourly = path[::3600 // STEP]
        gone = distance_km(*path[0][:2], *path[-1][:2])
        facts = {"layer": "smoke", "fire": r["entity"], "ts": r["ts"], "mw": data["mw"],
                 "km": round(km, 1), "hours": round((len(path) - 1) * STEP / 3600, 1),
                 "gone": round(gone), "calm": path[-1][2] < STILL,
                 "home": arrives(path, config.lat, config.lon),
                 "path": [[round(x, 4), round(y, 4)] for y, x, _ in hourly]}
        out.append({"type": "Feature", "properties": facts,
                    "geometry": {"type": "Polygon", "coordinates": [band(path)]}})
        out.append({"type": "Feature", "properties": facts, "geometry": {
            "type": "Point", "coordinates": facts["path"][-1]}})
    return {"type": "FeatureCollection", "active": wind is not None, "features": out}


def reaches_home(db: Database, config: Config, lat: float, lon: float, now: int) -> bool | None:
    """Would smoke that leaves that place now touch the house? None without a wind field."""
    wind = field(db, config)
    path = trace(wind, lat, lon, now) if wind else []
    return None if len(path) < 7 else arrives(path, config.lat, config.lon) is not None

"""Fog: the satellite draws it, the airports say whether it touches the ground.

Meteosat tells low clouds from everything else, at night by what they radiate and by day by what
they reflect. From above, though, fog and a cloud 500 metres up look the same: over ten days of
December one place in five that the picture took for fog had clear air below, and more had only
mist. So each patch is fog only where the nearest airport under it, or a notice on a road, says so.
And high clouds hide what is below: there only the airports are left.

Tried by hiding one airport at a time: of 33 times that this said fog there was fog 27 times,
mist 3, clear air 3.
"""

from __future__ import annotations

import io
import json
import math
import re
import time
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any

import aiohttp
import numpy as np
from PIL import Image

from .. import radar
from ..db import Batch, Track
from ..geo import distance_km
from ..roads import Gazetteer
from .satellite import ATTRIBUTION, ROOT, NotReady, _Picture
from .weather import METAR

NIGHT, DAY = "mtg_fd:rgb_fog", "mtg_fd:rgb_cloudtype"
HIGH, WIDE = 1.6, 2.9  # degrees of latitude and longitude on each side: the plain of the Po
SIZE = 320  # pixels: about 1.1 km each on the ground
NEAR = 60  # km that the word of an airport reaches, inside the same patch
CLEAR, MIST, FOG = 0, 1, 2
COLOURS = [(1, (150, 160, 176)), (2, (255, 214, 120))]
# Names in the table of the roads that say little to a driver.
DULL = re.compile(r"area di servizio|area di parcheggio|tangenziale|raccordo|allacciamento|"
                  r"diramazione|barriera|cavalcavia|galleria|^p le ")
SMALL = re.compile(r"\b(Di|Del|Della|Dei|Da|In|E|Al|A)\b")
MOTORWAYS = ("A7", "A21", "A26", "A4", "A1", "A10", "A6", "A5",
             "A8", "A9", "A12", "A32", "A33", "A55")


def sun(ts: int, lat: float, lon: float) -> float:
    """Height of the sun in degrees, good to half a degree."""
    t = datetime.fromtimestamp(ts, UTC)
    a = 2 * math.pi * (t.timetuple().tm_yday - 1 + (t.hour - 12) / 24) / 365
    tilt = (0.006918 - 0.399912 * math.cos(a) + 0.070257 * math.sin(a)
            - 0.006758 * math.cos(2 * a) + 0.000907 * math.sin(2 * a))
    late = 229.18 * (0.000075 + 0.001868 * math.cos(a) - 0.032077 * math.sin(a)
                     - 0.014615 * math.cos(2 * a) - 0.040849 * math.sin(2 * a))
    hour = math.radians((t.hour * 60 + t.minute + late + 4 * lon) / 4 - 180)
    here = math.radians(lat)
    return math.degrees(math.asin(math.sin(here) * math.sin(tilt)
                                  + math.cos(here) * math.cos(tilt) * math.cos(hour)))


def low_clouds(rgba: np.ndarray, height: float) -> np.ndarray:
    """Where the picture shows low clouds. Limits tried against 18 airports for ten days."""
    r, g, b = (rgba[..., i].astype(int) for i in range(3))
    if height < 0:
        return (g >= 110) & (b >= 100) & (r >= 110)
    return (r < 110) & (b >= g - 10) & (g - r >= (12 if height < 12 else 28))  # not snow


def report(m: dict[str, Any]) -> dict[str, Any] | None:
    """What an airport says: how far one can see, and how high the clouds are."""
    if m.get("visib") in (None, ""):
        return None
    metres = round(float(str(m["visib"]).rstrip("+")) * 1609, -1)
    base = min((c["base"] for c in m.get("clouds") or [] if c.get("base") is not None
                and c["cover"] in ("BKN", "OVC", "OVX", "VV")), default=None)
    level = FOG if metres < 1000 else MIST if metres < 5000 or (base or 9999) <= 500 else CLEAR
    return {"code": m["icaoId"], "lat": m["lat"], "lon": m["lon"], "ts": m["obsTime"],
            "metres": int(metres), "base": None if base is None else round(base * 0.3048),
            "level": level}


def patches(mask: np.ndarray) -> np.ndarray:
    """A number for each connected patch, 0 outside."""
    out = np.zeros(mask.shape, np.int32)
    number = 0
    for row, col in zip(*np.nonzero(mask), strict=True):
        if out[row, col]:
            continue
        number += 1
        out[row, col] = number
        todo = [(row, col)]
        while todo:
            i, j = todo.pop()
            for a, b in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if (0 <= a < mask.shape[0] and 0 <= b < mask.shape[1] and mask[a, b]
                        and not out[a, b]):
                    out[a, b] = number
                    todo.append((a, b))
    return out


def judge(mask: np.ndarray, witnesses: list[tuple[float, float, int]], lat: np.ndarray,
          lon: np.ndarray) -> np.ndarray:
    """1 where clouds are low, 2 where the nearest witness under the same patch finds fog."""
    grid = mask.astype(np.uint8)
    number = patches(mask)
    flat = 111.2 * math.cos(math.radians(float(lat.mean())))
    best = np.full(mask.shape, float(NEAR))
    for a, b, level in witnesses:
        far = np.hypot((lat[:, None] - a) * 111.2, (lon[None, :] - b) * flat)
        mine = set(number[(far <= 6) & (number > 0)].tolist())
        closer = np.isin(number, list(mine)) & (far < best) if mine else np.zeros_like(mask)
        grid[closer] = 2 if level == FOG else 1
        best[closer] = far[closer]
    return grid


class Fog(_Picture):
    name = "fog"
    interval = 900
    max_data_age = 5400
    step = 600
    local = True
    attribution = (ATTRIBUTION.format(time.gmtime().tm_year)
                   + "; airport reports from NOAA aviationweather.gov")

    def box(self) -> tuple[float, float, float, float]:
        lat, lon = round(self.config.lat, 1), round(self.config.lon, 1)
        return lat - HIGH, lon - WIDE, lat + HIGH, lon + WIDE

    def axes(self) -> tuple[np.ndarray, np.ndarray]:
        """Latitude of each row and longitude of each column."""
        south, west, north, east = self.box()
        top, bottom = radar.mercator_y(north), radar.mercator_y(south)
        part = (np.arange(SIZE) + 0.5) / SIZE
        lat = np.array([radar.inverse_y(top - p * (top - bottom)) for p in part])
        return lat, west + part * (east - west)

    async def photograph(self, layer: str) -> tuple[int, np.ndarray]:
        self.layer = layer
        ts, (south, west, north, east) = await self.newest(), self.box()
        async with self.session.get(f"{ROOT}/wms", params={
                "service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": layer,
                "styles": "", "format": "image/png", "crs": "EPSG:3857",
                "bbox": ",".join(f"{v * 1000:.0f}" for v in (
                    radar.mercator_x(west), radar.mercator_y(south), radar.mercator_x(east),
                    radar.mercator_y(north))), "width": str(SIZE), "height": str(SIZE),
                "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))},
                timeout=aiohttp.ClientTimeout(total=90)) as response:
            body = await response.read()
            if response.status != 200 or not body.startswith(b"\x89PNG"):
                raise NotReady(f"answer {response.status}")
        return ts, np.asarray(Image.open(io.BytesIO(body)).convert("RGBA"))

    async def collect(self) -> Batch:
        now, c = int(time.time()), self.config
        south, west, north, east = self.box()
        _, body, _ = await self.get(METAR, params={
            "format": "json", "bbox": f"{south:.1f},{west:.1f},{north:.1f},{east:.1f}"})
        airports = [r for m in json.loads(body or b"[]") if (r := report(m))
                    and now - r["ts"] < 5400]
        old = json.loads(self.db.get_state("fog") or "{}")
        height, problem = sun(now, c.lat, c.lon), ""
        mask, seen = None, 0
        if not -4 <= height <= 4:  # at dawn and dusk neither picture can be read
            try:
                seen, rgba = await self.photograph(NIGHT if height < 0 else DAY)
                if now - seen < 5400:
                    mask = low_clouds(rgba, sun(seen, c.lat, c.lon))
            except (NotReady, aiohttp.ClientError, TimeoutError, ValueError) as exc:
                problem = f"; PARTIAL, missing the picture, {type(exc).__name__}"
        path = c.data_dir / "fog.npy"
        if mask is not None:
            np.save(path, mask)
        elif path.is_file() and now - old.get("seen", 0) < 2 * 3600:
            mask, seen = np.load(path), old["seen"]  # fog does not go away in an hour
        else:
            mask, seen = np.zeros((SIZE, SIZE), bool), 0
        state = self.build(mask, airports, self.notices(now), now) | {"seen": seen}
        self.db.set_state("fog", json.dumps(state))
        foggy = [a for a in airports if a["level"] == FOG]
        return Batch(
            snapshot=[Track(a["code"], a["ts"], a["lat"], a["lon"],
                            {k: a[k] for k in ("metres", "base", "level")}
                            | {"name": self.names().get(a["code"], a["code"])}) for a in airports],
            data_ts=max((a["ts"] for a in airports), default=now),
            note=f"fog at {len(foggy)} of {len(airports)} airports, {len(state['roads'])} "
                 f"stretches of motorway{problem}")

    @staticmethod
    @cache
    def names() -> dict[str, str]:
        return json.loads((Path(__file__).parent.parent / "airports.json").read_text("utf-8"))

    def notices(self, now: int) -> list[dict[str, Any]]:
        """Fog told by the traffic service, where it says."""
        out = []
        for r in self.db.rows("SELECT lat, lon, data FROM events WHERE kind='road' AND ts > ? AND "
                              "lat IS NOT NULL", (now - 3 * 3600,)):
            data = json.loads(r["data"])
            if "nebbia" in data.get("text", "").lower() and data.get("what") != "cleared" and (
                    data.get("end") or now + 1) > now:
                out.append({"lat": r["lat"], "lon": r["lon"],
                            "road": data.get("road", "").split(" ")[0]})
        return out

    def build(self, mask: np.ndarray, airports: list[dict[str, Any]],
              notices: list[dict[str, Any]], now: int) -> dict[str, Any]:
        c, (lat, lon) = self.config, self.axes()
        grid = judge(mask, [(a["lat"], a["lon"], a["level"]) for a in airports]
                     + [(n["lat"], n["lon"], FOG) for n in notices], lat, lon)
        part = c.data_dir / "fog.part"
        part.write_bytes(radar.png(np.where(grid > 0, grid, np.nan), COLOURS))
        part.replace(c.data_dir / "fog.png")
        south, west, north, east = self.box()
        ground = [(x["lat"], x["lon"]) for x in [*notices, *(
            a for a in airports if a["level"] == FOG)]]

        def at(a: float, b: float) -> int:
            i, j = int(np.abs(lat - a).argmin()), int(np.abs(lon - b).argmin())
            if any(distance_km(a, b, *g) <= 6 for g in ground):
                return 2
            return int(grid[i, j]) if south <= a <= north and west <= b <= east else 0

        rows, cols = np.nonzero(grid == 2)
        flat = 111.2 * math.cos(math.radians(c.lat))
        away = np.hypot((lat[rows] - c.lat) * 111.2, (lon[cols] - c.lon) * flat)
        nearest = [(float(away.min()), float(lat[rows[away.argmin()]]),
                    float(lon[cols[away.argmin()]]))] if len(away) else []
        nearest += [(distance_km(c.lat, c.lon, *g), *g) for g in ground]
        close = min(nearest, default=None)
        return {"ts": now, "corners": [[west, north], [east, north], [east, south],
                                       [west, south]],
                "home": at(c.lat, c.lon), "near": close and {
                    "km": round(close[0]), "lat": round(close[1], 3), "lon": round(close[2], 3)},
                "roads": self.motorways(at)}

    def motorways(self, at: Any) -> list[dict[str, Any]]:
        """The stretches between junctions that lie in the fog, for the motorways around home."""
        path = self.config.data_dir / "road-table.json"
        if not path.is_file():
            return []
        if not (roads := getattr(self, "kept", None)):
            book = Gazetteer.read(path)
            roads = self.kept = {name: self.line(book._road(name)) for name in MOTORWAYS}
        out = []
        for name, line in roads.items():
            run: list[tuple[str, float, float]] = []
            for point in [*line, None]:
                if point and at(point[1], point[2]) == 2:
                    run.append(point)
                    continue
                if run:
                    km = sum(distance_km(*a[1:], *b[1:])
                             for a, b in zip(run, run[1:], strict=False))
                    middle = run[len(run) // 2]
                    out.append({"road": name, "from": run[0][0], "to": run[-1][0],
                                "km": round(km), "lat": middle[1], "lon": middle[2],
                                "path": [[p[2], p[1]] for p in run], "away": round(min(
                                    distance_km(self.config.lat, self.config.lon, *p[1:])
                                    for p in run))})
                run = []
        return sorted(out, key=lambda r: r["away"])

    def line(self, points: dict[str, list[float]]) -> list[tuple[str, float, float]]:
        """The junctions of a motorway one after the other, within 200 km from home."""
        c = self.config
        left = [(SMALL.sub(lambda m: m[0].lower(), name.title()), a, b)
                for name, (a, b) in points.items()
                if not DULL.search(name) and distance_km(c.lat, c.lon, a, b) <= 200]
        if not left:
            return []
        far = max(left, key=lambda p: distance_km(c.lat, c.lon, *p[1:]))
        out = [far]
        left.remove(far)
        while left:
            after = min(left, key=lambda p: distance_km(*out[-1][1:], *p[1:]))
            left.remove(after)
            out.append(after)
        return out

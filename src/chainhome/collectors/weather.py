"""Weather in the cities around home, and a map of air pollution.

Temperature, pressure and wind come from the nearest airport when there is one (METAR, measured);
otherwise, like all rain amounts, from the Open-Meteo model. Air pollution is the CAMS European
model through Open-Meteo: a calculation, not a measurement, on a grid of about 11 km.

Open-Meteo is free for non-commercial use up to 10,000 calls a day, and a place may count as a
call. Cities (at most 60, twice an hour) and air (about 270 points, eight times a day) stay near
5,000.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any

import numpy as np

from .. import radar
from ..cities import CITIES
from ..collector import Collector, parse_utc
from ..db import Batch, Sample, Track
from ..geo import distance_km

FORECAST = "https://api.open-meteo.com/v1/forecast"
AIR = "https://air-quality-api.open-meteo.com/v1/air-quality"
METAR = "https://aviationweather.gov/api/data/metar"
REACH, MOST = 500, 60  # km from home, cities
AIRPORT = 25  # km: farther than this it is other weather
CLOSE = 150  # km: a history is kept for these cities only
NOW = "temperature_2m,relative_humidity_2m,precipitation,weather_code,pressure_msl," \
      "wind_speed_10m,wind_direction_10m,wind_gusts_10m"


def around(lat: float, lon: float) -> list[tuple[str, float, float]]:
    """The nearest cities, home region first."""
    near = [(distance_km(lat, lon, float(a), float(b)), name, float(a), float(b))
            for name, a, b in CITIES]
    return [c[1:] for c in sorted(near)[:MOST] if c[0] <= REACH]


class Weather(Collector):
    name = "weather"
    interval = 1800
    max_data_age = 7200
    attribution = "Open-Meteo, CC BY 4.0; airport reports from NOAA aviationweather.gov"

    async def collect(self) -> Batch:
        c = self.config
        cities = around(c.lat, c.lon)
        d = REACH / 111
        e = d / math.cos(math.radians(c.lat))
        params = {"format": "json",
                  "bbox": f"{c.lat - d:.1f},{c.lon - e:.1f},{c.lat + d:.1f},{c.lon + e:.1f}"}
        model = airports = None
        problems = []
        try:
            _, body, _ = await self.get(FORECAST, params={
                "latitude": ",".join(f"{x[1]}" for x in cities),
                "longitude": ",".join(f"{x[2]}" for x in cities), "current": NOW})
            model = json.loads(body)
        except Exception as exc:  # either half is worth having alone
            problems.append(f"model: {type(exc).__name__}")
        try:
            _, body, _ = await self.get(METAR, params=params)
            airports = json.loads(body)
        except Exception as exc:
            problems.append(f"airports: {type(exc).__name__}")
        if len(problems) == 2:
            raise RuntimeError("; ".join(problems))
        batch = self.build(cities, model, airports or [], int(time.time()))
        if problems:
            batch.note += "; PARTIAL " + problems[0]
        return batch

    def build(self, cities: list, model: Any, airports: list[dict[str, Any]], now: int) -> Batch:
        batch = Batch(snapshot=[])
        fresh = [a for a in airports if a.get("temp") is not None and now - a["obsTime"] < 5400]
        if isinstance(model, dict):  # one place comes back without a list
            model = [model]
        measured = 0
        for i, (name, lat, lon) in enumerate(cities):
            data: dict[str, Any] = {}
            ts = now
            if model:
                cur = model[i]["current"]
                ts = parse_utc(cur["time"])
                data = {
                    "temp": cur["temperature_2m"], "humidity": cur["relative_humidity_2m"],
                    "rain": cur["precipitation"], "code": cur["weather_code"],
                    "pressure": cur["pressure_msl"], "wind": cur["wind_speed_10m"],
                    "wind_from": cur["wind_direction_10m"], "gusts": cur["wind_gusts_10m"],
                }
            near = min(fresh, default=None,
                       key=lambda a: distance_km(lat, lon, a["lat"], a["lon"]))
            if near and distance_km(lat, lon, near["lat"], near["lon"]) <= AIRPORT:
                measured += 1
                ts = near["obsTime"]
                data |= {"temp": near["temp"], "station": near["name"].split(",")[0]}
                if near.get("altim"):
                    data["pressure"] = near["altim"]
                if near.get("wspd") is not None:
                    data["wind"] = round(near["wspd"] * 1.852)
                    data["wind_from"] = near["wdir"] if isinstance(near["wdir"], int) else None
                    data["gusts"] = round(near["wgst"] * 1.852) if near.get("wgst") else None
                if near.get("wxString"):
                    data["wx"] = near["wxString"]
            if not data:
                continue
            data = {k: v for k, v in data.items() if v is not None}
            batch.snapshot.append(Track(name, ts, lat, lon, data))
            if distance_km(self.config.lat, self.config.lon, lat, lon) <= CLOSE:
                batch.samples += [Sample(f"{k}/{name}", ts, data[k])
                                  for k in ("temp", "rain", "pressure", "wind") if k in data]
        if not batch.snapshot:
            raise ValueError("no weather for any city")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = f"{len(batch.snapshot)} cities, {measured} measured at an airport"
        return batch


# For each substance: field, name, unit and the limits of the European Air Quality Index.
SUBSTANCES: dict[str, tuple[str, str, tuple[int, ...]]] = {
    "pm2_5": ("PM2.5", "µg/m³", (0, 5, 15, 50, 90, 140)),
    "pm10": ("PM10", "µg/m³", (0, 15, 45, 120, 195, 270)),
    "nitrogen_dioxide": ("NO₂", "µg/m³", (0, 10, 25, 60, 100, 150)),
    "ozone": ("Ozone", "µg/m³", (0, 60, 100, 120, 160, 180)),
}
WORDS = ("good", "fair", "moderate", "poor", "very poor", "extremely poor")
COLOURS = ((80, 200, 190), (110, 200, 120), (235, 215, 80), (245, 120, 90), (190, 50, 80),
           (130, 60, 150))
STEP = 0.4  # degrees between two points
SPAN = (2.4, 4.0)  # degrees of latitude and longitude on each side of home
PIXEL = 4  # each picture pixel covers this many radar pixels, about 2 km


class Air(Collector):
    name = "air"
    interval = 3 * 3600
    max_data_age = 6 * 3600
    attribution = "CAMS European air quality, Copernicus, through Open-Meteo, CC BY 4.0"

    def axes(self) -> tuple[list[float], list[float]]:
        def axis(middle: float, span: float) -> list[float]:
            start = round((middle - span) / STEP) * STEP
            return [round(start + i * STEP, 1) for i in range(int(2 * span / STEP) + 1)]

        return axis(self.config.lat, SPAN[0]), axis(self.config.lon, SPAN[1])

    async def collect(self) -> Batch:
        lats, lons = self.axes()
        points = [(a, b) for a in lats for b in lons]
        docs = []
        for i in range(0, len(points), 100):  # longer addresses are refused
            part = points[i:i + 100]
            _, body, _ = await self.get(AIR, params={
                "latitude": ",".join(str(p[0]) for p in part),
                "longitude": ",".join(str(p[1]) for p in part),
                "current": ",".join(SUBSTANCES), "domains": "cams_europe"})
            docs += json.loads(body)
            await asyncio.sleep(1)
        batch, state = await asyncio.to_thread(self.build, docs)
        self.db.set_state("air", json.dumps(state))
        return batch

    def build(self, docs: list[dict[str, Any]]) -> tuple[Batch, dict[str, Any]]:
        """Runs in another thread, so it must not touch the database."""
        lats, lons = self.axes()
        shape = (len(lats), len(lons))
        if len(docs) != shape[0] * shape[1]:
            raise ValueError(f"{len(docs)} points instead of {shape[0] * shape[1]}")
        ts = parse_utc(docs[0]["current"]["time"])
        folder = self.config.data_dir / "air"
        folder.mkdir(parents=True, exist_ok=True)
        home = (self.config.lat, self.config.lon)
        batch, state = Batch(data_ts=ts), {"ts": ts, "lats": lats, "lons": lons, "values": {}}
        notes = []
        for key, (label, _, limits) in SUBSTANCES.items():
            grid = np.array([d["current"][key] for d in docs], np.float32).reshape(shape)
            picture, corners = draw(grid, lats, lons, limits)
            part = folder / f"{key}.part"
            part.write_bytes(picture)
            part.replace(folder / f"{key}.png")
            state["values"][key] = [[None if math.isnan(v) else round(float(v), 1) for v in row]
                                    for row in grid]
            state["corners"] = corners
            here = value_at(state, key, *home)
            if here is not None:
                batch.samples.append(Sample(f"{key}/home", ts, here))
                notes.append(f"{label} {here:g}")
        batch.note = "at home: " + ", ".join(notes)
        return batch, state


def interpolate(grid: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> np.ndarray:
    """Smooth passage between the points of the grid; NaN outside."""
    r = np.clip(np.floor(rows).astype(int), 0, grid.shape[0] - 2)
    c = np.clip(np.floor(cols).astype(int), 0, grid.shape[1] - 2)
    a, b = rows - r, cols - c
    out = (grid[r, c] * (1 - a) * (1 - b) + grid[r + 1, c] * a * (1 - b)
           + grid[r, c + 1] * (1 - a) * b + grid[r + 1, c + 1] * a * b)
    outside = (rows < 0) | (cols < 0) | (rows > grid.shape[0] - 1) | (cols > grid.shape[1] - 1)
    return np.where(outside, np.nan, out)


def value_at(state: dict[str, Any], key: str, lat: float, lon: float) -> float | None:
    grid = np.array(state["values"][key], np.float32)
    row = np.array([(lat - state["lats"][0]) / STEP])
    col = np.array([(lon - state["lons"][0]) / STEP])
    value = float(interpolate(grid, row, col)[0])
    return None if math.isnan(value) else round(value, 1)


def draw(
    grid: np.ndarray, lats: list[float], lons: list[float], limits: tuple[int, ...]
) -> tuple[bytes, list[list[float]]]:
    """A picture with twelve shades, two for each class of the index."""
    size = radar.PIXEL * PIXEL
    west, north = radar.mercator_x(lons[0]), radar.mercator_y(lats[-1])
    width = int((radar.mercator_x(lons[-1]) - west) / size)
    height = int((north - radar.mercator_y(lats[0])) / size)
    x = west + (np.arange(width) + 0.5) * size
    y = north - (np.arange(height) + 0.5) * size
    lon = np.degrees(x / radar.MERCATOR)
    lat = np.degrees(np.arctan(np.sinh(y / radar.MERCATOR)))
    rows = np.repeat(((lat - lats[0]) / STEP)[:, None], width, 1)
    cols = np.repeat(((lon - lons[0]) / STEP)[None, :], height, 0)
    scale = []
    for i, low in enumerate(limits):
        high = limits[i + 1] if i + 1 < len(limits) else low * 1.5
        after = COLOURS[min(i + 1, len(COLOURS) - 1)]
        middle = tuple((a + b) // 2 for a, b in zip(COLOURS[i], after, strict=True))
        scale += [(low, COLOURS[i]), ((low + high) / 2, middle)]
    corners = [[round(math.degrees(a / radar.MERCATOR), 6), round(radar.inverse_y(b), 6)]
               for a, b in ((west, north), (west + width * size, north),
                            (west + width * size, north - height * size),
                            (west, north - height * size))]
    return radar.png(interpolate(grid, rows, cols), scale), corners

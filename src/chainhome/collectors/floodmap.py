"""Water on the ground seen by the radar of Sentinel-1, which looks through clouds and at night.

The Global Flood Monitoring of Copernicus turns each pass into a map within a few hours. Around
Tortona there is a pass about every other day. From March to June the rice fields are flooded on
purpose, over more than 100 km2, so the size alone says nothing. What tells them apart is the
place: in the floods of November 2019 and October 2020 the water stood almost only in the official
flood zones of the rivers, in the spring of 2026 for two thirds outside them.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import time
from datetime import UTC, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .. import radar
from ..collector import Collector, parse_utc
from ..db import Batch, Event, Sample
from ..geo import distance_km
from .exposed import HALF, SIDE, mercator

URL = "https://geoserver.gfm.eodc.eu/geoserver/gfm/wms"
DAYS = 10  # kept, and read at the first start
LATE = 8 * 3600  # the scenes of one pass come out one at a time, within this time
LEAST, SHARE = 3.0, 0.6  # km2 in the flood zones, and their part of all the water, for a flood
BLOCK = 32  # pixels: the map is searched in squares of about one mile
COLOURS = [(1, (150, 170, 190)), (2, (40, 200, 255))]  # fields, and water along the rivers


def read(body: bytes) -> np.ndarray:
    """Where the picture is painted, even faintly as the tracks of the satellite are."""
    return np.asarray(Image.open(io.BytesIO(body)).convert("RGBA"))[..., 3] > 50


@cache
def towns() -> list[tuple[str, float, float]]:
    kept = json.loads((Path(__file__).parent.parent / "towns.json").read_text("utf-8"))
    return [(t[0], t[1], t[2]) for t in kept if t[3] >= 1000]


class FloodMap(Collector):
    name = "flood_seen"
    interval = 3600
    max_data_age = 5 * 86400
    local = True  # it needs the Italian map of the flood zones
    attribution = "Copernicus Emergency Management Service, Global Flood Monitoring, CC BY 4.0"

    def box(self) -> tuple[float, float, float, float]:
        """The same square as the flood zones, rounded: the service never learns where home is."""
        lat, lon = round(self.config.lat, 1), round(self.config.lon, 1)
        wide = HALF / math.cos(math.radians(lat))
        return lat - HALF, lon - wide, lat + HALF, lon + wide

    async def ask(self, layer: str, day: str, side: int, **more: str) -> bytes:
        south, west, north, east = self.box()
        (x0, y0), (x1, y1) = mercator(south, west), mercator(north, east)
        _, body, headers = await self.get(URL, params={
            "service": "WMS", "version": "1.1.1", "request": "GetMap", "styles": "",
            "layers": layer, "srs": "EPSG:3857", "time": day,
            "bbox": f"{x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f}", "width": str(side),
            "height": str(side), "format": "image/png", "transparent": "true", **more})
        await asyncio.sleep(0.5)
        if not more and "image/png" not in headers.get("Content-Type", ""):
            raise ValueError("the map did not answer with a picture")
        return body

    async def passes(self, day: str) -> list[int]:
        """When the satellite passed over any part of the square."""
        layer = "observed_flood_extent_footprint"
        body = await self.ask(layer, day, 101, request="GetFeatureInfo", query_layers=layer,
                              x="50", y="50", info_format="application/json",
                              feature_count="50", buffer="50")
        return sorted({parse_utc(f["properties"]["sensing_date"])
                       for f in json.loads(body)["features"]})

    def zones(self) -> np.ndarray | None:
        path = self.config.data_dir / "flood.png"
        if not path.is_file():
            return None
        grid = np.asarray(Image.open(path))
        return grid if grid.shape == (SIDE, SIDE) else None

    async def collect(self) -> Batch:
        if (zones := self.zones()) is None:
            raise RuntimeError("waiting for the map of the flood zones")
        now = int(time.time())
        state = json.loads(self.db.get_state("flood_seen") or '{"days": {}}')
        days, today = state["days"], datetime.now(UTC).date()
        back = 1 if days else DAYS - 1
        folder = self.config.data_dir / "flood_seen"
        folder.mkdir(parents=True, exist_ok=True)
        batch = Batch()
        for day in (str(today - timedelta(days=i)) for i in range(back, -1, -1)):
            old = days.get(day)
            track = await self.ask("sentinel_1_footprint", day, 256)
            digest = hashlib.sha256(track).hexdigest()[:16]
            if not read(track).any() or (old and old["digest"] == digest and (
                    old["read"] > old["ts"] + LATE or now - old["read"] < 3 * 3600)):
                continue
            if not (when := await self.passes(day)):
                continue  # it has passed, the map is not out yet
            water = read(await self.ask("observed_flood_extent", day, SIDE))
            hidden = read(await self.ask("exclusion_mask", day, SIDE))
            one = self.measure(water, hidden, self.larger(read(track)), zones)
            days[day] = one | {"ts": when[-1], "passes": when, "digest": digest, "read": now}
            part = folder / f"{day}.part"
            part.write_bytes(radar.png(np.where(water, np.where(zones > 0, 2, 1), np.nan),
                                       COLOURS))
            part.replace(folder / f"{day}.png")
            batch.samples.append(Sample("km2/rivers", when[-1], one["rivers"]))
            batch.samples.append(Sample("km2/all", when[-1], one["km2"]))
            if one["flood"]:
                top = one["places"][0]
                batch.events.append(Event(
                    uid=f"flood-{day}", kind="water_seen", ts=when[-1], severity=2,
                    lat=top["lat"], lon=top["lon"], data={
                        "km2": one["rivers"], "towns": [p["town"] for p in one["places"]]},
                    title=f"Flood seen from space, {one['rivers']:.0f} km² along the rivers"))
        for day in sorted(days)[:-DAYS]:
            del days[day]
            (folder / f"{day}.png").unlink(missing_ok=True)
        south, west, north, east = self.box()
        state["corners"] = [[west, north], [east, north], [east, south], [west, south]]
        self.db.set_state("flood_seen", json.dumps(state))
        if days:
            last = days[max(days)]
            batch.data_ts = last["ts"]
            batch.note = (f"last pass: {last['rivers']} km² of water in the flood zones of "
                          f"{last['km2']} seen; {last['seen']}% of the zones visible")
        else:
            batch.note = f"no pass in {DAYS} days"
        return batch

    @staticmethod
    def larger(small: np.ndarray) -> np.ndarray:
        return small.repeat(SIDE // len(small), 0).repeat(SIDE // len(small), 1)

    def measure(self, water: np.ndarray, hidden: np.ndarray, seen: np.ndarray,
                zones: np.ndarray) -> dict[str, Any]:
        south, _, north, _ = self.box()
        pixel = ((north - south) * 111.2 / SIDE) ** 2
        rivers, possible = water & (zones > 0), zones > 0
        km2, along = water.sum() * pixel, rivers.sum() * pixel
        return {"km2": round(float(km2), 1), "rivers": round(float(along), 1),
                "seen": round(100 * float((possible & seen & ~hidden).sum())
                              / max(1, int(possible.sum()))),
                "flood": bool(along >= LEAST and along >= SHARE * km2),
                "places": self.places(rivers, pixel)}

    def places(self, water: np.ndarray, pixel: float) -> list[dict[str, Any]]:
        """The towns near most of the water."""
        south, west, north, east = self.box()
        n = SIDE // BLOCK
        sums = water.reshape(n, BLOCK, n, BLOCK).sum((1, 3)) * pixel
        out: dict[str, dict[str, Any]] = {}
        y0, y1 = mercator(south, west)[1], mercator(north, east)[1]
        for i, j in zip(*np.nonzero(sums >= 0.1), strict=True):
            lon = west + (j + 0.5) / n * (east - west)
            lat = radar.inverse_y((y1 - (i + 0.5) / n * (y1 - y0)) / 1000)
            town = min(towns(), key=lambda t: (t[1] - lat) ** 2 + ((t[2] - lon) * 0.7) ** 2)
            one = out.setdefault(town[0], {"town": town[0], "km2": 0.0, "lat": 0.0, "lon": 0.0})
            part = float(sums[i, j])
            one["lat"] += lat * part
            one["lon"] += lon * part
            one["km2"] += part
        for one in out.values():
            one["lat"], one["lon"] = (round(one[k] / one["km2"], 3) for k in ("lat", "lon"))
            one["km2"] = round(one["km2"], 1)
            one["km"] = round(distance_km(self.config.lat, self.config.lon, one["lat"],
                                          one["lon"]))
        return sorted(out.values(), key=lambda p: -p["km2"])[:6]

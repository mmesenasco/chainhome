"""Lightning and clouds seen by Meteosat Third Generation, through EUMETView.

The service gives pictures, not numbers. For lightning the colour of a pixel says how many flashes
lit that place in five minutes, from 1 to 20 or more, so the number is read back from the colour.
When a time is missing the service silently answers with the picture before, so first it is asked
for its newest time, and then a picture equal to the previous one is thrown away.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import math
import re
import time
from pathlib import Path
from typing import Any

import aiohttp
import numpy as np
from PIL import Image

from .. import radar
from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Cell, Event, Sample
from ..geo import distance_km

ROOT = "https://view.eumetsat.int/geoserver"
PIXEL = 4.0  # km on the projection
NEWEST = re.compile(r'name="time"[^>]*default="([^"]+)"')
KEEP = 25 * 3600
FRAME = re.compile(r"(\d{9,11})\.png")
ATTRIBUTION = "Contains modified EUMETSAT Meteosat imagery {}, CC BY 4.0"
# Colours of 1 to 20 flashes, read from the legend of the service.
FLASHES = np.array([
    (255, 255, 201), (255, 246, 182), (255, 237, 162), (255, 230, 146), (254, 221, 129),
    (254, 210, 111), (254, 195, 94), (254, 178, 76), (254, 165, 70), (253, 148, 63),
    (253, 131, 57), (252, 102, 49), (252, 79, 42), (242, 56, 36), (230, 34, 29), (219, 20, 29),
    (201, 8, 34), (188, 0, 37), (161, 0, 38), (139, 0, 38)], np.int32)


class NotReady(Exception):
    pass


class _Picture(Collector):
    layer: str
    step: int
    attribution = ATTRIBUTION.format(time.gmtime().tm_year)

    def frame(self) -> tuple[tuple[float, float, float, float], int, int]:
        """West, south, east, north in projected kilometres; width and height in pixels."""
        south, west, north, east = self.config.theatre
        box = (radar.mercator_x(west), radar.mercator_y(south),
               radar.mercator_x(east), radar.mercator_y(min(north, 75)))
        return box, round((box[2] - box[0]) / PIXEL), round((box[3] - box[1]) / PIXEL)

    async def picture(self, ts: int) -> bytes:
        box, width, height = self.frame()
        params = {
            "service": "WMS", "version": "1.3.0", "request": "GetMap", "layers": self.layer,
            "styles": "", "format": "image/png", "transparent": "true", "crs": "EPSG:3857",
            "bbox": ",".join(f"{x * 1000:.0f}" for x in box), "width": str(width),
            "height": str(height), "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)),
        }
        async with self.session.get(f"{ROOT}/wms", params=params,
                                    timeout=aiohttp.ClientTimeout(total=90)) as response:
            if response.status == 429:
                raise RateLimited(1800)
            body = await response.read()
            # A time that does not exist gives an XML message, or an error of the proxy in front.
            if response.status != 200 or not body.startswith(b"\x89PNG"):
                raise NotReady(f"answer {response.status}")
        return body

    async def newest(self) -> int:
        url = f"{ROOT}/{self.layer.replace(':', '/')}/wms"
        _, body, _ = await self.get(url, params={
            "service": "WMS", "version": "1.3.0", "request": "GetCapabilities"})
        found = NEWEST.search(body.decode("utf-8", "replace"))
        if not found:
            raise ValueError("the service does not say its newest time")
        return parse_utc(found[1])

    async def news(self, now: int, first: int, most: int) -> list[tuple[int, bytes]]:
        """The pictures that came out since the last run, oldest first."""
        last, seen = json.loads(self.db.get_state(f"{self.name}.last") or "[0, null]")
        newest = await self.newest()
        ts = max(last + self.step, (now - first) // self.step * self.step)
        out: list[tuple[int, bytes]] = []
        while ts <= newest and len(out) < most:
            try:
                body = await self.picture(ts)
            except NotReady:
                if not out and ts == newest:
                    raise
                body = b""
            digest = hashlib.sha256(body).hexdigest()
            if body and digest != seen:
                out.append((ts, body))
                seen = digest
            last = ts
            ts += self.step
            await asyncio.sleep(0.5)
        self.pending = json.dumps([last, seen])
        return out


def read_flashes(body: bytes, box: tuple[float, float, float, float]) -> dict[str, int]:
    """Strongest activity in each tenth of a degree, as 'lat,lon' of its centre."""
    rgba = np.asarray(Image.open(io.BytesIO(body)).convert("RGBA"), np.int32)
    rows, cols = np.nonzero(rgba[:, :, 3] > 200)
    if not len(rows):
        return {}
    colours = rgba[rows, cols, :3]
    count = ((colours[:, None, :] - FLASHES[None]) ** 2).sum(2).argmin(1) + 1
    height, width = rgba.shape[:2]
    x = box[0] + (cols + 0.5) * (box[2] - box[0]) / width
    y = box[3] - (rows + 0.5) * (box[3] - box[1]) / height
    lon = np.round(np.degrees(x / radar.MERCATOR), 1)
    lat = np.round(np.degrees(np.arctan(np.sinh(y / radar.MERCATOR))), 1)
    out: dict[str, int] = {}
    for a, b, n in zip(lat, lon, count, strict=True):
        key = f"{a:.1f},{b:.1f}"
        out[key] = max(out.get(key, 0), int(n))
    return out


class Lightning(_Picture):
    name = "lightning"
    layer = "mtg_fd:li_afa"
    step = 300
    interval = 420
    max_data_age = 3600
    cell_days = 14
    NEAR, OVERHEAD = 50, 15  # km from home
    PAUSE = 2700  # a storm is over after this long without flashes

    async def collect(self) -> Batch:
        now = int(time.time())
        found = await self.news(now, 3600, 12)
        box, _, _ = self.frame()
        read = [(ts, await asyncio.to_thread(read_flashes, body, box)) for ts, body in found]
        storm = json.loads(self.db.get_state("lightning.storm") or "null")
        batch, storm = self.build(read, storm)
        self.db.set_state("lightning.storm", json.dumps(storm))
        self.db.set_state("lightning.last", self.pending)
        if not found:
            batch.data_ts = json.loads(self.pending)[0]
            batch.note = "no new picture yet"
        return batch

    def build(self, read: list[tuple[int, dict[str, int]]], storm: dict[str, Any] | None
              ) -> tuple[Batch, dict[str, Any] | None]:
        batch = Batch()
        c = self.config
        near = 0
        for ts, cells in read:
            batch.data_ts = ts
            batch.cells += [Cell(k, ts, n, 0, 0) for k, n in cells.items()]
            close = sorted((distance_km(c.lat, c.lon, *map(float, k.split(","))), n, k)
                           for k, n in cells.items())
            close = [x for x in close if x[0] <= self.NEAR]
            near = len(close)
            batch.samples += [Sample("places/europe", ts, len(cells)),
                              Sample("places/near", ts, near)]
            if not close:
                continue
            if not storm or ts - storm["until"] > self.PAUSE:
                storm = {"start": ts, "km": 999.0, "peak": 0}
            storm["until"] = ts
            storm["peak"] = max(storm["peak"], *(n for _, n, _ in close))
            if close[0][0] < storm["km"]:
                storm["km"] = round(close[0][0], 1)
                storm["at"] = [float(v) for v in close[0][2].split(",")]
            batch.events.append(Event(
                uid=f"storm-{storm['start']}", kind="lightning", ts=storm["start"],
                severity=2 if storm["km"] <= self.OVERHEAD else 1,
                lat=storm["at"][0], lon=storm["at"][1],
                title=f"Thunderstorm, nearest flash {max(1, round(storm['km']))} km from home",
                data={"until": ts, "nearest_km": storm["km"], "peak": storm["peak"]}))
        batch.events = batch.events[-1:] if len({e.uid for e in batch.events}) < 2 else list(
            {e.uid: e for e in batch.events}.values())
        if read:
            batch.note = f"{len(read[-1][1])} places with flashes in five minutes, {near} near home"
        return batch, storm


def draw_clouds(body: bytes) -> bytes:
    """White where the infrared picture is bright, which means cold and high; clear elsewhere."""
    grey = np.asarray(Image.open(io.BytesIO(body)).convert("RGBA").convert("L"), np.float32)
    level = np.clip((grey - 88) / (190 - 88), 0, 1)
    index = np.round(level * 15).astype(np.uint8)
    picture = Image.fromarray(index)
    picture.putpalette([v for _ in range(16) for v in (226, 232, 240)])
    out = io.BytesIO()
    picture.save(out, "PNG", bits=4, transparency=bytes(round(i / 15 * 215) for i in range(16)))
    return out.getvalue()


def cloud_frames(folder: Path) -> list[tuple[int, Path]]:
    return sorted((int(m[1]), p) for p in folder.glob("*.png") if (m := FRAME.fullmatch(p.name)))


class Clouds(_Picture):
    name = "clouds"
    layer = "mtg_fd:ir105_hrfi"
    step = 1800
    interval = 900
    max_data_age = 2 * 3600

    async def collect(self) -> Batch:
        now = int(time.time())
        folder = self.config.data_dir / "clouds"
        folder.mkdir(parents=True, exist_ok=True)
        found = await self.news(now, 3 * 3600, 6)
        for ts, body in found:
            part = folder / f"{ts}.part"
            part.write_bytes(await asyncio.to_thread(draw_clouds, body))
            part.replace(folder / f"{ts}.png")
        self.db.set_state("clouds.last", self.pending)
        for ts, path in cloud_frames(folder):
            if now - ts > KEEP:
                path.unlink()
        return Batch(data_ts=json.loads(self.pending)[0],
                     note=f"{len(found)} new, {len(cloud_frames(folder))} pictures kept")

    def corners(self) -> list[list[float]]:
        (west, south, east, north), _, _ = self.frame()
        lon = [round(math.degrees(x / radar.MERCATOR), 5) for x in (west, east)]
        lat = [round(radar.inverse_y(y), 5) for y in (north, south)]
        return [[lon[0], lat[0]], [lon[1], lat[0]], [lon[1], lat[1]], [lon[0], lat[1]]]

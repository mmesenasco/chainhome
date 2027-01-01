"""When the satellites last looked at the ground around home, and how much cloud was in the way.

A satellite that sees ten metres sees only a strip, and only when it passes: the newest picture
may hold half of the area, or nothing but cloud. So each pass is measured on the area around home:
how much of it was seen, and how much of that under cloud. The pictures are not kept here.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import aiohttp
import numpy as np
from PIL import Image

from .. import space
from ..collector import Collector, parse_utc
from ..db import Batch, Sample
from .satellite import NEWEST, ROOT

SHARP = {"sentinel-2-l2a": 25, "landsat-c2-l2": 40, "sentinel-1-rtc": 14}  # days looked back
PASS = 900  # seconds: the scenes of one pass
LEAST = 0.2  # of the area around home: less is not worth a place in the list
MOST = 10  # passes kept for each satellite
WIDTH, HEIGHT = 96, 80
SLOW = 1800  # how often to ask for the passes; the weather satellite is asked at each run
DAYS = 8
DAILY = {k.source: k.layer for k in space.KINDS.values() if k.id in ("day", "night_heat", "lights")}


def clouded(collection: str, picture: np.ndarray) -> np.ndarray:
    """Where the satellite itself says that there is cloud or the shadow of a cloud."""
    if collection == "sentinel-2-l2a":
        return np.isin(picture, (3, 8, 9, 10))
    return (picture.astype(np.int64) & 0b11110) > 0


def passes(collection: str, features: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The scenes joined by pass, newest first. A scene worked out twice counts once."""
    out: list[dict[str, Any]] = []
    for f in sorted(features, key=lambda f: -parse_utc(f["properties"]["datetime"])):
        p, ts = f["properties"], parse_utc(f["properties"]["datetime"])
        tile = p.get("s2:mgrs_tile") or f["id"]
        one = next((o for o in out if o["sat"] == p["platform"].lower()
                    and abs(o["ts"] - ts) < PASS), None)
        if one is None:
            one = {"sat": p["platform"].lower(), "ts": ts, "tiles": {}}
            out.append(one)
        if f["id"] > one["tiles"].get(tile, ""):
            one["tiles"][tile] = f["id"]
    return [{"id": f"{o['sat']}-{time.strftime('%Y%m%dT%H%M', time.gmtime(o['ts']))}",
             "sat": o["sat"], "ts": o["ts"], "items": sorted(o["tiles"].values())} for o in out]


class Scenes(Collector):
    name = "scenes"
    interval = 600
    max_data_age = 3 * 86400
    attribution = ("EUMETSAT, NASA GIBS, Copernicus Sentinel and USGS Landsat, "
                   "the last two via Microsoft Planetary Computer")

    def box(self) -> tuple[float, float, float, float]:
        """South, west, north, east of the area that is judged, rounded to a tenth of a degree."""
        lat, lon = round(self.config.lat, 1), round(self.config.lon, 1)
        return lat - 0.4, lon - 0.65, lat + 0.4, lon + 0.65

    async def collect(self) -> Batch:
        kept = json.loads(self.db.get_state("scenes") or "{}")
        now, wrong = int(time.time()), []
        out = {"now": dict(kept.get("now", {})), "daily": dict(kept.get("daily", {})),
               "sharp": dict(kept.get("sharp", {})), "asked": kept.get("asked", 0),
               "box": self.box()}
        for kind in space.KINDS.values():
            if kind.group == "now":
                try:
                    out["now"][kind.source] = await self.newest(kind.layer)
                except (TimeoutError, aiohttp.ClientError, ValueError) as exc:
                    wrong.append(f"{kind.id}: {type(exc).__name__}")
        if now - out["asked"] >= SLOW:
            jobs = [*(("daily", s, self.daily(layer, now, out["daily"].get(s, [])))
                      for s, layer in DAILY.items()),
                    *(("sharp", c, self.sharp(c, now, out["sharp"].get(c, []))) for c in SHARP)]
            for group, source, job in jobs:
                # The first run takes some minutes: what is ready can be looked at already.
                self.db.set_state("scenes", json.dumps(out))
                try:
                    out[group][source] = await job
                except (TimeoutError, aiohttp.ClientError, ValueError, KeyError) as exc:
                    wrong.append(f"{source}: {type(exc).__name__}")
            if len(wrong) >= len(jobs):
                raise ValueError("; ".join(wrong))
            out["asked"] = now
        self.db.set_state("scenes", json.dumps(out))
        newest = [o["ts"] for rows in out["sharp"].values() for o in rows[:1]]
        return Batch(data_ts=max([*out["now"].values(), *newest], default=None),
                     samples=[Sample(f"cloud.{o['sat']}", o["ts"], o["cloud"])
                              for o in out["sharp"].get("sentinel-2-l2a", []) if "cloud" in o],
                     note="; ".join(wrong))

    async def newest(self, layer: str) -> int:
        _, body, _ = await self.get(f"{ROOT}/{layer.replace(':', '/')}/wms", params={
            "service": "WMS", "version": "1.3.0", "request": "GetCapabilities"})
        found = NEWEST.search(body.decode("utf-8", "replace"))
        if not found:
            raise ValueError("no newest time")
        return parse_utc(found[1])

    async def daily(self, layer: str, now: int, before: list[dict[str, Any]]) -> list[
            dict[str, Any]]:
        """The days that NASA has, with how much of the area is in each."""
        seen = {o["day"]: o["cover"] for o in before}
        south, west, north, east = self.box()
        out = []
        for ago in range(DAYS):
            day = (datetime.fromtimestamp(now, UTC) - timedelta(days=ago)).date().isoformat()
            if day not in seen or ago < 2:  # the last two are still being filled
                _, body, _ = await self.get(space.NASA, params={
                    "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": layer,
                    "STYLES": "", "SRS": "EPSG:4326", "BBOX": f"{west},{south},{east},{north}",
                    "WIDTH": "64", "HEIGHT": "64", "FORMAT": "image/png", "TRANSPARENT": "true",
                    "TIME": day})
                picture = np.asarray(Image.open(io.BytesIO(body)).convert("RGBA"))
                seen[day] = round(float((picture[..., 3] > 0).mean()), 2)
                await asyncio.sleep(0.3)
            if seen[day] >= LEAST:
                out.append({"id": day, "day": day, "cover": seen[day]})
        return out

    async def sharp(self, collection: str, now: int, before: list[dict[str, Any]]) -> list[
            dict[str, Any]]:
        known = {o["id"]: o for o in before}
        lat, lon = round(self.config.lat), round(self.config.lon)
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - SHARP[collection] * 86400))
        async with self.session.post(f"{space.PLANETARY}/stac/v1/search", json={
                "collections": [collection], "datetime": f"{since}/..", "limit": 500,
                "bbox": [lon - 2, lat - 1.5, lon + 1.5, lat + 1.5],
                "fields": {"include": ["id", "bbox", "properties.datetime", "properties.platform",
                                       "properties.s2:mgrs_tile"],
                           "exclude": ["assets", "links", "geometry"]}}) as response:
            response.raise_for_status()
            features = (await response.json())["features"]
        found, where = passes(collection, features), {f["id"]: f["bbox"] for f in features}
        south, west, north, east = self.box()
        out: list[dict[str, Any]] = []
        for one in found:
            old = known.get(one["id"])
            if old and old["items"] == one["items"]:
                one = old
            else:
                # The service answers with an error when a scene lies outside the area.
                touch = [i for i in one["items"]
                         if space.meets(tuple(where[i]), (west, south, east, north))]
                if not touch:
                    continue
                try:
                    one |= await self.measure(collection, touch)
                except (TimeoutError, aiohttp.ClientError):
                    continue  # tried again at the next run
            if one["cover"] >= LEAST:
                out.append(one)
            if len(out) >= MOST:
                break
        return out

    async def crop(self, collection: str, item: str, draw: list[tuple[str, str]]) -> np.ndarray:
        """One scene over the area around home, as numbers; the last layer says what was seen."""
        south, west, north, east = self.box()
        box = f"{west:.2f},{south:.2f},{east:.2f},{north:.2f}"
        _, body, _ = await self.get(
            f"{space.PLANETARY}/data/v1/item/bbox/{box}/{WIDTH}x{HEIGHT}.npy?"
            + urlencode([("collection", collection), ("item", item), *draw]))
        return np.load(io.BytesIO(body), allow_pickle=False)

    async def measure(self, collection: str, items: list[str]) -> dict[str, Any]:
        """How much of the area a pass saw, how much under cloud, and how warm the ground was."""
        seen = np.zeros((HEIGHT, WIDTH), bool)
        cloud, heat = seen.copy(), []
        asset = {"sentinel-2-l2a": "SCL", "landsat-c2-l2": "qa_pixel"}.get(collection, "vv")
        for item in items:
            try:
                picture = await self.crop(collection, item, [
                    ("assets", asset), ("resampling", "nearest")])
            except aiohttp.ClientResponseError as exc:
                if exc.status not in (400, 404):  # its empty corner lies over the area
                    raise
                continue
            there = picture[-1] > 0
            if collection == "landsat-c2-l2":  # its empty edge is not marked as empty: bit 0 is
                there &= (picture[0].astype(np.int64) & 1) == 0
            new, seen = there & ~seen, seen | there
            if collection != "sentinel-1-rtc":
                cloud |= new & clouded(collection, picture[0])
            if collection == "landsat-c2-l2" and there.any():
                warm = await self.crop(collection, item, [("assets", "lwir11")])
                ground = (warm[-1] > 0) & (warm[0] > 0) & ~clouded(collection, picture[0])
                heat.append(warm[0][ground] * 0.00341802 + 149 - 273.15)
            await asyncio.sleep(0.2)
        out: dict[str, Any] = {"cover": round(float(seen.mean()), 2)}
        if collection != "sentinel-1-rtc" and seen.any():
            out["cloud"] = round(float(cloud.sum() / seen.sum()), 2)
        values = np.concatenate(heat) if heat else np.array([])
        if len(values) > 50:  # the colours go from the coldest ground to the warmest of that day
            lo, hi = (float(v) for v in np.percentile(values, (2, 98)))
            low = max(int(np.floor(lo)), -15)  # colder than this it is thin cloud, not ground
            out |= {"lo": low, "hi": max(int(np.ceil(hi)), low + 8)}
        return out

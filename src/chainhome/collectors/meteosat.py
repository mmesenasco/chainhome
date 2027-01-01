"""Fires and thunderstorms seen by the Meteosat satellites every few minutes, through EUMETView.

Here the service gives numbers, not pictures. The satellite stands still above the equator, so it
looks at Europe all the time: it sees a fire within half an hour, where those of NASA pass a few
times a day, but only if the fire is large. Each request asks for one moment: a long period would
be heavy for the service. The service wants latitude before longitude.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any

from ..db import Batch, Event, Sample, Track
from ..geo import distance_km
from . import fires
from .satellite import ATTRIBUTION, ROOT, _Picture

HOUR = 3600


class _Features(_Picture):
    shape: str  # the name of the geometry
    attribution = ATTRIBUTION

    async def moment(self, ts: int) -> list[dict[str, Any]]:
        south, west, north, east = self.config.theatre
        when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        _, body, _ = await self.get(f"{ROOT}/wfs", params={
            "service": "WFS", "version": "2.0.0", "request": "GetFeature", "count": "5000",
            "typeNames": self.layer, "outputFormat": "application/json",
            "CQL_FILTER": f"BBOX({self.shape},{south},{west},{north},{east}) AND time='{when}'"})
        return json.loads(body)["features"]


class QuickFires(_Features):
    name = "fires_now"
    layer, shape = "mtg_fd:frp", "geom"
    step = interval = 600
    max_data_age = 5400
    attribution = ATTRIBUTION.format(time.gmtime().tm_year)
    SURE = 50  # of 100: below this it is often the sun on a lake or on a glass roof
    SAME = 3.0  # km: the pixels are one or two kilometres wide
    KEEP = 3 * HOUR

    async def collect(self) -> Batch:
        kept = json.loads(self.db.get_state("fires_now") or '{"last": 0, "fires": []}')
        newest = await self.newest()
        first = max(kept["last"] + self.step, newest - 5 * self.step)
        scans = []
        for ts in range(first, newest + 1, self.step):
            scans.append((ts, await self.moment(ts)))
            await asyncio.sleep(0.5)
        batch, found = self.build(scans, kept["fires"], newest)
        self.db.set_state("fires_now", json.dumps({"last": newest, "fires": found}))
        return batch

    def familiar(self) -> fires.Near:
        """The places that the other satellites see burning all the time."""
        near = fires.Near()
        for lat, lon, _, days in json.loads(self.db.get_state("fires.sites") or "[]"):
            if days and (fires.date.fromisoformat(days[-1])
                         - fires.date.fromisoformat(days[0])).days >= fires.FAMILIAR:
                near.add(True, lat, lon)
        return near

    def build(self, scans: list[tuple[int, list[dict[str, Any]]]], found: list[dict[str, Any]],
              newest: int) -> tuple[Batch, list[dict[str, Any]]]:
        batch, c = Batch(data_ts=newest, snapshot=[]), self.config
        for ts, features in scans:
            power: dict[int, float] = {}
            for p in (f["properties"] for f in features):
                lat, lon = p["Lat"], p["Lon"]
                near = [(distance_km(lat, lon, x["lat"], x["lon"]), i)
                        for i, x in enumerate(found)]
                away, i = min(near, default=(math.inf, -1))
                if away > self.SAME:
                    if p["Confidence"] < self.SURE:
                        continue
                    found.append({"lat": lat, "lon": lon, "first": ts, "last": ts, "scans": 0,
                                  "mw": 0.0, "top": 0.0, "sure": 0})
                    i = len(found) - 1
                power[i] = power.get(i, 0) + p["FRP"]
                found[i]["sure"] = max(found[i]["sure"], p["Confidence"])
            for i, mw in power.items():
                x = found[i]
                x |= {"last": ts, "scans": x["scans"] + 1, "mw": round(mw, 1),
                      "top": round(max(x["top"], mw), 1)}
        found = [x for x in found if newest - x["last"] <= self.KEEP]
        known, fresh = self.familiar(), 0
        for x in found:
            usual = any(known.find(x["lat"] + a, x["lon"] + b) for a in (-0.012, 0, 0.012)
                        for b in (-0.017, 0, 0.017))
            uid = f"{x['lat']:.3f},{x['lon']:.3f}-{x['first']}"
            data = {"mw": x["top"], "now": x["mw"], "first": x["first"], "scans": x["scans"],
                    "sure": x["sure"], "familiar": usual}
            batch.snapshot.append(Track(uid, x["last"], x["lat"], x["lon"], data))
            away = distance_km(c.lat, c.lon, x["lat"], x["lon"])
            if usual or x["scans"] < 2:  # seen once it may be a reflection
                continue
            fresh += 1
            if away <= fires.NEAR or x["top"] >= fires.FAR_MW:
                strong = x["top"] >= (100 if away <= fires.NEAR else 1000)
                batch.events.append(Event(
                    uid=uid, kind="heat", ts=x["last"], lat=x["lat"], lon=x["lon"],
                    severity=2 if strong else 1, data=data,
                    title=f"Fire seen for {(x['last'] - x['first']) // 60} minutes, "
                          f"{x['top']:.0f} MW"))
        batch.samples = [Sample("count/new", newest, fresh)]
        batch.note = f"{len(found)} hot places in three hours, {fresh} seen twice and not familiar"
        return batch, found


def heading_home(ring: list[list[float]], towards: float, kmh: float,
                 home: tuple[float, float]) -> int | None:
    """Minutes before the edge of the cloud is here; None if it does not come this way.

    The clouds have odd shapes, so what counts is the part of the outline that points to home.
    """
    flat = 111.2 * math.cos(math.radians(home[0]))
    points = [((x - home[1]) * flat, (y - home[0]) * 111.2) for x, y in ring]  # km east, north
    a = math.radians(towards)
    ahead, inside = [], False
    for (x0, y0), (x1, y1) in zip(points, points[1:], strict=False):
        if (y0 > 0) != (y1 > 0) and x0 + (x1 - x0) * y0 / (y0 - y1) > 0:
            inside = not inside
        steps = max(1, int(math.hypot(x1 - x0, y1 - y0) / 3))
        for k in range(steps):
            x, y = x0 + (x1 - x0) * k / steps, y0 + (y1 - y0) * k / steps
            if abs(x * math.cos(a) - y * math.sin(a)) <= ASIDE:
                ahead.append(-x * math.sin(a) - y * math.cos(a))
    if inside or any(math.hypot(x, y) <= 5 for x, y in points):
        return 0
    if kmh < 8 or not ahead or max(ahead) <= 0:  # almost still, or going elsewhere
        return None
    return round(max(0.0, min(ahead)) / kmh * 60)


ASIDE = 10  # km: a storm is not told apart from its surroundings better than this
PHASE = {"Triggering": "born", "Triggering_from_split": "born", "Growing": "growing",
         "Mature": "mature", "Decaying": "fading"}


class StormCells(_Features):
    name = "storm_cells"
    layer, shape = "msg_fes:rdt", "the_geom"
    step = 900
    interval = 600
    max_data_age = 5400
    attribution = ATTRIBUTION.format(time.gmtime().tm_year) + "; NWC SAF"
    AHEAD = 120  # minutes: beyond, a storm is another one
    PAUSE = 2700

    async def collect(self) -> Batch:
        last = json.loads(self.db.get_state("storm_cells") or '{"ts": 0, "coming": null}')
        newest = await self.newest()
        if newest == last["ts"]:
            old = self.db.rows("SELECT COUNT(*) AS n FROM snapshot WHERE source=?", (self.name,))
            return Batch(data_ts=newest, note=f"{old[0]['n']} storms, no new scan yet")
        batch, coming = self.build(await self.moment(newest), last["coming"], newest)
        self.db.set_state("storm_cells", json.dumps({"ts": newest, "coming": coming}))
        return batch

    def flashes(self, ts: int) -> list[tuple[float, float, int]]:
        return [(*map(float, r["cell"].split(",")), r["n"]) for r in self.db.rows(
            "SELECT cell, SUM(total) AS n FROM cells WHERE source='lightning' AND ts BETWEEN ? "
            "AND ? GROUP BY cell", (ts - 900, ts + 1200))]

    def build(self, features: list[dict[str, Any]], coming: dict[str, Any] | None, ts: int
              ) -> tuple[Batch, dict[str, Any] | None]:
        batch, c, flashes = Batch(data_ts=ts, snapshot=[]), self.config, self.flashes(ts)
        nearest = None
        for f in features:
            p, rings = f["properties"], f["geometry"]["coordinates"]
            ring = [[round(x, 3), round(y, 3)] for x, y in rings[0][0]]
            lat = sum(y for _, y in ring) / len(ring)
            lon = sum(x for x, _ in ring) / len(ring)
            wide = max(distance_km(lat, lon, y, x) for x, y in ring)
            struck = sum(n for a, b, n in flashes if abs(a - lat) < 1
                         and distance_km(a, b, lat, lon) <= wide + 8)
            data = {"phase": PHASE.get(p["PhaseLife"], "mature"), "to": round(p["MvtDirecti"]),
                    "kmh": round(p["MvtSpeed"]), "rain": p["CRainRate"],
                    "minutes": p["Duration"], "top": round(p["BTmin"]), "flashes": struck,
                    "wide": round(wide), "ring": ring}
            if data["phase"] != "fading" and (due := heading_home(
                    ring, data["to"], data["kmh"], (c.lat, c.lon))) is not None:
                if due <= self.AHEAD:
                    data["home"] = due
                    if struck and (nearest is None or due < nearest[0]):
                        nearest = (due, lat, lon, data)
            batch.snapshot.append(Track(f["id"], ts, lat, lon, data))
        if nearest:
            due, lat, lon, data = nearest
            if not coming or ts - coming["until"] > self.PAUSE:
                coming = {"start": ts}
            coming["until"] = ts
            batch.events.append(Event(
                uid=f"coming-{coming['start']}", kind="storm_coming", ts=ts, severity=1, lat=lat,
                lon=lon, title=f"Thunderstorm heading home, about {due} minutes away",
                data={k: v for k, v in data.items() if k != "ring"} | {
                    "due": ts + due * 60, "km": round(distance_km(c.lat, c.lon, lat, lon))}))
        live = sum(1 for t in batch.snapshot if t.data["flashes"])
        batch.samples = [Sample("count", ts, len(batch.snapshot))]
        batch.note = f"{len(batch.snapshot)} storms over Europe, {live} with lightning" + (
            f", one towards home in {nearest[0]} minutes" if nearest else "")
        return batch, coming

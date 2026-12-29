"""Traffic seen by TomTom: queues with their delay, accidents, closed roads.

It needs a free key. The free plan gives 2,500 readings of the incidents a month, not a day: one
every twenty minutes leaves a margin, and a counter stops before the limit. The key travels in the
address of the request, so errors are told in our own words.

Only the picture of now is kept, with how many queues there are and how long: the incidents
themselves belong to TomTom and are not made into an archive.
"""

from __future__ import annotations

import json
import math
import time
from datetime import UTC, datetime
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, parse_utc, retry_after
from ..db import Batch, Sample, Track
from ..geo import distance_km

API = "https://api.tomtom.com/traffic/services/5/incidentDetails"
FIELDS = ("{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,"
          "events{description,code,iconCategory},startTime,endTime,from,to,length,delay,"
          "roadNumbers,timeValidity}}}")
WHAT = {1: "accident", 2: "weather", 3: "hazard", 4: "weather", 5: "ice", 6: "jam", 7: "lane",
        8: "closed", 9: "works", 10: "weather", 11: "flood", 14: "breakdown"}
MONTH = 2400  # of 2,500
SIDE = 49  # km each way from home: the largest area allowed is 10,000 km2
NEAR = 30  # km, for the numbers kept
POINTS = 40  # of a line on the map


def box(lat: float, lon: float) -> str:
    tall = SIDE / 111.2
    broad = SIDE / (111.32 * math.cos(math.radians(lat)))
    return ",".join(f"{v:.4f}" for v in (lon - broad, lat - tall, lon + broad, lat + tall))


def thin(line: list[list[float]]) -> list[list[float]]:
    """Fewer points, with both ends."""
    step = max(1, math.ceil(len(line) / POINTS))
    kept = line[::step]
    if kept[-1] != line[-1]:
        kept.append(line[-1])
    return [[round(x, 5), round(y, 5)] for x, y in kept]


class TomTom(Collector):
    name = "tomtom"
    interval = 1200
    max_data_age = 3 * 3600
    sample_days = 365
    attribution = "© TomTom, Traffic Incidents"

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.tomtom_key)

    async def collect(self) -> Batch:
        c, now = self.config, int(time.time())
        month = f"{datetime.now(UTC):%Y-%m}"
        used = json.loads(self.db.get_state("tomtom.used") or "{}")
        count = used.get(month, 0)
        if count >= MONTH:
            raise RateLimited(6 * 3600)
        self.db.set_state("tomtom.used", json.dumps({month: count + 1}))
        try:
            async with self.session.get(API, params={
                    "key": c.tomtom_key, "bbox": box(c.lat, c.lon), "fields": FIELDS,
                    "language": "it-IT", "timeValidityFilter": "present"}) as resp:
                if resp.status == 429:
                    raise RateLimited(max(retry_after(resp.headers), 3600))
                body, status = await resp.read(), resp.status
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise RuntimeError(f"TomTom does not answer: {type(exc).__name__}") from None
        if status in (401, 403):
            raise RuntimeError("TomTom refuses the key: check CHAINHOME_TOMTOM_KEY, and that the "
                               "key is allowed to use the Traffic API")
        if status != 200:
            raise RuntimeError(f"TomTom answers {status}")
        batch = self.build(json.loads(body), now)
        batch.note += f", {count + 1} readings this month"
        return batch

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        c, batch = self.config, Batch(snapshot=[], data_ts=now)
        jams = accidents = delay = 0
        for one in doc["incidents"]:
            p, shape = one["properties"], one["geometry"]
            line = shape["coordinates"] if shape["type"] == "LineString" else [shape["coordinates"]]
            if not line:
                continue
            lon, lat = line[len(line) // 2]
            # A long queue touches home where it is closest, not in its middle.
            km = min(distance_km(c.lat, c.lon, y, x) for x, y in line)
            what = WHAT.get(p.get("iconCategory"), "other")
            minutes = round((p.get("delay") or 0) / 60)
            said = "; ".join(dict.fromkeys(e["description"] for e in p.get("events") or []
                                           if e.get("description")))
            data = {
                "layer": "jam", "what": what, "level": p.get("magnitudeOfDelay") or 0,
                "minutes": minutes, "length": round((p.get("length") or 0) / 1000, 1),
                "from": p.get("from") or "", "to": p.get("to") or "", "text": said[:200],
                "roads": p.get("roadNumbers") or [], "closest": round(km, 1),
                "since": parse_utc(p["startTime"]) if p.get("startTime") else None,
                "until": parse_utc(p["endTime"]) if p.get("endTime") else None,
                "path": thin(line) if len(line) > 1 else None}
            batch.snapshot.append(Track(str(p["id"])[:80], now, lat, lon, {
                k: v for k, v in data.items() if v is not None}))
            if km <= NEAR:
                jams += what == "jam"
                accidents += what == "accident"
                delay += minutes if what == "jam" else 0
        batch.samples = [Sample("count/jam", now, jams), Sample("count/accident", now, accidents),
                         Sample("minutes/jam", now, delay)]
        batch.note = (f"{len(batch.snapshot)} incidents, {jams} queues within {NEAR} km for "
                      f"{delay} minutes in all")
        return batch

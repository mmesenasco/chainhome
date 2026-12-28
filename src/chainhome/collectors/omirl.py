"""River levels and rain gauges from OMIRL (Regione Liguria), covering the upper Scrivia.

This is the API behind the public OMIRL map, not a documented service: it may change.
"""

from __future__ import annotations

import json
import time

from ..collector import Collector, parse_utc
from ..db import Batch, Place, Sample
from ..geo import inside

API = "https://omirl.regione.liguria.it/Omirl/rest/stations"
SENSORS = {"Idro": "level_m", "Pluvio": "rain_mm"}
MAX_AGE = 3 * 3600  # some stations keep showing a value from months ago


class Omirl(Collector):
    name = "omirl"
    interval = 900  # most level gauges report every 15 minutes
    max_data_age = 5400
    attribution = "OMIRL, Regione Liguria and ARPAL"
    local = True

    async def collect(self) -> Batch:
        docs = {}
        for sensor in SENSORS:
            _, body, _ = await self.get(f"{API}/{sensor}")
            docs[sensor] = json.loads(body)
        return self.build(docs, int(time.time()))

    def build(self, docs: dict[str, list[dict]], now: int) -> Batch:
        batch = Batch()
        silent = 0
        for sensor, stations in docs.items():
            for s in stations:
                if not inside(self.config.omirl_bbox, s["lat"], s["lon"]):
                    continue
                ts = parse_utc(s["refDate"]) if s.get("refDate") else 0
                if now - ts > MAX_AGE or s.get("value") is None:
                    silent += 1
                    continue
                series = f"{SENSORS[sensor]}/{s['shortCode']}/{s['name']}"
                batch.samples.append(Sample(series, ts, round(s["value"], 3)))
                batch.places.append(Place(series, s["name"], s["lat"], s["lon"]))
        batch.data_ts = max((s.ts for s in batch.samples), default=None)
        if not batch.samples:
            raise ValueError("no fresh station in the area")
        batch.note = f"{len(batch.samples)} stations, {silent} silent"
        return batch

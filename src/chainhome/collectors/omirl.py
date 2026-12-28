"""River levels and rain gauges from OMIRL (Regione Liguria), covering the upper Scrivia.

This is the API behind the public OMIRL map, not a documented service: it may change.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import replace
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Place, Sample
from ..geo import inside

log = logging.getLogger("chainhome")

API = "https://omirl.regione.liguria.it/Omirl/rest/stations"
CHARTS = "https://omirl.regione.liguria.it/Omirl/rest/charts"
SENSORS = {"Idro": "level_m", "Pluvio": "rain_mm"}
MAX_AGE = 3 * 3600  # some stations keep showing a value from months ago


THRESHOLDS = {"Soglia Gialla": 0, "Soglia Arancione": 1, "Soglia Rossa": 2}
def read_thresholds(doc: dict[str, Any]) -> list[float | None]:
    found: list[float | None] = [None, None, None]
    for line in doc.get("horizontalLines") or []:
        if line["name"] in THRESHOLDS:
            found[THRESHOLDS[line["name"]]] = line["value"]
    return found if any(v is not None for v in found) else []


PER_RUN = 4  # the answer with the thresholds of one gauge weighs 1 MB
KEEP = 30 * 86400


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
        now = int(time.time())
        batch = self.build(docs, now)
        await self.thresholds(batch, now)
        return batch

    async def thresholds(self, batch: Batch, now: int) -> None:
        """Learn the alert levels a few gauges at a time, and refresh them once a month."""
        known: dict[str, Any] = json.loads(self.db.get_state("omirl.thresholds") or "{}")
        asked = 0
        for i, place in enumerate(batch.places):
            kind, code = place.series.split("/")[:2]
            if kind != "level_m":
                continue
            if asked < PER_RUN and now - known.get(code, {"ts": 0})["ts"] > KEEP:
                asked += 1
                try:
                    _, body, _ = await self.get(
                        f"{CHARTS}/{code}/Idro", headers={"Accept": "application/json"})
                    known[code] = {"ts": now, "at": read_thresholds(json.loads(body)),
                                   "river": json.loads(body).get("river") or ""}
                except Exception as exc:  # the levels are worth keeping without them
                    log.info("omirl: no thresholds for %s: %s", code, type(exc).__name__)
            if code in known:
                batch.places[i] = replace(place, data={
                    "river": known[code]["river"], "thresholds": known[code]["at"]})
        self.db.set_state("omirl.thresholds", json.dumps(known))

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

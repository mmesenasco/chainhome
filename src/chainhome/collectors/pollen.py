"""Pollen in the air at home, today and for the next days: the European model CAMS, by Open-Meteo.

The estimate is for about ten kilometres around. The steps from low to high are those in use in
Italy for each family of plants.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..collector import Collector
from ..db import Batch, Sample, Track

URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
# Grains for each cubic metre from which it is low, medium and high.
STEPS = {"alder": (0.5, 16, 50), "birch": (0.5, 16, 50), "grass": (0.5, 10, 30),
         "olive": (0.5, 5, 25), "mugwort": (0.1, 5, 25), "ragweed": (0.1, 5, 25)}


class Pollen(Collector):
    name = "pollen"
    interval = 6 * 3600
    max_data_age = 86400
    attribution = "CAMS, Copernicus Atmosphere Monitoring Service, by Open-Meteo"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(URL, params={
            "latitude": f"{self.config.lat:.1f}", "longitude": f"{self.config.lon:.1f}",
            "hourly": ",".join(f"{k}_pollen" for k in STEPS), "timeformat": "unixtime",
            "forecast_days": "3"})
        return self.build(json.loads(body)["hourly"], int(time.time()))

    def build(self, hourly: dict[str, list[Any]], now: int) -> Batch:
        batch = Batch(data_ts=now, snapshot=[])
        ahead = {}
        for plant, steps in STEPS.items():
            values = [(t, v) for t, v in zip(hourly["time"], hourly[f"{plant}_pollen"],
                                             strict=True) if v is not None and v >= 0]
            batch.samples += [Sample(plant, t, round(v, 1)) for t, v in values if t <= now]
            soon = [v for t, v in values if now - 3600 < t <= now + 86400]
            if soon and (level := sum(max(soon) >= s for s in steps)):
                ahead[plant] = {"grains": round(max(soon), 1), "level": level}
        batch.snapshot = [Track("home", now, self.config.lat, self.config.lon, {"plants": ahead})]
        batch.note = ", ".join(f"{k} {v['grains']}" for k, v in ahead.items()) or "no pollen"
        return batch

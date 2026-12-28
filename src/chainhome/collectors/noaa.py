"""NOAA space weather scales, used to rule out a solar cause for GNSS trouble."""

from __future__ import annotations

import json

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Sample

URL = "https://services.swpc.noaa.gov/products/noaa-scales.json"
NAMES = {"R": "radio blackout", "S": "solar radiation storm", "G": "geomagnetic storm"}


class NoaaScales(Collector):
    name = "noaa_scales"
    interval = 1800  # context for other sources, not an alarm
    max_data_age = 7200
    attribution = "NOAA Space Weather Prediction Center"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(URL)
        return self.build(body)

    def build(self, body: bytes) -> Batch:
        current = json.loads(body)["0"]
        ts = parse_utc(f"{current['DateStamp']}T{current['TimeStamp']}")
        batch = Batch(data_ts=ts)
        levels = []
        for letter, name in NAMES.items():
            level = int(current[letter]["Scale"] or 0)
            levels.append(f"{letter}{level}")
            batch.samples.append(Sample(letter, ts, level))
            if level:
                batch.events.append(Event(
                    uid=f"{letter}{level}-{current['DateStamp']}", kind="space_weather", ts=ts,
                    severity=min(level, 4), title=f"{letter}{level} {name}",
                    data={"scale": letter, "level": level},
                ))
        batch.note = " ".join(levels)
        return batch

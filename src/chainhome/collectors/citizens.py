"""Dust in the air now, from the sensors that citizens keep at home: Sensor.Community.

The official stations of the region tell dust a day late; these tell it every few minutes. They are
cheap optical sensors: in damp air they count droplets too and read too high, some are broken and
some are indoors. So each is compared with its neighbours, what cannot be true is left out, and no
alarm ever starts from them. Their place is kept to about a kilometre: they stand at private houses.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from statistics import fmean, median
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Sample, Track
from ..forecasts import towns
from ..geo import distance_km
from .measured import AIR

URL = "https://data.sensor.community/airrohr/v1/filter/area="
REACH = 170  # km: from Ventimiglia to the Aosta valley
HOUR = 3600
# Field of theirs: ours, and what a working sensor can read.
FIELDS = {"P1": ("pm10", 0, 999), "P2": ("pm2_5", 0, 999), "humidity": ("humidity", 5, 100),
          "temperature": ("temp", -40, 50)}
DAMP = 70  # % of humidity: above it the maker of the commonest sensor promises nothing
NEIGHBOURS, FEW = 40, 3  # km, and how many it takes to judge one
LOW, HIGH = 1 / 6, 3  # against the middle value of the neighbours
WARM = 10  # degrees above the neighbours: it is indoors, whatever it declares
LIMITS = {field: limits for field, limits, _ in AIR.values()}


class AirCitizens(Collector):
    name = "air_citizens"
    interval = 600
    max_data_age = 2 * HOUR
    sample_days = 90
    attribution = "Sensor.Community and its contributors"
    local = True

    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        # (place, field) -> {time: value} of the last hour.
        self.recent: dict[int, dict[str, dict[int, float]]] = {}

    async def collect(self) -> Batch:
        c = self.config
        # Home is rounded: a kilometre changes nothing here.
        _, body, _ = await self.get(f"{URL}{c.lat:.1f},{c.lon:.1f},{REACH}")
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: list[dict[str, Any]], now: int) -> Batch:
        at: dict[int, tuple[float, float]] = {}
        for reading in doc:
            where = reading["location"]
            if where.get("indoor"):
                continue
            ts = parse_utc(reading["timestamp"])
            if not now - HOUR < ts <= now + 300:
                continue
            at[where["id"]] = (round(float(where["latitude"]), 2),
                               round(float(where["longitude"]), 2))
            mine = self.recent.setdefault(where["id"], defaultdict(dict))
            for v in reading["sensordatavalues"]:
                if v["value_type"] not in FIELDS:
                    continue
                field, low, high = FIELDS[v["value_type"]]
                try:
                    value = float(v["value"])
                except (TypeError, ValueError):  # "unknown"
                    continue
                if low <= value <= high:
                    mine[field][ts] = value
        for fields in self.recent.values():
            for values in fields.values():
                for ts in [t for t in values if t <= now - HOUR]:
                    del values[ts]
        self.recent = {i: f for i, f in self.recent.items() if any(f.values())}
        means = {i: {f: fmean(v.values()) for f, v in self.recent[i].items() if v} for i in at
                 if i in self.recent}
        batch = Batch(snapshot=[])
        left = 0
        for i, mine in means.items():
            if not {"pm10", "pm2_5"} <= mine.keys():
                continue
            around = {f: self.around(i, f, at, means) for f in ("pm10", "temp", "humidity")}
            dust, warmth = around["pm10"], around["temp"]
            if (warmth is not None and mine.get("temp", -99) > warmth + WARM) or (
                    dust is not None and dust >= 6 and mine["pm10"] < dust * LOW):
                left += 1  # indoors, or blind
                continue
            humidity = mine.get("humidity", around["humidity"])
            levels = {f: max(k for k, low in enumerate(LIMITS[f]) if mine[f] >= low or k == 0)
                      for f in ("pm10", "pm2_5")}
            worst = max(levels, key=lambda f: levels[f])
            last = max(self.recent[i]["pm10"])
            lat, lon = at[i]
            town = min(towns(), key=lambda t: distance_km(lat, lon, t[1], t[2]))
            batch.snapshot.append(Track(str(i), last, lat, lon, {
                "layer": "air_citizen", "name": town[0], "level": levels[worst], "worst": worst,
                "values": {f: [last, round(mine[f], 1)] for f in ("pm10", "pm2_5")},
                "humidity": None if humidity is None else round(humidity),
                "damp": humidity is not None and humidity > DAMP,
                # High here only: smoke next door, or a sensor that is going.
                "alone": dust is not None and mine["pm10"] > max(50, dust * HIGH)}))
            # One value an hour for the past, the mean as it grows.
            batch.samples += [Sample(f"{f}/{i}", now // HOUR * HOUR, round(mine[f], 1))
                              for f in ("pm10", "pm2_5")]
        if not batch.snapshot:
            raise ValueError("no sensor with a fresh value nearby")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = f"{len(batch.snapshot)} sensors, {left} left out"
        return batch

    @staticmethod
    def around(i: int, field: str, at: dict[int, tuple[float, float]],
               means: dict[int, dict[str, float]]) -> float | None:
        """The middle value of the neighbours, when there are enough of them."""
        near = [m[field] for k, m in means.items() if k != i and field in m
                and distance_km(*at[i], *at[k]) <= NEIGHBOURS]
        return median(near) if len(near) >= FEW else None

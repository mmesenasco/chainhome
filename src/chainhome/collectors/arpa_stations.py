"""Thermometers, humidity, wind and lying snow of Arpa Piemonte, as its own map shows them.

The official API (utility.arpa.piemonte.it/api_realtime) has the same readings four hours late;
the file of each station is written once an hour and is one hour late. So the stations are asked
once an hour, one after the other: all those near home, and further away as many as are needed to
cover the region without crowding, for each kind of instrument.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Place, Sample, Track
from ..geo import distance_km

BASE = "https://www.arpa.piemonte.it/rischi_naturali/data/tr"
# Its name for the instrument: ours, what a working one can read, and into our unit.
KINDS: dict[str, tuple[str, float, float, float]] = {
    "terma": ("temp", -40, 50, 1), "igro": ("humidity", 1, 100, 1), "nivo": ("snow", 0, 900, 1),
    "velv": ("kmh", 0, 80, 3.6), "velr": ("gust", 0, 100, 3.6), "dirv": ("from", 0, 360, 1),
}
LISTS = {"terma": ("terma",), "igro": ("igro",), "nivo": ("nivo",),
         "velv": ("velv", "velr", "dirv")}
REACH, FAR = 60, 220  # km: all the stations, and some of them
APART = {"terma": 11, "igro": 40, "nivo": 18, "velv": 16}  # km between two of the far ones
MOST = 260  # files in an hour
LATE = 4 * 3600
THIN, THAW = 5, 3  # cm, degrees: so little snow does not lie in air so mild


def last(doc: dict[str, Any], kind: str, now: int) -> tuple[int, float] | None:
    """The newest reading that the network itself calls good."""
    _, low, high, unit = KINDS[kind]
    values = doc["properties"].get(kind) or {}
    for when in sorted(values, reverse=True):
        one = values[when]
        ts = parse_utc(when)  # these files are in UTC
        if now - ts > LATE:
            break
        if one.get("value") is not None and one.get("valid_type") == "OK" \
                and low <= one["value"] <= high and ts <= now + 600:
            return ts, round(one["value"] * unit, 1)
    return None


def spread(rows: list[tuple[float, str, float, float]], apart: float) -> list[str]:
    """Every station near home, then the others only where there is none yet within `apart` km."""
    kept: list[tuple[str, float, float]] = []
    for km, sensor, lat, lon in sorted(rows):
        if km <= REACH or all(distance_km(lat, lon, a, b) >= apart for _, a, b in kept):
            kept.append((sensor, lat, lon))
    return [s for s, _, _ in kept]


class ArpaStations(Collector):
    name = "arpa_stations"
    interval = 3600
    max_data_age = 5 * 3600
    sample_days = 400
    local = True
    attribution = "Arpa Piemonte, CC BY 4.0"

    async def collect(self) -> Batch:
        wanted: list[tuple[float, str, str]] = []
        sites: dict[str, dict[str, Any]] = {}
        for listed, kinds in LISTS.items():
            _, body, _ = await self.get(f"{BASE}/{listed}/{listed}.geojson")
            rows = []
            for f in json.loads(body)["features"]:
                p, (lon, lat) = f["properties"], f["geometry"]["coordinates"][:2]
                km = distance_km(self.config.lat, self.config.lon, lat, lon)
                if km > FAR or not str(p["sensor"]).isalnum():
                    continue
                sites[p["sensor"]] = {"name": p["name"].title(), "alt": p.get("quote"),
                                      "at": (lat, lon)}
                rows.append((km, p["sensor"], lat, lon))
            chosen, far = set(spread(rows, APART[listed])), {s: km for km, s, _, _ in rows}
            wanted += [(far[s], kind, s) for s in chosen for kind in kinds]
        wanted.sort()
        now, found, problems = int(time.time()), {}, 0
        for _, kind, sensor in wanted[:MOST]:
            await asyncio.sleep(0.25)
            try:
                _, body, _ = await self.get(f"{BASE}/{kind}/{sensor}.geojson")
                reading = last(json.loads(body), kind, now)
            except RateLimited:
                raise
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError):
                problems += 1
                continue
            if reading:
                found.setdefault(sensor, {})[kind] = reading
        batch = self.build(sites, found)
        if problems:
            batch.note += f"; PARTIAL, {problems} files not read"
        return batch

    def build(self, sites: dict[str, dict[str, Any]],
              found: dict[str, dict[str, tuple[int, float]]]) -> Batch:
        batch = Batch(snapshot=[])
        for sensor, readings in found.items():
            site, newest = sites[sensor], max(ts for ts, _ in readings.values())
            lat, lon = site["at"]
            data = {"layer": "thermometer", "name": site["name"], "alt": site["alt"]}
            for kind, (ts, value) in readings.items():
                key = KINDS[kind][0]
                # A reading stuck two hours behind the others is not told as if it were new.
                if newest - ts <= 3600:
                    data[key] = value
                if key == "snow" and value < THIN and readings.get("terma", (0, 0))[1] > THAW:
                    data.pop(key, None)  # grass, or the drift of the instrument
                    continue
                batch.samples.append(Sample(f"{key}/{sensor}", ts, value))
                batch.places.append(Place(f"{key}/{sensor}", site["name"], lat, lon))
            batch.snapshot.append(Track(sensor, newest, lat, lon, data))
        temps = [t.data["temp"] for t in batch.snapshot if "temp" in t.data]
        if not temps:
            raise ValueError("no fresh thermometer of Arpa Piemonte near home")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = (f"{len(temps)} thermometers in Piedmont, {min(temps):.0f} to "
                      f"{max(temps):.0f} degrees")
        return batch

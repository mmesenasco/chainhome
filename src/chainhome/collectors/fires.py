"""Fires and other heat sources seen by satellites (NASA FIRMS, VIIRS sensor).

A steelworks or a refinery shines every night, so each place is remembered with the days it was
seen: a familiar source is shown but is not news. The first run reads a week of data, to know the
familiar ones from the start. Satellites pass a few times a day and clouds hide everything: no
detection does not mean no fire.
"""

from __future__ import annotations

import csv
import io
import json
import time
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from ..collector import Collector
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km, inside

BASE = "https://firms.modaps.eosdis.nasa.gov/data/active_fire/"
FILES = (  # satellite, area; the second area starts at 26° east and holds Ukraine
    ("noaa-20-viirs-c2/csv/J1_VIIRS_C2_Europe_", "N20"),
    ("noaa-21-viirs-c2/csv/J2_VIIRS_C2_Europe_", "N21"),
    ("noaa-20-viirs-c2/csv/J1_VIIRS_C2_Russia_Asia_", "N20"),
)
SAME = 1.5  # km: pixels closer than this are one source
FAMILIAR = 4  # days between the first and the last time: a wildfire is rarely that long
REMEMBER, FORGET_SINGLE = 60, 10  # days
NEAR, NEAR_MW, FAR_MW = 150, 20, 300  # km from home; megawatts that make it worth a word


@dataclass
class Source:
    lat: float
    lon: float
    pixels: int = 0
    first: int = 0
    last: int = 0
    passes: dict[tuple[str, int], float] = field(default_factory=dict)
    days: set[str] = field(default_factory=set)

    @property
    def power(self) -> float:
        """Megawatts at the strongest pass."""
        return max(self.passes.values())


def _around(lat: float, lon: float) -> list[tuple[int, int]]:
    a, b = round(lat / 0.02), round(lon / 0.03)
    return [(a + i, b + j) for i in (-1, 0, 1) for j in (-1, 0, 1)]


class Near:
    """Finds a remembered point close to another one."""

    def __init__(self) -> None:
        self.grid: dict[tuple[int, int], list[Any]] = {}

    def add(self, item: Any, lat: float, lon: float) -> None:
        self.grid.setdefault((round(lat / 0.02), round(lon / 0.03)), []).append((lat, lon, item))

    def find(self, lat: float, lon: float) -> Any:
        best, nearest = None, SAME
        for key in _around(lat, lon):
            for a, b, item in self.grid.get(key, []):
                if (away := distance_km(lat, lon, a, b)) <= nearest:
                    best, nearest = item, away
        return best


def group(rows: list[dict[str, str]]) -> list[Source]:
    near, out = Near(), []
    for r in sorted(rows, key=lambda r: (r["acq_date"], r["acq_time"].zfill(4))):
        lat, lon = float(r["latitude"]), float(r["longitude"])
        ts = int(datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M")
                 .replace(tzinfo=UTC).timestamp())
        source = near.find(lat, lon)
        if source is None:
            source = Source(lat, lon, first=ts)
            near.add(source, lat, lon)
            out.append(source)
        source.pixels += 1
        source.last = ts
        source.days.add(r["acq_date"])
        key = (r["satellite"], ts)
        source.passes[key] = source.passes.get(key, 0) + float(r["frp"])
    return out


class Fires(Collector):
    name = "fires"
    interval = 5400
    max_data_age = 12 * 3600
    attribution = "NASA LANCE FIRMS, VIIRS on NOAA-20 and NOAA-21"

    async def collect(self) -> Batch:
        known = json.loads(self.db.get_state("fires.sites") or "[]")
        period = "24h" if known else "7d"
        rows, missing = [], []
        for path, _ in FILES:
            try:
                async with self.session.get(f"{BASE}{path}{period}.csv") as response:
                    response.raise_for_status()
                    text = await response.text()
                if not text.startswith("latitude,"):
                    raise ValueError("not a table")
                rows += [r for r in csv.DictReader(io.StringIO(text)) if r["confidence"] != "low"
                         and inside(self.config.theatre, float(r["latitude"]),
                                    float(r["longitude"]))]
            except Exception as exc:
                missing.append(f"{path.rsplit('/', 1)[-1].rstrip('_')} {type(exc).__name__}")
        if len(missing) == len(FILES):
            raise RuntimeError("; ".join(missing))
        batch, sites = self.build(rows, known, int(time.time()))
        self.db.set_state("fires.sites", json.dumps(sites))
        if missing:
            batch.note += "; PARTIAL, missing " + ", ".join(missing)
        return batch

    def build(self, rows: list[dict[str, str]], known: list, now: int) -> tuple[Batch, list]:
        """Known sites are [latitude, longitude, first day of this fire, days seen]."""
        batch = Batch(snapshot=[])
        near = Near()
        for site in known:
            near.add(site, site[0], site[1])
        fresh = 0
        for s in group(rows):
            site = near.find(s.lat, s.lon)
            if site is None:
                site = [round(s.lat, 4), round(s.lon, 4), min(s.days), []]
                near.add(site, *site[:2])
                known.append(site)
            elif min(s.days) > _day(now - 5 * 86400) > max(site[3]):
                site[2] = min(s.days)  # quiet for days, then again: a new story
            site[3] = sorted(set(site[3]) | s.days)
            if now - s.last > 86400:
                continue
            span = date.fromisoformat(site[3][-1]) - date.fromisoformat(site[3][0])
            familiar = span.days >= FAMILIAR
            away = distance_km(self.config.lat, self.config.lon, s.lat, s.lon)
            data = {"mw": round(s.power, 1), "pixels": s.pixels, "first": s.first,
                    "days": len(site[3]), "familiar": familiar}
            batch.snapshot.append(Track(f"{site[0]:.4f},{site[1]:.4f}", s.last, s.lat, s.lon, data))
            if familiar:
                continue
            fresh += 1
            if away <= NEAR or s.power >= FAR_MW:
                strong = s.power >= (100 if away <= NEAR else 1000)
                batch.events.append(Event(
                    uid=f"{site[0]:.4f},{site[1]:.4f}-{site[2]}", kind="heat", ts=s.last,
                    severity=2 if strong else int(s.power >= NEAR_MW), lat=s.lat, lon=s.lon,
                    title=f"New heat source, {s.power:.0f} MW" if s.power >= 1
                    else "New heat source, under 1 MW", data=data))
        old, single = _day(now - REMEMBER * 86400), _day(now - FORGET_SINGLE * 86400)
        for site in known:
            site[3] = [d for d in site[3] if d >= old]
        known = [x for x in known if x[3] and (len(x[3]) > 1 or x[3][0] >= single)]
        batch.data_ts = max((t.ts for t in batch.snapshot), default=now)
        batch.samples = [Sample("count/new", now, fresh),
                         Sample("count/all", now, len(batch.snapshot))]
        batch.note = (f"{len(batch.snapshot)} sources in 24 h, {fresh} new, "
                      f"{len(known)} places remembered")
        return batch, known


def _day(ts: float) -> str:
    return f"{datetime.fromtimestamp(ts, UTC):%Y-%m-%d}"

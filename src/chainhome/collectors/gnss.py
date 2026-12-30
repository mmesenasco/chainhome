"""How well aircraft over Europe know where they are: one circle a minute, from adsb.fi.

No open network gives the whole continent in one answer, so Europe is covered with circles, asked
in turn: a round takes about half an hour. adsb.fi allows one request a second for personal use;
this is one a minute.

What is kept: how many aircraft crossed each 1 degree cell in an hour, and how many reported a poor
position. An aircraft counts once per cell and hour, so one faulty transponder is one aircraft and
not a hundred readings. Which aircraft they were is forgotten when the hour ends.
"""

from __future__ import annotations

import json
import math
import time

from ..collector import Collector
from ..db import Batch, Cell, Sample
from ..geo import cell, inside
from .adsb import has_position, navigation_quality

API = "https://opendata.adsb.fi/api/v3"
RADIUS = 463  # km, 250 nautical miles: the largest circle allowed
SIZE = 1.0  # degrees
AREA = (35.0, -11.0, 70.0, 43.0)  # south, west, north, east: where aircraft are heard


def circles(area: tuple[float, float, float, float] = AREA) -> list[tuple[float, float]]:
    """Centres that leave hardly a gap, in rows shifted by half a step, as bees do."""
    south, west, north, east = area
    out, lat, row = [], south + 2, 0
    while lat <= north + 1:
        # The step is the one of the edge nearest to the equator, where degrees are longest.
        wide = math.cos(math.radians(max(abs(lat) - 2.1, 0)))
        step = math.sqrt(3) * RADIUS * 0.96 / (111.32 * wide)
        lon = west + 2 + (step / 2 if row % 2 else 0)
        while lon - step / 2 < east:
            out.append((round(lat, 1), round(lon, 1)))
            lon += step
        lat += 1.5 * RADIUS * 0.96 / 111.2
        row += 1
    return out


def disturbed(rated: int, degraded: int, least: int = 5) -> int:
    """0 fine, 1 some trouble, 2 much. One aircraft is taken away: it may just be faulty.

    The same idea as gpsjam.org, with a higher first step: over quiet countries two or three
    aircraft in a hundred always report a poor position. `least` is for a day of readings.
    """
    share = (degraded - 1) / rated if rated else 0
    return 0 if degraded < least or share < 0.05 else 2 if share >= 0.12 else 1


class Gnss(Collector):
    name = "gnss_europe"
    interval = 60
    max_data_age = 1800
    FIRST = 10  # seconds between circles until Europe has been seen once: 33 requests
    cell_days = 8
    attribution = "adsb.fi (https://adsb.fi), personal and non-commercial use"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.round = circles()
        self.started = int(time.time())
        self.set_pace()
        self.hour = 0
        self.seen: dict[str, dict[str, bool | None]] = {}  # cell, then aircraft: this hour only

    def set_pace(self) -> None:
        """Nothing to show before the first round, or after half a day off: then it hurries."""
        done = int(self.db.get_state("gnss.round") or 0)
        self.interval = type(self).interval if time.time() - done < 43200 else self.FIRST

    async def collect(self) -> Batch:
        turn = int(self.db.get_state("gnss.turn") or 0) % len(self.round)
        self.db.set_state("gnss.turn", str(turn + 1))  # also when it fails: the next one may not
        lat, lon = self.round[turn]
        _, body, _ = await self.get(f"{API}/lat/{lat}/lon/{lon}/dist/250")
        batch = self.build(body, int(time.time()), turn)
        if turn == len(self.round) - 1:
            self.db.set_state("gnss.round", str(int(time.time())))
        self.set_pace()
        return batch

    def build(self, body: bytes, now: int, turn: int = 0) -> Batch:
        doc = json.loads(body)
        found = doc["ac"] if "ac" in doc else doc["aircraft"]
        if self.hour != now // 3600:
            self.hour, self.seen = now // 3600, {}
        # A new start in the middle of an hour must not write over what was counted before.
        ts = max(self.hour * 3600, self.started)
        touched = set()
        for ac in found or []:
            if not has_position(ac) or not inside(self.config.theatre, ac["lat"], ac["lon"]):
                continue
            quality = navigation_quality(ac)
            if quality is None:
                continue
            key = cell(ac["lat"], ac["lon"], SIZE)
            here = self.seen.setdefault(key, {})
            here[ac["hex"]] = bool(here.get(ac["hex"])) or quality
            touched.add(key)
        batch = Batch(data_ts=now)
        for key in touched:
            here = self.seen[key]
            batch.cells.append(Cell(key, ts, len(here), len(here), sum(map(bool, here.values()))))
        if turn == len(self.round) - 1:
            every = [bad for here in self.seen.values() for bad in here.values()]
            batch.samples = [Sample("rated", now, len(every)),
                             Sample("degraded", now, sum(map(bool, every)))]
        batch.note = (f"circle {turn + 1} of {len(self.round)}: {len(found or [])} aircraft; "
                      f"{len(self.seen)} cells this hour")
        return batch

"""Ships from Open Waters AIS, a network of volunteer receivers and partner feeds.

Anonymous use is free for non-commercial purposes: 20 area queries a minute, 100 square degrees
each. The last position of every ship is kept (without pleasure craft); a history only for those
that may matter, see ships.py. A warship usually does not transmit, so an empty list proves
nothing, and what a ship says about itself can be false.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from typing import Any

from .. import ships
from ..collector import Collector, parse_utc
from ..db import Batch, Sample, Track

API = "https://ais.openwaters.io/v1/vessels"
AREAS = {  # south, west, north, east
    "ligurian_sea": (42.5, 7.0, 44.6, 10.6),
    "sicily_channel": (35.0, 10.0, 38.5, 16.0),
    "baltic": (54.0, 13.0, 60.0, 29.0),
    "channel": (49.0, -6.0, 52.5, 4.5),
    "gibraltar": (35.0, -8.0, 37.5, -1.0),
    "aegean": (35.0, 20.0, 40.0, 28.0),
    "black_sea": (40.2, 28.0, 46.8, 41.0),
}
FRESH = 1800
SLOW_FOR = 2400  # seconds: one slow reading is a manoeuvre
KEEP = ("name", "type", "flag", "imo", "callsign", "destination", "eta", "draught", "length",
        "beam", "sog", "cog", "heading", "nav_status", "source")


class OpenWaters(Collector):
    name = "openwaters_ais"
    interval = 900
    max_data_age = 2700
    attribution = "Open Waters AIS (openwaters.io) and its sources, among them AISHub"

    async def collect(self) -> Batch:
        await self._lists_ready()
        docs = {}
        for area, box in AREAS.items():
            params = {"bbox": ",".join(map(str, box)), "max_age": "30m"}
            _, body, _ = await self.get(API, params=params)
            docs[area] = json.loads(body)
            await asyncio.sleep(1)
        seen = json.loads(self.db.get_state("openwaters.slow") or "{}")
        batch, slow_since = self.build(docs, int(time.time()), seen)
        self.db.set_state("openwaters.slow", json.dumps(slow_since))
        return batch

    async def _lists_ready(self) -> None:
        """On the very first start, give the sanctions list a moment to arrive."""
        if "ship_lists" in self.config.disabled:
            return
        for _ in range(30):
            if self.db.rows("SELECT 1 FROM reference WHERE source='ship_lists' LIMIT 1"):
                return
            await asyncio.sleep(1)

    def build(
        self, docs: dict[str, dict], now: int, seen: dict[str, int] | None = None
    ) -> tuple[Batch, dict[str, int]]:
        """Seen: when each slow ship was first found slow. Returned updated."""
        batch = Batch(snapshot=[])
        seen, slow_since, done = seen or {}, {}, set()
        notes = []
        for area, doc in docs.items():
            fleet = []
            for feature in doc["features"]:
                p = feature["properties"]
                if p.get("kind") != "vessel" or not p.get("position_at"):
                    continue
                ts = parse_utc(p["position_at"])
                if now - FRESH <= ts <= now + 300:
                    lon, lat = feature["geometry"]["coordinates"][:2]
                    fleet.append((p, ts, (lat, lon)))
                    batch.data_ts = max(batch.data_ts or 0, ts)
            anchored = [at for p, _, at in fleet
                        if p.get("nav_status") in (1, 5) and (p.get("length") or 0) >= 80]
            counts: Counter[str] = Counter()
            for p, ts, at in fleet:
                mmsi = str(p["mmsi"])
                listing = self.db.lookup("ship_lists", str(p["imo"])) if p.get("imo") else None
                kind = ships.category(p, listing)
                if ships.slow(p) and not ships.waiting(p, at, anchored):
                    slow_since[mmsi] = seen.get(mmsi, now)
                    if kind == "traffic" and now - slow_since[mmsi] >= SLOW_FOR:
                        kind = "slow"
                counts[kind] += 1
                if mmsi in done or (kind == "traffic" and p.get("type") in ships.PLEASURE):
                    continue
                done.add(mmsi)
                data: dict[str, Any] = {k: p[k] for k in KEEP if p.get(k) not in (None, "")}
                data["why"] = kind
                if kind == "slow":
                    data["slow_since"] = slow_since[mmsi]
                track = Track(entity=mmsi, ts=ts, lat=at[0], lon=at[1], data=data)
                batch.snapshot.append(track)
                if kind != "traffic":
                    batch.tracks.append(Track(mmsi, ts, *at, {
                        k: data[k] for k in ("name", "why", "sog", "cog") if k in data}))
            batch.samples.append(Sample(f"vessels/{area}", now, len(fleet)))
            batch.samples += [
                Sample(f"{k}/{area}", now, counts[k]) for k in ships.CATEGORIES if k != "traffic"
            ]
            notes.append(f"{area} {len(fleet)}")
        if batch.data_ts is None:
            raise ValueError("no fresh vessel in any area")
        batch.note = "vessels: " + ", ".join(notes)
        return batch, slow_since

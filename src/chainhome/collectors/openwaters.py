"""Ships from Open Waters AIS, a network of volunteer receivers and partner feeds.

Anonymous use is free for non-commercial purposes: 20 area queries a minute, 100 square degrees
each. Only two groups are stored ship by ship: military vessels, and large ships that claim to be
under way while barely moving, the pattern seen before some submarine cable breaks. Everything
else is counted. A warship usually does not transmit, so an empty list proves nothing.
"""

from __future__ import annotations

import asyncio
import json
import time

from ..collector import Collector, parse_utc
from ..db import Batch, Sample, Track

API = "https://ais.openwaters.io/v1/vessels"
AREAS = {  # south, west, north, east
    "ligurian_sea": (42.5, 7.0, 44.6, 10.6),
    "sicily_channel": (35.0, 10.0, 38.5, 16.0),
    "baltic": (54.0, 13.0, 60.0, 29.0),
}
MILITARY = 35  # ITU ship type
UNDER_WAY = 0  # navigation status "under way using engine"
FRESH = 1800


def loitering(p: dict) -> bool:
    return (
        p.get("nav_status") == UNDER_WAY
        and p.get("length", 0) >= 80
        and 0.3 <= p.get("sog", 99) <= 4
    )


class OpenWaters(Collector):
    name = "openwaters_ais"
    interval = 600
    max_data_age = 1800
    attribution = "Open Waters AIS (openwaters.io) and its sources, among them AISHub"

    async def collect(self) -> Batch:
        docs = {}
        for area, box in AREAS.items():
            params = {"bbox": ",".join(map(str, box)), "max_age": "30m"}
            _, body, _ = await self.get(API, params=params)
            docs[area] = json.loads(body)
            await asyncio.sleep(1)
        return self.build(docs, int(time.time()))

    def build(self, docs: dict[str, dict], now: int) -> Batch:
        batch = Batch()
        notes = []
        for area, doc in docs.items():
            vessels = military = slow = 0
            for feature in doc["features"]:
                p = feature["properties"]
                if p.get("kind") != "vessel" or not p.get("position_at"):
                    continue
                ts = parse_utc(p["position_at"])
                if not now - FRESH <= ts <= now + 300:
                    continue
                vessels += 1
                batch.data_ts = max(batch.data_ts or 0, ts)
                is_military, is_slow = p.get("type") == MILITARY, loitering(p)
                military += is_military
                slow += is_slow
                if is_military or is_slow:
                    lon, lat = feature["geometry"]["coordinates"][:2]
                    batch.tracks.append(Track(
                        entity=str(p["mmsi"]), ts=ts, lat=lat, lon=lon,
                        data={"name": p.get("name"), "flag": p.get("flag"), "type": p.get("type"),
                              "sog": p.get("sog"), "cog": p.get("cog"), "length": p.get("length"),
                              "why": "military" if is_military else "loitering",
                              "feed": p.get("source")},
                    ))
            batch.samples += [
                Sample(f"vessels/{area}", now, vessels), Sample(f"military/{area}", now, military),
                Sample(f"loitering/{area}", now, slow),
            ]
            notes.append(f"{area} {vessels}")
        if batch.data_ts is None:
            raise ValueError("no fresh vessel in any area")
        batch.note = "vessels: " + ", ".join(notes)
        return batch

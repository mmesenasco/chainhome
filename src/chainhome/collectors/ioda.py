"""Internet outages by country from IODA (Georgia Tech)."""

from __future__ import annotations

import json
import time

from ..collector import Collector
from ..db import Batch, Event, Sample

API = "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events"
COUNTRIES = set(
    "AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FR GB GE GR HR HU IE IS IT LI LT LU LV MC MD ME "
    "MK MT NL NO PL PT RO RS RU SE SI SK SM TR UA VA XK".split()
)
# In very small countries one operator's maintenance looks like a national outage.
TINY = {"AD", "LI", "MC", "SM", "VA"}


class Ioda(Collector):
    name = "ioda"
    interval = 600
    max_data_age = 3600
    attribution = "IODA, Georgia Institute of Technology"

    async def collect(self) -> Batch:
        now = int(time.time())
        params = {"entityType": "country", "from": now - 86400, "until": now, "limit": 1000}
        _, body, _ = await self.get(API, params=params)
        return self.build(body, now)

    def build(self, body: bytes, now: int) -> Batch:
        doc = json.loads(body)
        if doc.get("error"):
            raise ValueError(f"IODA: {doc['error']}")
        batch = Batch(data_ts=now)
        active: dict[str, set[str]] = {c: set() for c in COUNTRIES}
        for row in doc["data"]:
            code = row["location"].split("/")[1]
            if code not in COUNTRIES:
                continue
            end = row["start"] + row["duration"]
            ongoing = end >= now - 1800
            if ongoing:
                active[code].add(row["datasource"])
            severity = 0 if code in TINY else 1 if row["duration"] < 3600 else 2
            batch.events.append(Event(
                uid=f"{code}-{row['datasource']}-{row['start']}", kind="internet_outage",
                ts=row["start"], severity=severity,
                title=f"{row['location_name']}: drop seen by {row['datasource']}",
                data={"country": code, "datasource": row["datasource"], "score": row["score"],
                      "duration": row["duration"], "ongoing": ongoing},
            ))
        # How many independent methods see a drop right now: two is a confirmation.
        batch.samples = [Sample(f"methods/{c}", now, len(s)) for c, s in active.items()]
        batch.note = f"{len(batch.events)} European events in 24 h"
        return batch

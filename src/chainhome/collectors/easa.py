"""Conflict zone bulletins of the European aviation safety agency: where not to fly, and why."""

from __future__ import annotations

import html
import json
import re
import time
from datetime import datetime
from typing import Any

from ..collector import Collector
from ..db import Batch, Event, Track

URL = "https://www.easa.europa.eu/en/domains/air-operations/czibs/export-json?page&_format=json"
# A readable place for each area, by the first words of its title or by country.
PLACES = {
    "Persian Gulf": (26.0, 52.5), "Ukraine": (49.0, 31.4), "Russia": (55.0, 38.5),
    "Syria": (35.0, 38.5), "Iran": (32.5, 54.0), "Iraq": (33.0, 43.7), "Lebanon": (33.9, 35.9),
    "Jordan": (31.2, 36.5), "Saudi Arabia": (24.0, 45.0), "Israel": (31.4, 34.9),
    "Yemen": (15.5, 47.0), "Libya": (27.5, 17.5), "Sudan": (15.5, 30.0), "Somalia": (5.5, 46.0),
    "Mali": (17.5, -3.0), "Afghanistan": (34.0, 66.0), "Pakistan": (29.0, 67.0),
    "Cuba": (21.8, -79.0), "Belarus": (53.5, 28.0), "Moldova": (47.2, 28.5), "Egypt": (27.0, 30.0),
    "Armenia": (40.2, 45.0), "Azerbaijan": (40.4, 47.7), "Georgia": (42.1, 43.5),
    "Turkey": (39.0, 35.0), "Venezuela": (7.5, -66.0), "Ethiopia": (9.0, 39.5),
    "Niger": (17.0, 9.0), "Burkina Faso": (12.5, -1.6), "Haiti": (19.0, -72.5),
}


def place(name: str, country: str) -> tuple[float, float] | None:
    for text in (name, country.split(",")[0]):
        for key, at in PLACES.items():
            if re.search(rf"\b{key}\b", text):
                return at
    return None


class Easa(Collector):
    name = "easa_airspace"
    interval = 6 * 3600
    max_data_age = 2 * 86400
    attribution = "EASA Conflict Zone Information Bulletins"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(URL)
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        for z in doc["conflict_zones"]:
            name = html.unescape(z["name"]).strip()
            stamp = re.search(r'datetime="([^"]+)"', z["updated"])
            ts = int(datetime.fromisoformat(stamp[1] if stamp else z["issued_date"]).timestamp())
            active = z["status"] == "Active"
            at = place(name, html.unescape(z["country"] or ""))
            until = "-".join(reversed((z["valid_until_date"] or "").split("/")))
            data = {"name": name, "until": until, "status": z["status"],
                    "issued": z["issued_date"][:10],
                    "url": f"https://www.easa.europa.eu/en/node/{int(z['Nid'])}"}
            if active and at:
                batch.snapshot.append(Track(z["Nid"], ts, *at, data))
            if now - ts <= 90 * 86400:
                lat, lon = at or (None, None)
                batch.events.append(Event(
                    uid=f"{z['Nid']}-{ts}", kind="airspace_warning", ts=ts, lat=lat, lon=lon,
                    severity=int(active), data=data,
                    title=f"EASA {'warning' if active else 'withdraws its warning'}: {name}"))
        if not batch.snapshot:
            raise ValueError("no active bulletin: the page has probably changed")
        batch.note = f"{len(batch.snapshot)} active bulletins"
        return batch

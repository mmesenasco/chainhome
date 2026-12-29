"""Rain already fallen, with the amounts beyond which the region expects damage.

The table is an hour or so behind: it cannot tell of a cloudburst, but it tells how much water
is on its way down to the rivers.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Place, Sample
from ..geo import distance_km

URL = "https://www.arpa.piemonte.it/rischi_naturali/data/tr/tab_pluv.geojson"
MAX_AGE = 5 * 3600
REACH, NEAR = 250, 80  # km
SPANS = {"1h": "h24_1h", "3h": "h24_3h", "6h": "h24_6h", "12h": "h24_12h", "24h": "h48_24h"}


BROKEN = 9999  # written for a gauge out of order: without care it would be a red alert


def over(p: dict[str, Any]) -> tuple[int, str | None]:
    """The worst level reached, 0 to 3, and in which span of hours."""
    worst: tuple[int, str | None] = (0, None)
    for span, key in SPANS.items():
        value = p.get(f"max_{key}")
        for level in (1, 2, 3):
            limit = p.get(f"threshold_{key}_cod{level + 1}")
            if None in (value, limit) or value >= BROKEN or not 0 < limit < BROKEN:
                continue
            if value >= limit:
                worst = max(worst, (level, span), key=lambda x: x[0])
    return worst


class ArpaRain(Collector):
    name = "arpa_rain"
    interval = 1800
    max_data_age = 4 * 3600
    sample_days = 90
    local = True
    attribution = "Arpa Piemonte, CC BY 4.0"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(URL)
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        batch, high = Batch(), 0
        for f in doc["features"]:
            p = f["properties"]
            parts = [p.get(f"rain_h24_p{i}") for i in (1, 3, 5, 7)]
            if not p.get("last_date") or any(v is None or v >= BROKEN for v in parts):
                continue
            ts = parse_utc(p["last_date"])
            lon, lat = f["geometry"]["coordinates"][:2]
            km = distance_km(self.config.lat, self.config.lon, lat, lon)
            if now - ts > MAX_AGE or km > REACH:
                continue
            level, span = over(p)
            series, name = f"rain_24h_mm/{p['code']}", p["name"].title()
            total = round(sum(parts), 1)
            batch.samples.append(Sample(series, ts, total))
            batch.places.append(Place(series, name, lat, lon, {
                "river": (p.get("basin") or "").title(), "level": level, "span": span,
                "max_1h": p.get("max_h24_1h"), "max_3h": p.get("max_h24_3h")}))
            high += level > 0
            if level and km <= NEAR:
                batch.events.append(Event(
                    uid=f"{p['code']}-{p['day_0'][:10]}", kind="heavy_rain", ts=ts, lat=lat,
                    lon=lon, severity=level, title=f"Heavy rain at {name}: {total} mm in 24 h",
                    data={"name": name, "mm": total, "level": level, "span": span}))
        if not batch.samples:
            raise ValueError("no fresh rain gauge")
        batch.data_ts = max(s.ts for s in batch.samples)
        batch.note = f"{len(batch.samples)} rain gauges, {high} over a threshold"
        return batch

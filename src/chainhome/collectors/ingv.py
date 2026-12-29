"""Earthquakes from INGV: small ones near home, larger ones across Italy."""

from __future__ import annotations

import csv
import io
import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

import aiohttp

from ..collector import Collector, parse_utc
from ..db import Batch, Event
from ..geo import distance_km

log = logging.getLogger("chainhome")
URL = "https://webservices.ingv.it/fdsnws/event/1/query"


def severity(magnitude: float) -> int:
    return sum(magnitude >= limit for limit in (2.5, 4.0, 5.0, 6.0))


class Ingv(Collector):
    name = "ingv"
    interval = 300  # two requests each; a location takes minutes to be published anyway
    max_data_age = 86400
    attribution = "INGV, CC BY 4.0"
    keep = True
    local = True

    async def collect(self) -> Batch:
        start = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
        common = {"format": "text", "starttime": start, "orderby": "time"}
        near = {"lat": self.config.lat, "lon": self.config.lon, "maxradiuskm": 150, "minmag": 0}
        italy = {"minlat": 35, "maxlat": 48, "minlon": 6, "maxlon": 19, "minmag": 2}
        found: dict[str, Event] = {}
        for query in (near, italy):
            status, body, _ = await self.get(URL, params=common | query)
            if status != 204:  # 204 means "no earthquakes"
                found |= {e.uid: e for e in self.parse(body.decode("utf-8"))}
        batch = Batch(events=list(found.values()))
        recent = max((e.ts for e in batch.events), default=None)
        if not self.db.get_state("ingv.past"):
            batch.events += await self.past(common, near, found.keys())
        batch.data_ts = recent
        batch.note = f"{len(found)} earthquakes in 48 h"
        return batch

    async def past(self, common: dict[str, Any], near: dict[str, Any], known: Iterable[str]
                   ) -> list[Event]:
        """All those of magnitude 2 or more since 1985, asked once."""
        try:
            status, body, _ = await self.get(URL, params=common | near | {
                "starttime": "1985-01-01", "minmag": 2, "limit": 10000})
        except (aiohttp.ClientError, TimeoutError) as exc:
            log.warning("ingv: the past did not come, %s: again later", type(exc).__name__)
            return []
        out = [e for e in self.parse(body.decode("utf-8")) if e.uid not in known] \
            if status != 204 else []
        self.db.set_state("ingv.past", str(len(out)))
        return out

    def parse(self, text: str) -> list[Event]:
        events = []
        for r in csv.DictReader(io.StringIO(text), delimiter="|"):
            lat, lon, mag = float(r["Latitude"]), float(r["Longitude"]), float(r["Magnitude"])
            km = distance_km(self.config.lat, self.config.lon, lat, lon)
            events.append(Event(
                uid=r["#EventID"], kind=r["EventType"].replace(" ", "_"), ts=parse_utc(r["Time"]),
                severity=severity(mag), lat=lat, lon=lon,
                title=f"M {mag} {r['EventLocationName']}",
                data={"magnitude": mag, "magnitude_type": r["MagType"], "km": round(km),
                      "depth_km": float(r["Depth/Km"] or 0), "author": r["Author"]},
            ))
        return events

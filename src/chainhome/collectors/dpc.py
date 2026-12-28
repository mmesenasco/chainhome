"""National flood and landslide alert bulletin of the Italian Civil Protection."""

from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from ..collector import Collector
from ..db import Batch, Event, Sample

RAW = (
    "https://raw.githubusercontent.com/pcm-dpc/"
    "DPC-Bollettini-Criticita-Idrogeologica-Idraulica/master/files"
)
ROME = ZoneInfo("Europe/Rome")
LEVELS = {"NESSUNA": 0, "GIALLA": 1, "ARANCIONE": 2, "ROSSA": 3}
RISKS = {
    "Per rischio idraulico": "hydraulic", "Per rischio temporali": "thunderstorm",
    "Per rischio idrogeologico": "hydrogeological",
}


def bulletin_id(blob: bytes) -> str:
    """The 'latest' archive names its files after the bulletin: 20261227_1406_today.shp."""
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        for name in zf.namelist():
            if m := re.search(r"(\d{8}_\d{4})_today\.", name):
                return m[1]
    raise ValueError("no bulletin id in the archive")


def level(text: str) -> int:
    """'… / ALLERTA GIALLA' to 1. An unknown wording is an error, never a silent green."""
    words = text.rsplit("/", 1)[-1].split()
    for word in words:
        if word in LEVELS:
            return LEVELS[word]
    raise ValueError(f"unknown alert level: {text!r}")


def centroid(topo: dict[str, Any], geometry: dict[str, Any]) -> tuple[float, float]:
    """Centre of the bounding box, good enough to place a label."""
    sx, sy = topo["transform"]["scale"]
    tx, ty = topo["transform"]["translate"]
    xs, ys = [], []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
            return
        x = y = 0
        for dx, dy in topo["arcs"][~node if node < 0 else node]:
            x, y = x + dx, y + dy
            xs.append(x)
            ys.append(y)

    walk(geometry["arcs"])
    return (min(ys) + max(ys)) / 2 * sy + ty, (min(xs) + max(xs)) / 2 * sx + tx


def parse_zones(topo: dict[str, Any], stamp: str, day: str) -> tuple[list[Event], list[Sample]]:
    issued = datetime.strptime(stamp, "%Y%m%d_%H%M").replace(tzinfo=ROME)
    ts = int(issued.timestamp())
    valid = (issued + timedelta(days=day == "tomorrow")).date().isoformat()
    events, samples = [], []
    for geometry in next(iter(topo["objects"].values()))["geometries"]:
        props = geometry["properties"]
        zone = props["Nome zona"]
        risks = {short: level(props[label]) for label, short in RISKS.items()}
        worst = max(risks.values())
        lat, lon = centroid(topo, geometry)
        samples.append(Sample(f"{day}/{zone}@{lat:.2f},{lon:.2f}", ts, worst))
        if worst:
            colour = next(k for k, v in LEVELS.items() if v == worst).lower()
            events.append(Event(
                # Keyed by validity day: a corrected bulletin replaces the earlier one.
                uid=f"{valid}-{lat:.2f},{lon:.2f}", kind="weather_alert", ts=ts, severity=worst,
                lat=round(lat, 4), lon=round(lon, 4), title=f"Allerta {colour}: {zone} ({valid})",
                data={"zone": zone, "valid": valid, "bulletin": stamp, "risks": risks},
            ))
    return events, samples


class DpcBulletin(Collector):
    name = "dpc_bulletin"
    interval = 1800  # normally one bulletin a day
    max_data_age = 30 * 3600  # one bulletin a day, normally by 16:00
    attribution = "Dipartimento della Protezione Civile, CC BY 4.0"
    local = True

    async def collect(self) -> Batch:
        etag = self.db.get_state("dpc.etag")
        headers = {"If-None-Match": etag} if etag else {}
        status, blob, resp = await self.get(f"{RAW}/all/latest_all.zip", headers=headers)
        if status == 304:
            return Batch(note="no new bulletin")
        stamp = bulletin_id(blob)
        batch = Batch()
        for day in ("today", "tomorrow"):
            _, body, _ = await self.get(f"{RAW}/topojson/{stamp}_{day}.json")
            events, samples = parse_zones(json.loads(body), stamp, day)
            batch.events += events
            batch.samples += samples
        batch.data_ts = batch.samples[0].ts
        batch.note = f"bulletin {stamp}, {len(batch.events)} zones on alert"
        self.withdraw(stamp, {e.uid for e in batch.events})
        self.db.store(self.name, batch, private=self.private)
        if "ETag" in resp:
            self.db.set_state("dpc.etag", resp["ETag"])
        return batch

    def withdraw(self, stamp: str, current: set[str]) -> None:
        """Drop alerts that a newer bulletin no longer confirms for the same days."""
        issued = datetime.strptime(stamp, "%Y%m%d_%H%M").replace(tzinfo=ROME)
        for days in (0, 1):
            valid = (issued + timedelta(days=days)).date().isoformat()
            for row in self.db.rows(
                "SELECT uid FROM events WHERE source=? AND uid LIKE ?", (self.name, f"{valid}-%")
            ):
                if row["uid"] not in current:
                    with self.db.conn:
                        self.db.conn.execute(
                            "DELETE FROM events WHERE source=? AND uid=?", (self.name, row["uid"])
                        )

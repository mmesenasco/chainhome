"""Public charging points nearby, from the open export of Open Charge Map (CC BY 4.0), no key.

It is written by volunteers: a place may have changed since it was last seen, so its date goes with
it, and a price is shown only as they wrote it. The official register (PUN) answers only its own
site. The whole export, about 50 MB, is read once a week without being unpacked.
"""

from __future__ import annotations

import asyncio
import json
import re
import tarfile
import time
from pathlib import Path
from typing import Any

import aiohttp

from ..collector import Collector, parse_utc
from ..db import Batch, Track
from ..geo import distance_km

URL = "https://codeload.github.com/openchargemap/ocm-export/tar.gz/refs/heads/main"
REACH = 40  # km
VOLUNTEERS = 1  # the other providers have licences of their own
SHUT = {100, 150, 200, 210}  # not working, planned, removed, twice in the list
PLUGS = {25: "Type 2", 1036: "Type 2", 33: "CCS", 2: "CHAdeMO", 28: "Schuko", 30: "Tesla",
         27: "Tesla", 36: "Type 3A", 16: "CEE", 1: "Type 1"}


def price(text: str) -> float | None:
    """Euro for each kWh, only where the note says just that."""
    found = re.fullmatch(r"[€\s]*(\d)[.,](\d{1,3})\s*(?:€|euro)?\s*/?\s*(?:kwh?)?\s*",
                         text.strip(), re.I)
    value = float(f"{found[1]}.{found[2]}") if found else None
    return value if value and 0.1 <= value <= 1.5 else None


def site(raw: dict[str, Any], operators: dict[int, str]) -> dict[str, Any] | None:
    where = raw.get("AddressInfo") or {}
    if raw.get("DataProviderID") != VOLUNTEERS or raw.get("StatusTypeID") in SHUT:
        return None
    plugs: dict[tuple[str, float], int] = {}
    for c in raw.get("Connections") or []:
        if c.get("StatusTypeID") in SHUT:
            continue
        key = PLUGS.get(c.get("ConnectionTypeID"), "other"), float(c.get("PowerKW") or 0)
        plugs[key] = plugs.get(key, 0) + (c.get("Quantity") or 1)
    if not plugs:
        return None
    note = (raw.get("UsageCost") or "").strip()[:80]
    seen = raw.get("DateLastVerified") or raw.get("DateLastStatusUpdate") or raw["DateCreated"]
    return {"layer": "charging", "name": (where.get("Title") or "").strip(),
            "address": (where.get("AddressLine1") or "").strip(), "town": where.get("Town") or "",
            "operator": operators.get(raw.get("OperatorID") or 0, ""),
            "kw": max(k for _, k in plugs), "points": raw.get("NumberOfPoints"),
            "plugs": [[name, kw, n] for (name, kw), n in sorted(
                plugs.items(), key=lambda x: -x[0][1])],
            "price": note, "free": note.lower() in ("free", "gratis", "gratuito", "0"),
            "euro": price(note), "seen": parse_utc(seen.replace("Z", "+00:00"))}


def read(path: Path, lat: float, lon: float) -> list[Track]:
    raws, operators = [], {}
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            reference = member.name.endswith("/referencedata.json")
            if not member.isfile() or not (reference or "/data/IT/" in member.name):
                continue
            body = archive.extractfile(member)
            doc = json.load(body) if body else {}
            if reference:
                operators = {o["ID"]: o["Title"] for o in doc.get("Operators", [])}
                continue
            where = doc.get("AddressInfo") or {}
            if where.get("Latitude") is not None and distance_km(
                    lat, lon, where["Latitude"], where["Longitude"]) <= REACH:
                raws.append(doc)
    operators.pop(1, None)  # "unknown operator"
    out = []
    for raw in raws:
        if found := site(raw, operators):
            where = raw["AddressInfo"]
            out.append(Track(str(raw["ID"]), found["seen"], where["Latitude"],
                             where["Longitude"], found))
    return out


class Charging(Collector):
    name = "charging"
    interval = 7 * 86400
    max_data_age = 30 * 86400
    attribution = "Open Charge Map contributors, CC BY 4.0"
    local = True

    async def collect(self) -> Batch:
        path = self.config.data_dir / "charging.part"
        try:
            async with self.session.get(URL, timeout=aiohttp.ClientTimeout(
                    total=1800, connect=20)) as resp:
                resp.raise_for_status()
                with path.open("wb") as out:
                    async for part in resp.content.iter_chunked(1 << 16):
                        out.write(part)
            sites = await asyncio.to_thread(read, path, self.config.lat, self.config.lon)
        finally:
            path.unlink(missing_ok=True)
        if not sites:
            raise ValueError("no charging point nearby in the export")
        return Batch(data_ts=int(time.time()), snapshot=sites,
                     note=f"{len(sites)} places within {REACH} km, "
                          f"{sum(t.data['kw'] >= 50 for t in sites)} fast")

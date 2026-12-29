"""Traffic by TomTom, asked only while somebody looks at it. It needs a free key.

The terms (1 December 2026, clause 11.4) forbid storing the results, and keeping them to serve
several people; 11.6.1 forbids mixing them into a database of other data. So every browser gets its
own answer, straight through: nothing is written on disk, nothing reaches the engine of the
situations, and only the number of our own requests is kept. The source in the list below asks
nothing: it says how the last request went and how many are left.
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from datetime import UTC, datetime
from typing import Any

import aiohttp

from ..collector import Collector, parse_utc
from ..config import Config
from ..db import Batch, Database
from ..geo import distance_km

INCIDENTS = "https://api.tomtom.com/traffic/services/5/incidentDetails"
ROUTE = "https://api.tomtom.com/routing/1/calculateRoute"
FLOW = "https://api.tomtom.com/traffic/map/4/tile/flow/relative0-dark"
FIELDS = ("{incidents{type,geometry{type,coordinates},properties{id,iconCategory,magnitudeOfDelay,"
          "events{description,code,iconCategory},startTime,endTime,from,to,length,delay,"
          "roadNumbers,timeValidity}}}")
WHAT = {1: "accident", 2: "weather", 3: "hazard", 4: "weather", 5: "ice", 6: "jam", 7: "lane",
        8: "closed", 9: "works", 10: "weather", 11: "flood", 14: "breakdown"}
# Free each month: 2,500 readings of the incidents, 20,000 routes, 200,000 pictures.
MONTH = {"incidents": 2400, "routes": 19000, "tiles": 190000}
DAY = {"incidents": 80, "routes": 1200, "tiles": 12000}
SIDE = 49  # km each way from home: the largest area allowed is 10,000 km2
POINTS = 40  # of a line on the map


class Refused(RuntimeError):
    """What to tell the page: a status and a reason, never the key."""

    def __init__(self, status: int, reason: str) -> None:
        super().__init__(reason)
        self.status = status


def on(config: Config) -> bool:
    return bool(config.tomtom_key) and "tomtom" not in config.disabled


def used(db: Database) -> dict[str, int]:
    """Our own requests this month and today, by kind."""
    now = datetime.now(UTC)
    kept = json.loads(db.get_state("tomtom.used") or "{}")
    return {k: v for k, v in kept.items() if k.startswith((f"{now:%Y-%m} ", f"{now:%Y-%m-%d} "))}


def spend(db: Database, kind: str, many: int = 1) -> None:
    now, counts = datetime.now(UTC), used(db)
    for period, limit in ((f"{now:%Y-%m} {kind}", MONTH[kind]), (f"{now:%Y-%m-%d} {kind}",
                                                                 DAY[kind])):
        if counts.get(period, 0) + many > limit:
            raise Refused(429, "the free readings of TomTom are over for this period")
        counts[period] = counts.get(period, 0) + many
    db.set_state("tomtom.used", json.dumps(counts))


async def ask(session: Any, db: Database, kind: str, url: str, params: dict[str, str]
              ) -> tuple[bytes, str]:
    """One answer, and how long TomTom lets a browser keep it."""
    spend(db, kind)
    status, body, keep = 0, b"", ""
    try:
        async with session.get(url, params=params,
                               timeout=aiohttp.ClientTimeout(total=15)) as resp:
            status, body = resp.status, await resp.read()
            keep = resp.headers.get("Cache-Control", "")
        said = {200: "", 401: "refuses the key", 403: "refuses the key",
                429: "says that the requests are too many"}.get(status, f"answers {status}")
    except (aiohttp.ClientError, TimeoutError) as exc:
        said = f"does not answer: {type(exc).__name__}"
    if status in (401, 403):
        said += (": check CHAINHOME_TOMTOM_KEY, and that the key is allowed to use the "
                 + ("Routing API" if kind == "routes" else "Traffic API"))
    db.set_state("tomtom.last", json.dumps([int(time.time()), said and f"TomTom {said}"]))
    if said:
        raise Refused(502, f"TomTom {said}")
    return body, keep or "no-store"


def box(lat: float, lon: float) -> str:
    lat, lon = round(lat, 2), round(lon, 2)  # about a kilometre: no need to tell more
    tall = SIDE / 111.2
    broad = SIDE / (111.32 * math.cos(math.radians(lat)))
    return ",".join(f"{v:.4f}" for v in (lon - broad, lat - tall, lon + broad, lat + tall))


def thin(line: list[list[float]]) -> list[list[float]]:
    """Fewer points, with both ends."""
    step = max(1, math.ceil(len(line) / POINTS))
    kept = line[::step]
    if kept[-1] != line[-1]:
        kept.append(line[-1])
    return [[round(x, 5), round(y, 5)] for x, y in kept]


def readable(doc: dict[str, Any], config: Config, now: int) -> dict[str, Any]:
    """The incidents in the shape of the other layers of the map."""
    out = []
    for one in doc["incidents"]:
        p, shape = one["properties"], one["geometry"]
        line = shape["coordinates"] if shape["type"] == "LineString" else [shape["coordinates"]]
        if not line:
            continue
        # A long queue touches home where it is closest, not in its middle.
        km = min(distance_km(config.lat, config.lon, y, x) for x, y in line)
        said = "; ".join(dict.fromkeys(e["description"] for e in p.get("events") or []
                                       if e.get("description")))
        out.append({"type": "Feature", "geometry": {
            "type": "Point", "coordinates": line[len(line) // 2]}, "properties": {
            "layer": "jam", "source": "tomtom", "entity": str(p["id"])[:80], "ts": now,
            "what": WHAT.get(p.get("iconCategory"), "other"),
            "level": p.get("magnitudeOfDelay") or 0, "minutes": round((p.get("delay") or 0) / 60),
            "length": round((p.get("length") or 0) / 1000, 1), "from": p.get("from") or "",
            "to": p.get("to") or "", "text": said[:200], "roads": p.get("roadNumbers") or [],
            "closest": round(km, 1),
            "since": parse_utc(p["startTime"]) if p.get("startTime") else None,
            "until": parse_utc(p["endTime"]) if p.get("endTime") else None,
            "path": thin(line) if len(line) > 1 else None}})
    return {"type": "FeatureCollection", "features": out}


async def incidents(session: Any, db: Database, config: Config) -> tuple[dict[str, Any], str]:
    body, keep = await ask(session, db, "incidents", INCIDENTS, {
        "key": config.tomtom_key, "bbox": box(config.lat, config.lon), "fields": FIELDS,
        "language": "it-IT", "timeValidityFilter": "present"})
    return readable(json.loads(body), config, int(time.time())), keep


async def trips(session: Any, db: Database, config: Config) -> dict[str, Any]:
    """How long it takes now to the places in the settings, and how long it usually takes."""
    async def one(name: str, lat: float, lon: float) -> dict[str, Any]:
        body, _ = await ask(
            session, db, "routes",
            f"{ROUTE}/{config.lat:.3f},{config.lon:.3f}:{lat:.4f},{lon:.4f}/json", {
                "key": config.tomtom_key, "traffic": "true", "computeTravelTimeFor": "all",
                "routeRepresentation": "summaryOnly"})
        s = json.loads(body)["routes"][0]["summary"]
        usual = s.get("historicTrafficTravelTimeInSeconds") or s.get("noTrafficTravelTimeInSeconds")
        return {"name": name, "lat": lat, "lon": lon, "km": round(s["lengthInMeters"] / 1000),
                "minutes": round(s["travelTimeInSeconds"] / 60),
                "usual": round(usual / 60) if usual else None}

    found = await asyncio.gather(*(one(*trip) for trip in config.trips), return_exceptions=True)
    out = [x for x in found if isinstance(x, dict)]
    trouble = next((x for x in found if isinstance(x, Refused)), None)
    if trouble and not out:
        raise trouble
    return {"ts": int(time.time()), "trips": out}


def forget(db: Database) -> None:
    """Version 0.43.0 kept the last reading and a few counts: they must go, key or no key."""
    with db.conn as conn:
        for table in ("snapshot", "samples"):
            conn.execute(f"DELETE FROM {table} WHERE source='tomtom'")  # noqa: S608
        conn.execute("DELETE FROM situations WHERE key LIKE 'tomtom-%' OR data LIKE '%\"tomtom\"%'")


class TomTom(Collector):
    name = "tomtom"
    interval = 900
    max_data_age = 400 * 86400  # it is asked only when somebody looks
    attribution = "© TomTom. Asked only while a page shows it; nothing is kept"

    def enabled(self) -> bool:
        return super().enabled() and on(self.config)

    async def collect(self) -> Batch:
        forget(self.db)
        ts, trouble = json.loads(self.db.get_state("tomtom.last") or '[null, ""]')
        if trouble and time.time() - ts < 86400:
            raise RuntimeError(trouble)
        month = f"{datetime.now(UTC):%Y-%m} "
        counts = used(self.db)
        told = ", ".join(f"{counts.get(month + kind, 0):,} of {MONTH[kind]:,} {kind}"
                         for kind in MONTH)
        return Batch(note=f"asked only while a page shows it; this month {told}", data_ts=ts)

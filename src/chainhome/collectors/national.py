"""Weather stations of every network in the north-west, from the national Meteo-Hub.

ItaliaMeteo gathers there the networks of the regions and the amateurs of MeteoNetwork, open and
without a key, ten to forty minutes after the reading. It is the only way to have Lombardy now: its
own open data come six hours late. Nobody has checked these values, so the impossible is left out.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Place, Sample, Track
from ..forecasts import towns
from ..geo import distance_km

URL = "https://meteohub.agenziaitaliameteo.it/api/observations"
# From the French border to Parma, from Ventimiglia to the Alps; measured from home.
BOX = {"latmin": -1.15, "latmax": 1.6, "lonmin": -2.27, "lonmax": 1.43}
HOUR, DAY = 3600, 86400
# Code of the quantity: our name, into our unit, and what a working instrument can read.
READ: dict[str, tuple[str, float, float, float, float]] = {
    "B12101": ("temp", 1, -273.15, -40, 50), "B13003": ("humidity", 1, 0, 1, 100),
    "B11002": ("kmh", 3.6, 0, 0, 250), "B11001": ("from", 1, 0, 0, 360),
    "B11041": ("gust", 3.6, 0, 0, 300), "B13013": ("snow", 100, 0, 0, 900)}
NOW = "254,0,0"  # an instant, not a mean
THIN, THAW = 5, 3  # cm, degrees: so little snow does not lie in air so mild
GALE, STORM = 62, 90  # km/h
CLOUDBURST, WORSE = 30, 50  # mm in an hour
WETTEST = 200  # mm in an hour: above it the gauge is broken
NEAR = 120  # km: the past of temperature and wind is kept this far
ROOM = 80  # km: farther than this a cloudburst is no event
AMATEURS = "mnw"
# These regions have a source of their own for it, with thresholds: no double signals.
RAIN_ELSEWHERE, WIND_ELSEWHERE = "dpcn-piemonte", "dpcn-liguria"


def key(stat: dict[str, Any]) -> str:
    return f"{stat['net']}-{round(stat['lat'] * 1e4)}-{round(stat['lon'] * 1e4)}"


def fallen(prods: list[dict[str, Any]]) -> tuple[int, list[tuple[int, float]]]:
    """Length of the shortest intervals of a gauge, and (end, mm) of each; longer ones repeat."""
    best: tuple[int, list[tuple[int, float]]] = (0, [])
    for p in prods:
        kind, _, length = p["trange"].split(",")
        if kind != "1" or p["var"] != "B13011" or not int(length) or int(length) > HOUR:
            continue
        rows = sorted((parse_utc(v["ref"]), float(v["val"])) for v in p["val"]
                      if v.get("rel", 1) and v["val"] is not None and 0 <= v["val"] <= WETTEST)
        if rows and (not best[0] or int(length) < best[0]):
            best = int(length), rows
    return best


class NationalStations(Collector):
    name = "national_stations"
    interval = 1200
    max_data_age = 2 * HOUR
    sample_days = 60
    local = True
    attribution = ("Agenzia ItaliaMeteo, Meteo-Hub: networks of the regions and MeteoNetwork, "
                   "CC BY 4.0")

    async def ask(self, products: str, since: int, until: int) -> list[dict[str, Any]]:
        c, form = self.config, "%Y-%m-%d %H:%M"
        box = {k: str(round((c.lat if k.startswith("lat") else c.lon) + v, 2))
               for k, v in BOX.items()}
        first, last = (datetime.fromtimestamp(t, UTC).strftime(form) for t in (since, until))
        _, body, _ = await self.get(URL, params=box | {"reliabilityCheck": "true", "q": (
            f"reftime:>={first},<={last};product:{products};license:CCBY_COMPLIANT")})
        return json.loads(body)["data"]

    async def collect(self) -> Batch:
        now = int(time.time())
        seen = await self.ask("B12101 or B11001 or B11002 or B13003 or B13013", now - 4500, now)
        seen += await self.ask("B11041", now - 2 * HOUR, now)
        kept = json.loads(self.db.get_state("national.rain") or "{}")
        # The hours before the last reading; the first time, a whole day in four parts.
        since = max(kept.get("ts", 0) - 2 * HOUR, now - 25 * HOUR) // HOUR * HOUR
        rain = []
        while since < now:
            rain += await self.ask("B13011", since, min(since + 7 * HOUR, now))
            since += 7 * HOUR
        batch, hours = self.build(seen, rain, kept.get("hours", {}), now)
        self.db.set_state("national.rain", json.dumps({"ts": now, "hours": hours}))
        return batch

    def build(self, seen: list[dict[str, Any]], rain: list[dict[str, Any]],
              hours: dict[str, dict[str, float]], now: int
              ) -> tuple[Batch, dict[str, dict[str, float]]]:
        found: dict[str, dict[str, Any]] = {}
        for s in seen:
            one = found.setdefault(key(s["stat"]), {"stat": s["stat"], "read": {}})
            for p in s["prod"]:
                if p["var"] not in READ or (p["trange"] != NOW and p["var"] != "B11041"):
                    continue
                name, times, plus, low, high = READ[p["var"]]
                for v in p["val"]:
                    if v["val"] is None or not v.get("rel", 1):
                        continue
                    ts, value = parse_utc(v["ref"]), v["val"] * times + plus
                    if low <= value <= high and now - 2 * HOUR < ts <= now + 600 \
                            and ts >= one["read"].get(name, (0, 0))[0]:
                        one["read"][name] = (ts, round(value, 1))
        hours = self.rain(rain, found, hours, now)
        batch = Batch(snapshot=[])
        for code, one in found.items():
            self.tell(batch, code, one, hours.get(code, {}), now)
        if not batch.snapshot:
            raise ValueError("no fresh station nearby")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        count = [sum(k in t.data for t in batch.snapshot) for k in ("temp", "mm_1h", "kmh")]
        batch.note = f"{count[0]} thermometers, {count[1]} rain gauges, {count[2]} anemometers"
        return batch, hours

    def rain(self, doc: list[dict[str, Any]], found: dict[str, dict[str, Any]],
             hours: dict[str, dict[str, float]], now: int) -> dict[str, dict[str, float]]:
        """Adds the rain of the last hour to each station; gives back that of each hour."""
        parts: dict[str, dict[int, float]] = defaultdict(dict)
        steps: dict[str, int] = {}
        for s in doc:
            step, rows = fallen(s["prod"])
            if rows:
                code = key(s["stat"])
                found.setdefault(code, {"stat": s["stat"], "read": {}})
                steps[code] = min(step, steps.get(code, step))
                parts[code] |= dict(rows)
        for code, rows in parts.items():
            last, step = max(rows), steps[code]
            hour = [v for ts, v in rows.items() if last - HOUR < ts <= last]
            # An hour with a quarter of it missing is not told as an hour.
            if now - last < 2 * HOUR and len(hour) * step >= 2700 and sum(hour) <= WETTEST:
                found[code]["read"]["mm_1h"] = (last, round(sum(hour), 1))
            mine: dict[str, list[float]] = defaultdict(list)
            for ts, v in rows.items():
                mine[str((ts - 1) // HOUR)].append(v)
            hours.setdefault(code, {}).update({
                h: round(sum(v), 2) for h, v in mine.items() if len(v) * step >= 2700})
        first = now // HOUR - 25
        hours = {c: {h: v for h, v in mine.items() if int(h) >= first}
                 for c, mine in hours.items()}
        return {c: mine for c, mine in hours.items() if mine}

    def tell(self, batch: Batch, code: str, one: dict[str, Any], hours: dict[str, float],
             now: int) -> None:
        stat, read = one["stat"], one["read"]
        if not read:
            return
        lat, lon, net = round(stat["lat"], 4), round(stat["lon"], 4), stat["net"]
        named = next((d["val"] for d in stat.get("details", []) if d["var"] == "B01019"), "")
        if net == AMATEURS or not named:  # they only have a code: the nearest town says more
            named = min(towns(), key=lambda t: distance_km(lat, lon, t[1], t[2]))[0]
        newest = max(ts for ts, _ in read.values())
        data: dict[str, Any] = {"layer": "thermometer", "name": named, "net": net}
        data |= {k: v for k, (ts, v) in read.items() if newest - ts <= 1.5 * HOUR}
        if data.get("snow", 99) < THIN and data.get("temp", 0) > THAW:
            del data["snow"]  # grass, or the drift of the instrument
        km = distance_km(self.config.lat, self.config.lon, lat, lon)
        most = max(data.get("kmh", 0), data.get("gust", 0))
        data["strong"] = most >= GALE
        batch.snapshot.append(Track(code, newest, lat, lon, data))
        if km <= NEAR:  # one value an hour is enough for the past
            for k in ("temp", "kmh"):
                if k in data:
                    batch.samples.append(Sample(f"{k}/{code}", now // HOUR * HOUR, data[k]))
                    batch.places.append(Place(f"{k}/{code}", named, lat, lon))
        if net != RAIN_ELSEWHERE and "mm_1h" in data:
            last = sorted(hours.items(), key=lambda x: int(x[0]))[-24:]
            if len(last) >= 20:
                series = f"rain_24h_mm/{code}"
                batch.samples.append(Sample(series, now // HOUR * HOUR,
                                            round(sum(v for _, v in last), 1)))
                batch.places.append(Place(series, named, lat, lon, {
                    "max_1h": max(v for _, v in last)}))
        day = f"{datetime.fromtimestamp(now, UTC):%Y%m%d}"
        # A single amateur gauge may be washed, or in the wrong place: no alarm from those.
        if net in (AMATEURS, RAIN_ELSEWHERE) or data.get("mm_1h", 0) < CLOUDBURST or km > ROOM:
            pass
        else:
            mm = data["mm_1h"]
            batch.events.append(Event(
                uid=f"rain-{code}-{day}", kind="heavy_rain", ts=newest, lat=lat, lon=lon,
                severity=2 if mm >= WORSE else 1, title=f"Heavy rain at {named}: {mm} mm in 1 h",
                data={"name": named, "mm": mm, "level": 1 + (mm >= WORSE), "span": "1h"}))
        if net not in (AMATEURS, WIND_ELSEWHERE) and most >= GALE:
            batch.events.append(Event(
                uid=f"wind-{code}-{day}", kind="strong_wind", ts=newest, lat=lat, lon=lon,
                severity=2 if most >= STORM else 1,
                title=f"Strong wind at {named}: {most:.0f} km/h", data={"kmh": round(most)}))

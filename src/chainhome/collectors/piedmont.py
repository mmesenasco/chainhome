"""Air measured in Piedmont, Tortona included, from the regional portal "Aria Ambiente".

This is the service behind the public page, undocumented: it may change. The values of a day come
out the day after, so what is shown is yesterday. At Spinetta Marengo hydrogen fluoride and
chloride are measured too, beside the chemical site.
"""

from __future__ import annotations

import asyncio
import json
import logging
import statistics
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, retry_after
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km
from .measured import AIR, NAMES

log = logging.getLogger("chainhome")
API = "https://aria.ambiente.piemonte.it/ariaweb"
REACH, FAR = 60, 220  # km: with the past of ten years, and only from now on
WEEK = 7 * 86400
YEARS = 10
CHUNK = 60  # days of the past in each request
PER_RUN = 3
# How a day is told: gases that hurt at once by their worst hour, the others by their mean.
CODES = {"04": ("no2", "mean"), "05": ("o3", "max"), "01": ("so2", "max"), "02": ("co", "max"),
         "BENZENE": ("benzene", "mean"), "HF": ("hf", "max"), "HCL": ("hcl", "max"),
         "PM10_B": ("pm10", "mean"), "PM10_BD": ("pm10", "mean"), "PM10_GBV": ("pm10", "mean"),
         "PM2.5_B": ("pm2_5", "mean"), "PM2.5_BD": ("pm2_5", "mean"), "PM2.5": ("pm2_5", "mean")}
LIMITS = {f: limits for f, limits, _ in AIR.values()}
LEAST = {f: least for f, _, least in AIR.values()} | {"hf": 2, "hcl": 10}
SAID = NAMES | {"hf": "Hydrogen fluoride", "hcl": "Hydrogen chloride"}


def stamp(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, 12, tzinfo=UTC).timestamp())


class AirPiedmont(Collector):
    name = "air_piedmont"
    interval = 2 * 3600
    max_data_age = 3 * 86400
    keep = True
    attribution = "Regione Piemonte and Arpa Piemonte, Aria Ambiente"
    local = True

    async def ask(self, path: str, **query: Any) -> Any:
        _, body, _ = await self.get(f"{API}/{path}", params={k: str(v) for k, v in query.items()})
        return json.loads(body)

    async def stations(self) -> dict[str, dict[str, Any]]:
        """Which stations are at work nearby, and what each measures. Asked once a week."""
        kept = json.loads(self.db.get_state("piedmont.region") or "null")
        if kept and time.time() - kept["ts"] < WEEK:
            return kept["stations"]
        now = int(time.time() * 1000)
        span = {"beginDate": now - 7 * 86400_000, "endDate": now}
        near: dict[str, dict[str, Any]] = {}
        for s in await self.ask("awws/airdbService/stations"):
            # The end date of a record is not to be trusted: some working stations have one.
            r = s["records"][-1]
            if r.get("latitudine") is None:
                continue
            km = distance_km(self.config.lat, self.config.lon, r["latitudine"], r["longitudine"])
            if km <= FAR:
                near[f"{s['codice_istat_comune']}.{s['progr_punto_com']}"] = {
                    "name": r["denominazione"].strip(), "lat": r["latitudine"],
                    "lon": r["longitudine"], "km": round(km, 1), "codes": []}
        for key, s in near.items():
            for c in await self.ask(f"awws/airdbService/stations/{key}/sensorcategorynames",
                                    publicView="true", **span):
                for t in await self.ask(
                        f"awws/airdbService/sensorcategories/{c['key']}/sensortypenames",
                        publicView="true", **span):
                    for x in await self.ask(
                            f"awws/airdbService/sensortypes/{t['key']}/sensornames",
                            publicView="true", **span):
                        code = ".".join(x["key"].split(".")[2:])
                        if code in CODES:
                            s["codes"].append(code)
                    await asyncio.sleep(0.2)
        found = {k: s for k, s in near.items() if s["codes"]}
        if found:
            self.db.set_state("piedmont.region", json.dumps(
                {"ts": int(time.time()), "stations": found}))
        return found

    async def values(self, stations: dict[str, dict[str, Any]], first: date, last: date
                     ) -> dict[tuple[str, str, date], float]:
        """One value for each station, substance and day."""
        body = {"periodo_da": f"{first:%d%m%Y}", "periodo_a": f"{last:%d%m%Y}",
                "stazioni": [{"id_stazione": k, "parametri": s["codes"]}
                             for k, s in stations.items()],
                "flag_validato": False, "formato": "json"}
        async with self.session.post(f"{API}/ariaws/rest/getRilevamenti?offset=0&limit=200000",
                                     json=body) as resp:
            if resp.status == 429:
                raise RateLimited(retry_after(resp.headers))
            resp.raise_for_status()
            rows = json.loads(await resp.read())["risultati"]
        return self.days(rows)

    async def pieces(self, stations: dict[str, dict[str, Any]], first: date, last: date
                     ) -> dict[tuple[str, str, date], float]:
        """The same, when all at once is refused: a single instrument that was not there yet in
        those days is enough for the service to refuse the whole request."""
        try:
            return await self.values(stations, first, last)
        except aiohttp.ClientResponseError as exc:
            if exc.status != 500:
                raise
        await asyncio.sleep(0.5)
        out: dict[tuple[str, str, date], float] = {}
        if len(stations) > 1:
            for key, s in stations.items():
                out |= await self.pieces({key: s}, first, last)
        else:
            [(key, s)] = stations.items()
            for code in s["codes"] if len(s["codes"]) > 1 else ():
                out |= await self.pieces({key: s | {"codes": [code]}}, first, last)
        return out

    @staticmethod
    def days(rows: list[dict[str, Any]]) -> dict[tuple[str, str, date], float]:
        heard: dict[tuple[str, str, date], dict[str, list[float]]] = {}
        for r in rows:
            value, code = r.get("valore"), r["id_parametro"]
            if value is None or r.get("stato") not in ("P", "V") or code not in CODES:
                continue
            _, town, point = r["id_stazione"].split("-")
            day = datetime.strptime(r["data"], "%d/%m/%Y").replace(tzinfo=UTC).date()
            key = f"{town}.{point}", CODES[code][0], day
            heard.setdefault(key, {}).setdefault(code, []).append(float(value))
        out = {}
        for key, by_code in heard.items():
            # Two instruments for the same dust: the first that spoke is enough.
            code, values = next(iter(by_code.items()))
            hourly = not code.startswith("PM")
            if hourly and len(values) < 12:
                continue  # a day told by a few hours only
            out[key] = max(values) if CODES[code][1] == "max" else statistics.fmean(values)
        return out

    async def collect(self) -> Batch:
        stations = await self.stations()
        if not stations:
            raise ValueError("no station of Piedmont nearby")
        today = datetime.now(UTC).date()
        found = await self.pieces(stations, today - timedelta(days=6), today)
        batch = self.build(stations, found, today)
        self.db.store(self.name, batch, private=self.private)
        try:
            await self.past({k: s for k, s in stations.items() if s.get("km", 0) <= REACH}, today)
        except (RateLimited, aiohttp.ClientError, TimeoutError, ValueError) as exc:
            log.warning("air_piedmont: the past stops for now, %s", type(exc).__name__)
        return batch

    async def past(self, stations: dict[str, dict[str, Any]], today: date) -> None:
        """Two months for each request, a few at each run, back to ten years ago."""
        reached = date.fromisoformat(self.db.get_state("piedmont.past") or str(today))
        for _ in range(PER_RUN):
            if (today - reached).days > YEARS * 365:
                return
            first = reached - timedelta(days=CHUNK)
            old = await self.pieces(stations, first, reached)
            self.db.store(self.name, Batch(samples=self.samples(old)), private=self.private)
            reached = first
            self.db.set_state("piedmont.past", str(reached))
            await asyncio.sleep(1)

    @staticmethod
    def samples(found: dict[tuple[str, str, date], float]) -> list[Sample]:
        return [Sample(f"{f}/{key}", stamp(day), round(v, 2)) for (key, f, day), v in found.items()]

    def build(self, stations: dict[str, dict[str, Any]],
              found: dict[tuple[str, str, date], float], today: date) -> Batch:
        batch = Batch(samples=self.samples(found), snapshot=[])
        for key, s in stations.items():
            days = [d for k, _, d in found if k == key and d < today]
            if not days or today - max(days) > timedelta(days=3):
                continue
            day = max(days)
            values = {f: v for (k, f, d), v in found.items() if k == key and d == day}
            level, worst, peaks = 0, None, []
            for f, v in values.items():
                if limits := LIMITS.get(f):
                    step = max(i for i, low in enumerate(limits) if v >= low or i == 0)
                    if worst is None or step > level:
                        level, worst = step, f
                usual = self.usual(f"{f}/{key}", stamp(day))
                if v >= LEAST[f] and usual is not None and v > 2 * usual:
                    peaks.append(f)
                    batch.events.append(Event(
                        uid=f"{f}-{key}-{day}", kind="air_peak", ts=stamp(day), severity=1,
                        lat=s["lat"], lon=s["lon"],
                        title=f"{SAID[f]} at {s['name']}: {v:.0f} {'mg' if f == 'co' else 'µg'}/m³"
                              f", seldom above {usual:.0f}",
                        data={"station": key, "substance": f, "value": v, "seldom": usual}))
            batch.snapshot.append(Track(key, stamp(day), s["lat"], s["lon"], {
                "layer": "air_station", "name": s["name"], "level": level, "worst": worst,
                "peaks": peaks, "day": True,
                "values": {f: [stamp(day), round(v, 1)] for f, v in values.items()}}))
        if not batch.snapshot:
            raise ValueError("no value of the last days")
        batch.data_ts = max(t.ts for t in batch.snapshot) + 12 * 3600
        batch.note = f"{len(batch.snapshot)} stations, values of the day before"
        return batch

    def usual(self, series: str, before: int) -> float | None:
        """What a station stays under 98 days in a hundred, over the last year."""
        values = sorted(r["value"] for r in self.db.rows(
            "SELECT value FROM samples WHERE source=? AND series=? AND ts > ? AND ts < ?",
            (self.name, series, before - 365 * 86400, before)))
        return values[int(len(values) * 0.98)] if len(values) >= 60 else None

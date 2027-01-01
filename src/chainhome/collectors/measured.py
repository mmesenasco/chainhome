"""Air and wind as instruments measure them, beside the estimates of the models.

Air: the stations of Arpa Lombardia, every hour, from the open data of the region. Piedmont has no
such service for today's values. Wind: OMIRL for Liguria and the ridge, every ten minutes; Arpa
Lombardia for the Oltrepò and the plain comes up to a day late: it is kept for the past only.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Event, Place, Sample, Track
from ..geo import distance_km

log = logging.getLogger("chainhome")
DATA = "https://www.dati.lombardia.it/resource"
OMIRL = "https://omirl.regione.liguria.it/Omirl/rest/stations/Vento"
SOLAR = timezone(timedelta(hours=1))  # the regional data keep to solar time all year
DAY = 86400
PAGE = 50000

# Substance: field, limits of the European Air Quality Index, and the value under which even a
# jump is not worth telling. Benzene, ammonia and carbon monoxide are not in the index.
AIR: dict[str, tuple[str, tuple[int, ...] | None, float]] = {
    "Biossido di Azoto": ("no2", (0, 10, 25, 60, 100, 150), 100),
    "Ozono": ("o3", (0, 60, 100, 120, 160, 180), 160),
    "Biossido di Zolfo": ("so2", (0, 20, 40, 125, 190, 275), 40),
    "PM10 (SM2005)": ("pm10", (0, 15, 45, 120, 195, 270), 120),
    "Particelle sospese PM2.5": ("pm2_5", (0, 5, 15, 50, 90, 140), 90),
    "Benzene": ("benzene", None, 5),
    "Ammoniaca": ("nh3", None, 100),
    "Monossido di Carbonio": ("co", None, 4),
}
NAMES = {"no2": "Nitrogen dioxide", "o3": "Ozone", "so2": "Sulphur dioxide", "pm10": "PM10",
         "pm2_5": "PM2.5", "benzene": "Benzene", "nh3": "Ammonia", "co": "Carbon monoxide"}
DAILY = ("pm10", "pm2_5")  # often one value a day, published the day after
REACH = {"air": 150, "wind": 220, "late wind": 80}  # km
LATE = 36 * 3600
GALE = 62  # km/h, force 8


class _Lombardy(Collector):
    async def soda(self, name: str, **query: str) -> list[dict[str, Any]]:
        _, body, _ = await self.get(f"{DATA}/{name}.json", params={
            f"${k}": v for k, v in query.items()})
        return json.loads(body)

    async def sensors(self, name: str, kind: str, reach: float) -> dict[str, dict[str, Any]]:
        """The sensors at work nearby, asked once a day."""
        key = f"{self.name}.sensors"
        kept = json.loads(self.db.get_state(key) or "null")
        if kept and time.time() - kept["ts"] < DAY:
            return kept["sensors"]
        out = {}
        for s in await self.soda(name, limit="5000"):
            try:
                lat, lon = float(s["lat"]), float(s["lng"])
            except (KeyError, ValueError):
                continue
            if s.get("datastop") or distance_km(
                    self.config.lat, self.config.lon, lat, lon) > reach:
                continue
            out[s["idsensore"]] = {"what": s.get(kind, ""), "station": s["idstazione"],
                                   "name": s["nomestazione"], "lat": lat, "lon": lon}
        self.db.set_state(key, json.dumps({"ts": int(time.time()), "sensors": out}))
        return out

    async def values(self, name: str, ids: list[str], since: int) -> list[tuple[str, int, float,
                                                                                str]]:
        """(sensor, time, value, operator: 1 mean, 3 highest) of the valid readings."""
        first = datetime.fromtimestamp(since, SOLAR).strftime("%Y-%m-%dT%H:%M:%S")
        wanted = ",".join(f"'{int(i)}'" for i in ids)
        out: list[tuple[str, int, float, str]] = []
        for page in range(6):
            rows = await self.soda(
                name, where=f"idsensore in ({wanted}) AND data > '{first}' AND stato = 'VA'",
                order="data,idsensore", limit=str(PAGE), offset=str(page * PAGE))
            for r in rows:
                ts = int(datetime.fromisoformat(r["data"]).replace(tzinfo=SOLAR).timestamp())
                value = float(r["valore"])
                if value > -900:
                    out.append((r["idsensore"], ts, value, r.get("idoperatore", "1")))
            if len(rows) < PAGE:
                break
        return out


class AirMeasured(_Lombardy):
    name = "air_measured"
    interval = 1800
    max_data_age = 5 * 3600
    sample_days = 400
    attribution = "ARPA Lombardia, open data of Regione Lombardia, CC0"
    local = True

    async def collect(self) -> Batch:
        now = int(time.time())
        sensors = {i: s for i, s in (await self.sensors(
            "ib47-atvt", "nometiposensore", REACH["air"])).items() if s["what"] in AIR}
        if not sensors:
            raise ValueError("no station nearby: this source covers Lombardy")
        # The first time, eight weeks: what is unusual for a station is known from the start.
        past = self.db.get_state("air_measured.past")
        rows = await self.values("nicp-bhqi", list(sensors), now - (3 if past else 56) * DAY)
        batch = self.build(sensors, rows, now)
        self.db.set_state("air_measured.past", past or str(now))
        return batch

    def build(self, sensors: dict[str, dict[str, Any]],
              rows: list[tuple[str, int, float, str]], now: int) -> Batch:
        batch = Batch(snapshot=[])
        latest: dict[str, dict[str, tuple[int, float]]] = {}
        about: dict[str, dict[str, Any]] = {}
        for sensor, ts, value, _ in rows:
            s = sensors[sensor]
            field = AIR[s["what"]][0]
            batch.samples.append(Sample(f"{field}/{s['station']}", ts, round(value, 2)))
            about[s["station"]] = s
            mine = latest.setdefault(s["station"], {})
            if ts >= mine.get(field, (0, 0))[0]:
                mine[field] = (ts, value)
        by_field = {f: (limits, least) for f, limits, least in AIR.values()}
        for station, found in latest.items():
            s = about[station]
            fresh = {f: (ts, v) for f, (ts, v) in found.items()
                     if now - ts < (54 if f in DAILY else 6) * 3600}
            if not fresh:
                continue
            level, worst, peaks = 0, None, []
            for f, (ts, v) in fresh.items():
                limits, least = by_field[f]
                if limits:
                    step = max(i for i, low in enumerate(limits) if v >= low or i == 0)
                    if step > level or worst is None:
                        level, worst = step, f
                usual = self.usual(f"{f}/{station}", ts)
                if v >= least and usual is not None and v > 2 * usual:
                    peaks.append(f)
                    batch.events.append(Event(
                        uid=f"{f}-{station}-{datetime.fromtimestamp(ts, SOLAR):%Y%m%d}",
                        kind="air_peak", ts=ts, severity=1, lat=s["lat"], lon=s["lon"],
                        title=f"{NAMES[f]} at {s['name']}: {v:.0f} "
                              f"{'mg' if f == 'co' else 'µg'}/m³, seldom above {usual:.0f}",
                        data={"station": station, "substance": f, "value": v, "seldom": usual}))
            batch.snapshot.append(Track(station, max(ts for ts, _ in fresh.values()), s["lat"],
                                        s["lon"], {
                "layer": "air_station", "name": s["name"], "level": level, "worst": worst,
                "peaks": peaks, "values": {f: [ts, round(v, 1)] for f, (ts, v) in fresh.items()}}))
        if not batch.snapshot:
            raise ValueError("no recent value")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = f"{len(batch.snapshot)} stations"
        return batch

    def usual(self, series: str, before: int) -> float | None:
        """What a station stays under 98 times in a hundred, from at least two weeks of values."""
        values = sorted(r["value"] for r in self.db.rows(
            "SELECT value FROM samples WHERE source=? AND series=? AND ts > ? AND ts < ?",
            (self.name, series, before - 56 * DAY, before - 6 * 3600)))
        return values[int(len(values) * 0.98)] if len(values) >= 14 else None


class WindMeasured(_Lombardy):
    name = "wind_measured"
    interval = 900
    max_data_age = 5400
    sample_days = 400
    attribution = "OMIRL, Regione Liguria and ARPAL; ARPA Lombardia, CC0"
    local = True

    async def collect(self) -> Batch:
        now = int(time.time())
        _, body, _ = await self.get(OMIRL)
        rows = self.liguria(json.loads(body), now)
        note = ""
        try:
            rows += await self.lombardy(now)
        except (RateLimited, aiohttp.ClientError, TimeoutError, ValueError, KeyError) as exc:
            note = f"; Lombardy: {type(exc).__name__}"
        batch = self.build(rows, now)
        batch.note += note
        return batch

    def liguria(self, doc: list[dict[str, Any]], now: int) -> list[dict[str, Any]]:
        out = []
        for s in doc:
            ts = parse_utc(s["refDate"]) if s.get("refDate") else 0
            if s.get("value") is None or not 0 <= s["value"] < 300 or now - ts > 3 * 3600:
                continue
            if distance_km(self.config.lat, self.config.lon, s["lat"], s["lon"]) > REACH["wind"]:
                continue
            out.append({"id": s["shortCode"], "name": s["name"], "lat": s["lat"], "lon": s["lon"],
                        "alt": s.get("alt"), "ts": ts, "kmh": s["value"],
                        "from": s.get("increment")})
        return out

    async def lombardy(self, now: int) -> list[dict[str, Any]]:
        if now - int(self.db.get_state("wind_measured.asked") or 0) < 3 * 3600:
            return []
        sensors = {i: s for i, s in (await self.sensors(
            "nf78-nj6b", "tipologia", REACH["late wind"])).items()
            if s["what"] in ("Velocità Vento", "Direzione Vento")}
        if not sensors:
            return []
        rows: dict[tuple[str, int], dict[str, Any]] = {}
        # Values come up to a day late: a shorter window would miss them for good.
        for i, ts, value, operator in await self.values(
                "647i-nhxk", list(sensors), now - LATE):
            s = sensors[i]
            row = rows.setdefault((s["station"], ts), {
                "id": f"L{s['station']}", "name": s["name"], "lat": s["lat"], "lon": s["lon"],
                "ts": ts, "late": True})
            if s["what"] == "Direzione Vento":
                if operator == "1":
                    row["from"] = round(value)
            else:
                row["kmh" if operator == "1" else "gust"] = value * 3.6
        self.db.set_state("wind_measured.asked", str(now))
        return [r for r in rows.values() if "kmh" in r]

    def build(self, rows: list[dict[str, Any]], now: int) -> Batch:
        batch = Batch(snapshot=[])
        latest: dict[str, dict[str, Any]] = {}
        for r in rows:
            batch.samples.append(Sample(f"kmh/{r['id']}", r["ts"], round(r["kmh"], 1)))
            if r.get("from") is not None:
                batch.samples.append(Sample(f"from/{r['id']}", r["ts"], r["from"]))
            if r["ts"] >= latest.get(r["id"], {"ts": 0})["ts"]:
                latest[r["id"]] = r
        for r in latest.values():
            batch.places.append(Place(f"kmh/{r['id']}", r["name"], r["lat"], r["lon"]))
            if r.get("late") or now - r["ts"] > 2 * 3600:
                continue
            most = max(r["kmh"], r.get("gust") or 0)
            batch.snapshot.append(Track(r["id"], r["ts"], r["lat"], r["lon"], {
                "layer": "wind_station", "name": r["name"], "alt": r.get("alt"),
                "kmh": round(r["kmh"], 1), "from": r.get("from"),
                "gust": round(r["gust"], 1) if r.get("gust") else None, "strong": most >= GALE}))
            if most >= GALE:
                batch.events.append(Event(
                    uid=f"{r['id']}-{datetime.fromtimestamp(r['ts'], SOLAR):%Y%m%d}",
                    kind="strong_wind", ts=r["ts"], severity=2 if most >= 90 else 1, lat=r["lat"],
                    lon=r["lon"], title=f"Strong wind at {r['name']}: {most:.0f} km/h",
                    data={"kmh": round(most)}))
        if not batch.snapshot:
            raise ValueError("no fresh station nearby")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        top = max(batch.snapshot, key=lambda t: t.data["kmh"])
        batch.note = f"{len(batch.snapshot)} stations, at most {top.data['kmh']:.0f} km/h " \
                     f"at {top.data['name']}"
        return batch

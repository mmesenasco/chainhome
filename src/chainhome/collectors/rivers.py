"""River levels around home with their alert thresholds.

Three regions, three public services. All levels are stored in metres. Thresholds are, in order,
attention, guard and danger; the zero of a gauge is arbitrary, so a level means something only
next to its own thresholds. Lombardy publishes levels without thresholds.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Place, Sample
from ..geo import distance_km

MAX_AGE = 4 * 3600
REACH = 250  # km from home


def levels(values: list[Any], scale: float = 1.0) -> list[float | None]:
    """Thresholds in metres; the services write 'none' as 0, 9999 or nothing."""
    out = [None if v in (None, 0, 9999) else round(float(v) * scale, 2) for v in values]
    return out if any(v is not None for v in out) else []


class _Rivers(Collector):
    interval = 1800
    max_data_age = 3 * 3600
    local = True
    sample_days = 90

    def gauge(self, batch: Batch, key: str, name: str, at: tuple[float, float], ts: int,
              value: float, thresholds: list[float | None], river: str = "") -> None:
        if distance_km(self.config.lat, self.config.lon, *at) > REACH:
            return
        series = f"level_m/{key}"
        batch.samples.append(Sample(series, ts, round(value, 2)))
        batch.places.append(Place(series, name, *at, {"river": river, "thresholds": thresholds}))

    def finish(self, batch: Batch) -> Batch:
        if not batch.samples:
            raise ValueError("no fresh gauge")
        batch.data_ts = max(s.ts for s in batch.samples)
        over = 0
        for sample, place in zip(batch.samples, batch.places, strict=True):
            first = next((t for t in place.data["thresholds"] if t is not None), None)
            over += first is not None and sample.value >= first
        batch.note = f"{len(batch.samples)} gauges, {over} over a threshold"
        return batch


class ArpaRivers(_Rivers):
    name = "arpa_rivers"
    attribution = "Arpa Piemonte, CC BY 4.0"
    url = "https://www.arpa.piemonte.it/rischi_naturali/data/tr/tab_idro.geojson"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(self.url)
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        batch = Batch()
        for f in doc["features"]:
            p = f["properties"]
            if p["last_value"] in (None, 9999) or not p["last_value_date"]:
                continue
            ts = parse_utc(p["last_value_date"])
            if now - ts > MAX_AGE:
                continue
            lon, lat = f["geometry"]["coordinates"][:2]
            limits = levels([p["pre_alarm_threshold"], p["warning__threshold"],
                             p["danger_threshold"]], 0.01)
            self.gauge(batch, p["code"], p["name"].title(), (lat, lon), ts,
                       p["last_value"] / 100, limits, (p["river"] or "").title())
        return self.finish(batch)


class EmiliaRivers(_Rivers):
    """The Emilia-Romagna service also covers the Po upstream and the Trebbia in Liguria."""

    name = "emilia_rivers"
    attribution = "Allerta Meteo Emilia-Romagna, Arpae"
    url = ("https://allertameteo.regione.emilia-romagna.it/o/api/allerta/get-sensor-values"
           "?variabile=254,0,0/1,-,-,-/B13215&time={}")

    async def collect(self) -> Batch:
        ts = (int(time.time()) - 1800) // 1800 * 1800  # the last half hour is still incomplete
        _, body, _ = await self.get(self.url.format(ts * 1000))
        return self.build(json.loads(body), ts)

    def build(self, doc: list[dict[str, Any]], ts: int) -> Batch:
        batch = Batch()
        for s in doc:
            if s.get("value") is None or "nomestaz" not in s:
                continue
            at = (int(s["lat"]) / 1e5, int(s["lon"]) / 1e5)
            limits = levels([s["soglia1"], s["soglia2"], s["soglia3"]])
            if limits or s["value"] < 50:  # reservoirs give metres above the sea
                self.gauge(batch, s["idstazione"], s["nomestaz"], at, ts, s["value"], limits)
        return self.finish(batch)


class LombardyRivers(_Rivers):
    name = "lombardy_rivers"
    max_data_age = 6 * 3600
    attribution = "Regione Lombardia, Arpa Lombardia open data"
    stations = ("https://www.dati.lombardia.it/resource/nf78-nj6b.json?$limit=500&storico=N"
                "&tipologia=Livello%20Idrometrico&$select=idsensore,nomestazione,lat,lng")
    url = "https://www.dati.lombardia.it/resource/647i-nhxk.json"
    CLOCK = timezone(timedelta(hours=1))  # solar time all year round

    async def collect(self) -> Batch:
        _, body, _ = await self.get(self.stations)
        stations = {s["idsensore"]: s for s in json.loads(body)}
        since = datetime.now(self.CLOCK) - timedelta(hours=5)
        ids = ",".join(f"'{i}'" for i in stations)
        _, body, _ = await self.get(self.url, params={
            "$select": "idsensore,data,valore", "$limit": "20000", "$order": "data DESC",
            "$where": f"data > '{since:%Y-%m-%dT%H:%M:%S}' AND stato = 'VA' "
                      f"AND idsensore in ({ids})",
        })
        return self.build(stations, json.loads(body))

    def build(self, stations: dict[str, dict], rows: list[dict[str, Any]]) -> Batch:
        batch, done = Batch(), set()
        for r in rows:  # newest first
            s = stations.get(r["idsensore"])
            if s is None or r["idsensore"] in done or float(r["valore"]) <= -999:
                continue
            done.add(r["idsensore"])
            ts = int(datetime.fromisoformat(r["data"]).replace(tzinfo=self.CLOCK).timestamp())
            self.gauge(batch, r["idsensore"], s["nomestazione"], (float(s["lat"]), float(s["lng"])),
                       ts, float(r["valore"]) / 100, [])
        return self.finish(batch)

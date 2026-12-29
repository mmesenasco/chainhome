"""The past: every day of rain and of the rivers around here, from the archive of Arpa Piemonte.

Rain goes back to 1988 and rivers to 1995. It is asked page by page, a year each, a few dozen at a
time and one a second; when all is here, only the last days are asked, once a day. The rivers are
published once a year, after they are checked.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any

from ..collector import Collector
from ..db import Batch, Place, Sample
from ..geo import distance_km

log = logging.getLogger("chainhome")
API = "https://utility.arpa.piemonte.it/meteoidro"
PAGE, PER_RUN, PAUSE = 366, 60, 1.0
REACH = {"meteo": 45, "idro": 60}  # km
WARMTH = 2  # so many of the nearest stations also give temperature and gusts
FIELDS = {"meteo": {"ptot": "rain"}, "idro": {"portatamedia": "flow", "livellomedio": "level"}}
MORE = {"tmax": "tmax", "tmin": "tmin", "vraffica": "gust"}


def noon(day: str) -> int:
    d = date.fromisoformat(day)
    return int(datetime(d.year, d.month, d.day, 12, tzinfo=UTC).timestamp())


class ArpaArchive(Collector):
    name = "arpa_archive"
    interval = 1800
    max_data_age = 10 * 86400
    keep = True
    attribution = "Arpa Piemonte, meteorological and hydrological archive, CC BY 4.0"
    local = True

    async def ask(self, what: str, **query: Any) -> dict[str, Any]:
        _, body, _ = await self.get(f"{API}/{what}/", params={
            "format": "json", **{k: str(v) for k, v in query.items()}})
        return json.loads(body)

    async def stations(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for kind, listed in (("meteo", "stazione_meteorologica"), ("idro", "stazione_idrologica")):
            for s in (await self.ask(listed, limit=1000))["results"]:
                lat, lon = s.get("latitudine_n_wgs84_d"), s.get("longitudine_e_wgs84_d")
                if lat is None or lon is None:
                    continue
                km = distance_km(self.config.lat, self.config.lon, lat, lon)
                # A river gauge closed years ago has nothing to be compared with.
                if km > REACH[kind] or (s.get("data_fine") or "9999") < "2024":
                    continue
                key = s[f"fk_id_punto_misura_{kind}"].rstrip("/").split("/")[-2]
                if key.startswith("?"):
                    continue
                out[f"{kind}/{key}"] = {
                    "name": s["denominazione"].title(), "lat": lat, "lon": lon,
                    "km": round(km, 1), "river": (s.get("corso_acqua") or "").title(),
                    "page": 1, "done": False}
        near = sorted((k for k in out if k.startswith("meteo/")), key=lambda k: out[k]["km"])
        for k in near[:WARMTH]:
            out[k]["more"] = True
        return out

    async def collect(self) -> Batch:
        known: dict[str, dict[str, Any]] = json.loads(
            self.db.get_state("archive.stations") or "null") or await self.stations()
        if not known:
            raise ValueError("no station of the archive nearby")
        batch, left = Batch(), PER_RUN
        for key, s in known.items():
            while not s["done"] and left:
                left -= 1
                doc = await self.page(key, page=s["page"])
                batch.samples += self.read(key, s, doc["results"])
                s["done"] = not doc.get("next") or not doc["results"]
                s["page"] += 1
                await asyncio.sleep(PAUSE)
        waiting = sum(not s["done"] for s in known.values())
        today = datetime.now(UTC).date()
        if not waiting and self.db.get_state("archive.day") != str(today):
            for key, s in known.items():
                doc = await self.page(key, page=1, data_min=today - timedelta(days=30))
                batch.samples += self.read(key, s, doc["results"])
                await asyncio.sleep(PAUSE)
            self.db.set_state("archive.day", str(today))
        batch.places = [Place(f"{'rain' if k.startswith('meteo') else 'flow'}/{k.split('/')[1]}",
                              s["name"], s["lat"], s["lon"], {"river": s["river"], "km": s["km"]})
                        for k, s in known.items()]
        batch.data_ts = max((x.ts for x in batch.samples), default=None) if not waiting else None
        batch.note = f"{len(known)} stations, " + (
            f"{waiting} still to read" if waiting else "all the past is here")
        self.db.store(self.name, batch, private=self.private)
        self.db.set_state("archive.stations", json.dumps(known))
        return batch

    async def page(self, key: str, **query: Any) -> dict[str, Any]:
        kind, point = key.split("/")
        return await self.ask(f"dati_giornalieri_{kind}", limit=PAGE,
                              **{f"fk_id_punto_misura_{kind}": point}, **query)

    @staticmethod
    def read(key: str, station: dict[str, Any], rows: list[dict[str, Any]]) -> list[Sample]:
        kind, point = key.split("/")
        fields = FIELDS[kind] | (MORE if station.get("more") else {})
        return [Sample(f"{name}/{point}", noon(r["data"]), float(r[field]))
                for r in rows for field, name in fields.items() if r.get(field) is not None]

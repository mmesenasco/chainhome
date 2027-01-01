"""River levels around home with their alert thresholds.

Three regions, three public services. All levels are stored in metres. Thresholds are, in order,
attention, guard and danger; the zero of a gauge is arbitrary, so a level means something only
next to its own thresholds. Lombardy publishes none: there a level is set against the months before.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import aiohttp

from ..collector import Collector, parse_utc
from ..db import Batch, Place, Sample
from ..geo import distance_km

MAX_AGE = 4 * 3600
DAY = 86400
MONTH = 4000  # readings every ten minutes: with fewer nothing is known of what is usual
NATIONAL = "https://meteohub.agenziaitaliameteo.it/api/observations"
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


# The region gives the name of the place, not of the river. Only those that are certain.
RIVERS = {"voghera v. cambiaso": "Staffora", "pavia ss 35": "Ticino", "vigevano ss494": "Ticino",
          "sesto calende alzaia": "Ticino", "golasecca miorina": "Ticino", "ponte becca": "Po",
          "arena po spessa": "Po", "isola s.antonio": "Po", "cremona sp 10": "Po",
          "borgoforte": "Po", "castello d'agogna": "Agogna", "mezzana bigli": "Agogna",
          "gambolò": "Terdoppio", "palestro": "Sesia", "orio litta": "Lambro",
          "salerano": "Lambro", "milano v.feltre": "Lambro", "lesmo": "Lambro",
          "lodi v.": "Adda", "pizzighettone": "Adda", "rivolta d'adda sp": "Adda",
          "crema serio": "Serio", "montodine": "Serio", "cene ponte": "Serio"}


class LombardyRivers(_Rivers):
    """Now from the national Meteo-Hub, every ten minutes and half an hour late.

    The open data of the region come some six hours late, but hold seven months: from them comes
    what is usual for each gauge, since no threshold is published, and the gauges that Meteo-Hub
    does not have.
    """

    name = "lombardy_rivers"
    interval = 1200
    max_data_age = 6 * 3600
    attribution = ("Agenzia ItaliaMeteo, Meteo-Hub, CC BY 4.0; Regione Lombardia, Arpa Lombardia "
                   "open data")
    stations = ("https://www.dati.lombardia.it/resource/nf78-nj6b.json?$limit=500&storico=N"
                "&tipologia=Livello%20Idrometrico&$select=idsensore,nomestazione,lat,lng")
    url = "https://www.dati.lombardia.it/resource/647i-nhxk.json"
    CLOCK = timezone(timedelta(hours=1))  # solar time all year round
    BOX = {"latmin": "44.8", "latmax": "46.7", "lonmin": "8.4", "lonmax": "11.5"}

    async def collect(self) -> Batch:
        now, problems = int(time.time()), []
        try:
            live = await self.national(now)
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as exc:
            live = []
            problems.append(f"Meteo-Hub: {type(exc).__name__}")
        try:
            known = await self.region(now)
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as exc:
            known = json.loads(self.db.get_state("lombardy.gauges") or "{}").get("gauges", {})
            problems.append(f"open data: {type(exc).__name__}")
        batch = self.build(known, live)
        if problems:
            batch.note += "; PARTIAL " + "; ".join(problems)
        return batch

    async def national(self, now: int) -> list[dict[str, Any]]:
        first, last = (datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d %H:%M")
                       for t in (now - 2 * 3600, now))
        _, body, _ = await self.get(NATIONAL, params=self.BOX | {"reliabilityCheck": "true", "q": (
            f"reftime:>={first},<={last};product:B13215;license:CCBY_COMPLIANT")})
        return [s for s in json.loads(body)["data"] if s["stat"]["net"] == "dpcn-lombardia"]

    async def region(self, now: int) -> dict[str, dict[str, Any]]:
        """Each gauge with its last value, asked once an hour, and with its months, once a day."""
        kept = json.loads(self.db.get_state("lombardy.gauges") or "{}")
        gauges = kept.get("gauges", {})
        if now - kept.get("ts", 0) < 3600:
            return gauges
        if now - kept.get("day", 0) > DAY:
            _, body, _ = await self.get(self.stations)
            gauges = {s["idsensore"]: {"name": s["nomestazione"], "lat": float(s["lat"]),
                                       "lon": float(s["lng"])} for s in json.loads(body)}
            _, body, _ = await self.get(self.url, params={
                "$select": "idsensore,min(data) as since,min(valore) as low,avg(valore) as mean,"
                           "max(valore) as high,count(*) as many",
                "$where": f"stato = 'VA' AND valore > -999 AND idsensore in ({self.ids(gauges)})",
                "$group": "idsensore", "$limit": "500"})
            for r in json.loads(body):
                if int(r["many"]) >= MONTH:
                    gauges[r["idsensore"]]["usual"] = {
                        "since": r["since"][:10], **{k: round(float(r[k]) / 100, 2)
                                                     for k in ("low", "mean", "high")}}
            kept["day"] = now
        since = datetime.fromtimestamp(now, self.CLOCK) - timedelta(hours=12)
        _, body, _ = await self.get(self.url, params={
            "$select": "idsensore,data,valore", "$limit": "20000", "$order": "data DESC",
            "$where": f"data > '{since:%Y-%m-%dT%H:%M:%S}' AND stato = 'VA' "
                      f"AND idsensore in ({self.ids(gauges)})",
        })
        for g in gauges.values():
            g.pop("last", None)
        for r in json.loads(body):  # newest first
            g = gauges.get(r["idsensore"])
            if g is None or "last" in g or float(r["valore"]) <= -999:
                continue
            ts = int(datetime.fromisoformat(r["data"]).replace(tzinfo=self.CLOCK).timestamp())
            g["last"] = [ts, float(r["valore"]) / 100]
        self.db.set_state("lombardy.gauges", json.dumps(
            {"ts": now, "day": kept.get("day", now), "gauges": gauges}))
        return gauges

    @staticmethod
    def ids(gauges: dict[str, Any]) -> str:
        return ",".join(f"'{int(i)}'" for i in gauges)

    def build(self, known: dict[str, dict[str, Any]], live: list[dict[str, Any]]) -> Batch:
        batch, done = Batch(), set()
        for s in live:
            lat, lon = s["stat"]["lat"], s["stat"]["lon"]
            rows = sorted((parse_utc(v["ref"]), v["val"]) for p in s["prod"]
                          if p["var"] == "B13215" for v in p["val"]
                          if v["val"] is not None and v.get("rel", 1) and -50 < v["val"] < 50)
            if not rows:
                continue
            # The same gauge keeps its number, and with it its past.
            near = [(distance_km(lat, lon, g["lat"], g["lon"]), i) for i, g in known.items()
                    if i not in done]
            km, number = min(near, default=(9, ""))
            mine = known[number] if km < 0.3 else {}
            key = number if mine else f"mh{round(lat * 1e4)}-{round(lon * 1e4)}"
            done.add(key)
            named = mine.get("name") or next(
                (d["val"] for d in s["stat"].get("details", []) if d["var"] == "B01019"), "")
            if self.told(batch, key, named, (lat, lon), *rows[-1], mine.get("usual")):
                batch.samples += [Sample(f"level_m/{key}", ts, round(v, 2)) for ts, v in rows[:-1]
                                  if ts % 1800 == 0]
        for number, g in known.items():
            if number not in done and g.get("last"):
                self.told(batch, number, g["name"], (g["lat"], g["lon"]), *g["last"],
                          g.get("usual"))
        if not batch.samples:
            raise ValueError("no fresh gauge")
        batch.data_ts = max(s.ts for s in batch.samples)
        batch.note = f"{len(batch.places)} gauges, {len(live)} of them now"
        return batch

    def told(self, batch: Batch, key: str, name: str, at: tuple[float, float], ts: int,
             value: float, usual: dict[str, Any] | None) -> bool:
        river = next((r for start, r in RIVERS.items() if name.lower().startswith(start)), "")
        before = len(batch.places)
        self.gauge(batch, key, name, at, ts, value, [], river)
        if usual and len(batch.places) > before:
            batch.places[-1].data["usual"] = usual
        return len(batch.places) > before

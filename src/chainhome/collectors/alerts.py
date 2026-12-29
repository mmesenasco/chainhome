"""Large emergencies and dangerous weather over the whole of Europe."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Event, Track
from ..geo import COUNTRY_POINTS, distance_km

DAY = 86400

# ---- weather warnings of the national services ----
FEEDS = "https://feeds.meteoalarm.org/api/v1/warnings/feeds-{}"
COUNTRIES = {
    "AT": "austria", "BE": "belgium", "BA": "bosnia-herzegovina", "BG": "bulgaria",
    "HR": "croatia", "CY": "cyprus", "CZ": "czechia", "DK": "denmark", "EE": "estonia",
    "FI": "finland", "FR": "france", "DE": "germany", "GR": "greece", "HU": "hungary",
    "IS": "iceland", "IE": "ireland", "IT": "italy", "LV": "latvia", "LT": "lithuania",
    "LU": "luxembourg", "MT": "malta", "MD": "moldova", "ME": "montenegro", "NL": "netherlands",
    "MK": "republic-of-north-macedonia", "NO": "norway", "PL": "poland", "PT": "portugal",
    "RO": "romania", "RS": "serbia", "SK": "slovakia", "SI": "slovenia", "ES": "spain",
    "SE": "sweden", "CH": "switzerland", "UA": "ukraine", "GB": "united-kingdom"}


class MeteoAlarm(Collector):
    """Only orange and red: somewhere in Europe there is always something yellow."""

    name = "meteoalarm"
    interval = 2 * 3600
    max_data_age = 6 * 3600
    attribution = "EUMETNET MeteoAlarm and the national weather services, CC BY 4.0"

    async def collect(self) -> Batch:
        found, missing = {}, []
        for code, name in COUNTRIES.items():
            try:
                _, body, _ = await self.get(FEEDS.format(name))
                found[code] = json.loads(body)["warnings"]
            except RateLimited:
                raise
            except Exception:  # one country less, not none
                missing.append(code)
        if len(found) < 10:
            raise RuntimeError(f"only {len(found)} countries answered")
        batch = self.build(found, int(time.time()))
        if missing:
            batch.note += f"; PARTIAL without {', '.join(missing)}"
        return batch

    def build(self, countries: dict[str, list[dict[str, Any]]], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        for code, rows in countries.items():
            current: dict[tuple[str, str], tuple[int, int]] = {}
            for row in rows:
                info = next((i for i in row["alert"].get("info") or []
                             if str(i.get("language", "")).startswith("en")),
                            (row["alert"].get("info") or [None])[0])
                if not info or not info.get("expires") or parse_utc(info["expires"]) <= now:
                    continue
                words = {p["valueName"]: p["value"] for p in info.get("parameter") or []}
                level = int((words.get("awareness_level") or "0").split(";")[0] or 0)
                if level < 3 or parse_utc(info.get("onset") or info["effective"]) > now + DAY:
                    continue
                kind = (words.get("awareness_type") or "0; other").split(";")[-1].strip().lower()
                until = parse_utc(info["expires"])
                for area in info.get("area") or []:
                    key = (area["areaDesc"], kind)
                    current[key] = max(current.get(key, (0, 0)), (level, until))
            if not current or code not in COUNTRY_POINTS:
                continue
            worst = max(v[0] for v in current.values())
            kinds: dict[str, int] = {}
            for (_, kind), (level, _) in current.items():
                if level == worst:
                    kinds[kind] = kinds.get(kind, 0) + 1
            batch.snapshot.append(Track(code, now, *COUNTRY_POINTS[code], {
                "layer": "meteoalarm", "country": code, "level": worst,
                "kinds": sorted(kinds, key=lambda k: -kinds[k]),
                "areas": sorted({a for (a, _), v in current.items() if v[0] == worst})[:12],
                "many": len({a for (a, _), v in current.items() if v[0] == worst}),
                "until": max(v[1] for v in current.values())}))
        batch.note = (f"{len(countries)} countries, {len(batch.snapshot)} with an orange or red "
                      "warning")
        return batch


# ---- disasters ----
GDACS = "https://www.gdacs.org/gdacsapi/api/events/geteventlist/SEARCH"
EMS = "https://rapidmapping.emergency.copernicus.eu/backend/dashboard-api/public-activations-info/"
KINDS = {"EQ": "earthquake", "TC": "cyclone", "FL": "flood", "VO": "volcano",
         "WF": "wildfire"}  # droughts last for years: they are not news
RECENT = 14 * DAY


class Emergencies(Collector):
    """Orange and red alerts of GDACS in the world, and the maps asked of Copernicus."""

    name = "emergencies"
    interval = 3600
    max_data_age = 6 * 3600
    attribution = "GDACS (European Commission, UN); Copernicus Emergency Management Service"

    async def collect(self) -> Batch:
        now, problems, docs = datetime.now(UTC), [], {}
        for name, url, params in (
            ("GDACS", GDACS, {
                "eventlist": ";".join(KINDS),
                "alertlevel": "Orange;Red", "fromDate": f"{now - timedelta(days=14):%Y-%m-%d}",
                "toDate": f"{now + timedelta(days=1):%Y-%m-%d}"}),
            ("Copernicus", EMS, {"limit": "30"})):
            try:
                _, body, _ = await self.get(url, params=params)
                docs[name] = json.loads(body) if body else {}
            except RateLimited:
                raise
            except Exception as exc:
                problems.append(f"{name}: {type(exc).__name__}")
        if not docs:
            raise RuntimeError("; ".join(problems))
        batch = self.build(docs.get("GDACS") or {}, docs.get("Copernicus") or {},
                           int(now.timestamp()))
        if problems:
            batch.note += f"; PARTIAL {'; '.join(problems)}"
        return batch

    def build(self, gdacs: dict[str, Any], ems: dict[str, Any], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        south, west, north, east = self.config.theatre
        for f in gdacs.get("features") or []:
            p = f["properties"]
            if p["eventtype"] not in KINDS or now - parse_utc(p["todate"]) > 3 * DAY:
                continue
            lon, lat = f["geometry"]["coordinates"][:2]
            red = p["alertlevel"] == "Red"
            url = (p.get("url") or {}).get("report") or ""
            data = {"layer": "disaster", "from": "GDACS", "what": KINDS[p["eventtype"]],
                    "level": 3 if red else 2, "name": p["name"], "where": p.get("country") or "",
                    "url": url if url.startswith("https://www.gdacs.org/") else ""}
            ts = parse_utc(p["fromdate"])
            batch.snapshot.append(Track(f"{p['eventtype']}{p['eventid']}", ts, lat, lon, data))
            if south <= lat <= north and west <= lon <= east:
                batch.events.append(Event(
                    uid=f"{p['eventtype']}{p['eventid']}", kind="disaster", ts=ts, lat=lat, lon=lon,
                    severity=data["level"], title=p["name"],
                    data={"what": data["what"], "url": data["url"]}))
        for a in ems.get("results") or []:
            point = re.match(r"POINT \((-?[\d.]+) (-?[\d.]+)\)", a.get("centroid") or "")
            ts = parse_utc(a["activationTime"])
            if not point or now - ts > RECENT:
                continue
            lon, lat = float(point[1]), float(point[2])
            code = a["code"]
            batch.snapshot.append(Track(code, ts, lat, lon, {
                "layer": "disaster", "from": "Copernicus", "what": a["category"].lower(),
                "level": 2, "name": a["name"], "where": ", ".join(a.get("countries") or []),
                "km": round(distance_km(self.config.lat, self.config.lon, lat, lon)),
                "url": f"https://rapidmapping.emergency.copernicus.eu/{code}/"
                if re.fullmatch(r"EMS[RN]\d+", code) else ""}))
            if south <= lat <= north and west <= lon <= east:
                batch.events.append(Event(
                    uid=code, kind="disaster", ts=ts, lat=lat, lon=lon, severity=2,
                    title=a["name"], data={"what": a["category"].lower()}))
        batch.note = (f"{sum(t.data['from'] == 'GDACS' for t in batch.snapshot)} large disasters "
                      f"in the world, {sum(t.data['from'] != 'GDACS' for t in batch.snapshot)} "
                      f"Copernicus maps in {RECENT // DAY} days, {len(batch.events)} in Europe")
        return batch

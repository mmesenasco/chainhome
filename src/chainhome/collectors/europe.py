"""Slow or distant signals that explain others: earthquakes of Europe, dangerous weather for
aircraft, warnings to ships in the Mediterranean, and where a government tells people not to go."""

from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import UTC, datetime, timedelta
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Track
from ..geo import COUNTRY_POINTS, distance_km
from .ingv import severity

DAY = 86400

# ---- earthquakes ----
EMSC = "https://www.seismicportal.eu/fdsnws/event/1/query"


class Emsc(Collector):
    """The stronger earthquakes of the whole region; those that INGV already tells are left out."""

    name = "emsc"
    interval = 900
    max_data_age = 3 * DAY
    attribution = "EMSC-CSEM SeismicPortal, CC BY 4.0"
    LEAST = 3.5

    async def collect(self) -> Batch:
        south, west, north, east = self.config.theatre
        start = (datetime.now(UTC) - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%S")
        status, body, _ = await self.get(EMSC, params={
            "format": "json", "start": start, "minmag": str(self.LEAST), "minlat": str(south),
            "maxlat": str(north), "minlon": str(west), "maxlon": str(east), "limit": "500"})
        known = self.db.rows("SELECT ts, lat, lon FROM events WHERE source='ingv' AND ts > ?",
                             (int(time.time()) - 3 * DAY,))
        rows = [] if status == 204 else json.loads(body)["features"]
        return self.build(rows, [tuple(r) for r in known], int(time.time()))

    def build(self, rows: list[dict[str, Any]], known: list[tuple], now: int) -> Batch:
        batch, doubles = Batch(data_ts=now), 0
        for r in rows:
            p = r["properties"]
            ts, lat, lon, mag = parse_utc(p["time"]), p["lat"], p["lon"], round(p["mag"], 1)
            if any(abs(ts - t) < 60 and distance_km(lat, lon, a, b) < 100 for t, a, b in known):
                doubles += 1
                continue
            batch.events.append(Event(
                uid=p["unid"], kind="earthquake", ts=ts, severity=severity(mag), lat=lat, lon=lon,
                title=f"M {mag} {p['flynn_region'].title()}",
                data={"magnitude": mag, "magnitude_type": p.get("magtype"),
                      "km": round(distance_km(self.config.lat, self.config.lon, lat, lon)),
                      "depth_km": abs(p.get("depth") or 0), "author": p.get("auth")}))
        batch.note = f"{len(batch.events)} of magnitude {self.LEAST} or more in 48 h, " \
                     f"{doubles} already told by INGV"
        return batch


# ---- dangerous weather for aircraft ----
SIGMET = "https://aviationweather.gov/api/data/isigmet"
HAZARDS = {"TS": "Thunderstorms", "TURB": "Severe turbulence", "ICE": "Severe icing",
           "MTW": "Mountain waves", "VA": "Volcanic ash", "TC": "Tropical cyclone",
           "SS": "Sandstorm", "DS": "Duststorm", "RDOACT": "Radioactive cloud"}
MOST_POINTS = 80


class Sigmet(Collector):
    name = "sigmet"
    interval = 900
    max_data_age = 2 * 3600
    attribution = "SIGMET of the national weather services, through NOAA aviationweather.gov"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(SIGMET, params={"format": "json"})
        return self.build(json.loads(body or b"[]"), int(time.time()))

    def build(self, rows: list[dict[str, Any]], now: int) -> Batch:
        south, west, north, east = self.config.theatre
        batch = Batch(snapshot=[], data_ts=now)
        for r in rows:
            corners = [(c["lon"], c["lat"]) for c in r.get("coords") or [] if isinstance(c, dict)]
            if len(corners) < 3 or r.get("hazard") not in HAZARDS or r["validTimeTo"] < now:
                continue
            lon = sum(c[0] for c in corners) / len(corners)
            lat = sum(c[1] for c in corners) / len(corners)
            if not (south <= lat <= north and west <= lon <= east):
                continue
            step = len(corners) // MOST_POINTS + 1
            ring = [[round(x, 2), round(y, 2)] for x, y in corners[::step]]
            batch.snapshot.append(Track(
                f"{r['firId']}-{r['seriesId']}-{r['validTimeFrom']}", r["validTimeFrom"],
                round(lat, 2), round(lon, 2), {
                    "layer": "sigmet", "hazard": r["hazard"], "name": HAZARDS[r["hazard"]],
                    "region": str(r.get("firName") or "").split(" ", 1)[-1].title(),
                    "until": r["validTimeTo"], "base": r.get("base"), "top": r.get("top"),
                    "ring": ring if ring[0] == ring[-1] else [*ring, ring[0]]}))
        batch.note = f"{len(batch.snapshot)} warnings over Europe, {len(rows)} in the world"
        return batch


# ---- warnings to ships ----
NAVAREA = "https://armada.defensa.gob.es/ihm/XML/Index_navareas_eng.xml"
POSITION = re.compile(r"(\d{1,2})[ -](\d{1,2}(?:[.,]\d+)?)\s*'?\s*([NS])\W{0,4}"
                      r"(\d{1,3})[ -](\d{1,2}(?:[.,]\d+)?)\s*'?\s*([EW])")
SUBJECTS = (
    ("firing", r"firing|gunnery|missile|rocket|exercise|military|warship"),
    ("cable", r"cable"), ("drilling", r"drill|platform|\brig\b|offshore|pipe"),
    ("survey", r"survey|seismic|scientific|buoy|mooring"),
    ("danger", r"mine\b|mines|adrift|derelict|wreck|drifting|danger|hazard|unlit|migrant|sar\b"),
)


def positions(text: str) -> list[list[float]]:
    out = []
    for a, b, ns, c, d, ew in POSITION.findall(text):
        lat = int(a) + float(b.replace(",", ".")) / 60
        lon = int(c) + float(d.replace(",", ".")) / 60
        if lat <= 90 and lon <= 180:
            out.append([round(-lon if ew == "W" else lon, 4), round(-lat if ns == "S" else lat, 4)])
    return out


class Navarea(Collector):
    name = "navarea"
    interval = 3 * 3600
    max_data_age = 21 * DAY
    attribution = "NAVAREA III, Instituto Hidrográfico de la Marina, Spain"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(NAVAREA)
        return self.build(body, int(time.time()))

    def build(self, body: bytes, now: int) -> Batch:
        if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
            raise ValueError("unexpected document")
        batch, bare = Batch(snapshot=[]), 0
        for item in ET.fromstring(body).iter("navarea"):  # noqa: S314 - no entities
            subject = " ".join((item.get("asunto") or "").split())
            if "IN FORCE" in subject.upper():
                continue  # the list of the others
            text = " ".join(re.sub(r"<[^>]+>", " ", item.text or "").split())
            ts = parse_utc(item.get("fecha_emi"))
            batch.data_ts = max(batch.data_ts or 0, ts)
            points = positions(text)
            if not points:
                bare += 1
                continue
            words = f"{subject} {text}".lower()
            what = next((k for k, pattern in SUBJECTS if re.search(pattern, words)), "other")
            area = len(points) >= 3 and "bounded" in words
            data = {"layer": "navarea", "what": what, "name": subject.capitalize()[:120],
                    "sea": (item.get("loca") or "").title().strip(), "text": text[:700],
                    "number": item.get("id_nav")}
            if area:
                data["ring"] = [*points[:MOST_POINTS], points[0]]
            batch.snapshot.append(Track(
                f"{item.get('id_nav')}-{item.get('fecha_emi')}", ts,
                round(sum(p[1] for p in points) / len(points), 4),
                round(sum(p[0] for p in points) / len(points), 4), data))
        if batch.data_ts is None:
            raise ValueError("no warning in the document")
        batch.note = f"{len(batch.snapshot)} warnings on the map, {bare} without a position"
        return batch


# ---- where people are told not to go ----
ADVICE = "https://www.gov.uk/api/content/foreign-travel-advice"
SLUGS = {  # those around Europe; the others follow from the names below
    "AL": "albania", "AD": "andorra", "AT": "austria", "BA": "bosnia-and-herzegovina",
    "BE": "belgium", "BG": "bulgaria", "BY": "belarus", "CH": "switzerland", "CY": "cyprus",
    "CZ": "czech-republic", "DE": "germany", "DK": "denmark", "EE": "estonia", "ES": "spain",
    "FI": "finland", "FR": "france", "GE": "georgia", "GR": "greece", "HR": "croatia",
    "HU": "hungary", "IE": "ireland", "IS": "iceland", "IT": "italy", "LT": "lithuania",
    "LU": "luxembourg", "LV": "latvia", "MD": "moldova", "ME": "montenegro",
    "MK": "north-macedonia", "MT": "malta", "NL": "netherlands", "NO": "norway", "PL": "poland",
    "PT": "portugal", "RO": "romania", "RS": "serbia", "RU": "russia", "SE": "sweden",
    "SI": "slovenia", "SK": "slovakia", "TR": "turkey", "UA": "ukraine", "XK": "kosovo",
    "MA": "morocco", "DZ": "algeria", "TN": "tunisia", "LY": "libya", "EG": "egypt",
    "IL": "israel", "LB": "lebanon", "SY": "syria", "JO": "jordan", "IQ": "iraq", "IR": "iran",
    "AM": "armenia", "AZ": "azerbaijan",
}
FAR = {"MA": (31.8, -7.1), "DZ": (33.5, 3.0), "TN": (34.1, 9.6), "LY": (29.5, 17.5),
       "EG": (27.5, 30.0), "IL": (31.4, 35.0), "LB": (33.9, 35.9), "SY": (35.0, 38.5),
       "JO": (31.2, 36.5), "IQ": (33.0, 43.7), "IR": (32.5, 54.0), "AM": (40.3, 44.9),
       "AZ": (40.4, 47.7)}
STATUS = {"avoid_all_travel_to_whole_country": 4,
          "avoid_all_but_essential_travel_to_whole_country": 3,
          "avoid_all_travel_to_parts": 2, "avoid_all_but_essential_travel_to_parts": 1}


class TravelAdvice(Collector):
    """One list tells when each page changed: only the changed pages are read again."""

    name = "travel_advice"
    interval = 6 * 3600
    max_data_age = 2 * DAY
    attribution = "FCDO travel advice, Open Government Licence v3.0"

    async def collect(self) -> Batch:
        now = int(time.time())
        _, body, _ = await self.get(ADVICE)
        pages = {c["base_path"].rsplit("/", 1)[1]: c for c in json.loads(body)["links"]["children"]}
        known = json.loads(self.db.get_state("travel.known") or "{}")
        problems = 0
        for code, slug in SLUGS.items():
            page = pages.get(slug)
            changed = page and page.get("public_updated_at")
            if not page or (code in known and known[code]["changed"] == changed):
                continue
            try:
                _, body, _ = await self.get(f"{ADVICE}/{slug}")
                known[code] = {"changed": changed,
                               "status": json.loads(body)["details"].get("alert_status") or [],
                               "note": page["details"].get("change_description") or ""}
            except Exception:  # the page is asked for again next time
                problems += 1
        if not known:
            raise RuntimeError("no page of the travel advice answers")
        self.db.set_state("travel.known", json.dumps(known))
        batch = self.build(known, now)
        if problems:
            batch.note += f"; PARTIAL {problems} pages did not answer"
        return batch

    def build(self, known: dict[str, dict[str, Any]], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        for code, page in known.items():
            level = max((STATUS.get(s, 0) for s in page["status"]), default=0)
            if level:
                batch.snapshot.append(Track(code, parse_utc(page["changed"]), *(
                    COUNTRY_POINTS.get(code) or FAR[code]), {
                        "layer": "travel", "country": code, "level": level,
                        "note": page["note"][:400],
                        "url": f"https://www.gov.uk/foreign-travel-advice/{SLUGS[code]}"}))
        batch.note = f"{len(known)} countries read, {len(batch.snapshot)} with a warning"
        return batch

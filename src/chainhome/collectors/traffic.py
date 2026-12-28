"""Roads: incidents, queues and closures in Italy, and measured traffic in Piemonte.

CCISS publishes its latest hundred bulletins for the whole country, in words. The place is found
in the national table of junctions (see roads.py). Nothing says when a queue is over: the page shows
a bulletin for three hours, or until the end that it declares.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km
from ..roads import Gazetteer, parse_table

FEED = "https://www.cciss.it/rss"
TABLE_PAGE = "https://www.cciss.it/web/cciss/database-rds-tmc"
TABLE_LINK = re.compile(r'/documents/[\w/]+/Database\+RDS-TMC\+(\d+)\.(\d+)/[0-9a-f-]+')
FLOW = "https://opendata.5t.torino.it/get_fdt_piemonte"
ROME = ZoneInfo("Europe/Rome")
REACH = 250  # km from home: farther than this only what closes a road without notice
MONTHS = ("gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre "
          "dicembre").split()
DATES = re.compile(r"(dalle|alle) (\d\d):(\d\d) del (\d{1,2})(?: (" + "|".join(MONTHS)
                   + r"))?(?: (\d{4}))?")
# What happened, from the words of the bulletin: the first that fits.
KINDS = (
    ("cleared", ("ripristino",)),
    ("hazard", ("in fiamme", "incendio", "frana", "allagament", "esondazione", "valanga",
                "caduta massi", "nebbia", "neve", "ghiaccio", "vento forte", "contromano")),
    ("accident", ("incidente",)),
    ("works", ("lavori", "manutenzione", "spargisale", "personale su strada", "cantiere",
               "impianto di illuminazione")),
    ("event", ("manifestazione", "corteo", "gara", "evento sportivo", "mercato", "sciopero")),
    ("queue", ("code", "coda", "traffico rallentato", "traffico intenso", "rallentamenti")),
    ("obstacle", ("avaria", "veicolo fermo", "materiali dispersi", "perdita di carico", "animali",
                  "dissestato")),
)
CLOSED = ("tratto chiuso", "strada chiusa", "chiusura al traffico", "carreggiata chiusa",
          "chiuso al traffico", "traffico bloccato", "svincolo chiuso", "chiusa al traffico")


def classify(text: str) -> tuple[str, bool]:
    low = text.lower()
    kind = next((k for k, words in KINDS if any(w in low for w in words)), "other")
    return kind, any(w in low for w in CLOSED)


def period(text: str, published: int) -> tuple[int | None, int | None]:
    """Start and end written in the text; the month and year can be only on the last date."""
    found = DATES.findall(text)
    out: dict[str, int] = {}
    month = year = None
    for word, hour, minute, day, m, y in reversed(found):
        month = MONTHS.index(m) + 1 if m else month
        year = int(y) if y else year
        if month is None:
            continue
        try:
            when = datetime(year or datetime.fromtimestamp(published, ROME).year, month, int(day),
                            int(hour), int(minute), tzinfo=ROME)
        except ValueError:
            continue
        out[word] = int(when.timestamp())
    if "dalle" in out and "alle" in out and out["alle"] < out["dalle"]:
        del out["alle"]
    return out.get("dalle"), out.get("alle")


class Roads(Collector):
    name = "roads"
    interval = 600
    max_data_age = 2 * 3600
    local = True
    attribution = "CCISS Viaggiare Informati, www.cciss.it"
    TABLE_AGE = 90 * 86400

    async def gazetteer(self) -> tuple[Gazetteer | None, str]:
        path = self.config.data_dir / "road-table.json"
        if path.is_file() and time.time() - path.stat().st_mtime < self.TABLE_AGE:
            return await asyncio.to_thread(Gazetteer.read, path), ""
        try:
            _, page, _ = await self.get(TABLE_PAGE)
            links = {(int(m[1]), int(m[2])): m[0]
                     for m in TABLE_LINK.finditer(page.decode("utf-8", "replace"))}
            _, archive, _ = await self.get("https://www.cciss.it" + links[max(links)])
            table = await asyncio.to_thread(parse_table, archive)
            part = path.with_suffix(".part")
            part.write_text(json.dumps(table), "utf-8")
            part.replace(path)
            return Gazetteer(table), ""
        except Exception as exc:
            if path.is_file():
                return await asyncio.to_thread(Gazetteer.read, path), ""
            return None, f"; PARTIAL, no table of junctions: {type(exc).__name__}"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(FEED)
        places, problem = await self.gazetteer()
        batch = self.build(body.decode("utf-8"), places, int(time.time()))
        batch.note += problem
        return batch

    def build(self, text: str, places: Gazetteer | None, now: int) -> Batch:
        batch = Batch()
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("not a plain feed")
        items = ET.fromstring(text.encode()).findall("./channel/item")  # noqa: S314 - no DTD
        if not items:
            raise ValueError("no bulletin")
        placed = near = 0
        for item in items:
            road = html.unescape(item.findtext("title") or "").strip()
            words = re.sub(r"<br\s*/?>.*", "", html.unescape(item.findtext("description") or ""),
                           flags=re.S)
            words = " ".join(words.split()).removeprefix(" ".join(road.split())).strip()
            stamp = item.findtext("{http://purl.org/dc/elements/1.1/}date")
            if not road or not words or not stamp:
                continue
            ts = parse_utc(stamp)
            batch.data_ts = max(batch.data_ts or 0, ts)
            ends = places.find(road, words) if places else None
            town = places.town(road) if places and not ends else None
            if not ends and not town:
                continue
            placed += 1
            lat, lon = town or [sum(e[i] for e in ends) / len(ends) for i in (0, 1)]
            away = distance_km(self.config.lat, self.config.lon, lat, lon)
            kind, closed = classify(words)
            start, end = period(words, ts)
            if (start and start > now + 3600) or (end and end < now):
                continue
            serious = closed and kind not in ("works", "event", "cleared")
            if away > REACH and not serious:
                continue
            near += away <= REACH
            data = {"road": road, "text": words, "what": kind, "closed": closed, "start": start,
                    "end": end, "town_only": bool(town) or None,
                    "path": [[e[1], e[0]] for e in ends] if ends and len(ends) == 2 else None}
            severity = 2 if serious else 1 if kind in ("accident", "hazard") or (
                closed and kind != "cleared") else 0
            batch.events.append(Event(
                uid=hashlib.sha256(f"{road}|{words}".encode()).hexdigest()[:20], kind="road",
                ts=ts, severity=severity, lat=round(lat, 5), lon=round(lon, 5),
                title=f"{road}: {words[:140]}", data={k: v for k, v in data.items()
                                                      if v is not None}))
        batch.samples = [Sample(f"count/{k}", now, sum(
            e.data["what"] == k and distance_km(self.config.lat, self.config.lon, e.lat, e.lon)
            <= REACH for e in batch.events)) for k in ("accident", "queue", "hazard")]
        batch.note = f"{len(items)} bulletins, {placed} placed on the map, {near} within {REACH} km"
        return batch


class RoadFlow(Collector):
    """Speed and flow at about 110 points of Piemonte, two of them at the gates of Tortona."""

    name = "road_flow"
    interval = 600
    max_data_age = 3600
    local = True
    sample_days = 60
    attribution = "5T, Centrale Regionale della Mobilità, Piemonte"
    LEARN = 150  # readings before the usual speed of a place is trusted, about a day

    async def collect(self) -> Batch:
        _, body, _ = await self.get(FLOW)
        now = int(time.time())
        usual = json.loads(self.db.get_state("road_flow.usual") or "{}")
        if now - usual.get("ts", 0) > 86400:
            usual = self.learn(now)
            self.db.set_state("road_flow.usual", json.dumps(usual))
        return self.build(body, usual)

    def learn(self, now: int) -> dict[str, Any]:
        """The speed that one reading in seven exceeds: the road when it flows freely."""
        values: dict[str, list[float]] = {}
        for r in self.db.rows("SELECT series, value FROM samples WHERE source=? AND ts > ? "
                              "AND series LIKE 'speed/%'", (self.name, now - 14 * 86400)):
            values.setdefault(r["series"].split("/", 1)[1], []).append(r["value"])
        ready = {k: sorted(v)[int(len(v) * 0.85)] for k, v in values.items()
                 if len(v) >= self.LEARN}
        # Look again soon while there is something still to learn.
        return {"ts": now if ready else now - 82800, "speed": ready}

    def build(self, body: bytes, usual: dict[str, Any]) -> Batch:
        if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
            raise ValueError("not a plain feed")
        root = ET.fromstring(body)  # noqa: S314 - no DTD
        space = root.tag.partition("}")[0] + "}" if root.tag.startswith("{") else ""
        ts = parse_utc(root.get("end_time") or "")
        batch = Batch(snapshot=[], data_ts=ts)
        slow = 0
        for f in root.iter(f"{space}FDT_data"):
            reading = f.find(f"{space}speedflow")
            if reading is None or float(f.get("accuracy") or 0) <= 0:
                continue  # the sensor does not work
            speed, flow = float(reading.get("speed") or 0), float(reading.get("flow") or 0)
            key = f"{f.get('lcd1')}{'+' if f.get('direction') == 'positive' else '-'}" \
                  f"{f.get('offset') or 0}"
            data = {"name": f.get("Road_name"), "speed": round(speed), "flow": round(flow),
                    "direction": f.get("direction")}
            if flow > 0:
                batch.samples += [Sample(f"speed/{key}", ts, round(speed, 1)),
                                  Sample(f"flow/{key}", ts, flow)]
                free = usual.get("speed", {}).get(key)
                if free:
                    data |= {"usual": round(free), "ratio": round(speed / free, 2)}
                    slow += speed / free < 0.6
            batch.snapshot.append(Track(key, ts, float(f.get("lat")), float(f.get("lng")), data))
        if not batch.snapshot:
            raise ValueError("no working sensor")
        batch.note = f"{len(batch.snapshot)} working sensors, " + (
            f"{slow} slow" if usual.get("speed") else "still learning the usual speeds")
        return batch

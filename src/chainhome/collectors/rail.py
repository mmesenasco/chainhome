"""Trains that stop: notices on railway lines, from RFI, and strikes in transport, from the MIT."""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from ..collector import Collector
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km
from ..running import clock, merge, passes

log = logging.getLogger("chainhome")

ROME = ZoneInfo("Europe/Rome")
NOTICES = "https://www.rfi.it/content/rfi/it/news-e-media/infomobilita.rss.updates.xml"
STRIKES = "https://scioperi.mit.gov.it/scioperi"

REGULAR = re.compile(r"\b(?:tornat[oa]|torna)\s+(?:\w+\s+)?regolare|riattivat|ripres[ao]\b", re.I)
CAUSES = (  # the first that matches
    ("accident", r"investiment|rinveniment|incidente|collision|deragliament"),
    ("theft", r"furt[oi]"),
    ("trespass", r"persone non autorizzate|persona non autorizzata|presenza di person"),
    ("weather", r"meteo|maltempo|allagament|frana|neve|caduta di (?:un )?alber|esondazion"),
    ("fire", r"incendi|vigili del fuoco"),
    ("police", r"forze dell.ordine|autorit. giudiziaria|ordigno|bomba"),
    ("crossing", r"passaggio a livello"),
    ("technical", r"inconvenient|guasto|accertament|tecnic"),
    ("strike", r"scioper"),
)
END = r"(?=\s+(?:dopo|per|a seguito|a causa|in direzione|direzione|dalle|su)\b|[,.;(]|$)"
BETWEEN = re.compile(r"\btra\s+(?:le stazioni di\s+)?(.+?)\s+e\s+(.+?)" + END, re.I)
NEAR = re.compile(r"(?:in prossimità di|nei pressi di|nella stazione di|presso)\s+(.+?)" + END,
                  re.I)
LINE = re.compile(r"^(?:Line[ae]|Nodo di)?\s*(.*?)\s*(?::|\bcircolazione|\btraffico|\bdalle ore|"
                  r"\bin direzione|\bdirezione|$)", re.I)
RESUMED = re.compile(r"dalle ore\s+(\d{1,2})[:.](\d{2})(?:\s+del\s+(\d{1,2})/(\d{1,2}))?", re.I)


def plain(name: str) -> str:
    """A name without accents, dots or the kind of saint, which each list writes in its own way."""
    text = unicodedata.normalize("NFKD", name.lower().replace("’", "'"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\b(?:santo|santa|sant'|san|s\.|ss\.)\s*", "s ", text)
    text = re.sub(r"\b(?:av|alta velocita|c\.le)\b", " ", text)
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())


class Stations:
    def __init__(self, table: dict[str, list[float]]):
        self.at: dict[str, tuple[str, list[float]]] = {}
        for name, at in table.items():
            self.at.setdefault(plain(name), (name, at))

    def find(self, text: str) -> tuple[str, list[float]] | None:
        """The whole name, or the only station whose name begins or ends with it."""
        key = plain(text)
        if len(key) < 3:
            return None
        if key in self.at:
            return self.at[key]
        for main in ("centrale", "porta nuova"):
            if found := self.at.get(f"{key} {main}"):
                return found
        longer = [v for k, v in self.at.items() if k.startswith(key + " ") or (
            " " in key and k.endswith(" " + key))]
        return longer[0] if len(longer) == 1 else None

    def near(self, text: str, last: tuple[float, float]) -> tuple[str, list[float]] | None:
        """A stop as boards shorten it, "MI ROGOREDO" or "CASTEL S.P.": each piece begins a word
        of the full name, in order. Of several, the one closest to the stop before; the full
        name wins, unless it is far and another is close: "VILLANOVA" after San Paolo Solbrito
        is not the one of Bologna."""
        text = re.sub(r"c\.le\b", "centrale", text.lower().replace("'", " "))
        key = plain(text)
        exact = self.at.get(key)
        away = distance_km(*last, *exact[1]) if exact else 0
        if exact and away <= 60:
            return exact
        parts, best = key.split(), None
        for full, found in self.at.items():
            words = iter(full.split())
            if parts and all(any(w.startswith(p) for w in words) for p in parts):
                far = distance_km(*last, *found[1])
                if far < 150 and (best is None or far < best[0]):
                    best = (far, found)
        if exact and (best is None or best[0] > 25):
            return exact
        return best[1] if best else None

    def place(self, notice: str) -> tuple[list[tuple[str, list[float]]], bool]:
        """One or two stations, and whether the notice names only the line."""
        if m := BETWEEN.search(notice):
            ends = [self.find(m[1]), self.find(m[2])]
            if any(ends):
                return [e for e in ends if e], False
        if (m := NEAR.search(notice)) and (one := self.find(m[1])):
            return [one], False
        line = LINE.match(notice)
        names = re.split(r"\s+[-–—]\s+", line[1]) if line else []  # noqa: RUF001 - RFI's dashes
        found = [f for n in (names[:1] + names[1:][-1:]) if (f := self.find(n))]
        if len(names) > 1 and len(found) < 2:
            return [], True
        return found, len(found) == 2


def station_table() -> Stations:
    path = Path(__file__).parent.parent / "stations.json"
    return Stations(json.loads(path.read_text("utf-8")))


def cause(text: str) -> str:
    low = text.lower()
    return next((name for name, words in CAUSES if re.search(words, low)), "other")


def resumed(text: str, ts: int) -> int | None:
    """When trains ran again, if the notice says so."""
    m = RESUMED.search(text)
    if not m:
        return None
    said = datetime.fromtimestamp(ts, ROME)
    try:
        end = said.replace(hour=int(m[1]), minute=int(m[2]), second=0)
        if m[3]:
            end = end.replace(day=int(m[3]), month=int(m[4]))
        elif end < said and said.hour >= 18 and end.hour <= 8:
            end += timedelta(days=1)
    except ValueError:
        return None
    return max(int(end.timestamp()), ts)


class Rail(Collector):
    name = "rail"
    interval = 600
    max_data_age = 3 * 86400  # quiet days have no notice
    local = True
    attribution = "RFI, Rete Ferroviaria Italiana"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(NOTICES)
        known = {r["uid"]: json.loads(r["data"]) for r in self.db.rows(
            "SELECT uid, data FROM events WHERE source=?", (self.name,))}
        return self.build(body.decode("utf-8"), station_table(), known, int(time.time()))

    def build(self, text: str, stations: Stations, known: dict[str, Any], now: int) -> Batch:
        if "<!DOCTYPE" in text or "<!ENTITY" in text:
            raise ValueError("not a plain feed")
        items = ET.fromstring(text.encode()).findall("./channel/item")  # noqa: S314 - no DTD
        if not items:
            raise ValueError("no notice")
        batch, open_now, placed = Batch(), 0, 0
        for item in items:
            title = " ".join(html.unescape(item.findtext("title") or "").split())
            stamp, guid = item.findtext("pubDate"), item.findtext("guid")
            if not title or not stamp or not guid:
                continue
            uid = hashlib.sha256(guid.encode()).hexdigest()[:20]
            ts = int(parsedate_to_datetime(stamp).timestamp())
            before = known.get(uid) or {}
            ts = min(ts, before.get("start", ts))  # RFI may date a notice again when it changes it
            batch.data_ts = max(batch.data_ts or 0, ts)
            over, end = bool(REGULAR.search(title)), None
            if over:
                end = resumed(title, ts) or before.get("end") or (
                    now if before and not before.get("over") else None)
            stopped = bool(re.search(r"sospes|interrott", title, re.I))
            ends, whole = stations.place(title)
            placed += bool(ends)
            open_now += not over
            lat = lon = None
            if ends:
                lat, lon = (round(sum(e[1][i] for e in ends) / len(ends), 5) for i in (0, 1))
            home = [distance_km(self.config.lat, self.config.lon, *e[1]) for e in ends]
            data = {"start": ts, "end": end, "over": over, "stopped": stopped or None,
                    "cause": cause(title), "whole_line": whole or None,
                    "stations": [e[0] for e in ends] or None,
                    "path": [[e[1][1], e[1][0]] for e in ends] if len(ends) == 2 else None,
                    "km": round(min(home)) if home else None,
                    "url": item.findtext("link")}
            batch.events.append(Event(
                uid=uid, kind="rail", ts=ts, title=title, lat=lat, lon=lon,
                severity=0 if over else 2 if stopped else 1,
                data={k: v for k, v in data.items() if v is not None}))
        batch.note = f"{len(items)} notices, {open_now} still open, {placed} placed on the map"
        return batch


# ---- the boards of the stations ----
BOARDS = "https://iechub.rfi.it/ArriviPartenze/ArrivalsDepartures/"
OPTION = re.compile(r'<option\b[^>]*value="(\d+)"[^>]*>\s*([^<]+?)\s*</option>')
UPDATED = re.compile(r"aggiornato il\D+(\d{2}/\d{2}/\d{4})\D+(\d{2}:\d{2}:\d{2})", re.S)
TRAIN = re.compile(r'<tr id="[^"]*" name="treno".*?</tr>', re.S)
CELL = re.compile(r'<td id="(R\w+)"[^>]*>(.*?)</td>', re.S)
STOPS = re.compile(r"FERMA A:(.*?)</div>", re.S)
STOP = re.compile(r"([^()]+?)\s*\((\d{1,2}:\d{2})\)")
CANCELLED = re.compile(r"cancellat|soppress", re.I)
LATE, VERY_LATE = 15, 30  # minutes
REACH = 30  # km: delays count for the event only if the train stops this close to home


def board(page: str) -> tuple[int, list[dict[str, Any]]]:
    """The time of a board of RFI and its departures."""
    m = UPDATED.search(re.sub(r"<[^>]*>", " ", page))
    if not m:
        raise ValueError("not a board")
    ts = int(datetime.strptime(f"{m[1]} {m[2]}", "%d/%m/%Y %H:%M:%S")
             .replace(tzinfo=ROME).timestamp())
    trains = []
    for row in TRAIN.findall(page):
        cells = {k: v for k, v in CELL.findall(row)}
        said = {k: " ".join(html.unescape(re.sub(r"<[^>]*>", " ", v)).split())
                for k, v in cells.items()}
        delay = said.get("RRitardo", "")
        minutes = re.search(r"\d+", delay)
        stops = STOPS.search(html.unescape(html.unescape(row)))
        kind = re.search(r'alt="Categoria ([^"]*)"', cells.get("RCategoria", ""))
        trains.append({
            "n": said.get("RTreno", ""), "to": said.get("RStazione", "").title(),
            "at": said.get("ROrario", ""), "platform": said.get("RBinario") or None,
            "kind": html.unescape(kind[1]) if kind else None,
            # "RITARDO" without a number: late, nobody knows how much.
            "late": int(minutes[0]) if minutes else None if delay else 0,
            "cancelled": bool(CANCELLED.search(delay)) or None,
            "next": [[name.strip(" -\n\r\t"), at] for name, at in STOP.findall(stops[1])]
            if stops else []})
    return ts, trains


class Trains(Collector):
    """Departures at a few stations. A page weighs about 200 kB, so only those named are read."""

    name = "trains"
    interval = 600
    max_data_age = 3600
    local = True
    sample_days = 60
    arriving: dict[str, set[str]] = {}  # noqa: RUF012 - replaced at each reading, never changed
    attribution = "RFI, monitor arrivi e partenze"

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.stations)

    async def ids(self) -> dict[str, str]:
        wanted = ",".join(self.config.stations)
        saved = json.loads(self.db.get_state("trains.ids") or "{}")
        complete = len(saved.get("ids", ())) == len(self.config.stations)
        # A name not found is looked for again every day: the list may change.
        if saved.get("wanted") == wanted and (complete or time.time() - saved["ts"] < 86400):
            return saved["ids"]
        _, body, _ = await self.get(BOARDS + "Home")
        listed = {plain(html.unescape(name)): number
                  for number, name in OPTION.findall(body.decode("utf-8"))}
        found = {n: listed[plain(n)] for n in self.config.stations if plain(n) in listed}
        if not found:
            raise ValueError(f"RFI does not know these stations: {wanted}")
        self.db.set_state("trains.ids", json.dumps(
            {"wanted": wanted, "ids": found, "ts": int(time.time())}))
        return found

    async def origins(self, now: int) -> None:
        """Where trains come from: only the boards of the arrivals say it. Every third time."""
        kept = json.loads(self.db.get_state("trains.origins") or "{}")
        if now - kept.get("ts", 0) < 1700:
            return
        known = {k: v for k, v in kept.get("from", {}).items() if now - v[1] < 86400}
        self.arriving = {}
        for name, number in (await self.ids()).items():
            await asyncio.sleep(1)
            try:
                _, body, _ = await self.get(BOARDS + "Monitor", params={
                    "placeId": number, "arrivals": "True"})
                rows = {t["n"]: t["to"] for t in board(body.decode("utf-8"))[1]
                        if t["n"] and t["to"]}
                known |= {n: [place, now] for n, place in rows.items()}
                self.arriving[name] = set(rows)
            except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
                log.info("trains: no arrivals, %s", type(exc).__name__)
        self.db.set_state("trains.origins", json.dumps({"ts": now, "from": known}))

    def starting(self, boards: dict[str, tuple[int, list[dict[str, Any]]]], now: int) -> None:
        """A train that leaves later and is not expected to arrive begins its journey there."""
        kept = json.loads(self.db.get_state("trains.origins") or "{}")
        known, soon = kept.setdefault("from", {}), datetime.fromtimestamp(now + 900, ROME)
        for name, arriving in self.arriving.items():
            for t in boards.get(name, (0, []))[1]:
                leaves = clock(t["at"], soon)
                if t["n"] not in arriving and t["n"] not in known and leaves and leaves > soon:
                    known[t["n"]] = [name, now]
        self.arriving = {}
        self.db.set_state("trains.origins", json.dumps(kept))

    async def collect(self) -> Batch:
        boards, problems = {}, []
        for i, (name, number) in enumerate((await self.ids()).items()):
            if i:
                await asyncio.sleep(2)
            try:
                _, body, _ = await self.get(BOARDS + "Monitor", params={
                    "placeId": number, "arrivals": "False"})
                boards[name] = board(body.decode("utf-8"))
            except Exception as exc:
                problems.append(f"{name}: {type(exc).__name__}")
                last = exc
        if not boards:
            raise last
        episode = json.loads(self.db.get_state("trains.episode") or "null")
        now, stations = int(time.time()), station_table()
        await self.origins(now)
        known = json.loads(self.db.get_state("trains.running") or "{}")
        running = merge(known, boards, stations, ROME, now)
        self.db.set_state("trains.running", json.dumps(running))
        if self.arriving:
            self.starting(boards, now)
        near = {t["n"] for t in running.values()
                if passes(t, self.config.lat, self.config.lon, REACH)}
        batch, episode = self.build(boards, stations, episode, now, near)
        self.db.set_state("trains.episode", json.dumps(episode))
        missing = [n for n in self.config.stations if n not in boards
                   and not any(p.startswith(f"{n}:") for p in problems)]
        problems += [f"{n}: not in the list of RFI" for n in missing]
        batch.note += "; PARTIAL, " + ", ".join(problems) if problems else ""
        return batch

    def build(self, boards: dict[str, tuple[int, list[dict[str, Any]]]], stations: Stations,
              episode: dict[str, Any] | None, now: int, near: set[str] | None = None,
              ) -> tuple[Batch, dict[str, Any] | None]:
        batch = Batch(snapshot=[], data_ts=max(ts for ts, _ in boards.values()))
        bad: dict[str, dict[str, Any]] = {}  # the same train is on several boards
        every: dict[str, int] = {}
        for name, (ts, trains) in boards.items():
            for t in trains:
                if near is not None and t["n"] not in near:
                    continue
                every[t["n"]] = max(every.get(t["n"], 0), t["late"] or 0)
                if t["cancelled"] or (t["late"] or 0) >= VERY_LATE:
                    bad.setdefault(t["n"], t)
            worst = max((t["late"] or 0 for t in trains), default=0)
            off = sum(bool(t["cancelled"]) for t in trains)
            batch.samples += [Sample(f"worst/{name}", ts, worst),
                              Sample(f"cancelled/{name}", ts, off)]
            if place := stations.find(name):
                state = 2 if off or worst >= VERY_LATE else 1 if worst >= LATE else 0
                batch.snapshot.append(Track(name, ts, *place[1], {
                    "name": place[0], "state": state, "worst": worst, "cancelled": off,
                    "trains": [{k: v for k, v in t.items() if k != "next"} for t in trains[:12]]}))
        if len(bad) >= 3:
            if not episode or now - episode["last"] > 3600:
                episode = {"start": now, "last": now, "most": 0}
            episode |= {"last": now, "most": max(episode["most"], len(bad))}
            lat, lon = self.config.lat, self.config.lon
            batch.events.append(Event(
                uid=f"trains-{episode['start']}", kind="train_delays", ts=episode["start"],
                severity=2 if episode["most"] >= 6 else 1, lat=lat, lon=lon,
                title=f"{len(bad)} trains cancelled or at least {VERY_LATE} minutes late nearby",
                data={"until": now, "most": episode["most"], "stations": list(boards),
                      "trains": [f"{t['at']} to {t['to']}: " + (
                          "cancelled" if t["cancelled"] else f"{t['late']} min late")
                          for t in list(bad.values())[:12]]}))
        late = sum(v >= LATE for v in every.values())
        batch.samples.append(Sample("late", now, late))
        batch.note = f"{len(boards)} stations, {len(every)} trains that stop near home, " \
                     f"{late} at least {LATE} minutes late"
        return batch, episode


# ---- strikes ----
SECTORS = {"ferroviario": "Railways", "appalti ferroviari": "Railway contractors", "aereo": "Air",
           "marittimo": "Sea", "trasporto pubblico locale": "Local transport", "taxi": "Taxi",
           "trasporto merci": "Freight", "generale": "General strike", "ncc": "Hire cars",
           "plurisettoriale": "Several sectors", "elicotteri": "Helicopters",
           "circolazione e sicurezza stradale": "Roads"}
NEARBY = {"piemonte", "liguria", "lombardia", "emilia romagna", "emilia-romagna"}
HOURS = re.compile(r"DALLE(?: ORE)?\s+(\d{1,2})[.:](\d{2})", re.I)
UNTIL = re.compile(r"ALLE(?: ORE)?\s+(\d{1,2})[.:](\d{2})", re.I)
CAPITALS = {"RFI", "FS", "ENAV", "APT", "ACC", "AMT", "SBB", "TPL", "NTV", "GSA", "ATM", "GTT",
            "ANAS", "SEA", "SAGAT", "PDM", "ENAC", "TUA", "ASPI"}


class Rows(HTMLParser):
    """The table of the MIT keeps every strike in the attributes of its row."""

    def __init__(self) -> None:
        super().__init__()
        self.found: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        row = {k[5:]: " ".join((v or "").split()) for k, v in attrs if k.startswith("data-")}
        if tag == "tr" and "inizio" in row:
            self.found.append(row)


def calmer(text: str) -> str:
    """Capitals only where they belong."""
    text = re.sub(r"\bSOC\.\s*", "", text)
    words = [w if w.strip("(),.") in CAPITALS else w.lower() for w in text.split()]
    out = " ".join(words)
    return out[:1].upper() + out[1:]


def hours(row: dict[str, str]) -> tuple[int, int, bool]:
    """Start, end and whether the hours are known; otherwise the whole days."""
    first, last = (datetime.strptime(row[k], "%d/%m/%Y").replace(tzinfo=ROME)
                   for k in ("inizio", "fine"))
    how, start, end = row.get("modalita", ""), first, last + timedelta(days=1)
    begins, ends = HOURS.findall(how), UNTIL.findall(re.sub(r"DALLE", "", how, flags=re.I))
    if len(begins) == 1 and len(ends) == 1:
        a, b = ([int(x) for x in t[0]] for t in (begins, ends))
        if a[0] < 24 and a[1] < 60 and b[0] <= 24 and b[1] < 60:
            start = first.replace(hour=a[0], minute=a[1])
            end = last + timedelta(days=1) if b[0] == 24 else last.replace(hour=b[0], minute=b[1])
            if end > start:
                return int(start.timestamp()), int(end.timestamp()), True
            start, end = first, last + timedelta(days=1)
    return int(start.timestamp()), int(end.timestamp()), False


class Strikes(Collector):
    name = "strikes"
    interval = 6 * 3600
    max_data_age = 3 * 86400
    local = True
    attribution = "Ministero delle Infrastrutture e dei Trasporti, calendario degli scioperi"
    PAGES = 5

    async def collect(self) -> Batch:
        rows: list[dict[str, str]] = []
        for page in range(1, self.PAGES + 1):
            _, body, _ = await self.get(STRIKES, params={"per_page": "100", "page": str(page)})
            parser = Rows()
            parser.feed(body.decode("utf-8", "replace"))
            rows += parser.found
            if f"page={page + 1}" not in body.decode("utf-8", "replace"):
                break
            await asyncio.sleep(1)
        now = int(time.time())
        batch = self.build(rows, now)
        self.withdraw({e.uid for e in batch.events}, now)
        return batch

    def build(self, rows: list[dict[str, str]], now: int) -> Batch:
        if not rows:
            # There is always something planned: an empty table means that the page has changed.
            raise ValueError("no strike in the table")
        merged: dict[str, dict[str, Any]] = {}
        for row in rows:
            sector, region = row.get("settore", "").lower(), row.get("regione", "").lower()
            wide = region in ("italia", "") and row.get("rilevanza", "").lower() in (
                "nazionale", "generale")
            if row.get("stato", "").lower().startswith(("revoc", "annull")) or not (
                    wide or region in NEARBY):
                continue
            start, end, exact = hours(row)
            key = "|".join((row["inizio"], row["fine"], sector, region, row.get("categoria", ""),
                            row.get("modalita", "")))
            uid = hashlib.sha256(key.encode()).hexdigest()[:20]
            if uid in merged:
                merged[uid]["unions"] += f", {row.get('sindacato')}"
                continue
            merged[uid] = {
                "end": end, "start": start, "exact": exact or None, "wide": wide or None,
                "sector": SECTORS.get(sector, sector.capitalize()),
                "who": calmer(row.get("categoria", "")), "how": calmer(row.get("modalita", "")),
                "unions": row.get("sindacato", ""), "note": calmer(row.get("note", "")) or None,
                "where": None if wide else ", ".join(x for x in (
                    row.get("provincia"), row.get("regione")) if x and x != "Tutte")}
        batch = Batch(data_ts=now)
        for uid, d in merged.items():
            big = d["wide"] and d["sector"] in ("Railways", "General strike", "Several sectors")
            batch.events.append(Event(
                uid=uid, kind="strike", ts=d["start"], severity=1 if big else 0,
                title=f"Strike, {d['sector'][:1].lower()}{d['sector'][1:]}: {d['who']}",
                data={k: v for k, v in d.items() if v is not None}))
        batch.note = f"{len(rows)} planned in Italy, {len(merged)} national or near home"
        return batch

    def withdraw(self, current: set[str], now: int) -> None:
        """A strike that leaves the list before it starts was called off or changed."""
        for r in self.db.rows("SELECT uid FROM events WHERE source=? AND ts > ?",
                              (self.name, now)):
            if r["uid"] not in current:
                with self.db.conn:
                    self.db.conn.execute("DELETE FROM events WHERE source=? AND uid=?",
                                         (self.name, r["uid"]))

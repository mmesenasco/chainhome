"""The state of the Internet, from the line of the house out to the rest of Europe.

One question ties these sources together: when something does not work, is it this house, the area,
the operator, the service, or everybody?
"""

from __future__ import annotations

import asyncio
import json
import re
import statistics
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Sample, Track
from ..geo import COUNTRY_POINTS, distance_km
from .news import Towns

HOUR, DAY = 3600, 86400


def episode(state: dict[str, Any], key: str, bad: bool, now: int, **facts: Any
            ) -> dict[str, Any] | None:
    """Remembers since when something is bad. Returns the episode while it lasts, or as it ends."""
    known = state.get(key)
    if bad:
        state[key] = {"start": now} | (known or {}) | facts | {"last": now}
        return state[key]
    return state.pop(key, None)


# ---- the line of the house ----
RESOLVERS = {"Cloudflare": "1.1.1.1", "Google": "8.8.8.8", "Quad9": "9.9.9.9"}
SITES = {"Google": "www.google.com", "YouTube": "www.youtube.com", "WhatsApp": "web.whatsapp.com",
         "Facebook": "www.facebook.com", "Netflix": "www.netflix.com", "Amazon": "www.amazon.it",
         "Apple": "www.apple.com", "Microsoft": "www.microsoft.com", "RaiPlay": "www.raiplay.it"}


async def knock(host: str, wait: float = 4) -> float | None:
    """Milliseconds to open a connection, without sending anything; None if it does not open."""
    started = time.monotonic()
    try:
        async with asyncio.timeout(wait):
            _, writer = await asyncio.open_connection(host, 443)
    except (OSError, TimeoutError):
        return None
    took = (time.monotonic() - started) * 1000
    writer.close()
    return round(took, 1)


class HomeLine(Collector):
    """Every minute: do three large public resolvers answer from here? Every five: known sites."""

    name = "home_line"
    interval = 60
    max_data_age = 300
    sample_days = 60
    attribution = "Measured by this installation"

    async def collect(self) -> Batch:
        now = int(time.time())
        times = await asyncio.gather(*(knock(h) for h in RESOLVERS.values()))
        if min((t for t in times if t is not None), default=999) > 80:
            # Slow or silent: ask again, since it may be this program that was busy.
            again = await asyncio.gather(*(knock(h) for h in RESOLVERS.values()))
            times = [min((t for t in pair if t is not None), default=None)
                     for pair in zip(times, again, strict=True)]
        sites = json.loads(self.db.get_state("line.sites") or "{}")
        # When nothing answers the line is down, and the sites would say nothing about themselves.
        if any(times) and now - sites.get("ts", 0) >= 290:
            found = await asyncio.gather(*(knock(h, 6) for h in SITES.values()))
            sites = {"ts": now, "ms": dict(zip(SITES, found, strict=True))}
            self.db.set_state("line.sites", json.dumps(sites))
        state = json.loads(self.db.get_state("line.state") or "{}")
        batch = self.build(list(times), sites, state, now)
        self.db.set_state("line.state", json.dumps(state))
        return batch

    def build(self, times: list[float | None], sites: dict[str, Any], state: dict[str, Any],
              now: int) -> Batch:
        good = [t for t in times if t is not None]
        batch = Batch(data_ts=now)
        batch.samples.append(Sample("up", now, int(bool(good))))
        if good:
            batch.samples.append(Sample("ms", now, min(good)))
        history = self.db.rows("SELECT ts, value FROM samples WHERE source=? AND series='up' "
                               "AND ts > ?", (self.name, now - DAY))
        down = sum(r["value"] == 0 for r in history) + (not good)
        now_down = episode(state, "line", not good, now)
        # One missed minute can be anything; two in a row are an interruption.
        if now_down and now_down["last"] - now_down["start"] >= 50:
            length = max(1, round((now_down["last"] - now_down["start"]) / 60))
            batch.events.append(Event(
                uid=f"line-{now_down['start']}", kind="line_down", ts=now_down["start"], severity=2,
                lat=self.config.lat, lon=self.config.lon,
                title=f"The Internet line of the house was down for {length} minutes"
                if good else "The Internet line of the house is down",
                data={"until": now_down["last"], "ongoing": not good}))
        batch.snapshot = [Track("line", now, self.config.lat, self.config.lon, {
            "up": bool(good), "ms": min(good) if good else None, "answers": len(good),
            "asked": len(times), "since": now_down["start"] if not good and now_down else None,
            "down_minutes": down, "watched_minutes": len(history) + 1, "sites": sites})]
        batch.note = f"{len(good)} of {len(times)} answer" + (
            f" in {min(good):.0f} ms" if good else "") + f", {down} minutes down in 24 h"
        return batch


# ---- RIPE Atlas: small probes in houses and data centres ----
ATLAS = "https://atlas.ripe.net/api/v2"
WIDE, NEAR = 300, 60  # km
ROOTS = {1001: "k-root", 1004: "f-root"}  # pings every four minutes, run by RIPE for everybody
FRESH = 1800  # s: disconnected for less than this is happening now
LEAST = 3  # probes: fewer prove nothing


class Atlas(Collector):
    name = "atlas"
    interval = 600
    max_data_age = 3600
    attribution = "RIPE Atlas, RIPE NCC"
    PAGE = 500

    async def collect(self) -> Batch:
        c, now, probes = self.config, int(time.time()), []
        for page in range(1, 5):
            _, body, _ = await self.get(f"{ATLAS}/probes/", params={
                "radius": f"{c.lat:.2f},{c.lon:.2f}:{WIDE}", "status__in": "1,2",
                "page_size": str(self.PAGE), "page": str(page),
                "fields": "id,asn_v4,geometry,status,is_anchor"})
            doc = json.loads(body)
            probes += doc["results"]
            if not doc["next"]:
                break
        close = [p["id"] for p in probes if p["status"]["id"] == 1 and p.get("geometry")
                 and self.away(p) <= NEAR]
        pings: dict[int, list[dict[str, Any]]] = {}
        if close:
            for number in ROOTS:
                _, body, _ = await self.get(f"{ATLAS}/measurements/{number}/latest/", params={
                    "probe_ids": ",".join(map(str, close[:100]))})
                pings[number] = json.loads(body)
        state = json.loads(self.db.get_state("atlas.state") or "{}")
        batch = self.build(probes, pings, state, now)
        self.db.set_state("atlas.state", json.dumps(state))
        return batch

    def away(self, probe: dict[str, Any]) -> float:
        lon, lat = probe["geometry"]["coordinates"]
        return distance_km(self.config.lat, self.config.lon, lat, lon)

    def build(self, probes: list[dict[str, Any]], pings: dict[int, list[dict[str, Any]]],
              state: dict[str, Any], now: int) -> Batch:
        names = {number: name for name, number in self.config.operators}
        seen: dict[int, list[tuple[float, bool]]] = defaultdict(list)
        for results in pings.values():
            for r in results:
                if now - r["timestamp"] < FRESH:
                    seen[r["prb_id"]].append((r.get("avg", -1), bool(r.get("rcvd"))))
        batch = Batch(snapshot=[], data_ts=now)
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for p in probes:
            since = parse_utc(p["status"]["since"]) if p["status"].get("since") else 0
            on = p["status"]["id"] == 1
            if not p.get("geometry") or (not on and now - since > 7 * DAY):
                continue  # off for long: a probe in a drawer
            lon, lat = p["geometry"]["coordinates"]
            answers = [a for a, ok in seen[p["id"]] if ok and a > 0]
            data = {"asn": p["asn_v4"], "on": on, "since": since, "anchor": bool(p["is_anchor"]),
                    "operator": names.get(p["asn_v4"]),
                    "rtt": round(statistics.median(answers), 1) if answers else None,
                    "lost": len(seen[p["id"]]) > 0 and not answers}
            # Two decimals: enough for a map, not for a doorbell.
            batch.snapshot.append(Track(str(p["id"]), now, round(lat, 2), round(lon, 2),
                                        {k: v for k, v in data.items() if v is not None}))
            if self.away(p) <= NEAR:
                groups["area"].append(data)
            if p["asn_v4"] in names:
                groups[f"as{p['asn_v4']}"].append(data)
        for key, members in groups.items():
            gone = [m for m in members if not m["on"] and now - m["since"] < FRESH]
            batch.samples.append(Sample(f"on/{key}", now, sum(m["on"] for m in members)))
            bad = len(gone) >= LEAST and len(gone) >= 0.3 * len(members)
            lasting = episode(state, key, bad, now, gone=len(gone), of=len(members))
            if lasting:
                who = "around home" if key == "area" else f"of {names[int(key[2:])]}"
                batch.events.append(Event(
                    uid=f"atlas-{key}-{lasting['start']}", kind="network_drop", severity=2,
                    ts=lasting["start"], lat=self.config.lat, lon=self.config.lon,
                    title=f"{lasting['gone']} of {lasting['of']} probes {who} went off together",
                    data={"scope": key, "until": lasting["last"], "ongoing": bad}))
        rtt = [m["rtt"] for m in groups["area"] if m["rtt"]]
        if rtt:
            batch.samples.append(Sample("rtt/area", now, statistics.median(rtt)))
        near = groups["area"]
        batch.note = f"{len(batch.snapshot)} probes within {WIDE} km, " \
                     f"{sum(m['on'] for m in near)} of {len(near)} on within {NEAR} km"
        return batch


# ---- operators and provinces, from IODA ----
IODA = "https://api.ioda.inetintel.cc.gatech.edu/v2"
METHODS = {"bgp": (0.9, 0.6), "ping-slash24": (0.8, 0.5)}  # share of the usual: low, very low
PROVINCES = {"Turin": "Torino", "Milan": "Milano", "Genoa": "Genova", "Monza and Brianza": "Monza"}


def compare(values: list[Any], start: int, step: int) -> dict[str, Any] | None:
    """The newest value against the median of the day before; None without enough of either."""
    points = [(start + i * step, v) for i, v in enumerate(values)
              if isinstance(v, (int, float))]
    if len(points) < 12:
        return None
    last = points[-1][0]
    usual = statistics.median([v for t, v in points if t < last - HOUR] or [0])
    if usual < 5:
        return None
    # The better of the last two: one odd reading is not a drop.
    return {"ts": last, "share": round(max(v for _, v in points[-2:]) / usual, 3)}


class Networks(Collector):
    name = "networks"
    interval = 1200
    max_data_age = 2 * HOUR
    sample_days = 60
    local = True
    attribution = "IODA, Georgia Institute of Technology"

    async def collect(self) -> Batch:
        c, now = self.config, int(time.time())
        _, body, _ = await self.get(f"{IODA}/entities/query", params={
            "entityType": "region", "relatedTo": "country/IT"})
        towns, wanted = Towns.bundled(c.lat, c.lon), []
        for r in json.loads(body)["data"]:
            name = PROVINCES.get(r["name"], r["name"])
            town = towns.find(name)
            if town and town[0] == name and distance_km(c.lat, c.lon, *town[1:]) <= 80:
                wanted.append(("region", r["code"], name, town[1:]))
        wanted += [("asn", str(n), name, None) for name, n in c.operators]
        found, problems = [], 0
        for kind, code, name, at in wanted:
            try:
                _, body, _ = await self.get(f"{IODA}/signals/raw/{kind}/{code}", params={
                    "from": str(now - DAY), "until": str(now)})
                found.append((kind, code, name, at, json.loads(body)["data"]))
            except Exception:  # one entity must not hide the others
                problems += 1
        if not found:
            raise RuntimeError("IODA gives no signal")
        state = json.loads(self.db.get_state("networks.state") or "{}")
        batch = self.build(found, state, now)
        self.db.set_state("networks.state", json.dumps(state))
        if problems:
            batch.note += f"; PARTIAL {problems} without an answer"
        return batch

    def build(self, found: list[tuple], state: dict[str, Any], now: int) -> Batch:
        batch = Batch(snapshot=[])
        for kind, code, name, at, data in found:
            methods = {}
            for s in (s for group in data for s in group):
                limits = METHODS.get(s["datasource"])
                got = limits and compare(s["values"], s["from"], s["step"])
                if got and now - got["ts"] < 2 * HOUR:
                    level = (got["share"] < limits[0]) + (got["share"] < limits[1])
                    methods[s["datasource"]] = got | {"level": level}
                    batch.samples.append(Sample(f"{s['datasource']}/{kind}{code}", got["ts"],
                                                got["share"]))
            if not methods:
                continue
            key, level = f"{kind}{code}", max(m["level"] for m in methods.values())
            lasting = episode(state, key, level > 0, now, level=level)
            place = at or (self.config.lat, self.config.lon)
            batch.snapshot.append(Track(key, max(m["ts"] for m in methods.values()), *place, {
                "scope": kind, "name": name, "level": level, "methods": methods,
                "placed": bool(at), "since": lasting["start"] if level and lasting else None}))
            if lasting:
                batch.events.append(Event(
                    uid=f"net-{key}-{lasting['start']}", kind="network_drop", ts=lasting["start"],
                    severity=max(1, lasting["level"]), lat=place[0], lon=place[1],
                    title=f"Fewer networks answer: {name}",
                    data={"scope": key, "until": lasting["last"], "ongoing": level > 0}))
        if not batch.snapshot:
            raise ValueError("no recent signal")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        low = [t.data["name"] for t in batch.snapshot if t.data["level"]]
        batch.note = f"{len(batch.snapshot)} operators and provinces, low: {', '.join(low) or '-'}"
        return batch


# ---- traffic of the public exchanges ----
EXCHANGES = {  # addresses that the exchanges themselves publish through the IXP database
    "MINAP": ("Milano", 45.464, 9.19,
              "https://manager.minap.it/grapher/infrastructure?id=1&type=log&period=day"),
    "Namex": ("Roma", 41.892, 12.511,
              "https://my.namex.it/grapher/ixp?id=1&type=log&period=day"),
}


class Exchanges(Collector):
    name = "exchanges"
    interval = 900
    max_data_age = 2 * HOUR
    local = True
    attribution = "MINAP, Milano; Namex, Roma"

    async def collect(self) -> Batch:
        logs, problems = {}, []
        for name, (*_, url) in EXCHANGES.items():
            try:
                _, body, _ = await self.get(url)
                logs[name] = json.loads(body)
            except Exception as exc:
                problems.append(f"{name}: {type(exc).__name__}")
        if not logs:
            raise RuntimeError("; ".join(problems))
        batch = self.build(logs, int(time.time()))
        if problems:
            batch.note += "; PARTIAL " + "; ".join(problems)
        return batch

    def build(self, logs: dict[str, list[list[float]]], now: int) -> Batch:
        batch = Batch(snapshot=[])
        for name, rows in logs.items():
            city, lat, lon, _ = EXCHANGES[name]
            points = [(int(r[0]), r[1]) for r in rows if len(r) >= 3 and r[1] > 0]
            if len(points) < 30:
                continue
            ts, bits = points[-1]
            # The oldest hour of the log is this same hour of yesterday.
            before = [v for t, v in points if abs(t - (ts - DAY)) <= HOUR]
            hour = [v for t, v in points if ts - HOUR - 300 <= t < ts - 300]
            usual = statistics.median(before) if before else None
            peak = max(v for _, v in points)
            low = bool(usual and hour and bits < 0.5 * usual
                       and bits < 0.6 * statistics.median(hour))
            batch.snapshot.append(Track(name, ts, lat, lon, {
                "name": name, "city": city, "gbps": round(bits / 1e9, 1), "low": low,
                "peak": round(peak / 1e9, 1), "yesterday": usual and round(usual / 1e9, 1)}))
            batch.samples.append(Sample(f"gbps/{name}", ts, round(bits / 1e9, 2)))
            if low:
                batch.events.append(Event(
                    uid=f"ix-{name}-{ts // DAY}", kind="network_drop", ts=ts, severity=2, lat=lat,
                    lon=lon, title=f"Traffic of the exchange in {city} fell by half",
                    data={"scope": name, "gbps": round(bits / 1e9, 1)}))
        if not batch.snapshot:
            raise ValueError("no traffic in the logs")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = ", ".join(f"{t.data['city']} {t.data['gbps']:.0f} Gb/s"
                               for t in batch.snapshot)
        return batch


# ---- what the services say of themselves ----
PAGES = {  # Statuspage sites, all with the same address below
    "Cloudflare": "www.cloudflarestatus.com", "ChatGPT": "status.openai.com",
    "Claude": "status.claude.com", "GitHub": "www.githubstatus.com",
    "Discord": "discordstatus.com", "Dropbox": "status.dropbox.com", "Zoom": "www.zoomstatus.com",
    "Akamai": "www.akamaistatus.com", "DigitalOcean": "status.digitalocean.com",
    "Tailscale": "status.tailscale.com",
}
GOOGLE = {"Google": "https://www.google.com/appsstatus/dashboard/incidents.json",
          "Google Cloud": "https://status.cloud.google.com/incidents.json"}
APPLE = "https://www.apple.com/support/systemstatus/data/system_status_en_US.js"
SLACK = "https://slack-status.com/api/v2.0.0/current"
AWS = "https://health.aws.amazon.com/public/currentevents"
AZURE = "https://azurestatuscdn.azureedge.net/en-us/status/feed/"
INDICATOR = {"none": 0, "minor": 1, "major": 2, "critical": 3}
IMPACT = {"SERVICE_OUTAGE": 3, "SERVICE_DISRUPTION": 2}


def read_page(doc: dict[str, Any]) -> tuple[int, str]:
    status = doc["status"]
    level = INDICATOR.get(status.get("indicator") or "none", 0)
    return level, status.get("description", "") if level else ""


def read_google(doc: list[dict[str, Any]]) -> tuple[int, str]:
    worst = (0, "")
    for i in doc:
        if not i.get("end"):
            level = IMPACT.get(i.get("status_impact", ""), 1)
            names = ", ".join(p["title"] for p in i.get("affected_products", [])[:3])
            worst = max(worst, (level, names or i.get("service_name", "")))
    return worst


def read_apple(doc: dict[str, Any]) -> tuple[int, str]:
    open_ = [(s["serviceName"], e) for s in doc["services"] for e in s["events"]
             if e.get("eventStatus") not in ("resolved", "completed")]
    outage = any(e.get("statusType") == "Outage" for _, e in open_)
    return (2 if outage else 1 if open_ else 0), ", ".join(sorted({n for n, _ in open_})[:3])


def read_slack(doc: dict[str, Any]) -> tuple[int, str]:
    open_ = doc.get("active_incidents") or []
    outage = any(i.get("type") == "outage" for i in open_)
    return (2 if outage else 1 if open_ else 0), open_[0].get("title", "") if open_ else ""


def read_aws(doc: list[dict[str, Any]]) -> tuple[int, str]:
    worst = (0, "")
    for e in doc:
        europe = "-eu-" in f"-{e.get('service', '')}-" or e.get("region_name") in ("", "Global")
        if europe and not e.get("end_time") and e.get("status") in ("1", "2", "3"):
            worst = max(worst, (int(e["status"]), f"{e['service_name']}, {e['region_name']}"))
    return worst


def read_azure(body: bytes) -> tuple[int, str]:
    if b"<!ENTITY" in body or b"<!DOCTYPE" in body:
        raise ValueError("unexpected feed")
    items = ET.fromstring(body).findall(".//item")  # noqa: S314 - no entities
    return (2, items[0].findtext("title") or "") if items else (0, "")


class Services(Collector):
    name = "services"
    interval = 900
    max_data_age = HOUR
    attribution = "Status pages of the services themselves"

    async def _one(self, name: str) -> tuple[int, str]:
        if name in PAGES:
            _, body, _ = await self.get(f"https://{PAGES[name]}/api/v2/status.json")
            return read_page(json.loads(body))
        if name in GOOGLE:
            _, body, _ = await self.get(GOOGLE[name])
            return read_google(json.loads(body))
        if name == "Azure":
            _, body, _ = await self.get(AZURE)
            return read_azure(body)
        if name == "Amazon AWS":
            _, body, _ = await self.get(AWS)
            return read_aws(json.loads(body.decode("utf-16")))
        url, read = {"Apple": (APPLE, read_apple), "Slack": (SLACK, read_slack)}[name]
        _, body, _ = await self.get(url)
        return read(json.loads(body))

    async def collect(self) -> Batch:
        names = [*GOOGLE, "Apple", *PAGES, "Slack", "Amazon AWS", "Azure"]
        answers = await asyncio.gather(*(self._one(n) for n in names), return_exceptions=True)
        state = json.loads(self.db.get_state("services.state") or "{}")
        good = {n: a for n, a in zip(names, answers, strict=True) if isinstance(a, tuple)}
        if not good:
            raise RuntimeError("no status page answers")
        batch = self.build(good, state, int(time.time()))
        self.db.set_state("services.state", json.dumps(state))
        if len(good) < len(names):
            batch.note += "; PARTIAL " + ", ".join(n for n in names if n not in good)
        return batch

    def build(self, answers: dict[str, tuple[int, str]], state: dict[str, Any], now: int) -> Batch:
        c, batch = self.config, Batch(snapshot=[], data_ts=now)
        for name, (level, text) in answers.items():
            text = " ".join(str(text).split())[:160]
            lasting = episode(state, name, level > 0, now, level=level, text=text)
            batch.samples.append(Sample(f"level/{name}", now, level))
            batch.snapshot.append(Track(name, now, c.lat, c.lon, {
                "name": name, "level": level, "text": text, "placed": False,
                "since": lasting["start"] if level and lasting else None}))
            if lasting and lasting["level"] >= 2:
                batch.events.append(Event(
                    uid=f"service-{name}-{lasting['start']}", kind="service_down",
                    ts=lasting["start"], severity=lasting["level"] - 1,
                    title=f"{name} reports a fault: {lasting['text']}",
                    data={"service": name, "until": lasting["last"], "ongoing": level > 0}))
        low = [n for n, (level, _) in answers.items() if level]
        batch.note = f"{len(answers)} services, with a fault: {', '.join(low) or '-'}"
        return batch


# ---- applications blocked in a country ----
OONI = "https://api.ooni.io/api/v1/aggregation"
APPS = {"whatsapp": "WhatsApp", "telegram": "Telegram", "signal": "Signal",
        "facebook_messenger": "Messenger", "tor": "Tor"}


class Blocked(Collector):
    name = "blocked"
    interval = 6 * HOUR
    max_data_age = 2 * DAY
    attribution = "OONI, CC BY-NC-SA 4.0"
    ENOUGH, SHARE = 20, 0.5  # measurements, and part of them that must fail

    async def collect(self) -> Batch:
        now = int(time.time())
        day = [datetime.fromtimestamp(now + d * DAY, UTC).date().isoformat() for d in (-3, 1)]
        found = {}
        for test in APPS:
            _, body, _ = await self.get(OONI, params={
                "test_name": test, "since": day[0], "until": day[1], "axis_x": "probe_cc"})
            found[test] = json.loads(body)["result"]
        return self.build(found, now)

    def build(self, found: dict[str, list[dict[str, Any]]], now: int) -> Batch:
        blocked: dict[str, list[str]] = defaultdict(list)
        tested = set()
        for test, rows in found.items():
            for r in rows:
                code, total = r["probe_cc"], r["measurement_count"]
                if code not in COUNTRY_POINTS or total < self.ENOUGH:
                    continue
                tested.add(code)
                if r["anomaly_count"] + r["confirmed_count"] >= self.SHARE * total:
                    blocked[code].append(APPS[test])
        batch = Batch(data_ts=now, snapshot=[
            Track(code, now, *COUNTRY_POINTS[code], {"country": code, "apps": apps})
            for code, apps in blocked.items()])
        batch.samples = [Sample(f"blocked/{c}", now, len(blocked.get(c, []))) for c in tested]
        batch.note = f"{len(tested)} countries tested, blocks in {', '.join(blocked) or 'none'}"
        return batch


# ---- warnings of the Italian national agency ----
CSIRT = "https://www.acn.gov.it/portale/feedrss/-/journal/rss/20119/723192"
HOUSE = re.compile(
    r"windows|android|iphone|\bios\b|\bapple\b|chrome|firefox|\bedge\b|safari|whatsapp|telegram|"
    r"\boffice\b|outlook|gmail|acrobat|fritz|tp-link|d-link|netgear|asus|linksys|zyxel|mikrotik|"
    r"ubiquiti|synology|qnap|\bhp\b|telecamer|router|home assistant|plex|smishing|phishing|truff|"
    r"campagna|\binps\b|\bspid\b|poste|agenzia delle entrate|pagopa", re.I)


LAB = re.compile(  # what runs on a server at home
    r"open ?ssh|docker|portainer|grafana|nextcloud|samba|\bsmb\b|postgre|mariadb|mysql|mongodb|"
    r"redis|proxmox|debian|ubuntu|\blinux\b|nginx|traefik|apache|asterisk|freepbx|truenas|"
    r"tailscale|wireguard|openvpn|strongswan|raspberry|kubernetes|\bk3s\b|git(?:ea|lab)|node\.js|\bphp\b|"
    r"python|wordpress|jellyfin|vmware|crowdsec|influxdb|prometheus|mosquitto|openwrt|keycloak|authentik|"
    r"wireshark|libreoffice|rust\b|curl\b|openssl|sudo\b|systemd", re.I)


def group_of(title: str) -> str:
    return "house" if HOUSE.search(title) else "lab" if LAB.search(title) else "firms"


class Cyber(Collector):
    name = "cyber"
    interval = HOUR
    max_data_age = 7 * DAY  # few on holidays
    local = True
    attribution = "CSIRT Italia, Agenzia per la Cybersicurezza Nazionale"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(CSIRT)
        return self.build(body, int(time.time()))

    def build(self, body: bytes, now: int) -> Batch:
        if b"<!ENTITY" in body or b"<!DOCTYPE" in body:
            raise ValueError("unexpected feed")
        batch = Batch()
        for item in ET.fromstring(body).iter("item"):  # noqa: S314 - no entities
            title, url = " ".join((item.findtext("title") or "").split()), item.findtext("link")
            ts = int(parsedate_to_datetime(item.findtext("pubDate") or "").timestamp())
            if not title or not (url or "").startswith("https://www.acn.gov.it/") \
                    or now - ts > 14 * DAY:
                continue
            words = f"{title} {item.findtext('description') or ''}"
            used = bool(re.search(r"sfruttamento attivo|attivamente sfruttat|in the wild", words))
            batch.events.append(Event(
                uid=url.rsplit("/", 1)[1][:120], kind="cyber_alert", ts=ts, severity=int(used),
                title=title[:240], data={"url": url, "house": bool(HOUSE.search(title)),
                                         "group": group_of(title), "exploited": used}))
        if not batch.events:
            raise ValueError("no warning in the feed")
        batch.data_ts = max(e.ts for e in batch.events)
        batch.note = f"{len(batch.events)} warnings in two weeks, " \
                     f"{sum(e.data['house'] for e in batch.events)} about things found at home"
        return batch

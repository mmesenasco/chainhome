"""What is going on: single signals joined into situations.

A source says one thing: a flash, a late train, a hot spot. Here the signals about the same fact are
put together, and each situation gets
- a gravity, 0 to 4, as events have;
- a certainty, from the proofs for it and against it;
- what it means for the house, 0 to 3.
Every proof is kept and shown, so that a person can disagree. A silent source is never a proof that
nothing is happening: it is listed as blind.

The rules only read the database. The words are chosen by the page, in the language of the reader.
"""

from __future__ import annotations

import json
import math
import re
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import normal
from .config import Config
from .db import Database
from .geo import distance_km
from .smoke import reaches_home

HOUR, DAY = 3600, 86400
ROME = ZoneInfo("Europe/Rome")
STATES, MEASURES, HINTS, CONTEXT, AGAINST = 3, 2, 1, 0, -1
POSSIBLE, LIKELY, CERTAIN = 0, 1, 2
# Two sources that repeat each other are one witness.
FAMILY = {"emsc": "ingv", "networks": "ioda", "adsb_area": "adsb", "adsb_military": "adsb",
          "air_piedmont": "air_stations", "air_measured": "air_stations"}
# Without its first source a situation cannot be seen to end: it stays open, but not for ever.
EYES = {"quake": ("ingv", "emsc"), "storm": ("lightning",), "flood": ("arpa_rivers",),
        "fire": ("fires", "fires_now", "local_news"), "power": ("power_cuts",),
        "line": ("home_line",),
        "network": ("networks", "atlas"), "trains": ("trains", "rail"), "road": ("roads",),
        "air": ("air_piedmont", "air_measured"), "warning": ("dpc_bulletin",), "grid": ("grid",),
        "gnss": ("adsb_area",), "space": ("noaa_scales",), "tension": ("adsb_military",),
        "aircraft": ("adsb_area",), "disaster": ("emergencies",)}
BLIND_HOLD = 6 * HOUR


@dataclass(frozen=True)
class Proof:
    """One reason to believe a situation, or to doubt it. The page has the words for each code."""

    source: str
    code: str
    weight: int  # 3 states the fact, 2 measures a sign of it, 1 hints, 0 explains, -1 against
    ts: int
    facts: dict[str, Any] = field(default_factory=dict)


@dataclass
class Case:
    """A situation as the rules see it now."""

    kind: str
    key: str
    level: int
    house: int
    start: int
    seen: int
    lat: float
    lon: float
    proofs: list[Proof]
    facts: dict[str, Any] = field(default_factory=dict)
    quiet: int = 2 * HOUR  # without signals for this long it is over
    join_km: float = 0.0  # a signal this close belongs to the same situation
    was: str = ""  # the key it had before it was understood


def certainty(proofs: Iterable[Proof]) -> int | None:
    """None when what speaks against weighs as much as what speaks for."""
    best: dict[str, int] = {}
    doubts: dict[str, int] = {}
    for p in proofs:
        # Each paper is a witness of its own.
        who = FAMILY.get(p.source, p.source) + str(p.facts.get("paper", ""))
        if p.weight > 0:
            best[who] = max(best.get(who, 0), p.weight)
        elif p.weight < 0:
            doubts[who] = max(doubts.get(who, 0), -p.weight)
    score = sum(best.values()) - sum(doubts.values())
    return None if score <= 0 else CERTAIN if score >= 3 else LIKELY if score == 2 else POSSIBLE


def exceeded(value: float, thresholds: list[float | None]) -> int | None:
    """How many alert levels are reached, 0 to 3; None when there is nothing to compare with."""
    if not any(t is not None for t in thresholds):
        return None
    return max((i for i, t in enumerate(thresholds, 1) if t is not None and value >= t), default=0)


def shaking(magnitude: float, km: float, depth: float | None) -> float:
    """Expected macroseismic intensity, after Musson (2005): a rough idea, not a measure."""
    reach = max(math.hypot(km, depth if depth is not None else 10), 3)
    return 3.31 + 1.28 * magnitude - 1.22 * math.log(reach)


def _moment(value: Any) -> int:
    """Some sources give the day of the end in words: that is no moment."""
    return value if isinstance(value, int) else 0


def bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    a, b, d = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    return math.degrees(math.atan2(
        math.sin(d) * math.cos(b),
        math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d))) % 360


class View:
    """What the rules can look at, at one moment. Nothing later than that moment is seen."""

    def __init__(self, db: Database, config: Config, now: int) -> None:
        self.db, self.config, self.now = db, config, now
        self.lat, self.lon = config.lat, config.lon
        self.by_kind: dict[str, list[dict[str, Any]]] = {}
        for r in db.rows("SELECT * FROM events WHERE ts BETWEEN ? AND ? AND private=0 AND kind NOT "
                         "IN ('news_violence', 'aircraft_nearby', 'cyber_alert')",
                         (now - 2 * DAY, now + DAY)):
            e = dict(r) | {"data": json.loads(r["data"])}
            e["km"] = None if r["lat"] is None else self.away(r["lat"], r["lon"])
            self.by_kind.setdefault(r["kind"], []).append(e)
        self.kept: dict[str, list[dict[str, Any]]] = {}

    def away(self, lat: float, lon: float) -> float:
        return distance_km(self.lat, self.lon, lat, lon)

    def events(self, kind: str, age: float, km: float = math.inf) -> list[dict[str, Any]]:
        """Events of a kind that began or were still going on within the last seconds."""
        return [e for e in self.by_kind.get(kind, ())
                if e["ts"] <= self.now and (km == math.inf or (e["km"] or 0) <= km)
                and max(e["ts"], _moment(e["data"].get("until"))) > self.now - age]

    def present(self, source: str, age: float) -> list[dict[str, Any]]:
        """The picture of now given by a source, if it is recent."""
        if source not in self.kept:
            self.kept[source] = [
                json.loads(r["data"]) | {"entity": r["entity"], "ts": r["ts"], "lat": r["lat"],
                                         "lon": r["lon"], "km": self.away(r["lat"], r["lon"])}
                for r in self.db.rows("SELECT * FROM snapshot WHERE source=?", (source,))]
        return [x for x in self.kept[source] if self.now - age < x["ts"] <= self.now + 60]

    def series(self, source: str, series: str, age: float) -> list[tuple[int, float]]:
        return [(r["ts"], r["value"]) for r in self.db.rows(
            "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts BETWEEN ? AND ? "
            "ORDER BY ts", (source, series, self.now - int(age), self.now))]

    def ahead(self, place: str, key: str, hours: int) -> float:
        """The forecast for one place: rain adds up, of gusts and showers the strongest counts."""
        for x in self.present("rain_forecast", 12 * HOUR):
            if x["entity"] == place:
                values = [h.get(key) or 0 for h in x["hours"]
                          if self.now < h["ts"] <= self.now + hours * HOUR]
                return round(sum(values) if key == "mm" else max(values, default=0), 1)
        return 0.0

    def stories(self, topics: tuple[str, ...], age: float, km: float,
                near: tuple[float, float] | None = None) -> list[dict[str, Any]]:
        """Headlines that name a town within reach of a point, or of home."""
        lat, lon = near or (self.lat, self.lon)
        return [x for x in self.present("local_news", age) if x["topic"] in topics
                and x.get("town") and distance_km(lat, lon, x["lat"], x["lon"]) <= km]

    def alert(self) -> dict[str, Any] | None:
        """The Civil Protection warning of today for the zone nearest to home."""
        today = datetime.fromtimestamp(self.now, ROME).date().isoformat()
        rows = self.db.rows("SELECT series, MAX(ts) AS ts, value FROM samples WHERE source="
                            "'dpc_bulletin' AND ts BETWEEN ? AND ? GROUP BY series",
                            (self.now - 2 * DAY, self.now))
        zones = []
        for r in rows:
            day, _, rest = r["series"].partition("/")
            name, _, at = rest.rpartition("@")
            issued = datetime.fromtimestamp(r["ts"], ROME).date().toordinal() + (day == "tomorrow")
            if datetime.fromordinal(issued).date().isoformat() == today:
                lat, lon = map(float, at.split(","))
                zones.append((self.away(lat, lon), -r["ts"], name, int(r["value"]), lat, lon))
        if not zones or min(zones)[0] > 45:
            return None
        _, issued, name, level, lat, lon = min(zones)
        risks = next((e["data"]["risks"] for e in self.by_kind.get("weather_alert", ())
                      if e["data"]["valid"] == today and e["data"]["zone"] == name), {})
        return {"zone": name, "level": level, "risks": risks, "ts": -issued,
                "lat": lat, "lon": lon}

    def smoke(self, lat: float, lon: float) -> bool:
        """Would the wind carry smoke from there to the house in the next hours?"""
        if (sure := reaches_home(self.db, self.config, lat, lon, self.now)) is not None:
            return sure
        for x in self.present("wind", 12 * HOUR):
            hour = min(x["hours"], key=lambda h: abs(h["ts"] - self.now), default=None)
            if hour and hour["kmh"] >= 4:
                to = (hour["from"] + 180) % 360
                off = abs((bearing(lat, lon, self.lat, self.lon) - to + 180) % 360 - 180)
                return off <= 35
        return False


# ---- the rules: each one looks for one kind of situation ----
def quakes(v: View) -> list[Case]:
    out: list[Case] = []
    found = sorted(v.events("earthquake", DAY), key=lambda e: (e["source"] != "ingv", e["ts"]))
    for e in found:
        twin = next((c for c in out if abs(c.start - e["ts"]) < 90
                     and distance_km(c.lat, c.lon, e["lat"], e["lon"]) < 60), None)
        m, km = e["data"]["magnitude"], e["km"]
        proof = Proof(e["source"], "quake", STATES, e["ts"], {"magnitude": m, "km": round(km)})
        if twin:
            twin.proofs.append(proof)
            continue
        felt = shaking(m, km, e["data"].get("depth_km"))
        if felt < 2.5 and m < (4 if e["source"] == "ingv" else 5.5):
            continue
        level = (felt >= 2.5) + (felt >= 4.5) + (felt >= 5.5) + (felt >= 7)
        far = 3 if m >= 6 else 2 if m >= 5 else 1
        case = Case("quake", e["uid"], max(level, far), min(level, 3), e["ts"], e["ts"],
                    e["lat"], e["lon"], [proof],
                    {"magnitude": m, "km": round(km), "where": e["title"].split(" ", 2)[-1],
                     "felt": round(felt, 1), "depth": e["data"].get("depth_km")},
                    quiet=12 * HOUR if level else 6 * HOUR)
        out.append(case)
    for s in v.events("ground_shake", 6 * HOUR):
        # The waves take up to a minute for the distances at which people feel them.
        same = next((c for c in out if -10 <= s["ts"] - c.start <= 120), None)
        shake = Proof("seismograph", "shake", MEASURES, s["ts"], {"severity": s["severity"]})
        if same:
            same.proofs.append(shake)
            same.was = f"shake-{s['ts']}"  # the same one, before the agencies told it
        elif s["severity"] >= 1 and v.now - s["ts"] < HOUR:
            doubt = [Proof("ingv", "no_quake", AGAINST, v.now)] if v.now - s["ts"] > 1500 else []
            out.append(Case("quake", f"shake-{s['ts']}", s["severity"], min(s["severity"], 3),
                            s["ts"], s["ts"], s["lat"], s["lon"], [shake, *doubt],
                            {"magnitude": None, "km": round(s["km"])}, quiet=HOUR))
    return out


def storms(v: View) -> list[Case]:
    proofs: list[Proof] = []
    level = house = 0
    flashes = [(r["ts"], r["total"], km) for r in v.db.rows(
        "SELECT ts, cell, total FROM cells WHERE source='lightning' AND ts BETWEEN ? AND ?",
        (v.now - HOUR, v.now)) if (km := v.away(*map(float, r["cell"].split(",")))) <= 40]
    if flashes:
        close = min(f[2] for f in flashes)
        proofs.append(Proof("lightning", "lightning", STATES, max(f[0] for f in flashes),
                            {"km": round(close), "many": sum(f[1] for f in flashes)}))
        level, house = (2, 2) if close <= 10 else (1, 1)
    for e in sorted(v.events("heavy_rain", 6 * HOUR, 40), key=lambda e: -e["severity"])[:3]:
        proofs.append(Proof(e["source"], "heavy_rain", STATES, e["ts"], {
            "name": e["data"]["name"], "mm": e["data"]["mm"], "km": round(e["km"])}))
        level = max(level, e["severity"])
        house = max(house, min(e["severity"], 2) if e["km"] <= 15 else 1)
    for e in sorted(v.events("strong_wind", 2 * HOUR, 60), key=lambda e: -e["severity"])[:2]:
        proofs.append(Proof(e["source"], "strong_wind", STATES, e["ts"], {
            "title": e["title"], "km": round(e["km"])}))
        level = max(level, e["severity"])
        house = max(house, 1 if e["km"] <= 40 else 0)
    for e in sorted(v.events("storm_coming", 1800), key=lambda e: e["data"]["due"])[:1]:
        proofs.append(Proof("storm_cells", "coming", MEASURES, e["ts"], {
            k: e["data"][k] for k in ("due", "km", "kmh", "to")}))
        level, house = max(level, 1), max(house, 1)
    if not proofs:
        return []
    start = min([p.ts for p in proofs] + [e["ts"] for e in v.events("lightning", HOUR)])
    seen = max(p.ts for p in proofs)
    for ring, floor in (("10km", 45), ("50km", 50)):
        got = [x for _, x in v.series("arpa_radar", f"max_dbz/{ring}", 1200)]
        if got and max(got) >= floor:
            proofs.append(Proof("arpa_radar", "radar", MEASURES, v.now,
                                {"ring": ring, "hail": max(got) >= 55}))
            if ring == "10km" and max(got) >= 55:
                level, house = max(level, 2), 2
            break
    if (a := v.alert()) and a["level"]:
        proofs.append(Proof("dpc_bulletin", "alert", HINTS, a["ts"], {"level": a["level"]}))
    if (most := v.ahead("home", "most", 3)) >= 5:
        proofs.append(Proof("rain_forecast", "rain_expected", HINTS, v.now, {"mm": most}))
    told = [x for x in v.stories(("weather",), 6 * HOUR, 25) if not SMOG.search(x["title"])]
    proofs += [paper(x) for x in told[:2]]
    wettest = max((p.facts for p in proofs if p.code == "heavy_rain"), key=lambda f: f["mm"],
                  default={})
    return [Case("storm", "home", max(level, 1), house, start, seen, v.lat, v.lon, proofs,
                 {"flash_km": round(min(f[2] for f in flashes)) if flashes else None,
                  "mm": wettest.get("mm"), "name": wettest.get("name"),
                  "due": next((p.facts["due"] for p in proofs if p.code == "coming"), None)},
                 quiet=5400)]


SMOG = re.compile(r"polveri|smog|\bpm ?(?:10|2[.,]5)\b|qualità dell.aria", re.I)


def paper(x: dict[str, Any], weight: int = HINTS) -> Proof:
    return Proof("local_news", "story", weight, x["ts"], {
        "title": x["title"], "paper": x["paper"], "url": x["url"], "town": x.get("town")})


def gauges(v: View, km: float) -> list[dict[str, Any]]:
    """River gauges with official thresholds: where they are now and an hour ago."""
    out = []
    for p in v.db.rows("SELECT * FROM places WHERE series LIKE 'level_m/%'"):
        data = json.loads(p["data"])
        away = v.away(p["lat"], p["lon"])
        limits = data.get("thresholds") or []
        if away > km or not any(t is not None for t in limits):
            continue
        values = v.series(p["source"], p["series"], 4 * HOUR)
        if not values or v.now - values[-1][0] > 3 * HOUR:
            continue
        ts, value = values[-1]
        before = [x for t, x in values if 3000 <= ts - t <= 5400]
        out.append({"source": p["source"], "name": p["name"], "lat": p["lat"], "lon": p["lon"],
                    "river": data.get("river") or "", "km": away, "ts": ts, "value": value,
                    "limits": limits, "over": exceeded(value, limits),
                    "change": round(value - before[-1], 2) if before else None})
    return out


def floods(v: View) -> list[Case]:
    rivers: dict[str, list[dict[str, Any]]] = {}
    rain = sorted(v.events("heavy_rain", 12 * HOUR, 60), key=lambda e: -e["severity"])
    for g in gauges(v, 60):
        first = next(t for t in g["limits"] if t is not None)
        g["climbing"] = bool(rain and (g["change"] or 0) >= 0.4 and g["value"] > first - 1)
        if g["over"] or g["climbing"]:
            rivers.setdefault((g["river"] or g["name"]).title(), []).append(g)
    zones = json.loads(v.db.get_state("flood") or "{}").get("home", 0)
    out = []
    for river, found in rivers.items():
        found.sort(key=lambda g: (-g["over"], g["km"]))
        top, level = found[0], max(found[0]["over"], 1)
        proofs = [Proof(g["source"], "over" if g["over"] else "climbing",
                        STATES if g["over"] else HINTS, g["ts"],
                        {"name": g["name"], "metres": g["value"], "over": g["over"],
                         "change": g["change"]}) for g in found[:4]]
        proofs += [Proof(e["source"], "heavy_rain", MEASURES, e["ts"], {
            "name": e["data"]["name"], "mm": e["data"]["mm"], "km": round(e["km"])})
            for e in rain[:2]]
        if (a := v.alert()) and a["risks"].get("hydraulic"):
            proofs.append(Proof("dpc_bulletin", "alert", HINTS, a["ts"],
                                {"level": a["risks"]["hydraulic"]}))
        for e in v.events("water_seen", 2 * DAY, 60)[-1:]:
            proofs.append(Proof("flood_seen", "water_seen", STATES, e["ts"], {
                "km2": e["data"]["km2"], "towns": ", ".join(e["data"]["towns"][:3])}))
        basin = next((b for b in ("Scrivia", "Curone", "Orba") if b in river), None)
        if basin and (mm := v.ahead(basin, "mm", 12)) >= 15:
            proofs.append(Proof("rain_forecast", "rain_upstream", HINTS, v.now, {"mm": mm}))
        if (top["change"] or 0) <= -0.1:
            proofs.append(Proof(f"{top['source']}/trend", "falling", AGAINST, top["ts"],
                                {"change": top["change"]}))
        # The map of the flood zones says whether that water can come to the door.
        house = min(level, zones + 1) if top["km"] <= 25 and zones else 1 if top["km"] <= 25 else 0
        out.append(Case("flood", river, level, house, min(g["ts"] for g in found), top["ts"],
                        top["lat"], top["lon"], proofs,
                        {"river": river, "name": top["name"], "over": top["over"],
                         "metres": top["value"], "change": top["change"]}, quiet=3 * HOUR))
    # Water still out of its bed, where no gauge is over its threshold any more, or none stands.
    for e in v.events("water_seen", 2 * DAY, 60)[-1:] if not out else []:
        facts = {"km2": e["data"]["km2"], "towns": ", ".join(e["data"]["towns"][:3])}
        out.append(Case("flood", "seen", 2, 1 if e["km"] <= 15 else 0, e["ts"], e["ts"], e["lat"],
                        e["lon"], [Proof("flood_seen", "water_seen", STATES, e["ts"], facts)],
                        {"seen": True, "km": round(e["km"]), **facts}, quiet=2 * DAY))
    return out


def plants(lat: float, lon: float, km: float) -> list[str]:
    """Dangerous plants of which the exact place is known, near a point."""
    path = Path(__file__).parent / "static" / "seveso.json"
    if not (kept := getattr(plants, "kept", None)):
        kept = plants.kept = [  # type: ignore[attr-defined]
            (f["geometry"]["coordinates"], f["properties"]["name"])
            for f in json.loads(path.read_bytes())["features"] if f["properties"].get("exact")]
    return [name for (x, y), name in kept if distance_km(lat, lon, y, x) <= km]


def live(e: dict[str, Any]) -> Proof:
    """A fire followed every ten minutes."""
    d = e["data"]
    return Proof("fires_now", "burning", MEASURES, e["ts"], {
        "mw": d["now"], "km": round(e["km"]), "minutes": (e["ts"] - d["first"]) // 60})


def fires(v: View) -> list[Case]:
    out = []
    # A place burning in the news and one seen from space are one fire if close in space and time.
    stories = v.stories(("fire",), 1.5 * DAY, 60)
    heat = v.events("heat", DAY, 60)
    passing = [e for e in heat if e["source"] == "fires"]
    always = [e for e in heat if e["source"] == "fires_now"]  # the satellite that stands still
    for e in passing + always:
        mw, at = e["data"]["mw"], (e["lat"], e["lon"])
        if e in passing:
            proofs = [Proof("fires", "heat", MEASURES, e["ts"], {"mw": mw, "km": round(e["km"])})]
            for x in [x for x in always if distance_km(*at, x["lat"], x["lon"]) <= 4]:
                proofs.append(live(x))
                mw = max(mw, x["data"]["mw"])
                always.remove(x)
        elif e not in always:
            continue
        else:
            proofs = [live(e)]
        told = [x for x in stories if distance_km(*at, x["lat"], x["lon"]) <= 10]
        stories = [x for x in stories if x not in told]
        proofs += [paper(x, MEASURES) for x in told[:3]] + around(v, at, 8)
        if len(proofs) == 1:
            if mw < 5:
                continue  # a bonfire in a field
            if v.now - e["ts"] > 12 * HOUR:
                proofs.append(Proof("local_news", "no_story", AGAINST, v.now))
        level = 3 if mw >= 100 else 2 if mw >= 20 or len(proofs) > 2 else 1
        out.append(burning(v, f"heat-{e['uid']}", at, level, e["data"]["first"], proofs,
                           {"mw": mw, "town": told[0]["town"] if told else None}))
    for x in stories:
        at = (x["lat"], x["lon"])
        if x["ts"] < v.now - 12 * HOUR or v.away(*at) > 40:
            continue
        proofs = [paper(x, STATES if x.get("more") else MEASURES), *around(v, at, 8)]
        out.append(burning(v, f"story-{x['entity']}", at, 1 + (len(proofs) > 1), x["ts"], proofs,
                           {"town": x["town"]}))
    return out


def around(v: View, at: tuple[float, float], km: float) -> list[Proof]:
    """Aircraft that circle over a place, and air that got worse beside it."""
    out = [Proof("adsb_area", "circling", MEASURES, e["ts"], {"title": e["title"].split(":")[0]})
           for e in v.events("aircraft_circling", 6 * HOUR)
           if e["data"].get("role") in ("rescue", "police", "helicopter")
           and distance_km(*at, e["lat"], e["lon"]) <= km]
    out += [Proof(e["source"], "air_peak", HINTS, e["ts"], {"title": e["title"]})
            for e in v.events("air_peak", DAY) if distance_km(*at, e["lat"], e["lon"]) <= 2 * km]
    return out[:3]


def burning(v: View, key: str, at: tuple[float, float], level: int, start: int,
            proofs: list[Proof], facts: dict[str, Any]) -> Case:
    km = v.away(*at)
    seen = max(p.ts for p in proofs if p.weight > 0)
    exact = "mw" in facts  # a town in a headline is not the place of the fire
    if exact and (near := plants(*at, 1.5)):
        proofs.append(Proof("seveso", "plant", CONTEXT, v.now, {"name": near[0]}))
        level += 1
    house = (2 if exact else 1) if km <= 5 else 0
    if exact and km <= 25 and v.smoke(*at):
        proofs.append(Proof("wind", "smoke", CONTEXT, v.now, {"km": round(km)}))
        house = max(house, 1)
    if level >= 3 and km <= 12:
        house = max(house, 2)
    return Case("fire", key, min(level, 4), house, start, seen, *at, proofs,
                facts | {"km": round(km)}, quiet=18 * HOUR, join_km=3)


def weather_of(v: View, kind: str, cut: dict[str, Any]) -> Proof | None:
    """Wind or lightning close to a power cut, in the three hours before it: a possible cause."""
    since, found = cut["since"], []
    for e in v.events(kind, 2 * DAY, 60):
        end = max(e["ts"], _moment(e["data"].get("until")))
        km = distance_km(cut["lat"], cut["lon"], e["lat"], e["lon"])
        if e["ts"] <= since + 900 and end >= since - 3 * HOUR and km <= 20:
            found.append((km, e))
    if not found:
        return None
    km, e = min(found, key=lambda x: x[0])
    return Proof(e["source"], "weather", CONTEXT, e["ts"], {
        "what": kind, "title": e["title"], "km": round(km)})


def power(v: View) -> list[Case]:
    cuts = [x for x in v.present("power_cuts", 2 * HOUR) if x["fault"] and x["km"] <= 25]
    total = sum(x["customers"] for x in cuts)
    door = sum(x["customers"] for x in cuts if x["km"] <= 5)
    if total < 200 and door < 20:
        return []
    cuts.sort(key=lambda x: -x["customers"])
    proofs = [Proof("power_cuts", "cut", STATES, x["ts"], {
        "name": x["name"], "customers": x["customers"], "until": x["until"],
        "km": round(x["km"])}) for x in cuts[:4]]
    line = v.present("home_line", 600)
    if line and not line[0]["up"]:
        proofs.append(Proof("home_line", "line_down", MEASURES, line[0]["ts"]))
    for e in v.events("network_drop", HOUR):
        if e["source"] == "atlas" and e["data"]["scope"] == "area":
            proofs.append(Proof("atlas", "probes_off", MEASURES, e["ts"]))
    proofs += [Proof("grid", "frequency", MEASURES, e["ts"]) for e in
               v.events("grid_frequency", HOUR)[:1]]
    proofs += [p for kind in ("strong_wind", "lightning")
               if (p := weather_of(v, kind, cuts[0]))]
    level = 3 if total >= 10_000 else 2 if total >= 1000 else 1
    house = 2 if door >= 100 else 1 if door or total >= 1000 else 0
    ends = [x["until"] for x in cuts if x["until"]]
    # The biggest cut names the situation; the place is where it is.
    top = cuts[0]
    began = min(x["since"] for x in cuts)
    trend = [[ts, round(n)] for ts, n in v.series("power_cuts", "fault/home", DAY)
             if ts >= began - 1800]
    return [Case("power", "home", level, house, began,
                 max(x["ts"] for x in cuts), top["lat"], top["lon"], proofs,
                 {"customers": total, "towns": len(cuts), "name": top["name"],
                  "until": max(ends) if ends else None, "km": round(top["km"]),
                  "trend": trend}, quiet=2700)]


def line(v: View) -> list[Case]:
    """The Internet line of the house, and where the fault is likely to be."""
    now = v.present("home_line", 600)
    down = bool(now) and not now[0]["up"]
    drops = [e for e in v.events("network_drop", 1800) if e["data"].get("ongoing", True)]
    area = [e for e in drops if e["data"].get("scope") == "area"]
    others = [e for e in drops if e["data"].get("scope") != "area"]
    out = []
    if down:
        since = now[0]["since"] or v.now
        if v.now - since < 120:
            return []
        proofs = [Proof("home_line", "line_down", STATES, now[0]["ts"], {"since": since})]
        proofs += [Proof(e["source"], "drop", CONTEXT, e["ts"], {"title": e["title"]})
                   for e in (area + others)[:3]]
        cut = [x for x in v.present("power_cuts", 2 * HOUR) if x["fault"] and x["km"] <= 5]
        proofs += [Proof("power_cuts", "cut", CONTEXT, x["ts"], {
            "name": x["name"], "customers": x["customers"], "until": x["until"],
            "km": round(x["km"])}) for x in cut[:1]]
        where = "power" if cut else "area" if area else "operator" if others else "house"
        return [Case("line", "home", 2, 2, since, now[0]["ts"], v.lat, v.lon, proofs,
                     {"where": where}, quiet=600)]
    for key, found in (("area", area), ("operator", others)):
        if found:
            proofs = [Proof(e["source"], "drop", MEASURES, e["ts"], {"title": e["title"]})
                      for e in found[:4]]
            if now:
                proofs.append(Proof("home_line", "line_works", AGAINST, now[0]["ts"]))
            top = max(found, key=lambda e: e["severity"])
            out.append(Case("network", key, top["severity"], 0, min(e["ts"] for e in found),
                            v.now, top["lat"], top["lon"], proofs, {"where": key}, quiet=2400))
    return out


RAILS = re.compile(r"\btren[oi]\b|ferrovi|\bbinari", re.I)


def linked(v: View, title: str) -> bool:
    """A notice about a line that joins two of the cities whose boards are read."""
    if re.search(r"\bAV\b|alta velocit", title, re.I):
        return False
    cities = {s.split()[0].lower() for s in v.config.stations}
    return len(cities & set(re.findall(r"\w+", title.lower()))) >= 2


def railway(title: str) -> str | None:
    """The name of the line in a notice: "Milano - Genova"."""
    m = re.match(r"line[ae]\s+(.+?)\s*(?::|\bcircolazione|\btraffico|\bdalle ore|"
                 r"\b(?:in )?direzione|$)", title, re.I)
    return m[1].strip(" ,.;") or None if m else None


def way(text: str) -> str | None:
    """Where the traffic of a bulletin goes: they end with "in direzione Genova Voltri"."""
    m = re.search(r"\bin direzione (?:di )?([^,;.]+?)\s*$", text, re.I)
    return m[1] if m else None


def trains(v: View) -> list[Case]:
    late = v.events("train_delays", 2700)
    halted = [e for e in v.events("rail", 12 * HOUR) if not e["data"].get("over")
              and (e["data"].get("km", 999) <= 40 or linked(v, e["title"]))]
    if not late and not any(e["severity"] >= 2 for e in halted):
        return []
    proofs = [Proof("trains", "delays", STATES, e["data"]["until"], {
        "many": int(e["title"].split()[0]), "most": e["data"]["most"]}) for e in late[-1:]]
    proofs += [Proof("rail", "notice", STATES, e["ts"], {
        "title": e["title"], "cause": e["data"].get("cause"), "url": e["data"].get("url")})
        for e in sorted(halted, key=lambda e: (-e["severity"], e["data"].get("km", 999)))[:3]]
    strikes = [e for e in v.events("strike", 2 * DAY)
               if e["data"]["start"] <= v.now < (e["data"].get("end") or 0)
               and e["data"]["sector"] in ("Railways", "General strike", "Several sectors",
                                           "Railway contractors")]
    proofs += [Proof("strikes", "strike", HINTS, e["ts"], {"who": e["data"]["who"]})
               for e in strikes[:1]]
    told = [x for x in json.loads(v.db.get_state("news.items") or "[]")
            if v.now - 10 * HOUR < x["ts"] <= v.now and RAILS.search(x["title"])
            and x["topic"] not in ("event", "politics", "sport", "memory")
            and (linked(v, x["title"]) or (x["town"] and v.away(*x["town"][1:]) <= 40))]
    told = [x | {"town": x["town"] and x["town"][0]} for x in told]
    proofs += [paper(x) for x in told[:2]]
    most = max((e["data"]["most"] for e in late), default=0)
    stopped = any(e["severity"] >= 2 for e in halted)
    causes = [e["data"]["cause"] for e in halted if e["data"].get("cause")]
    start = min([e["ts"] for e in late] + [e["ts"] for e in halted if e["severity"] >= 2])
    seen = max([e["data"]["until"] for e in late] + [v.now if stopped else 0])
    level = 3 if stopped and most >= 12 else 2 if stopped or most >= 6 else 1
    return [Case("trains", "home", level, 1, start, seen, v.lat, v.lon, proofs, {
                     "many": int(late[-1]["title"].split()[0]) if late else 0, "most": most,
                     "stopped": stopped,
                     "line": next((railway(e["title"]) for e in sorted(
                         halted, key=lambda e: e["data"].get("km", 999))
                         if e["severity"] >= 2), None),
                     "cause": "strike" if strikes and not causes else causes[0] if causes else None,
                 }, quiet=HOUR)]


def roads(v: View) -> list[Case]:
    out: list[Case] = []
    found = [e for e in v.events("road", 3 * HOUR, 25)
             if e["data"]["what"] in ("accident", "hazard")
             or (e["data"].get("closed") and e["data"]["what"] not in ("works", "cleared"))]
    for e in sorted(found, key=lambda e: (not e["data"].get("closed"), -e["severity"], e["km"])):
        proof = Proof("roads", "road", STATES, e["ts"], {"title": e["title"]})
        same = next((c for c in out if distance_km(c.lat, c.lon, e["lat"], e["lon"]) <= 6), None)
        if same:
            same.proofs.append(proof)
            continue
        at, big = (e["lat"], e["lon"]), e["data"]["road"][:1] == "A"
        proofs = [proof, *around(v, at, 5)]
        proofs += [paper(x) for x in v.stories(("crash",), 6 * HOUR, 8, at)[:2]]
        slow = [x for x in v.present("road_flow", 1800) if x.get("ratio") is not None
                and x["ratio"] < 0.6 and distance_km(*at, x["lat"], x["lon"]) <= 8]
        proofs += [Proof("road_flow", "slow", MEASURES, x["ts"], {"name": x["name"]})
                   for x in slow[:1]]
        level = 1 + bool(e["data"].get("closed") and big) + (len(proofs) > 2)
        out.append(Case("road", f"road-{e['uid']}", min(level, 3), int(e["km"] <= 12), e["ts"],
                        e["last_seen"], *at, proofs,
                        {"road": e["data"]["road"], "what": e["data"]["what"],
                         "way": way(e["data"].get("text") or ""),
                         "closed": bool(e["data"].get("closed")), "km": round(e["km"])},
                        quiet=5400, join_km=4))
    return out


def air(v: View) -> list[Case]:
    out = []
    proofs = []
    worst = 0.0
    for source in ("air_piedmont", "air_measured"):
        near = [x for x in v.present(source, 2.5 * DAY) if x["km"] <= 25
                and x["values"].get("pm10") and v.now - x["values"]["pm10"][0] < 2.5 * DAY]
        for x in sorted(near, key=lambda x: x["km"])[:2]:
            ts, value = x["values"]["pm10"]
            if value > 50:
                worst = max(worst, value)
                proofs.append(Proof(source, "dust", MEASURES, ts, {
                    "name": x["name"], "value": round(value), "km": round(x["km"])}))
            else:
                proofs.append(Proof(source, "dust_low", AGAINST, ts, {
                    "name": x["name"], "value": round(value), "km": round(x["km"])}))
    today = [x for _, x in v.series("air", "pm10/home", 6 * HOUR)]
    if today and sum(today) / len(today) > 50:
        worst = max(worst, sum(today) / len(today))
        proofs.append(Proof("air", "dust_estimate", HINTS, v.now,
                            {"value": round(sum(today) / len(today))}))
    told = [x for x in v.stories(("weather", "service", "other"), DAY, 25)
            if SMOG.search(x["title"])]
    proofs += [paper(x, MEASURES) for x in told[:2]]
    if any(p.weight > 0 for p in proofs):
        blow = [h["kmh"] for x in v.present("wind", 12 * HOUR) for h in x["hours"]
                if v.now <= h["ts"] <= v.now + 12 * HOUR]
        if blow and max(blow) < 10:
            proofs.append(Proof("wind", "still", CONTEXT, v.now))
        if (mm := v.ahead("home", "mm", 24)) >= 3:
            proofs.append(Proof("rain_forecast", "rain_cleans", CONTEXT, v.now, {"mm": mm}))
        # A warning in the papers, with good air measured here, is about another town.
        x = told[0] if told and not worst else None
        away = bool(x) and v.away(x["lat"], x["lon"]) > 10
        at = (x["lat"], x["lon"]) if x else (v.lat, v.lon)
        out.append(Case("air", "dust", 2 if worst > 100 else 1, int(not away),
                        min(p.ts for p in proofs if p.weight > 0), v.now, *at, proofs,
                        {"value": round(worst), "town": x["town"] if x else None}, quiet=DAY))
    for e in v.events("air_peak", 1.5 * DAY, 30):
        if e["uid"].split("-")[0] in ("hf", "hcl"):
            out.append(Case("air", f"acid-{e['uid']}", 2, int(v.smoke(e["lat"], e["lon"])),
                            e["ts"], e["ts"], e["lat"], e["lon"],
                            [Proof(e["source"], "acid", MEASURES, e["ts"], {"title": e["title"]})],
                            {"acid": e["uid"].split("-")[0], "km": round(e["km"])}, quiet=1.5 * DAY,
                            join_km=2))
    return out


def warning(v: View) -> list[Case]:
    a = v.alert()
    if not a or not a["level"]:
        return []
    proofs = [Proof("dpc_bulletin", "alert", STATES, a["ts"], {"level": a["level"]})]
    if (mm := v.ahead("home", "mm", 24)) >= 10:
        proofs.append(Proof("rain_forecast", "rain_expected", HINTS, v.now, {"mm": mm}))
    return [Case("warning", "home", a["level"], a["level"], a["ts"], v.now, a["lat"], a["lon"],
                 proofs, {"zone": a["zone"], "level": a["level"],
                          "risks": [k for k, n in a["risks"].items() if n == a["level"]]},
                 quiet=2 * HOUR)]


def grid(v: View) -> list[Case]:
    odd = v.events("grid_frequency", HOUR)
    missing = v.events("power_missing", 6 * HOUR)
    if not odd and not missing:
        return []
    proofs = [Proof("grid", "frequency", STATES, e["data"].get("until") or e["ts"],
                    {"hz": e["data"].get("worst")}) for e in odd[-1:]]
    proofs += [Proof("entsoe", "missing", STATES, e["ts"], {"title": e["title"]})
               for e in missing[-1:]]
    since = min(e["ts"] for e in odd + missing)
    down = [e for e in v.events("plant_down", 12 * HOUR) if e["ts"] >= since - 2 * HOUR]
    if down:
        proofs.append(Proof("plants", "stopped", STATES, max(e["ts"] for e in down), {
            "many": len(down), "gone": sum(e["data"]["gone"] for e in down),
            "name": down[-1]["data"].get("town") or down[-1]["data"].get("unit", "")}))
    out_now = v.series("power_cuts", "fault/italy", 2 * HOUR)
    usual = sorted(x for _, x in v.series("power_cuts", "fault/italy", 14 * DAY))
    if out_now and len(usual) > 100 and out_now[-1][1] > 3 * usual[len(usual) // 2]:
        proofs.append(Proof("power_cuts", "cuts_italy", MEASURES, out_now[-1][0],
                            {"customers": int(out_now[-1][1])}))
    level = min(4, max(e["severity"] for e in odd + missing) + len(proofs) - 1)
    return [Case("grid", "europe", level, 2 if level >= 3 else 1 if level == 2 else 0,
                 min(e["ts"] for e in odd + missing),
                 max(p.ts for p in proofs), v.lat, v.lon, proofs, {}, quiet=2 * HOUR)]


def space(v: View) -> list[Case]:
    top = {k: max((x for _, x in v.series("noaa_scales", k, 3 * HOUR)), default=0) for k in "GRS"}
    worst = max(top, key=lambda k: top[k])
    if top[worst] < 3:
        return []
    proofs = [Proof("noaa_scales", "space", STATES, v.now,
                    {"scale": worst, "level": int(top[worst])})]
    proofs += [Proof("grid", "frequency", HINTS, e["ts"]) for e in
               v.events("grid_frequency", 3 * HOUR)[:1]]
    level = int(top[worst]) - 2
    return [Case("space", "sun", level, 1 if level >= 2 else 0, v.now, v.now, v.lat, v.lon, proofs,
                 {"scale": worst, "level": int(top[worst])}, quiet=3 * HOUR)]


def gnss(v: View) -> list[Case]:
    bad = rated = 0
    centre: list[tuple[float, float, int]] = []
    for r in v.db.rows("SELECT cell, SUM(degraded) AS bad, SUM(rated) AS rated FROM cells WHERE "
                       "source='adsb_area' AND ts BETWEEN ? AND ? GROUP BY cell",
                       (v.now - HOUR, v.now)):
        lat, lon = map(float, r["cell"].split(","))
        if v.away(lat, lon) <= 150:
            bad, rated = bad + r["bad"], rated + r["rated"]
            centre += [(lat, lon, r["bad"])] if r["bad"] else []
    if bad < 8 or bad / rated < 0.1:
        return []
    lat, lon = (sum(c[i] * c[2] for c in centre) / bad for i in (0, 1))
    proofs = [Proof("adsb_area", "gnss", MEASURES, v.now, {"share": round(100 * bad / rated)})]
    if max((x for _, x in v.series("noaa_scales", "G", 6 * HOUR)), default=0) >= 2:
        proofs.append(Proof("noaa_scales", "sun", CONTEXT, v.now))
    return [Case("gnss", "area", 1, 0, v.now, v.now, lat, lon, proofs,
                 {"share": round(100 * bad / rated)}, quiet=2 * HOUR)]


def aircraft(v: View) -> list[Case]:
    out = []
    for e in v.events("aircraft_emergency", HOUR, 150):
        out.append(Case("aircraft", e["uid"], 2, 0, e["ts"], e["ts"], e["lat"], e["lon"],
                        [Proof("adsb_area", "squawk", MEASURES, e["ts"], {"title": e["title"]})],
                        {"what": "emergency", "km": round(e["km"])}, quiet=HOUR, join_km=80))
    for e in v.events("aircraft_circling", 2700, 25):
        if e["data"].get("role") not in ("rescue", "police", "helicopter"):
            continue
        at = (e["lat"], e["lon"])
        told = v.stories(("rescue", "crash", "crime", "fire"), 8 * HOUR, 10, at)
        out.append(Case("aircraft", e["uid"], 1, int(e["km"] <= 5), e["ts"], e["ts"], *at,
                        [Proof("adsb_area", "circling", MEASURES, e["ts"],
                               {"title": e["title"].split(":")[0]}),
                         *(paper(x) for x in told[:2])],
                        {"what": "search", "km": round(e["km"])}, quiet=HOUR, join_km=8))
    return out


FAR = {"military": "adsb_military", "tankers": "adsb_military", "recon": "adsb_military",
       "awacs": "adsb_military", "sirens": "sirens", "war_news": "gdelt",
       "baltic": "openwaters_ais"}


def tension(v: View, measures: list[dict[str, Any]]) -> list[Case]:
    """One number out of the ordinary is a coincidence: two different kinds are asked for."""
    known = [m for m in measures if m["key"] in FAR and m["level"] is not None]
    high = [m for m in known if m["level"] == 1]
    proofs = [Proof(FAR[m["key"]], "above_usual", HINTS, v.now,
                    {"key": m["key"], "value": m["value"], "usual": m["usual"]}) for m in high]
    fresh = [e for e in v.events("airspace_warning", 2 * DAY) if e["km"] is not None
             and e["km"] < 3500]
    proofs += [Proof("easa_airspace", "airspace", MEASURES, e["ts"], {"name": e["data"]["name"]})
               for e in fresh[:2]]
    families = {FAMILY.get(p.source, p.source) for p in proofs}
    if len(families) < 2:
        return []
    calm = [m["key"] for m in known if m["level"] != 1]
    if len(calm) > len(high):
        proofs.append(Proof("normal", "others_usual", AGAINST, v.now, {"keys": calm}))
    level = min(len(families) - 1, 3)
    return [Case("tension", "europe", level, 1 if level >= 3 else 0, v.now, v.now, 49.0, 31.0,
                 proofs, {"signs": len(high) + len(fresh)}, quiet=6 * HOUR)]


def disasters(v: View) -> list[Case]:
    south, west, north, east = v.config.theatre
    return [Case("disaster", x["entity"], 3, 0, x["ts"], v.now, x["lat"], x["lon"],
                 [Proof("emergencies", "disaster", STATES, x["ts"], {"title": x["name"]})],
                 {"what": x["what"], "where": x["where"], "name": x["name"], "km": round(x["km"])},
                 quiet=6 * HOUR)
            for x in v.present("emergencies", 14 * DAY) if x["level"] > 2
            and south <= x["lat"] <= north and west <= x["lon"] <= east]


RULES: tuple[Callable[[View], list[Case]], ...] = (
    quakes, storms, floods, fires, power, line, trains, roads, air, warning, grid, space, gnss,
    aircraft, disasters)
CAP = {POSSIBLE: 1, LIKELY: 2, CERTAIN: 3}  # a doubt must not alarm the house


def examine(v: View, measures: list[dict[str, Any]] | None = None
            ) -> tuple[list[tuple[Case, int]], list[str]]:
    """Every situation seen now with its certainty, and the rules that failed."""
    found, broken = [], []
    for rule in (*RULES, None):
        name = rule.__name__ if rule else "tension"
        try:
            cases = rule(v) if rule else tension(v, measures or [])
        except Exception as exc:  # one broken rule must not hide the other situations
            broken.append(f"{name}: {type(exc).__name__}: {exc}")
            continue
        for case in cases:
            if (sure := certainty(case.proofs)) is not None:
                found.append((case, sure))
    return found, broken


def update(db: Database, found: list[tuple[Case, int]], blind: set[str], now: int
           ) -> list[dict[str, Any]]:
    """Joins what is seen now to what was already open, and closes what is over."""
    rows = [dict(r) | {"data": json.loads(r["data"])}
            for r in db.rows("SELECT * FROM situations WHERE closed IS NULL")]
    left, out = list(rows), []
    for case, sure in sorted(found, key=lambda x: -x[0].level):
        old = next((r for key in (case.key, case.was) for r in left
                    if r["kind"] == case.kind and r["key"] == key), None) or \
            next((r for r in left if r["kind"] == case.kind and case.join_km
                  and distance_km(r["lat"], r["lon"], case.lat, case.lon) <= case.join_km), None)
        if old:
            left.remove(old)
        elif now - case.seen > case.quiet:
            continue  # already over when it was first seen
        out.append(renew(old, case, sure, now))
    for r in left:
        eyes = EYES.get(r["kind"], ())
        unseen = bool(eyes) and all(e in blind for e in eyes)
        r["data"] |= {"fading": True, "unseen": unseen}
        if now - r["seen"] > r["data"]["quiet"] + (BLIND_HOLD if unseen else 0):
            r["closed"] = r["seen"]
            r["data"]["story"].append({"ts": now, "what": "over"})
        out.append(r)
    with db.conn:
        db.conn.executemany(
            "INSERT OR REPLACE INTO situations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(r["id"], r["kind"], r["key"], r["start"], r["seen"], r["closed"], r["level"],
              r["top"], r["house"], r["sure"], r["lat"], r["lon"],
              json.dumps(r["data"], ensure_ascii=False)) for r in out])
    return out


def renew(old: dict[str, Any] | None, case: Case, sure: int, now: int) -> dict[str, Any]:
    house = min(case.house, CAP[sure])
    story = list(old["data"]["story"]) if old else [
        {"ts": now, "what": "opened", "level": case.level, "sure": sure}]
    known = set(old["data"]["codes"]) if old else set()
    codes = {f"{p.source}/{p.code}" for p in case.proofs}
    if old:
        if case.level != old["level"]:
            story.append({"ts": now, "what": "level", "from": old["level"], "to": case.level})
        if sure != old["sure"]:
            story.append({"ts": now, "what": "sure", "from": old["sure"], "to": sure})
        story += [{"ts": now, "what": "proof", "source": p.source, "code": p.code}
                  for p in case.proofs if f"{p.source}/{p.code}" not in known and p.weight]
    # A cause that was known stays known when its source goes quiet.
    facts = {k: v if v is not None or not old else old["data"]["facts"].get(k)
             for k, v in case.facts.items()} if case.kind == "trains" else case.facts
    data = {"facts": facts, "quiet": int(case.quiet), "codes": sorted(known | codes),
            "story": story[:1] + story[1:][-30:],
            "top_sure": max(sure, old["data"]["top_sure"] if old else 0),
            "proofs": [vars(p) for p in case.proofs]}
    return {"id": old["id"] if old else f"{case.kind}-{case.start}-{abs(hash_of(case.key))}",
            "kind": case.kind, "key": case.key, "start": min(case.start, old["start"])
            if old else case.start, "seen": max(case.seen, old["seen"] if old else 0),
            "closed": None, "level": case.level, "top": max(case.level, old["top"] if old else 0),
            "house": house, "sure": sure, "lat": round(case.lat, 4), "lon": round(case.lon, 4),
            "data": data}


def hash_of(text: str) -> int:
    """The same after a restart, unlike the one of Python."""
    value = 0
    for c in text:
        value = (value * 131 + ord(c)) % 1_000_003
    return value


def blind_sources(db: Database, collectors: Iterable[Any], now: int) -> set[str]:
    """Sources in use that do not answer, or answer with old data."""
    from .collector import source_state
    status = {r["source"]: r for r in db.rows("SELECT * FROM source_status")}
    return {c.name for c in collectors if c.name in status
            and source_state(c, status[c.name], now) in ("blind", "stale")}


def report(db: Database, blind: Iterable[str], now: int | None = None) -> dict[str, Any]:
    """What the pages show: the level of the house, what is open and what ended this week."""
    now = now or int(time.time())
    rows = [dict(r) | json.loads(r["data"]) for r in db.rows(
        "SELECT * FROM situations WHERE closed IS NULL OR closed > ? ORDER BY start DESC",
        (now - 7 * DAY,))]
    for r in rows:
        del r["data"], r["codes"], r["key"], r["quiet"]
    live = sorted((r for r in rows if r["closed"] is None),
                  key=lambda r: (-r["house"], -r["level"], -r["sure"], -r["start"]))
    eyes = {e for names in EYES.values() for e in names}
    return {"ts": now, "house": max((r["house"] for r in live if not r.get("fading")), default=0),
            "open": live, "closed": sorted((r for r in rows if r["closed"]),
                                           key=lambda r: -r["closed"])[:40],
            "blind": sorted(set(blind) & eyes)}


def run(db: Database, config: Config, collectors: Iterable[Any], now: int,
        measures: list[dict[str, Any]] | None = None) -> tuple[list[dict[str, Any]], list[str]]:
    if measures is None:
        measures = normal.look(db, now)
    found, broken = examine(View(db, config, now), measures)
    return update(db, found, blind_sources(db, collectors, now), now), broken

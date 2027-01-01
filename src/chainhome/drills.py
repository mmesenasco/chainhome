"""Emergencies that never happened, to see what the program would do in a real one.

Each one is played in a database of its own, kept in memory: the same rules and the same alerts,
minute by minute, with signals written as the sources would write them. Nothing touches the real
data and no message leaves. It is the only way to try rules for facts that, luckily, are rare.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from . import alerts, situations
from .config import Config
from .db import Batch, Cell, Database, Event, Place, Sample, Track

MINUTE = 60


class Stage:
    """Writes the signals of a drill, by the minute since its beginning."""

    def __init__(self, db: Database, config: Config, start: int) -> None:
        self.db, self.start, self.now = db, start, start
        self.lat, self.lon = config.lat, config.lon

    def put(self, source: str, **parts: Any) -> None:
        self.db.store(source, Batch(**parts), private=False, now=self.now)

    def off(self, north: float, east: float) -> tuple[float, float]:
        """A point some kilometres from home."""
        return (round(self.lat + north / 111.2, 4),
                round(self.lon + east / 111.2 / math.cos(math.radians(self.lat)), 4))

    def ts(self, minute: int) -> int:
        return self.start + minute * MINUTE

    def event(self, source: str, uid: str, kind: str, minute: int, at: tuple[float, float],
              title: str, severity: int = 1, **data: Any) -> None:
        self.put(source, events=[Event(uid, kind, self.ts(minute), title, severity, *at, data)])

    def line(self, minute: int, down: int | None) -> None:
        self.put("home_line", snapshot=[Track("line", self.ts(minute), self.lat, self.lon, {
            "up": down is None, "since": None if down is None else self.ts(down)})])

    def story(self, minute: int, title: str, topic: str, at: tuple[float, float]) -> None:
        self.put("local_news", snapshot=[Track("story", self.ts(minute), *at, {
            "title": title, "url": "", "paper": "Giornale di prova", "topic": topic,
            "town": "Tortona"})])


def blackout(s: Stage, m: int) -> None:
    here, near = s.off(1, 1), s.off(4, -6)
    if m < 90:
        def cut(name: str, at: tuple[float, float], customers: int) -> Track:
            return Track(name, s.ts(m), *at, {"name": name, "fault": True, "since": s.ts(0),
                                              "customers": customers, "until": s.ts(120)})
        cuts = [cut("Tortona", here, 1850)] if m >= 15 else []  # the list comes late
        s.put("power_cuts", snapshot=cuts + ([cut("Castelnuovo Scrivia", near, 640)]
                                             if m >= 30 else []))
    else:
        s.put("power_cuts", snapshot=[])
    s.line(m, 0 if 0 < m < 95 else None)
    if m == 10:
        s.event("atlas", "area", "network_drop", m, here, "9 of 14 probes around home went off "
                "together", 2, scope="area", ongoing=True, until=s.ts(95))


def quake(s: Stage, m: int) -> None:
    at = s.off(-20, -19)
    if m == 0:
        s.event("seismograph", "shake", "ground_shake", 0, s.off(9, 3), "The ground shook", 2)
    if m == 5:
        s.event("emsc", "a", "earthquake", 0, at, "M 5.1 Northern Italy", 3, magnitude=5.1,
                depth_km=10.0)
    if m == 10:
        s.event("ingv", "a", "earthquake", 0, at, "M 5.2 4 km SE Acqui Terme", 3, magnitude=5.2,
                depth_km=9.0)
    if m == 40:
        s.event("ingv", "b", "earthquake", 35, at, "M 3.4 3 km SE Acqui Terme", 1, magnitude=3.4,
                depth_km=8.0)


def flood(s: Stage, m: int) -> None:
    gauge, hour = s.off(-18, 3), m / 60
    top = 3.4  # metres, with the thresholds at 1.5, 2.3 and 3
    level = (0.6 + (top - 0.6) * math.sin(min(hour, 7) / 7 * math.pi / 2) ** 2 if hour <= 9
             else max(0.9, top - (hour - 9) * 0.35))
    s.put("arpa_rivers", samples=[Sample("level_m/1", s.ts(m), round(level, 2))], places=[
        Place("level_m/1", "Serravalle Scrivia", *gauge,
              {"thresholds": [1.5, 2.3, 3.0], "river": "SCRIVIA"})])
    if m % 60 == 0 and hour <= 8:
        s.event("arpa_rain", "rain", "heavy_rain", m, s.off(-30, 5), "Heavy rain", min(
            3, 1 + m // 180), name="Cabella Ligure", mm=40 + round(hour * 15))
    if m == 660:
        s.event("flood_seen", "day", "water_seen", 600, s.off(13, -2), "Flood seen from space", 2,
                km2=14.0, towns=["Castelnuovo Scrivia", "Alzano Scrivia"])


def storm(s: Stage, m: int) -> None:
    left = 60 - m
    if left > 0 and m % 15 == 0:
        s.event("storm_cells", "one", "storm_coming", m, s.off(-left * .5, -left * .5),
                "Thunderstorm heading home", 1, due=s.ts(60), km=round(left * .7), kmh=42, to=45)
    if 30 <= m <= 110 and m % 5 == 0:
        far = abs(m - 65) * 0.6
        lat, lon = s.off(-far * .7, -far * .7)
        s.put("lightning", cells=[Cell(f"{lat:.1f},{lon:.1f}", s.ts(m), 14, 0, 0)])
    s.put("arpa_radar", samples=[Sample("max_dbz/10km", s.ts(m), 57 if 50 <= m <= 80 else 20)])
    if m == 90:
        s.event("arpa_rain", "rain", "heavy_rain", 80, s.off(-2, 1), "Heavy rain", 2,
                name="Tortona", mm=52)


def fire(s: Stage, m: int) -> None:
    at = s.off(3, -4)
    if 30 <= m <= 150 and m % 10 == 0:
        mw = 30 + min(m, 90)
        s.event("fires_now", "one", "heat", m, at, f"Fire seen, {mw} MW", 2, mw=float(mw),
                now=float(mw), first=s.ts(0), scans=m // 10, familiar=False)
    if m >= 60:
        s.story(60, "Incendio in un capannone, colonna di fumo visibile da lontano", "fire", at)


def truck(s: Stage, m: int) -> None:
    """A single instrument that shakes, a field that burns for ten minutes: no reason to worry."""
    if m == 0:
        s.event("seismograph", "shake", "ground_shake", 0, s.off(9, 3), "The ground shook", 1)
    s.line(m, 20 if m == 20 else None)  # the line blinks for less than two minutes
    if m == 30:
        s.event("fires", "one", "heat", 20, s.off(12, 3), "New heat source, 3 MW", 0, mw=3.0,
                first=s.ts(20), familiar=False)


@dataclass(frozen=True)
class Drill:
    play: Callable[[Stage, int], None]
    minutes: int
    names: tuple[str, str]
    about: tuple[str, str]
    step: int = 5


DRILLS = {
    "blackout": Drill(blackout, 200, ("Blackout a Tortona", "Power cut at home"), (
        "Manca la corrente a quasi 2.500 utenze, casa compresa, per un’ora e mezza.",
        "Almost 2,500 customers without power, home included, for an hour and a half.")),
    "quake": Drill(quake, 120, ("Terremoto vicino", "Earthquake nearby"), (
        "Magnitudo 5,2 a meno di 30 km, con una replica dopo mezz’ora.",
        "Magnitude 5.2 less than 30 km away, and another shake half an hour later.")),
    "flood": Drill(flood, 1080, ("Piena dello Scrivia", "Flood of the Scrivia"), (
        "Piove forte a monte per ore, il fiume supera una soglia dopo l’altra.",
        "Hours of hard rain upstream, and the river goes over one threshold after the other."),
        15),
    "storm": Drill(storm, 240, ("Temporale in arrivo", "Thunderstorm on its way"), (
        "Il satellite lo vede un’ora prima; poi fulmini, grandine e pioggia forte.",
        "The satellite sees it an hour before; then lightning, hail and heavy rain.")),
    "fire": Drill(fire, 240, ("Incendio a 5 km", "Fire 5 km away"), (
        "Un grande fuoco visto dal satellite, poi raccontato dai giornali.",
        "A large fire seen from space, then told by the papers.")),
    "truck": Drill(truck, 180, ("Falso allarme", "False alarm"), (
        "Piccoli segnali senza importanza: qui non deve partire nessun avviso.",
        "Small signals that mean nothing: here no alert should leave.")),
}


def catalogue(italian: bool) -> list[dict[str, Any]]:
    side = 0 if italian else 1
    return [{"id": k, "name": d.names[side], "about": d.about[side], "minutes": d.minutes}
            for k, d in DRILLS.items()]


def play(name: str, config: Config, rule: str, night: bool, italian: bool, *, zone: int = 0,
         hour: int = 15, today: float | None = None) -> dict[str, Any]:
    """Runs a drill and tells each moment at which something changed."""
    drill = DRILLS[name]
    day = datetime.fromtimestamp(today or time.time(), situations.ROME)
    start = int(day.replace(hour=hour, minute=0, second=0, microsecond=0).timestamp())
    db = Database(":memory:")
    try:
        db.set_state("flood", json.dumps({"home": zone}))
        stage, steps, before = Stage(db, config, start), [], None
        for minute in range(0, drill.minutes + 1, drill.step):
            stage.now = now = stage.ts(minute)
            drill.play(stage, minute)
            _, broken = situations.run(db, config, [], now, [])
            if broken:
                raise RuntimeError("; ".join(broken))
            messages = alerts.due(db, rule, night, now, italian)
            for m in messages:
                alerts.note(db, m, True, now)
            seen = situations.report(db, [], now)
            live = [x for x in seen["open"] if not x.get("fading")]
            shape = (seen["house"], sorted((x["id"], x["level"], x["house"], x["sure"],
                                            len(x["proofs"])) for x in live))
            if shape != before or messages:
                steps.append({"minute": minute, "ts": now, "house": seen["house"], "open": live,
                              "messages": [m.payload() for m in messages]})
            before = shape
        return {"id": name, "start": start, "rule": rule, "steps": steps}
    finally:
        db.close()

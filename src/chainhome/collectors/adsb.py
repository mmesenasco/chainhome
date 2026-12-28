"""Aircraft from adsb.lol: military traffic over the theatre, all traffic around home.

The "military" list also holds state aircraft: fire brigade, police and government flights.

adsb.lol allows 500 requests a day per address. The two collectors use 120 + 262 = 382: more often
around home, where a rescue flight lasts twenty minutes, than over Europe. The rest leaves
room for checks by hand and for other programs at home. Do not shorten the intervals without
changing that sum: a test enforces it.

The navigation-quality rule follows God's Eye View (MIT, Copyright (c) 2026 Bilawal Sidhu),
src/layers/gnss/model.js: NIC below 7 or NACp below 8 on ADS-B version 1 or 2. It marks low
quality, which jamming can cause but so can a faulty transponder.
"""

from __future__ import annotations

import json
import re
from collections import deque
from functools import cache
from pathlib import Path
from typing import Any

from ..collector import Collector
from ..db import Batch, Cell, Event, Sample, Track
from ..geo import cell, distance_km, inside

API = "https://api.adsb.lol/v2"
EMERGENCY = {"7500": "hijacking", "7600": "radio failure", "7700": "general emergency"}

# ICAO type designators that point to one military role. Business jets (GLF5, CL60, GLEX, B350) are
# left out on purpose: as "military" aircraft they are far more often government transport than
# early-warning or reconnaissance versions. The aircraft list tells them apart one by one.
ROLES: dict[str, set[str]] = {
    "tanker": {"K35R", "K35E", "KC2", "A332", "KC46", "B762"},
    "awacs": {"E3TF", "E3CF", "E737", "E2", "SB20"},
    "recon": {"R135", "P8", "P3", "ATLA", "Q4", "Q9", "U2"},
    "combat": {"EUFI", "TOR", "F16", "F15", "F18S", "F18H", "F18", "F35", "F22", "RFAL", "MIR2",
               "GRIP", "A10", "AMX", "B52", "B1", "B2"},
    "trainer": {"M346", "M339", "M345", "HAWK", "T38", "TEX2", "PC21", "PC7", "PC9", "AJET",
                "SF26", "TUCA", "G12T", "G120", "L39"},
    "transport": {"C17", "C5M", "A400", "C130", "C30J", "C295", "C27J", "A124", "IL76"},
    "government": set(), "police": set(), "rescue": set(), "helicopter": set(),
}
# The same roles from the words of plane-alert-db, most telling first.
CATEGORY_ROLES = {
    "Police Forces": "police", "UK National Police Air Service": "police", "Coastguard": "police",
    "Flying Doctors": "rescue", "Aerial Firefighter": "rescue", "Fire Fighting": "rescue",
    "Governments": "government", "Head of State": "government", "Royal Aircraft": "government",
    "Dictator Alert": "government",
}
WORDS = (
    ("awacs", ("awacs", "aew", "caew", "airborne early warning", "hawkeye")),
    ("tanker", ("air2air", "refuel", "tanker", "mrtt")),
    ("rescue", ("air ambo", "medical evac", "search and rescue", "wildfire")),
    ("recon", ("spyplane", "isr", "sigint", "surveillance", "maritime patrol", "artemis",
               "anti submarine", "asw", "eye in the sky")),
    ("combat", ("fighter", "bomber", "attack jet", "gunship", "warthog", "multi role")),
    ("trainer", ("training wheels", "trainer", "l-plate")),
    ("transport", ("cargo", "airlift", "transport", "heavy lift")),
)
# Radio names of state and rescue aircraft that are often missing from the list.
CALLSIGNS = {
    "DRAGO": "rescue",  # Vigili del Fuoco, and the French Sécurité civile
    "PEGASO": "rescue", "SAMU": "rescue", "CHX": "rescue", "RGA": "rescue",  # air ambulances
    "VOLPE": "police", "FIAMMA": "police", "POLI": "police",  # Finanza, Carabinieri, Polizia
    "NEMO": "police",  # Guardia Costiera
}
# Civil helicopters of the models that air ambulances fly. Many are; some are not.
AMBULANCE_MODELS = {"A139", "A169", "A189", "EC35", "EC45", "B412"}
HELICOPTERS = {"A109", "A139", "A169", "A189", "AS32", "AS3B", "AS50", "AS65", "B06", "B212",
               "B412", "EC35", "EC45", "EH10", "GAZL", "H47", "H53", "H53S", "H60", "H64", "LYNX",
               "NH90", "PUMA", "TIGR", "UH1", "UH1Y", "V22"}


def role(aircraft_type: str, known: dict[str, Any] | None = None) -> str:
    """What an aircraft is for: from the list if it is there, else a hint from the type."""
    if known:
        words = " ".join([known["model"], *known["tags"]]).lower()
        for name, clues in WORDS[:2]:
            if any(re.search(rf"\b{re.escape(c)}", words) for c in clues):
                return name
        if known["category"] in CATEGORY_ROLES:
            return CATEGORY_ROLES[known["category"]]
        for name, clues in WORDS[2:]:
            if any(re.search(rf"\b{re.escape(c)}", words) for c in clues):
                return name
    return next((r for r, types in ROLES.items() if aircraft_type in types), "other")


def identify(ac: dict[str, Any], known: dict[str, Any] | None) -> str:
    kind = role(ac.get("t", ""), known)
    if kind == "other":
        kind = CALLSIGNS.get((ac.get("flight") or "").rstrip("0123456789 "), kind)
    return kind


def track(ac: dict[str, Any], kind: str, known: dict[str, Any] | None, ts: int) -> Track:
    data = {
        "flight": (ac.get("flight") or "").strip(), "reg": ac.get("r"), "type": ac.get("t"),
        "role": kind, "alt": ac.get("alt_baro"), "gs": ac.get("gs"),
        "track": ac.get("track"), "squawk": ac.get("squawk"), "climb": ac.get("baro_rate"),
        "model": None if known else ac.get("desc"),
        "owner": None if known else ac.get("ownOp"),
        "heli": ac.get("category") == "A7" or ac.get("t") in HELICOPTERS or None,
    }
    return Track(entity=ac["hex"], ts=ts, lat=ac["lat"], lon=ac["lon"],
                 data={k: v for k, v in data.items() if v not in (None, "")})


@cache
def airfields() -> list[tuple[float, float]]:
    text = (Path(__file__).parent.parent / "airfields.json").read_text("utf-8")
    return [(a, b) for a, b in json.loads(text)]


def near_airfield(lat: float, lon: float, km: float = 5) -> bool:
    return any(abs(a - lat) < 0.1 and distance_km(a, b, lat, lon) < km for a, b in airfields())


Fix = tuple[int, float, float, float]  # time, latitude, longitude, ground speed in knots


def circling(fixes: list[Fix]) -> dict[str, Any] | None:
    """Whether an aircraft stays over one area, from a few positions minutes apart.

    It must have flown at least three times the width of the area it stayed in: one that crosses
    it, or a slow one that simply has not left yet, does not count.
    """
    if len(fixes) < 4 or fixes[-1][0] - fixes[0][0] < 900:
        return None
    lat = sum(f[1] for f in fixes) / len(fixes)
    lon = sum(f[2] for f in fixes) / len(fixes)
    radius = max(distance_km(lat, lon, f[1], f[2]) for f in fixes)
    flown = sum((b[0] - a[0]) / 3600 * (a[3] + b[3]) / 2 * 1.852
                for a, b in zip(fixes, fixes[1:], strict=False))
    if radius > 10 or flown < 6 * max(radius, 1):
        return None
    return {"lat": round(lat, 4), "lon": round(lon, 4), "radius_km": round(radius, 1),
            "minutes": round((fixes[-1][0] - fixes[0][0]) / 60)}


def parse(body: bytes) -> tuple[list[dict[str, Any]], int]:
    doc = json.loads(body)
    now = doc["now"]
    return doc["ac"] or [], int(now / 1000 if now > 1e11 else now)


def has_position(ac: dict[str, Any]) -> bool:
    return isinstance(ac.get("lat"), int | float) and isinstance(ac.get("lon"), int | float)


def navigation_quality(ac: dict[str, Any]) -> bool | None:
    """True if degraded, False if good, None if the aircraft cannot be judged."""
    if ac.get("gpsOkBefore"):
        return True
    if ac.get("type") not in {"adsb_icao", "mlat"} or ac.get("version") not in {1, 2}:
        return None
    if not isinstance(ac.get("alt_baro"), int | float):  # "ground" or missing
        return None
    nic, nacp = ac.get("nic"), ac.get("nac_p")
    if nic is None and nacp is None:
        return None
    if nacp is not None and nacp < 8:
        return True
    return nic is not None and nic < 7 and not (nic == 0 and (nacp or 0) >= 10)


def emergency(ac: dict[str, Any], ts: int) -> Event | None:
    meaning = EMERGENCY.get(ac.get("squawk", ""))
    if not meaning:
        return None
    name = (ac.get("flight") or ac.get("r") or ac["hex"]).strip()
    return Event(
        uid=f"{ac['hex']}-{ac['squawk']}-{ts // 21600}",  # one event per aircraft per 6 h
        kind="aircraft_emergency", ts=ts, severity=2, lat=ac["lat"], lon=ac["lon"],
        title=f"{name} squawks {ac['squawk']} ({meaning})",
        data={"hex": ac["hex"], "type": ac.get("t"), "squawk": ac["squawk"]},
    )


class AdsbMilitary(Collector):
    name = "adsb_military"
    interval = 720
    max_data_age = 2400
    attribution = "adsb.lol contributors, ODbL 1.0"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(f"{API}/mil")
        return self.build(body)

    def build(self, body: bytes) -> Batch:
        aircraft, now = parse(body)
        batch = Batch(data_ts=now)
        counts = dict.fromkeys([*(r for r in ROLES if r != "helicopter"), "other"], 0)
        for ac in aircraft:
            if not has_position(ac) or not inside(self.config.theatre, ac["lat"], ac["lon"]):
                continue
            known = self.db.lookup("aircraft_list", ac["hex"].lstrip("~"))
            kind = identify(ac, known)
            counts[kind] += 1
            batch.tracks.append(track(ac, kind, known, now))
            if event := emergency(ac, now):
                batch.events.append(event)
        # Zeros are stored too: a baseline needs the quiet hours.
        batch.samples = [Sample(f"count/{k}", now, v) for k, v in counts.items()]
        batch.samples.append(Sample("count/all", now, len(batch.tracks)))
        batch.note = f"{len(batch.tracks)} military aircraft in the theatre"
        return batch


NEARBY = 50  # km from home: a rescue or police flight is worth an event
WATCH = 100  # km from home: look for circling, and keep possible air ambulances
WINDOW = 1700  # seconds of positions to judge circling by
CELLS_EVERY = 900
CIRCLING_MODELS_LEFT_OUT = {"B1", "B2", "B3", "B4"}  # gliders, balloons, parachutists, ultralights


class AdsbArea(Collector):
    name = "adsb_area"
    interval = 330
    max_data_age = 1200
    attribution = "adsb.lol contributors, ODbL 1.0"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.paths: dict[str, deque[Fix]] = {}  # in memory only, for half an hour
        self.cells_at = 0

    async def collect(self) -> Batch:
        c = self.config
        _, body, _ = await self.get(f"{API}/point/{c.lat:.2f}/{c.lon:.2f}/250")
        return self.build(body)

    def build(self, body: bytes) -> Batch:
        """Counts per cell; single flights only if military, state or rescue, or if they circle."""
        aircraft, now = parse(body)
        batch = Batch(data_ts=now)
        cells: dict[str, list[int]] = {}
        self.paths = {k: p for k, p in self.paths.items() if now - p[-1][0] <= WINDOW}
        for ac in aircraft:
            if not has_position(ac):
                continue
            if event := emergency(ac, now):
                batch.events.append(event)
            self.watch(ac, now, batch)
            if ac.get("alt_baro") == "ground":
                continue
            row = cells.setdefault(cell(ac["lat"], ac["lon"]), [0, 0, 0])
            quality = navigation_quality(ac)
            row[0] += 1
            row[1] += quality is not None
            row[2] += bool(quality)
        if now - self.cells_at >= CELLS_EVERY - 60:  # finer than this only fills the disk
            self.cells_at = now
            batch.cells = [Cell(k, now, *v) for k, v in cells.items()]
        total, rated, degraded = (sum(v[i] for v in cells.values()) for i in range(3))
        batch.samples = [
            Sample("count/airborne", now, total), Sample("count/rated", now, rated),
            Sample("count/degraded", now, degraded), Sample("count/shown", now, len(batch.tracks)),
        ]
        batch.note = (f"{total} airborne within 250 NM, {len(batch.tracks)} military, state or "
                      f"rescue; {degraded} of {rated} with low GNSS quality")
        return batch

    def watch(self, ac: dict[str, Any], now: int, batch: Batch) -> None:
        away = distance_km(self.config.lat, self.config.lon, ac["lat"], ac["lon"])
        known = self.db.lookup("aircraft_list", ac["hex"].lstrip("~"))
        kind = identify(ac, known)
        flags = ac.get("dbFlags") or 0
        state = bool(flags & 1) or kind in ("rescue", "police", "government")
        reserved = bool(flags & 12) and not state  # the owner asked not to be followed
        if kind == "other" and ac.get("t") in AMBULANCE_MODELS and away <= WATCH \
                and not reserved and not state:
            kind = "helicopter"
        if state or kind == "helicopter":
            batch.tracks.append(track(ac, kind, known, now))
        if ac.get("alt_baro") == "ground" or away > WATCH:
            self.paths.pop(ac["hex"], None)
            return
        name = (ac.get("flight") or ac.get("r") or ac["hex"]).strip()
        if kind in ("rescue", "police", "helicopter") and away <= NEARBY:
            what = {"rescue": "rescue or firefighting", "police": "police or coast guard",
                    "helicopter": "helicopter, often an air ambulance"}[kind]
            batch.events.append(Event(
                uid=f"near-{ac['hex']}-{now // 21600}", kind="aircraft_nearby", ts=now, severity=0,
                title=f"{name}: {what}", lat=ac["lat"], lon=ac["lon"],
                data={"hex": ac["hex"], "type": ac.get("t"), "reg": ac.get("r"), "role": kind}))
        speed, altitude = ac.get("gs"), ac.get("alt_baro")
        if (not isinstance(speed, int | float) or not isinstance(altitude, int | float)
                or altitude > 15000 or ac.get("category") in CIRCLING_MODELS_LEFT_OUT
                or (ac.get("seen_pos") or 0) > 60):
            return
        path = self.paths.setdefault(ac["hex"], deque())
        if not path or now > path[-1][0]:
            path.append((now, ac["lat"], ac["lon"], speed))
        while now - path[0][0] > WINDOW:
            path.popleft()
        found = circling(list(path))
        # Around an airfield it is almost always a lesson.
        if not found or (not state and near_airfield(found["lat"], found["lon"])):
            return
        lat, lon = found.pop("lat"), found.pop("lon")
        data = found | {"type": ac.get("t"), "alt": altitude, "role": kind,
                        "path": [[round(f[2], 4), round(f[1], 4)] for f in path]}
        if reserved:
            who, uid = ac.get("t") or "An aircraft", f"circling-{lat:.1f},{lon:.1f}-{now // 10800}"
        else:
            who, uid = name, f"circling-{ac['hex']}-{now // 10800}"
            data |= {"hex": ac["hex"], "reg": ac.get("r"), "model": ac.get("desc")}
        batch.events.append(Event(
            uid=uid, kind="aircraft_circling", ts=now, severity=1, lat=lat, lon=lon,
            title=f"{who} circling for {found['minutes']} min or more",
            data={k: v for k, v in data.items() if v is not None}))

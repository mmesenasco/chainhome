"""Aircraft from adsb.lol, and from FlyItalyADSB with a free key: military traffic over the theatre,
all traffic around home, and with the key the airliners passing overhead.

The "military" list also holds state aircraft: fire brigade, police and government flights.

adsb.lol allows 500 requests a day per address. The two collectors use 120 + 262 = 382: more often
around home, where a rescue flight lasts twenty minutes, than over Europe. The rest leaves
room for checks by hand and for other programs at home. Do not shorten the intervals without
changing that sum: a test enforces it.

FlyItalyADSB allows 300,000 requests a month per key. With a key each collector runs more often on
that network and asks adsb.lol only when its own time has come, so the sum above does not change.
Two networks hear more than one, but a count is only stored when both have answered: otherwise it
would rise and fall with the networks and not with the sky.

The navigation-quality rule follows God's Eye View (MIT, Copyright (c) 2026 Bilawal Sidhu),
src/layers/gnss/model.js: NIC below 7 or NACp below 8 on ADS-B version 1 or 2. It marks low
quality, which jamming can cause but so can a faulty transponder.
"""

from __future__ import annotations

import json
import re
import time
from collections import deque
from functools import cache
from pathlib import Path
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited
from ..db import Batch, Cell, Event, Sample, Track
from ..geo import cell, distance_km, inside

API = "https://api.adsb.lol/v2"
FLYITALY = "https://api.flyitalyadsb.com/v2"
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
        "flight": (ac.get("flight") or "").replace("@", "").strip(), "reg": ac.get("r"),
        "type": ac.get("t"),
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
    if ac["type"] == "mlat" and not nic:  # worked out on the ground: it says nothing of the GPS
        return None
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


Seen = tuple[dict[str, Any], int]  # an aircraft, and when its network answered


def merge(bodies: tuple[bytes, ...]) -> tuple[list[Seen], int]:
    """Every aircraft once, from the network that saw its position last."""
    best: dict[str, tuple[float, dict[str, Any], int]] = {}
    newest = 0
    for body in bodies:
        aircraft, now = parse(body)
        newest = max(newest, now)
        for ac in aircraft:
            ac["hex"] = ac["hex"].lower()
            fresh = now - (ac.get("seen_pos") or 0) if has_position(ac) else 0
            other = best.get(ac["hex"])
            if other and other[0] >= fresh:
                fresh, winner, at = other
                loser = ac
            else:
                winner, at, loser = ac, now, other[1] if other else {}
            # Who it is does not change: what one network does not know, the other may.
            for key in ("flight", "r", "t", "desc", "ownOp", "category"):
                if not winner.get(key) and loser.get(key):
                    winner[key] = loser[key]
            if flags := (winner.get("dbFlags") or 0) | (loser.get("dbFlags") or 0):
                winner["dbFlags"] = flags
            best[ac["hex"]] = (fresh, winner, at)
    return [(ac, at) for _, ac, at in best.values()], newest


class FlyItaly(Collector):
    """What the collectors that use the key have in common."""

    async def flyitaly(self, path: str, **params: str) -> bytes:
        try:
            _, body, _ = await self.get(f"{FLYITALY}/{path}", params=params,
                                        headers={"X-Api-Key": self.config.flyitaly_key})
        except aiohttp.ClientResponseError as exc:
            if exc.status in (401, 403):  # said plainly, never with the key in it
                raise PermissionError(f"FlyItalyADSB refuses the request ({exc.status}): "
                                      "check the key") from None
            raise RuntimeError(f"FlyItalyADSB answers {exc.status}") from None
        return body


class _Adsb(FlyItaly):
    attribution = "adsb.lol contributors, ODbL 1.0; FlyItalyADSB (flyitalyadsb.com), CC BY-SA 4.0"
    interval_with_key: int

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.set_pace()

    def set_pace(self) -> None:
        """The faster pace is for FlyItalyADSB: without it there would be nobody to ask."""
        fast = self.config.flyitaly_key and self.due("flyitaly", time.time())
        self.interval = self.interval_with_key if fast else type(self).interval

    def due(self, network: str, now: float) -> bool:
        return now >= float(self.db.get_state(f"{self.name}.{network}") or 0)

    def ask_again(self, network: str, when: float) -> None:
        # Kept in the database: a restart must not add requests.
        self.db.set_state(f"{self.name}.{network}", str(int(when)))

    async def ask(self, lol: str, fly: str) -> tuple[list[bytes], bool, str]:
        """The answers, whether every network in use has given one, and what went wrong."""
        now, bodies, problems, full = time.time(), [], [], True
        limited: RateLimited | None = None
        key = bool(self.config.flyitaly_key)
        if key and self.due("flyitaly", now):
            try:
                bodies.append(await self.flyitaly(fly))
                json.loads(bodies[-1])["ac"]  # half an answer is no answer
            except PermissionError as exc:
                self.ask_again("flyitaly", now + 3600)
                problems.append(str(exc))
            except RateLimited as exc:
                self.ask_again("flyitaly", now + exc.seconds)
                full, limited = False, exc
                problems.append("FlyItalyADSB asks to wait")
            except (aiohttp.ClientError, TimeoutError, RuntimeError, ValueError, KeyError) as exc:
                bodies, full = [], False
                problems.append(f"FlyItalyADSB: {type(exc).__name__} {exc}"[:120])
        elif key:
            problems.append("FlyItalyADSB: waiting after a refusal")
        if not key or self.due("adsb_lol", now):
            spacing = type(self).interval
            try:
                self.ask_again("adsb_lol", now + spacing - 5)
                _, body, _ = await self.get(f"{API}/{lol}")
                json.loads(body)["ac"]
                bodies.append(body)
            except RateLimited as exc:
                self.ask_again("adsb_lol", now + max(exc.seconds, spacing))
                full, limited = False, exc
                problems.append("adsb.lol asks to wait")
            except (aiohttp.ClientError, TimeoutError, ValueError, KeyError) as exc:
                full = False
                problems.append(f"adsb.lol: {type(exc).__name__} {exc}"[:120])
        else:
            full = False
        self.set_pace()
        if not bodies:
            if limited and not key:
                raise limited
            raise RuntimeError("; ".join(problems) or "no network to ask now")
        return bodies, full, "; ".join(problems)


class AdsbMilitary(_Adsb):
    name = "adsb_military"
    interval = 720
    interval_with_key = 360
    max_data_age = 2400

    async def collect(self) -> Batch:
        bodies, full, problems = await self.ask("mil", "mil")
        batch = self.build(*bodies, full=full)
        batch.note += f"; {problems}" if problems else ""
        return batch

    def build(self, *bodies: bytes, full: bool = True) -> Batch:
        aircraft, now = merge(bodies)
        batch = Batch(data_ts=now)
        counts = dict.fromkeys([*(r for r in ROLES if r != "helicopter"), "other"], 0)
        for ac, at in aircraft:
            if not has_position(ac) or not inside(self.config.theatre, ac["lat"], ac["lon"]):
                continue
            known = self.db.lookup("aircraft_list", ac["hex"].lstrip("~"))
            kind = identify(ac, known)
            counts[kind] += 1
            batch.tracks.append(track(ac, kind, known, at))
            if event := emergency(ac, at):
                batch.events.append(event)
        if full:  # zeros too: a baseline needs the quiet hours
            batch.samples = [Sample(f"count/{k}", now, v) for k, v in counts.items()]
            batch.samples.append(Sample("count/all", now, len(batch.tracks)))
        batch.note = f"{len(batch.tracks)} military aircraft in the theatre"
        return batch


NEARBY = 50  # km from home: a rescue or police flight is worth an event
WATCH = 100  # km from home: look for circling, and keep possible air ambulances
WINDOW = 1700  # seconds of positions to judge circling by
CELLS_EVERY = 900
CIRCLING_MODELS_LEFT_OUT = {"B1", "B2", "B3", "B4"}  # gliders, balloons, parachutists, ultralights


class AdsbArea(_Adsb):
    name = "adsb_area"
    interval = 330
    interval_with_key = 120
    max_data_age = 1200

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.paths: dict[str, deque[Fix]] = {}  # in memory only, for half an hour
        self.cells_at = 0

    async def collect(self) -> Batch:
        c = self.config
        bodies, full, problems = await self.ask(
            f"point/{c.lat:.2f}/{c.lon:.2f}/250",  # nautical miles, and the same in kilometres
            f"lat/{c.lat:.2f}/lon/{c.lon:.2f}/dist/463")
        batch = self.build(*bodies, full=full)
        batch.note += f"; {problems}" if problems else ""
        return batch

    def build(self, *bodies: bytes, full: bool = True) -> Batch:
        """Counts per cell; single flights only if military, state or rescue, or if they circle."""
        aircraft, now = merge(bodies)
        batch = Batch(data_ts=now)
        cells: dict[str, list[int]] = {}
        self.paths = {k: p for k, p in self.paths.items() if now - p[-1][0] <= WINDOW}
        for ac, at in aircraft:
            if not has_position(ac):
                continue
            if event := emergency(ac, at):
                batch.events.append(event)
            self.watch(ac, at, batch)
            if ac.get("alt_baro") == "ground":
                continue
            row = cells.setdefault(cell(ac["lat"], ac["lon"]), [0, 0, 0])
            quality = navigation_quality(ac)
            row[0] += 1
            row[1] += quality is not None
            row[2] += bool(quality)
        if full and now - self.cells_at >= CELLS_EVERY - 60:  # finer than this only fills the disk
            self.cells_at = now
            batch.cells = [Cell(k, now, *v) for k, v in cells.items()]
        total, rated, degraded = (sum(v[i] for v in cells.values()) for i in range(3))
        if full:
            batch.samples = [
                Sample("count/airborne", now, total), Sample("count/rated", now, rated),
                Sample("count/degraded", now, degraded),
                Sample("count/shown", now, len(batch.tracks))]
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


AIRLINE = re.compile(r"[A-Z]{3}\d[0-9A-Z]{0,4}$")  # three letters of the company, then the flight


@cache
def airports() -> dict[str, str]:
    return json.loads((Path(__file__).parent.parent / "airports.json").read_text("utf-8"))


class Overhead(FlyItaly):
    """Airliners passing over home now, with the route they usually fly. Nothing is kept."""

    name = "overhead"
    interval = 60
    max_data_age = 600
    attribution = "FlyItalyADSB (flyitalyadsb.com), CC BY-SA 4.0"
    REACH = 60  # km

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.flyitaly_key)

    async def collect(self) -> Batch:
        c = self.config
        return self.build(await self.flyitaly(
            f"lat/{c.lat:.2f}/lon/{c.lon:.2f}/dist/{self.REACH}", **{"with": "route"}))

    def build(self, body: bytes) -> Batch:
        aircraft, now = parse(body)
        shown = []
        for ac in aircraft:
            flight, flags = (ac.get("flight") or "").strip(), ac.get("dbFlags") or 0
            # Only flights of companies: private ones, and who asked not to be followed, stay out.
            # Military and state aircraft are the work of the other two.
            if not has_position(ac) or ac.get("alt_baro") == "ground" or flags & 13 \
                    or not AIRLINE.match(flight):
                continue
            route = ac.get("route") or {}
            ends = [airports().get(route.get(k) or "", route.get(k)) for k in ("from", "to")]
            data = {"layer": "overhead", "flight": flight, "type": ac.get("t"),
                    "alt": ac.get("alt_baro"), "gs": ac.get("gs"), "track": ac.get("track"),
                    "climb": ac.get("baro_rate")}
            if all(ends) and ends[0] != ends[1]:
                data |= {"from": ends[0], "to": ends[1]}
            shown.append(Track(ac["hex"], now, ac["lat"], ac["lon"],
                               {k: v for k, v in data.items() if v is not None}))
        return Batch(snapshot=shown, data_ts=now,
                     note=f"{len(shown)} airliners within {self.REACH} km")

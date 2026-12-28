"""Aircraft from adsb.lol: military traffic over the theatre, all traffic around home.

The "military" list also holds state aircraft: fire brigade, police and government flights.

adsb.lol allows 500 requests a day per address. The two collectors use 288 + 96 = 384, which leaves
room for checks by hand and for other programs at home. Do not shorten the intervals without
changing that sum: a test enforces it.

The navigation-quality rule follows God's Eye View (MIT, Copyright (c) 2026 Bilawal Sidhu),
src/layers/gnss/model.js: NIC below 7 or NACp below 8 on ADS-B version 1 or 2. It marks low
quality, which jamming can cause but so can a faulty transponder.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..collector import Collector
from ..db import Batch, Cell, Event, Sample, Track
from ..geo import cell, inside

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
    "government": set(), "police": set(), "rescue": set(),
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
# Radio names of Italian state aircraft that are often missing from the list.
CALLSIGNS = {"DRAGO": "rescue", "VOLPE": "police"}  # fire brigade, Guardia di Finanza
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
    interval = 300
    max_data_age = 900
    attribution = "adsb.lol contributors, ODbL 1.0"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(f"{API}/mil")
        return self.build(body)

    def build(self, body: bytes) -> Batch:
        aircraft, now = parse(body)
        batch = Batch(data_ts=now)
        counts = dict.fromkeys([*ROLES, "other"], 0)
        for ac in aircraft:
            if not has_position(ac) or not inside(self.config.theatre, ac["lat"], ac["lon"]):
                continue
            known = self.db.lookup("aircraft_list", ac["hex"].lstrip("~"))
            kind = role(ac.get("t", ""), known)
            if kind == "other":
                name = (ac.get("flight") or "").rstrip("0123456789 ")
                kind = CALLSIGNS.get(name, kind)
            counts[kind] += 1
            data = {
                "flight": (ac.get("flight") or "").strip(), "reg": ac.get("r"), "type": ac.get("t"),
                "role": kind, "alt": ac.get("alt_baro"), "gs": ac.get("gs"),
                "track": ac.get("track"), "squawk": ac.get("squawk"), "climb": ac.get("baro_rate"),
                "model": None if known else ac.get("desc"),
                "owner": None if known else ac.get("ownOp"),
                "heli": ac.get("category") == "A7" or ac.get("t") in HELICOPTERS or None,
            }
            batch.tracks.append(Track(
                entity=ac["hex"], ts=now, lat=ac["lat"], lon=ac["lon"],
                data={k: v for k, v in data.items() if v not in (None, "")},
            ))
            if event := emergency(ac, now):
                batch.events.append(event)
        # Zeros are stored too: a baseline needs the quiet hours.
        batch.samples = [Sample(f"count/{k}", now, v) for k, v in counts.items()]
        batch.samples.append(Sample("count/all", now, len(batch.tracks)))
        batch.note = f"{len(batch.tracks)} military aircraft in the theatre"
        return batch


class AdsbArea(Collector):
    name = "adsb_area"
    interval = 900
    max_data_age = 2700
    attribution = "adsb.lol contributors, ODbL 1.0"

    async def collect(self) -> Batch:
        c = self.config
        _, body, _ = await self.get(f"{API}/point/{c.lat:.2f}/{c.lon:.2f}/250")
        return self.build(body)

    def build(self, body: bytes) -> Batch:
        """Counts per cell only: individual civil flights are not stored."""
        aircraft, now = parse(body)
        batch = Batch(data_ts=now)
        cells: dict[str, list[int]] = {}
        for ac in aircraft:
            if not has_position(ac):
                continue
            if event := emergency(ac, now):
                batch.events.append(event)
            if ac.get("alt_baro") == "ground":
                continue
            row = cells.setdefault(cell(ac["lat"], ac["lon"]), [0, 0, 0])
            quality = navigation_quality(ac)
            row[0] += 1
            row[1] += quality is not None
            row[2] += bool(quality)
        batch.cells = [Cell(k, now, *v) for k, v in cells.items()]
        total, rated, degraded = (sum(v[i] for v in cells.values()) for i in range(3))
        batch.samples = [
            Sample("count/airborne", now, total), Sample("count/rated", now, rated),
            Sample("count/degraded", now, degraded),
        ]
        batch.note = f"{total} airborne within 250 NM, {degraded} of {rated} with low GNSS quality"
        return batch

"""What AIS says about a ship, in words, and why it may deserve a look."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from .geo import distance_km

# In order of importance: a ship belongs to the first that fits.
CATEGORIES = ("listed", "military", "authority", "works", "slow", "traffic")
LISTED = {"sanctioned", "shadow fleet", "of interest"}
PLEASURE = {36, 37}
NAV_STATUS = {
    0: "under way", 1: "at anchor", 2: "not under command", 3: "restricted in manoeuvring",
    4: "constrained by draught", 5: "moored", 6: "aground", 7: "fishing", 8: "sailing",
}
TYPES = {
    30: "fishing", 31: "towing", 32: "towing", 33: "dredging or underwater works", 34: "diving",
    35: "military", 36: "sailing", 37: "pleasure craft", 50: "pilot", 51: "search and rescue",
    52: "tug", 53: "port tender", 54: "anti-pollution", 55: "law enforcement", 58: "medical",
}
GROUPS = {4: "high-speed craft", 6: "passenger", 7: "cargo", 8: "tanker"}
WARSHIP = re.compile(r"\b(WARSHIP|NAVY)\b")
SMALL = 50  # metres: listed ships are nearly all large
NEAR_PORT = 80  # km from the destination: it is arriving or waiting its turn
NEAR_ANCHORED = 25  # km from three large ships at anchor or moored: a waiting area


def type_name(code: int | None) -> str | None:
    if code is None:
        return None
    return TYPES.get(code) or GROUPS.get(code // 10) or "other"


@lru_cache(maxsize=1)
def ports() -> dict[str, list]:
    """UN/LOCODE ports: code to name, latitude, longitude (the position can be missing)."""
    return json.loads((Path(__file__).parent / "ports.json").read_text("utf-8"))


def port(destination: str | None) -> dict[str, Any] | None:
    """The port meant by the free text that crews type: 'IT GOA', 'RUPRI>EGPSD', 'NLRTM ANCH'."""
    text = re.split(r"[>=]+", (destination or "").upper())[-1].strip()
    match = re.match(r"([A-Z]{2})[ .-]?([A-Z2-9]{3})\b", text)
    entry = ports().get(match[1] + match[2]) if match else None
    if not entry:
        return None
    return {"name": entry[0].title(), "country": match[1],
            "at": entry[1:3] if len(entry) > 1 else None}


def believable(p: dict[str, Any], listing: dict[str, Any]) -> bool:
    """Is it the listed ship, or a yacht whose crew typed the number of a tanker?"""
    if (p.get("name") or "").upper() in (n.upper() for n in listing["names"]):
        return True
    return p.get("type") not in PLEASURE and (p.get("length") or SMALL) >= SMALL


def category(p: dict[str, Any], listing: dict[str, Any] | None) -> str:
    if listing and LISTED & set(listing["status"]) and believable(p, listing):
        return "listed"
    if p.get("type") == 35 or WARSHIP.search(p.get("name") or ""):
        return "military"
    # A rescue boat matters when it goes out, not at its berth.
    if p.get("type") in (51, 55) and ((p.get("sog") or 0) >= 2 or (p.get("length") or 0) >= 50):
        return "authority"
    # Moored dredgers are not at work.
    if p.get("type") in (33, 34) and p.get("nav_status") != 5 and (p.get("length") or 0) >= 30:
        return "works"
    return "traffic"


def slow(p: dict[str, Any]) -> bool:
    """A large ship that says it is under way and barely moves."""
    return (p.get("nav_status") == 0 and (p.get("length") or 0) >= 80
            and 0.3 <= p.get("sog", 99) <= 4)


def waiting(
    p: dict[str, Any], at: tuple[float, float], anchored: list[tuple[float, float]]
) -> bool:
    """Slow for an ordinary reason: near its port, or where others wait too."""
    goal = port(p.get("destination"))
    if goal and goal["at"] and distance_km(*at, *goal["at"]) <= NEAR_PORT:
        return True
    near = 0
    for other in anchored:
        if abs(other[0] - at[0]) < 0.3 and distance_km(*at, *other) <= NEAR_ANCHORED:
            near += 1
            if near == 3:
                return True
    return False

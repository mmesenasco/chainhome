"""Who flies an aircraft: from the public list, else the country its transponder belongs to.

ICAO gives each country a block of addresses. The blocks below were checked against the operators
of the aircraft list. Private owners are never told: the list calls them only "Private".
"""

from __future__ import annotations

import bisect
from typing import Any

from .db import Database

BLOCKS = sorted((int(first, 16), int(last, 16), iso) for iso, first, last in (
    line.split() for line in """
EG 010000 017FFF
LY 018000 01FFFF
MA 020000 027FFF
TN 028000 02FFFF
QA 06A000 06A3FF
DZ 0A0000 0A7FFF
RU 100000 1FFFFF
IT 300000 33FFFF
ES 340000 37FFFF
FR 380000 3BFFFF
DE 3C0000 3FFFFF
GB 400000 43FFFF
AT 440000 447FFF
BE 448000 44FFFF
BG 450000 457FFF
DK 458000 45FFFF
FI 460000 467FFF
GR 468000 46FFFF
HU 470000 477FFF
NO 478000 47FFFF
NL 480000 487FFF
PL 488000 48FFFF
PT 490000 497FFF
CZ 498000 49FFFF
RO 4A0000 4A7FFF
SE 4A8000 4AFFFF
CH 4B0000 4B7FFF
TR 4B8000 4BFFFF
RS 4C0000 4C7FFF
CY 4C8000 4C83FF
IE 4CA000 4CAFFF
IS 4CC000 4CCFFF
LU 4D0000 4D03FF
MT 4D2000 4D23FF
HR 501C00 501FFF
LV 502C00 502FFF
LT 503C00 503FFF
SK 505C00 505FFF
SI 506C00 506FFF
UA 508000 50FFFF
BY 510000 5103FF
BA 513000 5133FF
ME 516000 5163FF
AZ 600800 600BFF
KW 706000 706FFF
SA 710000 717FFF
IL 738000 73FFFF
JO 740000 747FFF
IN 800000 83FFFF
AE 896000 896FFF
US A00000 AFFFFF
CA C00000 C3FFFF
""".split("\n") if line))
# Radio names that only one air force uses, for the aircraft that the list does not have.
CALLSIGNS = {
    ("IAM", "IT"): "Italian Air Force", ("GAF", "DE"): "German Air Force",
    ("CTM", "FR"): "French Air Force", ("FAF", "FR"): "French Air Force",
    ("RRR", "GB"): "Royal Air Force", ("AME", "ES"): "Spanish Air Force",
    ("PLF", "PL"): "Polish Air Force", ("RCH", "US"): "USAF",
}
STARTS = [first for first, *_ in BLOCKS]


def country(address: str) -> str | None:
    """The ISO code of the country, from the 24 bit address."""
    try:
        value = int(address, 16)
    except ValueError:
        return None
    i = bisect.bisect_right(STARTS, value) - 1
    return BLOCKS[i][2] if i >= 0 and value <= BLOCKS[i][1] else None


def who(db: Database, address: str, flight: str = "") -> dict[str, Any]:
    known = db.lookup("aircraft_list", address) or {}
    name = known.get("operator")
    name, land = None if name == "Private" else name, country(address)
    if not name and flight[3:4].isdigit():
        name = CALLSIGNS.get((flight[:3], land or ""))
    return {k: v for k, v in (("operator", name), ("country", land)) if v}

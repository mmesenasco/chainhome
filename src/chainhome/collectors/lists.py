"""Public lists that say who a ship or an aircraft is. Read once a day, never bundled.

Ships: the maritime collection of OpenSanctions, under CC BY-NC 4.0. It joins government
sanctions, port inspections and the "shadow fleet" research, by IMO number.
Aircraft: plane-alert-db, under ODbL 1.0, by ICAO address.
"""

from __future__ import annotations

import asyncio
import csv
import io
import time
from typing import Any

from ..collector import Collector
from ..db import Batch

SHIPS = "https://data.opensanctions.org/datasets/latest/maritime/maritime.csv"
AIRCRAFT = (
    "https://raw.githubusercontent.com/sdr-enthusiasts/plane-alert-db/main/plane-alert-db.csv"
)
# Whose list it is, by the start of the data set name.
LISTS = {
    "us_ofac": "United States", "eu_": "European Union", "gb_": "United Kingdom",
    "ch_": "Switzerland", "ca_": "Canada", "ua_": "Ukraine", "un_": "United Nations",
    "fr_": "France", "mc_": "Monaco", "be_": "Belgium", "kp_rusi": "RUSI, North Korea research",
}


def parse_ships(text: str) -> dict[str, Any]:
    ships: dict[str, dict[str, Any]] = {}
    for r in csv.DictReader(io.StringIO(text)):
        imo = r["imo"].removeprefix("IMO")
        if r["type"] != "VESSEL" or not imo.isdigit():
            continue
        risks = set(r["risk"].split(";"))
        entry = ships.setdefault(imo, {"status": [], "names": [], "lists": [], "url": r["url"]})
        for risk, status in (("sanction", "sanctioned"), ("mare.shadow", "shadow fleet"),
                             ("poi", "of interest"), ("mare.detained", "detained")):
            if risk in risks and status not in entry["status"]:
                entry["status"].append(status)
        if "sanction" in risks:
            entry["url"] = r["url"]
        if r["caption"] and r["caption"] not in entry["names"]:
            entry["names"].append(r["caption"])
        for name in r["datasets"].split(";"):
            label = next((v for k, v in LISTS.items() if name.startswith(k)), None)
            if label and "mou" not in name and label not in entry["lists"]:
                entry["lists"].append(label)
    return {imo: e for imo, e in ships.items() if e["status"]}


def parse_aircraft(text: str) -> dict[str, Any]:
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        tags = [t for k in ("$Tag 1", "$#Tag 2", "$#Tag 3") if (t := r[k])]
        out[r["$ICAO"].lower()] = {
            "operator": r["$Operator"], "model": r["$Type"], "category": r["Category"],
            "tags": tags, "link": r["$#Link"],
        }
    return out


class _List(Collector):
    interval = 86400
    max_data_age = 4 * 86400
    url: str
    least: int  # fewer entries than this means a broken download: keep the previous list

    def parse(self, text: str) -> dict[str, Any]:
        raise NotImplementedError

    async def collect(self) -> Batch:
        _, body, _ = await self.get(self.url)
        found = await asyncio.to_thread(self.parse, body.decode("utf-8"))
        if len(found) < self.least:
            raise ValueError(f"only {len(found)} entries, the previous list is kept")
        return Batch(reference=found, data_ts=int(time.time()), note=f"{len(found)} entries")


class ShipLists(_List):
    name = "ship_lists"
    attribution = "OpenSanctions, CC BY-NC 4.0"
    url = SHIPS
    least = 5000

    def parse(self, text: str) -> dict[str, Any]:
        return parse_ships(text)


class AircraftList(_List):
    name = "aircraft_list"
    attribution = "plane-alert-db by SDR-Enthusiasts, ODbL 1.0"
    url = AIRCRAFT
    least = 8000

    def parse(self, text: str) -> dict[str, Any]:
        return parse_aircraft(text)

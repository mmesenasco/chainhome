"""Everything known about one point: what happened around it, in time order."""

from __future__ import annotations

import json
import math
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from .db import Database
from .geo import cell, distance_km
from .infrastructure import contains, lines


@cache
def _countries() -> list[tuple[str, list[np.ndarray]]]:
    doc = json.loads((Path(__file__).parent / "static" / "countries.json").read_bytes())
    return [(f["properties"]["code"], [np.array(r, float) for r in lines(f["geometry"])])
            for f in doc["features"] if f["properties"].get("code")]


def country_of(lat: float, lon: float) -> str | None:
    return next((code for code, rings in _countries() if contains(rings, lat, lon)), None)


def look(db: Database, lat: float, lon: float, km: float, since: int, until: int,
         hidden: set[str]) -> dict[str, Any]:
    """Events, aircraft and ships within some kilometres, newest first."""
    d_lat, d_lon = km / 110, km / (111 * max(math.cos(math.radians(lat)), 0.05))
    box = (lat - d_lat, lat + d_lat, lon - d_lon, lon + d_lon)
    land = country_of(lat, lon)
    items = []

    def away(row: Any) -> float:
        return round(distance_km(lat, lon, row["lat"], row["lon"]), 1)

    for r in db.rows("SELECT * FROM events WHERE ts BETWEEN ? AND ? AND kind NOT IN "
                     "('internet_outage', 'space_weather', 'aircraft_nearby', 'lightning') "
                     "AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?", (since, until, *box)):
        if r["source"] not in hidden and (d := away(r)) <= km:
            items.append({"ts": r["ts"], "kind": r["kind"], "title": r["title"], "km": d,
                          "severity": r["severity"], "lat": r["lat"], "lon": r["lon"],
                          "uid": r["uid"]})
    # The name of an event is that of the source and the day it began.
    told = {i["uid"][:-11] for i in items if i["kind"] == "heat"}
    for r in db.rows("SELECT * FROM snapshot WHERE source='fires' AND ts BETWEEN ? AND ? "
                     "AND lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?", (since, until, *box)):
        if r["entity"] not in told and (d := away(r)) <= km:
            data = json.loads(r["data"])
            what = "Familiar heat source" if data["familiar"] else "New heat source"
            items.append({"ts": r["ts"], "kind": "heat", "title": f"{what}, {data['mw']:g} MW",
                          "km": d, "severity": 0, "lat": r["lat"], "lon": r["lon"]})
    # These have no exact place: they count for the whole country, or for everyone.
    wide: dict[tuple, dict[str, Any]] = {}
    for r in db.rows("SELECT * FROM events WHERE ts BETWEEN ? AND ? AND severity > 0 AND kind IN "
                     "('internet_outage', 'space_weather') ORDER BY ts", (since, until)):
        code = json.loads(r["data"]).get("country")
        if r["kind"] == "internet_outage" and (land is None or code != land):
            continue
        key = (r["kind"], r["title"])
        times = wide[key]["times"] + 1 if key in wide else 1
        wide[key] = {"ts": r["ts"], "kind": r["kind"], "title": r["title"], "times": times,
                     "severity": r["severity"],
                     "where": "whole country" if r["kind"] == "internet_outage" else "everywhere"}
    items += wide.values()

    passages: dict[tuple, dict[str, Any]] = {}
    for r in db.rows("SELECT * FROM tracks WHERE ts BETWEEN ? AND ? AND lat BETWEEN ? AND ? "
                     "AND lon BETWEEN ? AND ? ORDER BY ts", (since, until, *box)):
        if r["source"] in hidden or r["source"] == "meshmonitor" or (d := away(r)) > km:
            continue
        plane = r["source"].startswith("adsb")  # two sources can see the same aircraft
        key = ("aircraft" if plane else "ship", r["entity"])
        old = passages.get(key)
        data = json.loads(r["data"])
        passages[key] = {
            "ts": r["ts"], "since": old["since"] if old else r["ts"],
            "kind": key[0],
            "entity": r["entity"], "title": (data.get("flight") or data.get("reg")
                                             or data.get("name") or r["entity"]).strip(),
            "detail": data.get("role") or data.get("why"), "severity": 0,
            "km": min(d, old["km"]) if old else d, "lat": r["lat"], "lon": r["lon"],
        }
    items += passages.values()

    gnss = db.rows("SELECT SUM(degraded) AS bad, SUM(rated) AS rated, MAX(CASE WHEN degraded > 0 "
                   "THEN ts END) AS ts FROM cells WHERE source='adsb_area' AND cell=? "
                   "AND ts BETWEEN ? AND ?",
                   (cell(lat, lon), since, until))[0]
    if gnss["ts"] and gnss["bad"] >= 2 and gnss["bad"] / gnss["rated"] >= 0.05:
        items.append({"ts": gnss["ts"], "kind": "gnss", "severity": 1, "where": "in this square",
                      "title": f"Poor GNSS for {gnss['bad']} of {gnss['rated']} aircraft"})
    storm = [(r["ts"], r["total"], d) for r in db.rows(
        "SELECT ts, cell, total FROM cells WHERE source='lightning' AND ts BETWEEN ? AND ? "
        "AND CAST(cell AS REAL) BETWEEN ? AND ? "  # the text starts with the latitude
        "AND CAST(substr(cell, instr(cell, ',') + 1) AS REAL) BETWEEN ? AND ?",
        (since, until, *box))
        if (d := distance_km(lat, lon, *map(float, r["cell"].split(",")))) <= km]
    if storm:
        items.append({"ts": max(s[0] for s in storm), "since": min(s[0] for s in storm),
                      "kind": "lightning", "severity": 1, "km": round(min(s[2] for s in storm), 1),
                      "title": f"Lightning, up to {max(s[1] for s in storm)} flashes in 5 minutes"})
    items.sort(key=lambda x: x["ts"], reverse=True)
    return {"country": land, "items": items}

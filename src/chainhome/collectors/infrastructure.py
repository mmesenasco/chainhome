"""Submarine cables, pipelines, platforms, wind farms, military areas and nuclear plants.

TeleGeography draws every cable in the world with its name, but along schematic routes. EMODnet
publishes the surveyed routes of some cables, mostly French, without names, and the rest. Nothing
here is bundled: each installation downloads its own copy once a week.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from ..collector import Collector
from ..db import Batch
from ..infrastructure import lines, simplify

CABLES = "https://www.submarinecablemap.com/api/v3/cable/cable-geo.json"
LANDINGS = "https://www.submarinecablemap.com/api/v3/landing-point/landing-point-geo.json"
WFS = ("https://ows.emodnet-humanactivities.eu/wfs?service=WFS&version=2.0.0&request=GetFeature"
       "&outputFormat=application/json&srsName=EPSG:4326&typeName=emodnet:")
BOX = (-32.0, 25.0, 46.0, 73.0)  # west, south, east, north
IN_USE, NOT_IN_USE = "in use or not stated", "not in use"


def _cable(p: dict[str, Any]) -> dict[str, Any]:
    return {"id": p["id"], "name": p["name"]}


def _landing(p: dict[str, Any]) -> dict[str, Any]:
    return {"id": p["id"], "name": p["name"]}


def _sig(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["name"] or "Telecom cable", "status": p["status"] and IN_USE}


def _shom(p: dict[str, Any]) -> dict[str, Any]:  # status 4 of the S-57 standard for sea charts
    return {"id": p["inspireid"], "name": "Cable on French sea charts",
            "status": NOT_IN_USE if p["status"] == "4" else IN_USE}


def _pipeline(p: dict[str, Any]) -> dict[str, Any]:
    ends = " to ".join(x for x in (p["from_loc"], p["to_loc"]) if x)
    return {"name": p["name"] or ends or "Pipeline", "carries": p["medium"], "route": ends,
            "status": p["status"], "operator": p["operator"], "country": p["country"]}


def _platform(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["name"] or "Platform", "status": p["current_status"],
            "use": (p["function"] or "").capitalize(), "operator": p["operator"],
            "country": p["country"]}


def _wind(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["name"] or "Wind farm", "status": p["status"], "power_mw": p["power_mw"],
            "turbines": p["n_turbines"], "country": p["country"]}


def _military(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["type_1"] or "Military area", "status": p["status"], "country": p["country"],
            "also": p["type_2"]}


def _nuclear(p: dict[str, Any]) -> dict[str, Any]:
    return {"name": p["name"].title(), "status": p["status"], "country": p["country"]}


# What to call it, where it comes from, how to describe one, tolerance in degrees.
PARTS = (
    ("cable", CABLES, _cable, 0.005), ("landing", LANDINGS, _landing, 0),
    ("surveyed", WFS + "sigcables", _sig, 0.001), ("surveyed", WFS + "shomcables", _shom, 0.001),
    ("pipeline", WFS + "pipelines", _pipeline, 0.001),
    ("platform", WFS + "platforms", _platform, 0),
    ("wind", WFS + "windfarmspoly", _wind, 0.002),
    ("military", WFS + "militaryareaspoly", _military, 0.002),
    ("nuclear", WFS + "nuclear", _nuclear, 0),
)


def convert(kind: str, doc: dict[str, Any], describe: Any, tolerance: float) -> list[dict]:
    out = []
    west, south, east, north = BOX
    for f in doc["features"]:
        if not f["geometry"]:
            continue
        shapes = [x for x in lines(f["geometry"])
                  if any(west <= p[0] <= east and south <= p[1] <= north for p in x)]
        if not shapes:
            continue
        properties = {k: v for k, v in describe(f["properties"]).items() if v not in (None, "")}
        kind_of = f["geometry"]["type"]
        if kind_of == "Point":
            geometry = {"type": "Point", "coordinates": [round(x, 4) for x in shapes[0][0][:2]]}
        elif kind_of.endswith("Polygon"):
            parts = f["geometry"]["coordinates"]
            parts = [parts] if kind_of == "Polygon" else parts
            smaller = [[r for ring in part if len(r := simplify(ring, tolerance)) >= 4]
                       for part in parts]
            smaller = [part for part in smaller if part]
            if not smaller:
                continue
            geometry = {"type": "MultiPolygon", "coordinates": smaller}
        else:
            geometry = {"type": "MultiLineString",
                        "coordinates": [simplify(x, tolerance) for x in shapes]}
        out.append({"type": "Feature", "properties": {"kind": kind} | properties,
                    "geometry": geometry})
    if kind == "nuclear":  # one row for each reactor: keep one for each plant, the busiest state
        order = ("Operational", "Under construction", "Planned")
        out.sort(key=lambda f: order.index(s) if (s := f["properties"].get("status")) in order
                 else 9)
        plants: dict[str, dict] = {}
        for f in out:
            plants.setdefault(f["properties"]["name"], f)
        out = list(plants.values())
    return out


class Infrastructure(Collector):
    name = "infrastructure"
    interval = 7 * 86400
    max_data_age = 30 * 86400
    attribution = ("TeleGeography Submarine Cable Map, CC BY-NC-SA; EMODnet Human Activities, "
                   "Shom and national sources")

    async def collect(self) -> Batch:
        features, counts, missing = [], {}, []
        for kind, url, describe, tolerance in PARTS:
            try:
                async with self.session.get(url) as response:
                    response.raise_for_status()
                    body = await response.read()
                found = await asyncio.to_thread(
                    lambda b=body, k=kind, d=describe, t=tolerance: convert(k, json.loads(b), d, t))
            except Exception as exc:
                missing.append(f"{url.rsplit('/', 1)[-1].rsplit(':', 1)[-1]} {type(exc).__name__}")
                continue
            features += found
            counts[kind] = counts.get(kind, 0) + len(found)
        path = self.config.data_dir / "infrastructure.json"
        if missing and path.is_file():  # last week's complete copy is better than half of today's
            raise RuntimeError("kept the previous copy; missing " + ", ".join(missing))
        if not features:
            raise RuntimeError("nothing could be read: " + ", ".join(missing))
        part = path.with_suffix(".part")
        part.write_text(json.dumps({"type": "FeatureCollection", "features": features},
                                   ensure_ascii=False, separators=(",", ":")))
        part.replace(path)
        note = ", ".join(f"{n} {k}" for k, n in counts.items())
        return Batch(data_ts=int(time.time()), note=note + (
            "; PARTIAL, missing " + ", ".join(missing) if missing else ""))

"""Italian power plants that stand still, from the outage notices of the ENTSO-E platform.

A notice names the unit, how much it can make and how much is left, but not where it is: known
names are put in their town, the others are only listed. Some Italian units write kilowatts and
call them megawatts: no unit of the country goes beyond 2,000 MW, so larger numbers are divided.
"""

from __future__ import annotations

import io
import re
import time
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from typing import Any

from ..collector import parse_utc
from ..db import Batch, Event, Sample, Track
from .entsoe import CENTRE, ITALY, KINDS, STEP, Entsoe, bare, child, text

PAGE, PAGES = 200, 8  # notices in one answer, and answers at most
LARGEST = 2000  # MW
AHEAD = 7 * 86400
SMALL = 10  # MW: less than this is a trim, not a stop
GREAT = 300  # MW: a sudden stop worth telling
UNZIPPED = 3_000_000  # bytes of one notice: a real one has a few thousand
ONE_STEP = STEP | {"PT1M": 60, "PT5M": 300, "P1D": 86400}
# Part of the name of the unit, town, and where the town is.
TOWNS: dict[str, tuple[str, float, float]] = {
    "VOGHERA": ("Voghera", 44.99, 9.01), "ERBOGNONE": ("Ferrera Erbognone", 45.11, 8.87),
    "FERRERA": ("Ferrera Erbognone", 45.11, 8.87), "CASELLA": ("La Casella", 45.09, 9.48),
    "PIACENZA": ("Piacenza", 45.06, 9.70), "TAVAZZANO": ("Tavazzano", 45.33, 9.41),
    "TURBIGO": ("Turbigo", 45.53, 8.74), "CHIVASSO": ("Chivasso", 45.19, 7.89),
    "MONCALIERI": ("Moncalieri", 45.00, 7.68), "FERRARIS": ("Livorno Ferraris", 45.28, 8.08),
    "LEINI": ("Leini", 45.18, 7.71), "VADO": ("Vado Ligure", 44.27, 8.44),
    "TORINO": ("Torino", 45.07, 7.69), "ENTRACQUE": ("Entracque", 44.24, 7.40),
    "CASSANO": ("Cassano d’Adda", 45.53, 9.52), "MANTOVA": ("Mantova", 45.16, 10.79),
    "OSTIGLIA": ("Ostiglia", 45.07, 11.14), "SERMIDE": ("Sermide", 45.01, 11.30),
    "MINCIO": ("Ponti sul Mincio", 45.41, 10.69), "EDOLO": ("Edolo", 46.18, 10.33),
    "RONCOVAL": ("Roncovalgrande", 46.07, 8.73), "RAVENNA": ("Ravenna", 44.42, 12.20),
    "CORSINI": ("Porto Corsini", 44.49, 12.28), "FERRARA": ("Ferrara", 44.84, 11.62),
    "TORVISCOSA": ("Torviscosa", 45.82, 13.28), "MONFALCONE": ("Monfalcone", 45.81, 13.54),
    "FUSINA": ("Fusina", 45.43, 12.24), "MARGHERA": ("Marghera", 45.46, 12.23),
    "ROSIGNANO": ("Rosignano", 43.39, 10.44), "TORREVALDALIGA": ("Civitavecchia", 42.13, 11.76),
    "MONTALTO": ("Montalto di Castro", 42.35, 11.53), "APRILIA": ("Aprilia", 41.59, 12.65),
    "GISSI": ("Gissi", 42.02, 14.55), "TERMOLI": ("Termoli", 42.00, 15.00),
    "CANDELA": ("Candela", 41.14, 15.52), "SEVERO": ("San Severo", 41.69, 15.38),
    "MODUGNO": ("Modugno", 41.08, 16.78), "BRINDISI": ("Brindisi", 40.63, 17.94),
    "TEVEROLA": ("Teverola", 40.99, 14.21), "SPARANISE": ("Sparanise", 41.19, 14.10),
    "PRESENZANO": ("Presenzano", 41.37, 14.08), "NAPOLI": ("Napoli", 40.83, 14.25),
    "ALTOMONTE": ("Altomonte", 39.70, 16.13), "RIZZICONI": ("Rizziconi", 38.41, 15.96),
    "SIMERI": ("Simeri Crichi", 38.88, 16.68), "SCANDALE": ("Scandale", 39.12, 16.96),
    "PRIOLO": ("Priolo Gargallo", 37.16, 15.18), "TERMINI": ("Termini Imerese", 37.98, 13.70),
    "FIUME": ("Fiume Santo", 40.85, 8.30), "SULCIS": ("Portovesme", 39.20, 8.40),
    "SARROCH": ("Sarroch", 39.07, 9.01),
}


def notices(body: bytes) -> list[bytes]:
    """The documents of an answer: none, if ENTSO-E says that nothing matches."""
    if body[:2] != b"PK":
        if b"No matching data" in body:
            return []
        why = re.search(rb"<text>([^<]*)", body)
        raise ValueError("ENTSO-E: " + (why[1].decode("utf-8", "replace")[:120] if why
                                        else "not the outages it was asked for"))
    out = []
    with zipfile.ZipFile(io.BytesIO(body)) as box:
        for one in box.infolist()[:2 * PAGE]:
            if one.filename.lower().endswith(".xml") and one.file_size <= UNZIPPED:
                out.append(box.read(one))
    return out


def left(series: ET.Element) -> Iterator[tuple[int, int, float]]:
    """From when to when, and what the unit can still make."""
    for period in (n for n in series if bare(n.tag) == "Available_Period"):
        start, end = (parse_utc(text(period, "timeInterval", k).replace("Z", "+00:00"))
                      for k in ("start", "end"))
        step = ONE_STEP.get(text(period, "resolution"))
        points = sorted((int(text(p, "position")), float(text(p, "quantity")))
                        for p in period if bare(p.tag) == "Point")
        for i, (position, quantity) in enumerate(points):
            if step is None and len(points) > 1:
                break  # an unknown step: better nothing than a wrong hour
            begins = start + (position - 1) * (step or 0)
            ends = start + (points[i + 1][0] - 1) * step if i + 1 < len(points) else end
            yield begins, ends, quantity


def outage(body: bytes) -> dict[str, Any] | None:
    """One notice in force, or None if it was called off or cannot be read."""
    if re.search(rb"<!(DOCTYPE|ENTITY)", body[:2000]):
        return None
    root = ET.fromstring(body)  # noqa: S314
    if text(root, "docStatus", "value") in ("A09", "A13"):  # cancelled, withdrawn
        return None
    series = [n for n in root if bare(n.tag) == "TimeSeries"]
    if not series:
        return None
    unit = "production_RegisteredResource"
    first = series[0]
    power = text(first, f"{unit}.pSRType.powerSystemResources.nominalP")
    name = text(first, f"{unit}.pSRType.powerSystemResources.name") or text(first, f"{unit}.name")
    if not power or not name:
        return None
    nominal = float(power)
    steps = sorted(p for one in series for p in left(one))
    scale = 1000 if nominal > LARGEST else 1
    if any(q > 1.2 * nominal / scale for *_, q in steps):  # the rest in kilowatts too
        steps = [(a, b, q / 1000) for a, b, q in steps]
    nominal /= scale
    return {"id": text(root, "mRID"), "version": int(text(root, "revisionNumber") or 0),
            "name": " ".join(name.split()), "nominal": round(nominal),
            "kind": KINDS.get(text(first, f"{unit}.pSRType.psrType"), "other"),
            "forced": text(first, "businessType") == "A54", "steps": steps} \
        if steps and nominal >= SMALL and child(first, "businessType") is not None else None


def town(name: str) -> tuple[str, float, float] | None:
    flat = re.sub(r"[^A-Z]", "", name.upper())
    return next((place for key, place in TOWNS.items() if key in flat), None)


class Plants(Entsoe):
    name = "plants"
    interval = 1800
    max_data_age = 6 * 3600
    sample_days = 730

    async def collect(self) -> Batch:
        now = int(time.time())
        found: list[bytes] = []
        for page in range(PAGES):
            part = notices(await self.ask(
                now - 3600, now + AHEAD, documentType="A80", biddingZone_Domain=ITALY,
                offset=str(page * PAGE)))
            found += part
            if len(part) < PAGE:
                break
        return self.stopped(found, now)

    def stopped(self, documents: list[bytes], now: int) -> Batch:
        best: dict[str, dict[str, Any]] = {}
        unread = 0
        for body in documents:
            try:
                one = outage(body)
            except (ET.ParseError, ValueError, KeyError):
                unread += 1
                continue
            if one and one["version"] >= best.get(one["id"], {"version": -1})["version"]:
                best[one["id"]] = one
        if documents and unread == len(documents):
            raise ValueError("none of the notices can be read: their form may have changed")
        # A unit can have several notices at once: the one that takes most away counts.
        units: dict[str, dict[str, Any]] = {}
        soon: dict[str, dict[str, Any]] = {}
        for one in best.values():
            for start, end, rest in one["steps"]:
                gone = round(one["nominal"] - rest)
                if gone < SMALL or end <= now:
                    continue
                group = units if start <= now else soon
                was = group.get(one["name"])
                if not was or (gone > was["gone"] if group is units else start < was["since"]):
                    group[one["name"]] = {k: one[k] for k in ("name", "nominal", "kind", "forced")
                                          } | {"gone": gone, "since": min(
                                              one["steps"][0][0], start) if group is units
                                              else start, "until": end}
        batch = Batch(data_ts=now, snapshot=[])
        for state, group in (("now", units), ("soon", soon)):
            for name, one in group.items():
                if state == "soon" and (name in units or one["gone"] < 100):
                    continue
                place = town(name)
                where = place[1:] if place else CENTRE
                batch.snapshot.append(Track(f"{state}/{name}"[:90], now, *where, one | {
                    "layer": "plant", "state": state, "town": place[0] if place else None}))
                if state == "now" and one["forced"] and one["gone"] >= GREAT \
                        and now - one["since"] < 86400:
                    batch.events.append(Event(
                        uid=f"{name}-{one['since']}"[:120], kind="plant_down", ts=one["since"],
                        severity=1, lat=where[0], lon=where[1],
                        title=f"Power plant stopped: {name}, {one['gone']} MW less",
                        data={"unit": name, "gone": one["gone"], "nominal": one["nominal"], "until":
                              one["until"], "fuel": one["kind"], "town": place and place[0]}))
        for forced, series in ((True, "gone/forced"), (False, "gone/planned")):
            batch.samples.append(Sample(series, now, sum(
                u["gone"] for u in units.values() if u["forced"] is forced)))
        gone = sum(u["gone"] for u in units.values())
        sudden = [u for u in units.values() if u["forced"]]
        batch.note = (f"{len(units)} units stopped or reduced, {gone / 1000:.1f} GW; "
                      f"{len(sudden)} without warning")
        if unread:
            batch.note += f"; PARTIAL, {unread} notices not read"
        return batch


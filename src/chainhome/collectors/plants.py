"""Italian power plants that stand still, from the outage notices of the ENTSO-E platform.

A notice names the unit by a code, how much it can make and how much is left, but not where it
is: known codes are put where their plant is, the others are only listed. Some Italian units write
kilowatts and call them megawatts: no unit of the country goes beyond 2,000 MW, so larger numbers
are divided.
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
GREAT = 500  # MW: a sudden stop worth telling
UNZIPPED = 3_000_000  # bytes of one notice: a real one has a few thousand
ONE_STEP = STEP | {"PT1M": 60, "PT5M": 300, "P1D": 86400}
# How the code of a unit begins, without "UP_", signs and digits: the plant, and where it is.
# Codes from the list of production units of Terna; places from powerplantmatching (CC BY 4.0).
PLACES: dict[str, tuple[str, float, float]] = {
    "TAVAZZANO": ("Tavazzano", 45.33, 9.44),
    "CNTRLDSCND": ("Scandale", 39.10, 17.03),
    "SCANDALE": ("Scandale", 39.10, 17.03),
    "NAPOLIL": ("Napoli Levante", 40.83, 14.30),
    "LEVANTE": ("Marghera Levante", 45.45, 12.26),
    "TORREVALN": ("Torrevaldaliga Nord", 42.13, 11.76),
    "TORREVALD": ("Torrevaldaliga Sud", 42.12, 11.76),
    "TRRVLDLIGA": ("Torrevaldaliga Sud", 42.12, 11.76),
    "BRNDSSUDCE": ("Brindisi Sud", 40.56, 18.03),
    "BRINDISI": ("Brindisi Nord", 40.64, 17.98),
    "NPWRBRNDSI": ("Brindisi, Enipower", 40.63, 17.99),
    "NPWRFRRRRB": ("Ferrera Erbognone", 45.10, 8.87),
    "NPWRRVENNA": ("Ravenna", 44.45, 12.24),
    "NPWRMNTOVA": ("Mantova", 45.15, 10.83),
    "SCTNPWPFRR": ("Ferrara", 44.86, 11.59),
    "NCTLVRNFRR": ("Livorno Ferraris", 45.28, 8.08),
    "FUSINA": ("Fusina", 45.43, 12.25),
    "FIUMESANT": ("Fiume Santo", 40.85, 8.31),
    "OSTIGLIA": ("Ostiglia", 45.06, 11.14),
    "SERMIDE": ("Sermide", 45.03, 11.25),
    "LACASELL": ("La Casella", 45.09, 9.48),
    "PIACENZA": ("Piacenza", 45.05, 9.71),
    "TURBIGO": ("Turbigo", 45.52, 8.74),
    "CHIVASSO": ("Chivasso", 45.19, 7.90),
    "CASSANO": ("Cassano d’Adda", 45.51, 9.51),
    "MONCAL": ("Moncalieri", 44.99, 7.68),
    "VOGHERA": ("Voghera", 45.03, 8.97),
    "LEINI": ("Leini", 45.16, 7.75),
    "CTEDELM": ("Ponti sul Mincio", 45.40, 10.71),
    "VADOTERM": ("Vado Ligure", 44.28, 8.43),
    "SPEZIA": ("La Spezia", 44.11, 9.88),
    "GENOVAT": ("Genova", 44.40, 8.90),
    "ETQ": ("Entracque", 44.18, 7.42),
    "RONCOVALG": ("Roncovalgrande", 46.07, 8.73),
    "EDOLO": ("Edolo", 46.17, 10.34),
    "PREMGROSIO": ("Grosio e Premadio", 46.29, 10.27),
    "MONFALCO": ("Monfalcone", 45.80, 13.55),
    "TORVISCOSA": ("Torviscosa", 45.82, 13.29),
    "PORTOCOR": ("Porto Corsini", 44.48, 12.27),
    "PORTOMAR": ("Porto Marghera", 45.46, 12.23),
    "AZOTATI": ("Marghera Azotati", 45.45, 12.22),
    "PORTOVIR": ("Porto Viro", 45.02, 12.24),
    "SARMATO": ("Sarmato", 45.05, 9.51),
    "SSTSNGVNN": ("Sesto San Giovanni", 45.54, 9.25),
    "SBARBARA": ("Santa Barbara, Cavriglia", 43.56, 11.48),
    "PIETRAFIT": ("Pietrafitta", 43.00, 12.20),
    "BASTARDO": ("Gualdo Cattaneo", 42.90, 12.54),
    "ROSELECTRA": ("Rosignano", 43.38, 10.45),
    "ROSIGNANO": ("Rosignano", 43.38, 10.45),
    "LIVORNOM": ("Livorno", 43.58, 10.34),
    "PIOMBINO": ("Piombino", 42.94, 10.54),
    "BARGI": ("Bargi, Suviana", 44.12, 11.04),
    "JESI": ("Jesi", 43.55, 13.29),
    "MONTALTO": ("Montalto di Castro", 42.36, 11.54),
    "TORDIVA": ("Roma, Tor di Valle", 41.81, 12.42),
    "APRILIA": ("Aprilia", 41.56, 12.63),
    "GALLETO": ("Galleto", 42.55, 12.70),
    "BUSSI": ("Bussi", 42.20, 13.84),
    "GISSI": ("Gissi", 42.05, 14.56),
    "NRGAMOLISE": ("Termoli", 41.94, 15.00),
    "LARINO": ("Larino", 41.82, 14.97),
    "CANDELA": ("Candela", 41.20, 15.48),
    "SRGNPGLCNT": ("Modugno", 41.10, 16.76),
    "CNTRLDTVRL": ("Teverola", 41.01, 14.23),
    "SPARANISE": ("Sparanise", 41.18, 14.11),
    "PRESENZAN": ("Presenzano", 41.39, 14.09),
    "CAPRIATI": ("Capriati a Volturno", 41.48, 14.13),
    "MADDALONI": ("Maddaloni", 41.03, 14.38),
    "GIUGLIANO": ("Giugliano", 40.96, 14.11),
    "SMRICRICHI": ("Simeri Crichi", 38.88, 16.66),
    "RIZZICONI": ("Rizziconi", 38.45, 15.99),
    "ALTOMONTE": ("Altomonte", 39.71, 16.21),
    "ROSSANO": ("Rossano", 39.62, 16.61),
    "TIMPAGRAN": ("Timpagrande", 39.18, 16.78),
    "ORICHELLA": ("Orichella", 39.19, 16.73),
    "MUCONE": ("Mucone", 39.47, 16.41),
    "PRIOLO": ("Priolo Gargallo, Archimede", 37.14, 15.22),
    "ANAPO": ("Priolo Gargallo, Anapo", 37.11, 15.15),
    "AUGUSTA": ("Augusta", 37.21, 15.17),
    "SFDEL": ("San Filippo del Mela", 38.20, 15.28),
    "TERMINII": ("Termini Imerese", 37.97, 13.75),
    "TERMINI": ("Termini Imerese", 37.97, 13.75),
    "TRAPANI": ("Trapani", 37.88, 12.59),
    "PORTOEMP": ("Porto Empedocle", 37.29, 13.52),
    "GUADALAMI": ("Guadalami", 37.87, 13.34),
    "SULCIS": ("Portovesme, Sulcis", 39.20, 8.40),
    "PORTOSCU": ("Portoscuso", 39.20, 8.40),
    "SARROCH": ("Sarroch", 39.08, 9.02),
    "ASSEMINI": ("Assemini", 39.23, 9.00),
    "STTNNRGSRL": ("Ottana", 40.23, 9.04),
    "TALORO": ("Taloro", 40.13, 9.14),
    "SMASSCL": ("Santa Massenza", 46.07, 10.98),
    "SFIORANO": ("San Fiorano", 46.04, 10.35),
    "SGIACOMO": ("San Giacomo al Vomano", 42.56, 13.56),
    "PROVVIDEN": ("Provvidenza", 42.51, 13.41),
    "MONTORIO": ("Montorio al Vomano", 42.59, 13.71),
    "LANZADA": ("Lanzada", 46.27, 9.88),
    "CIMEGO": ("Cimego", 45.92, 10.63),
    "GARGNANO": ("Gargnano", 45.70, 10.69),
    "RIVADEL": ("Riva del Garda", 45.88, 10.84),
    "FADALTO": ("Fadalto", 46.07, 12.33),
    "SOVERZENE": ("Soverzene", 46.20, 12.30),
    "SOMPLAGO": ("Somplago", 46.34, 13.07),
    "VENAUS": ("Venaus", 45.16, 7.01),
    "PNTVENTOUX": ("Pont Ventoux", 45.15, 7.02),
    "ROSONE": ("Rosone", 45.44, 7.42),
    "VALPELLIN": ("Valpelline", 45.83, 7.33),
    "SLDGLRENZA": ("Glorenza", 46.67, 10.58),
    "CNTRLNTRNO": ("Naturno", 46.65, 10.99),
    "LESSANDRIA": ("Alessandria", 44.91, 8.61),
    "CARPITUR": ("Carpi", 44.78, 10.88),
    "CMRTPICENA": ("Camerata Picena", 43.58, 13.35),
    "CAMPOMARI": ("Campomarino", 41.96, 15.03),
    "CNTRLLTTRG": ("Gorizia", 45.94, 13.62),
    "TORINONORD": ("Torino Nord", 45.10, 7.61),
    "TURANO": ("Turano Lodigiano", 45.23, 9.64),
    "SANSEVERO": ("San Severo", 41.63, 15.42),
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
    flat = re.sub(r"[^A-Z]", "", re.sub(r"^UP[_ ]", "", name.upper()))
    known = [key for key in PLACES if flat.startswith(key)]
    return PLACES[max(known, key=len)] if known else None


class Plants(Entsoe):
    name = "plants"
    attribution = "ENTSO-E Transparency Platform; places from powerplantmatching, CC BY 4.0"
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


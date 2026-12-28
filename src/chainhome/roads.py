"""Finds on the map a place described in words by the Italian traffic service.

The bulletins name junctions exactly as the national RDS-TMC table does, and the table has their
coordinates. It is published by CCISS without terms of use, so it is not bundled: each installation
downloads its own copy.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

from .cities import CITIES
from .geo import distance_km

OFFSET = re.compile(r"(\d+(?: \d+)?) (km|m) (dopo|prima di) (?:\w+ ){0,3}$")
STREET = re.compile(r" (via|viale|corso|piazza|piazzale|largo|strada|vicolo|lungo\w+|galleria|"
                    r"ponte|sp\d+|ss\d+|sr\d+)\b")
LONGEST = 80  # km between two named junctions; more means a wrong match
MOST_BYTES = 40_000_000


def plain(text: str) -> str:
    """Lower case letters and digits only, one space between words."""
    ascii_text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


def parse_table(archive: bytes) -> dict[str, Any]:
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        if sum(i.file_size for i in z.infolist()) > MOST_BYTES:
            raise ValueError("the table is larger than expected")

        def table(name: str) -> list[dict[str, str]]:
            entry = next(i for i in z.namelist() if i.upper().endswith(f"/{name}.DAT")
                         or i.upper() == f"{name}.DAT")
            text = z.read(entry).decode("utf-8-sig")
            return list(csv.DictReader(io.StringIO(text), delimiter=";", quoting=csv.QUOTE_NONE))

        names = {r["NID"]: r["NAME"] for r in table("NAMES")}
        segment_road = {r["LCD"]: r["ROA_LCD"] for r in table("SEGMENTS")}
        roads: dict[str, set[str]] = defaultdict(set)
        for r in table("ROADS"):
            number, ends = r["ROADNUMBER"], [names.get(r[k], "") for k in ("N1ID", "N2ID")]
            for label in (number, names.get(r["RNID"], ""), f"{number} {names.get(r['RNID'], '')}",
                          f"{number} {ends[0]} {ends[1]}"):
                if plain(label):
                    roads[plain(label)].add(r["LCD"])
        points: dict[str, dict[str, list[float]]] = defaultdict(dict)
        towns: dict[str, list[list[float]]] = defaultdict(list)
        for p in table("POINTS"):
            if not p["XCOORD"] or not p["YCOORD"]:
                continue
            at = [int(p["YCOORD"]) / 1e5, int(p["XCOORD"]) / 1e5]
            road = p["ROA_LCD"] or segment_road.get(p["SEG_LCD"], "")
            name = plain(names.get(p["N1ID"], ""))
            if road and name:
                points[road][name] = at
            if name:
                towns[name].append(at)
    # A junction with the plain name of a town is in or near it; if they are far apart the name is
    # not unique.
    centres = {name: places[0] for name, places in towns.items()
               if all(distance_km(*places[0], *p) < 10 for p in places)}
    centres |= {plain(name): [float(lat), float(lon)] for name, lat, lon in CITIES}
    if len(points) < 100:
        raise ValueError("the table has changed shape")
    return {"roads": {k: sorted(v) for k, v in roads.items()}, "points": points, "towns": centres}


class Gazetteer:
    def __init__(self, table: dict[str, Any]) -> None:
        self.roads, self.points, self.towns = table["roads"], table["points"], table["towns"]

    @classmethod
    def read(cls, path: Path) -> Gazetteer:
        return cls(json.loads(path.read_text("utf-8")))

    def _road(self, title: str) -> dict[str, list[float]]:
        words = plain(title)
        codes = self.roads.get(words) or self.roads.get(words.split(" ")[0], [])
        return {name: at for code in codes for name, at in self.points.get(code, {}).items()}

    def find(self, title: str, text: str) -> list[list[float]] | None:
        """One or two [latitude, longitude]: a place, or the two ends of a stretch of road."""
        words = f" {plain(text.split(' in direzione ')[0])} "
        found: list[tuple[int, int, str]] = []
        names = self._road(title)
        for name in sorted(names, key=len, reverse=True):
            at = words.find(f" {name} ")
            if at >= 0 and all(at >= end or at + len(name) + 1 <= start for start, end, _ in found):
                found.append((at, at + len(name) + 1, name))
        if not found:
            return None
        # Names hidden inside a longer one, such as a town of a junction, are already left out.
        found = sorted(found)[:2] if " tra " in words else sorted(found)[:1]
        ends = [names[name] for _, _, name in found]
        if len(ends) == 1 or distance_km(*ends[0], *ends[1]) > LONGEST:
            return ends[:1]
        length = max(distance_km(*ends[0], *ends[1]), 0.1)
        moved = []
        for i, (start, _, _) in enumerate(found):
            here, other = ends[i], ends[1 - i]
            shift = OFFSET.search(words[:start + 1])
            part = 0.0
            if shift:
                far = float(shift[1].replace(" ", ".")) / (1 if shift[2] == "km" else 1000)
                part = min(far / length, 0.95)
            moved.append([round(h + (o - h) * part, 5) for h, o in zip(here, other, strict=True)])
        return moved

    def town(self, title: str) -> list[float] | None:
        """The town a street belongs to, from titles such as 'Genova Via Donghi'."""
        cut = STREET.search(plain(title))
        return self.towns.get(plain(title)[:cut.start()]) if cut else None

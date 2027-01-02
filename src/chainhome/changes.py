"""What has changed in the last hours in the north-west: what is new, over, worse or better.

It is worked out from what is already recorded, so it does not matter whether a page was open. A
notice that is only rewritten ("queue for 1 km", then "for 2 km") is still the same notice. Small
moves are left out: a list of everything that moves would say nothing.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .collectors.measured import AIR
from .config import Config
from .db import Database
from .geo import distance_km

HOURS = (1, 3, 12, 24)
REACH = 200  # km from home
ROME = ZoneInfo("Europe/Rome")
MINUTES = 60
# How long after its last reading a notice is taken as over.
SILENT = {"road": 25 * MINUTES, "power_cut": 75 * MINUTES, "rail": 45 * MINUTES}
RISE, NEAR_RIVER = 0.3, 110  # metres, km
LATE, WARMER, GALE = 3, 4, 50  # trains, degrees, km/h
TOWN = 30  # km: farther than this a street of a town does not matter, only numbered roads
SKY = {"wind": r"\bvento\b", "snow": r"\bnev[ei]|ghiaccio|catene", "fog": r"\bnebbia",
       "rain": r"\bpioggia|allagament|nubifragi"}
RANK = {"new": 0, "worse": 1, "better": 2, "over": 3, "change": 4}


def _road(title: str) -> str:
    """The number of a road, however it is written."""
    m = re.search(r"\b(A|T|SS|SP|SR|R|RA)\s?0*(\d+)", title)
    return f"{m[1]}{m[2]}" if m else ""


def _sky(text: str) -> str:
    """Bad weather on a road: the same wind on ten stretches is one thing."""
    return next((k for k, words in SKY.items() if re.search(words, text.lower())), "")


class Changes:
    def __init__(self, db: Database, config: Config, now: int, hours: int) -> None:
        self.db, self.c, self.now, self.then = db, config, now, now - hours * 3600
        self.out: list[dict[str, Any]] = []

    def km(self, lat: float, lon: float) -> float:
        return distance_km(self.c.lat, self.c.lon, lat, lon)

    def add(self, what: str, way: str, **more: Any) -> None:
        one = {"what": what, "way": way} | {k: v for k, v in more.items() if v is not None}
        if "lat" in one:
            one["km"] = round(self.km(one["lat"], one["lon"]))
        self.out.append(one)

    def series(self, source: str, series: str, first: int) -> list[tuple[int, float]]:
        return [(r["ts"], r["value"]) for r in self.db.rows(
            "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts>=? AND ts<=? "
            "ORDER BY ts", (source, series, first, self.now))]

    def pair(self, source: str, series: str, old: int) -> tuple[float, float, int] | None:
        """The value then and the value now, if there is a fresh one of each."""
        rows = self.series(source, series, self.then - old)
        before = [r for r in rows if r[0] <= self.then]
        if not before or rows[-1][0] <= self.then or self.now - rows[-1][0] > old:
            return None
        return before[-1][1], rows[-1][1], rows[-1][0]

    # ---- notices that begin and end ----
    def notices(self, kind: str, what: str, worth: Any, same: Any) -> None:
        seen = self.db.rows("SELECT MAX(last_seen) AS t FROM events WHERE kind=?", (kind,))[0]["t"]
        if not seen or self.now - seen > 3 * 3600:
            return  # the source is silent: nothing can be said to be over
        groups: dict[Any, list[dict[str, Any]]] = {}
        for r in self.db.rows("SELECT * FROM events WHERE kind=? AND last_seen>=? AND lat NOTNULL",
                              (kind, self.then)):
            e = dict(r) | {"data": json.loads(r["data"])}
            if self.km(e["lat"], e["lon"]) <= REACH and worth(e):
                groups.setdefault(same(e), []).append(e)
        for rows in groups.values():
            rows.sort(key=lambda e: e["last_seen"])
            # A notice may reach us long after the thing began.
            last, first = rows[-1], min(min(e["first_seen"], e["data"].get("start") or e["ts"])
                                        for e in rows)
            there_then, there_now = first <= self.then, seen - last["last_seen"] <= SILENT[kind]
            if there_then == there_now:
                continue
            self.add(what, "new" if there_now else "over",
                     at=first if there_now else last["last_seen"], lat=last["lat"],
                     lon=last["lon"], title=last["title"], data={k: last["data"].get(k) for k in (
                         "road", "what", "closed", "text", "customers", "line") if
                         last["data"].get(k) is not None}, grave=last["severity"])

    def roads(self) -> None:
        def worth(e: dict[str, Any]) -> bool:
            return (e["severity"] >= 1 or e["data"].get("what") == "queue") and (
                bool(_road(e["data"].get("road", ""))) or self.km(e["lat"], e["lon"]) <= TOWN)

        def same(e: dict[str, Any]) -> tuple[Any, ...]:
            road, sky = _road(e["data"].get("road", "")), _sky(e["data"].get("text", ""))
            if e["data"].get("closed"):  # several notices tell the same closure
                return road, "closed", round(e["lat"]), round(e["lon"])
            if sky:
                return road, sky
            return road, e["data"].get("what"), round(e["lat"] * 5), round(e["lon"] * 4)
        self.notices("road", "road", worth, same)
        merged: dict[tuple[str, str], dict[str, Any]] = {}
        for one in [o for o in self.out if o["what"] == "road" and not o["data"].get("closed")]:
            if not (sky := _sky(one["data"].get("text", ""))):
                continue
            self.out.remove(one)
            road = _road(one["data"].get("road", "")) or one["data"].get("road", "")
            there = merged.get((sky, one["way"]))
            if there is None:
                merged[sky, one["way"]] = {**one, "what": "sky", "sky": sky, "roads": [(
                    one["km"], road)]}
            else:
                nearer = one if one["km"] < there["km"] else there
                there |= {k: nearer[k] for k in ("km", "lat", "lon")}
                there["at"] = max(there["at"], one["at"])
                there["roads"].append((one["km"], road))
        for one in merged.values():
            one["roads"] = list(dict.fromkeys(road for _, road in sorted(one["roads"])))
            del one["title"], one["data"]
            self.out.append(one)

    def cuts(self) -> None:
        self.notices("power_cut", "power", lambda e: e["data"].get("customers", 0) >= 50,
                     lambda e: e["uid"])

    def trains(self) -> None:
        if found := self.pair("trains", "late", 1800):
            before, after, ts = found
            if abs(after - before) >= LATE:
                self.add("trains", "worse" if after > before else "better", at=ts,
                         old=round(before), new=round(after))

    # ---- measures ----
    def rivers(self) -> None:
        for r in self.db.rows("SELECT * FROM places WHERE series LIKE 'level_m/%'"):
            away = self.km(r["lat"], r["lon"])
            if away > NEAR_RIVER:  # as far as the tile of the rivers looks
                continue
            found = self.pair(r["source"], r["series"], 3 * 3600)
            if not found:
                continue
            (before, after, ts), about = found, json.loads(r["data"] or "{}")
            limits = [v for v in about.get("thresholds") or [] if v is not None]
            old, new = (sum(v >= x for x in limits) for v in (before, after))
            if old == new and abs(after - before) < RISE:
                continue
            way = "worse" if after > before else "better"
            self.add("river", way, at=ts, old=round(before, 2), new=round(after, 2),
                     lat=r["lat"], lon=r["lon"], name=r["name"], series=r["series"],
                     river=about.get("river"),
                     level=new, was=old, grave=new if way == "worse" else 0)

    def weather(self) -> None:
        near = sorted((self.km(r["lat"], r["lon"]), r["series"], r["name"], r["lat"], r["lon"])
                      for r in self.db.rows("SELECT * FROM places WHERE source='arpa_stations' "
                                            "AND series LIKE 'temp/%'"))
        for km, series, name, lat, lon in near[:4]:
            found = self.pair("arpa_stations", series, 3 * 3600) if km < 30 else None
            if found:
                if abs(found[1] - found[0]) >= WARMER:
                    self.add("temp", "change", at=found[2], old=round(found[0], 1),
                             new=round(found[1], 1), name=name, lat=lat, lon=lon)
                break
        top: tuple[float, dict[str, Any]] | None = None
        for r in self.db.rows("SELECT * FROM places WHERE series LIKE 'kmh/%' "
                              "OR (source='arpa_stations' AND series LIKE 'gust/%')"):
            if self.km(r["lat"], r["lon"]) > REACH:
                continue
            found = self.pair(r["source"], r["series"], 3 * 3600)
            if not found:
                continue
            before, after, ts = found
            if max(before, after) < GALE or abs(after - before) < 15:
                continue
            if top is None or max(before, after) > top[0]:
                top = max(before, after), {
                    "way": "worse" if after > before else "better", "at": ts,
                    "old": round(before), "new": round(after), "name": r["name"],
                    "lat": r["lat"], "lon": r["lon"], "grave": 1 if after > before else 0}
        if top:
            self.add("wind", **top[1])

    def air(self) -> None:
        steps = {"pm2_5": "pm2_5", "pm10": "pm10", "nitrogen_dioxide": "no2", "ozone": "o3"}
        limits = {f: limits for f, limits, _ in AIR.values() if limits}

        def level(at: int) -> int | None:
            found = []
            for name, field in steps.items():
                rows = [v for ts, v in self.series("air", f"{name}/home", at - 4 * 3600)
                        if ts <= at]
                if rows:
                    found.append(max(i for i, low in enumerate(limits[field])
                                     if rows[-1] >= low or i == 0))
            return max(found) if found else None
        before, after = level(self.then), level(self.now)
        if before is not None and after is not None and before != after:
            self.add("air", "worse" if after > before else "better", at=self.now, old=before,
                     new=after)

    def alerts(self) -> None:
        """The worst colour of each day, as it was known then and as it is known now."""
        days: dict[str, list[int]] = {}
        today = datetime.fromtimestamp(self.now, ROME).date().isoformat()
        for r in self.db.rows("SELECT lat, lon, severity, first_seen, data FROM events WHERE "
                              "kind='weather_alert' AND ts>? AND lat NOTNULL",
                              (self.now - 3 * 86400,)):
            valid = json.loads(r["data"]).get("valid", "")
            if valid < today or self.km(r["lat"], r["lon"]) > REACH:
                continue
            one = days.setdefault(valid, [0, 0])
            one[1] = max(one[1], r["severity"])
            if r["first_seen"] <= self.then:
                one[0] = max(one[0], r["severity"])
        for valid, (before, after) in sorted(days.items()):
            if after > before:
                self.add("alert", "worse", at=self.now, day=valid, old=before, new=after,
                         grave=after)

    def quakes(self) -> None:
        for r in self.db.rows("SELECT * FROM events WHERE kind='earthquake' AND ts>? AND "
                              "lat NOTNULL", (self.then,)):
            size = json.loads(r["data"]).get("magnitude") or 0
            if size >= 2 and self.km(r["lat"], r["lon"]) <= REACH:
                self.add("quake", "new", at=r["ts"], lat=r["lat"], lon=r["lon"], new=size,
                         title=r["title"], grave=int(size >= 3) + int(size >= 4))

    def network(self) -> None:
        if (found := self.pair("home_line", "up", 1800)) and found[0] != found[1]:
            self.add("line", "better" if found[1] else "worse", at=found[2],
                     grave=0 if found[1] else 2)
        for r in self.db.rows("SELECT DISTINCT series FROM samples WHERE source='services' AND "
                              "series LIKE 'level/%' AND ts>?", (self.then,)):
            found = self.pair("services", r["series"], 2 * 3600)
            if found and found[0] != found[1]:
                self.add("service", "worse" if found[1] > found[0] else "better", at=found[2],
                         name=r["series"].split("/", 1)[1], old=round(found[0]),
                         new=round(found[1]))

    def situations(self) -> None:
        for r in self.db.rows("SELECT * FROM situations WHERE start>=? OR closed>=?",
                              (self.then, self.then)):
            new = r["closed"] is None
            if (not new and r["start"] >= self.then) or self.km(r["lat"], r["lon"]) > REACH:
                continue
            way = "new" if new else "over"
            if any(o["way"] == way and "lat" in o and distance_km(
                    o["lat"], o["lon"], r["lat"], r["lon"]) < 10 for o in self.out):
                continue  # the signal it was made of is in the list already
            self.add("situation", way, at=r["start"] if new else r["closed"],
                     lat=r["lat"], lon=r["lon"], id=r["id"], kind=r["kind"],
                     grave=r["level"] if new else 0)

    def all(self) -> list[dict[str, Any]]:
        for part in (self.roads, self.cuts, self.trains, self.rivers, self.weather, self.air,
                     self.alerts, self.quakes, self.network, self.situations):
            part()
        return sorted(self.out, key=lambda o: (-o.get("grave", 0) if o["way"] in (
            "new", "worse") else 9, RANK[o["way"]], o.get("km", 0)))


def changes(db: Database, config: Config, now: int, hours: int) -> dict[str, Any]:
    rows = Changes(db, config, now, hours).all()
    return {"since": now - hours * 3600, "hours": hours, "list": rows,
            "worse": sum(o["way"] in ("new", "worse") for o in rows),
            "better": sum(o["way"] in ("over", "better") for o in rows)}

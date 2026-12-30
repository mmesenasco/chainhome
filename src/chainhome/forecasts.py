"""Forecasts that are checked: each one is written down before, and judged after.

Three things are foretold: rain or a storm over home within the hour, from the motion of the radar;
whether it rains today, from the model of ItaliaMeteo; a wave coming down the Scrivia, from the
gauges upstream. A forecast that came true, a false alarm, and what came without a word all count:
the page shows how many of each, so that everybody knows how far to trust the next one.
"""

from __future__ import annotations

import json
import math
import time
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
from PIL import Image

from . import nowcast, radar
from .config import Config
from .db import Database
from .geo import distance_km

SOURCE = "forecasts"
MINUTE, HOUR, DAY = 60, 3600, 86400
STEP = 5 * MINUTE  # between two pictures
AROUND = 130  # km of picture on each side of home
OVER = 2.5  # km around home that must see the rain
# Kind: echo in dBZ, part of the circle that makes it real, part upstream that makes a forecast.
DRIZZLE = 15.0  # dBZ: clouds that let little or nothing fall
RAIN: dict[str, tuple[float, float, float]] = {
    "rain_hour": (nowcast.RAIN, 0.12, 0.25), "storm_hour": (nowcast.STORM, 0.05, 0.15)}
# How often it rained within the hour for each part of the area upstream that was wet, on 14,500
# cases of the German radar of 27 to 29 December 2026.
KNOWN = ((0.0, 0.05), (0.075, 0.29), (0.15, 0.40), (0.25, 0.54), (0.35, 0.66), (0.5, 0.73),
         (0.8, 0.88))
WET_DAY = 1.0  # mm
ROME = ZoneInfo("Europe/Rome")
# Gauges of the Scrivia: from, to, kilometres of river between them.
WAVES = (("level_m/MONTG/Montoggio", "level_m/006160900", 36),
         ("level_m/006160900", "level_m/006086700", 40))
FAST, SLOW = 4.0, 1.5  # metres a second: a first guess, until enough waves have been seen
RISE, ARRIVED = 0.5, 0.25  # metres upstream in two hours; metres downstream


def chance(part: float) -> float:
    return float(np.interp(part, [k for k, _ in KNOWN], [v for _, v in KNOWN]))


def picture(path: Path, home: tuple[float, float]) -> tuple[np.ndarray, float, float, float]:
    """The echoes around home from a picture of the map: field, row and column, km a pixel."""
    from .collectors.arpa_radar import GRID
    index = np.asarray(Image.open(path))
    values = np.array([0.0] + [float(low) for low, _ in radar.SCALE])
    pixel = radar.PIXEL * math.cos(math.radians(home[0]))
    row = (GRID.north - radar.mercator_y(home[0])) / radar.PIXEL - 0.5
    col = (radar.mercator_x(home[1]) - GRID.west) / radar.PIXEL - 0.5
    reach = int(AROUND / pixel)
    top, left = max(0, int(row) - reach), max(0, int(col) - reach)
    part = index[top:int(row) + reach, left:int(col) + reach]
    return values[np.minimum(part, len(values) - 1)], row - top, col - left, pixel


class Book:
    """The table of the forecasts."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def open(self, kind: str) -> list[dict[str, Any]]:
        return self.rows("kind=? AND outcome IS NULL", kind)

    def rows(self, where: str, *values: Any) -> list[dict[str, Any]]:
        return [dict(r) | {"data": json.loads(r["data"])} for r in self.db.rows(
            f"SELECT * FROM forecasts WHERE {where} ORDER BY made DESC", values)]  # noqa: S608

    def write(self, kind: str, made: int, due: int, until: int, sure: float | None,
              data: dict[str, Any], outcome: str | None = None, key: str = "") -> None:
        with self.db.conn as conn:
            conn.execute("INSERT OR IGNORE INTO forecasts VALUES (?,?,?,?,?,?,?,?,?)", (
                f"{kind}-{key}{made}", kind, made, due, until, sure,
                json.dumps(data, ensure_ascii=False), outcome, made if outcome else None))

    def settle(self, one: dict[str, Any], outcome: str, when: int, **more: Any) -> None:
        with self.db.conn as conn:
            conn.execute("UPDATE forecasts SET outcome=?, settled=?, data=? WHERE id=?", (
                outcome, when, json.dumps(one["data"] | more, ensure_ascii=False), one["id"]))


def series(db: Database, source: str, name: str, since: int, until: int | None = None
           ) -> list[tuple[int, float]]:
    return [(r["ts"], r["value"]) for r in db.rows(
        "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts BETWEEN ? AND ? "
        "ORDER BY ts", (source, name, since, until or 2**40))]


def upstream(field: np.ndarray, at: tuple[float, float], move: nowcast.Motion, pixel: float,
             home: tuple[float, float]) -> dict[str, Any]:
    """The place whose clouds will be over home in an hour, and what falls there now."""
    lat = home[0] - move.south / 111.2
    lon = home[1] - move.east / (111.32 * math.cos(math.radians(home[0])))
    row, col = at[0] - move.south / pixel, at[1] - move.east / pixel
    parts = [nowcast.share(field, row, col, 3, pixel, floor)
             for floor in (nowcast.STORM, nowcast.RAIN, DRIZZLE)]
    falls = "unknown" if parts[0] is None else next(
        (name for name, part, enough in zip(("storm", "rain", "drizzle"), parts, (.1, .25, .3),
                                            strict=True) if part >= enough), "dry")
    town = min(towns(), key=lambda t: distance_km(lat, lon, t[1], t[2]))
    known = distance_km(lat, lon, town[1], town[2]) <= 12
    return {"lat": round(lat, 3), "lon": round(lon, 3), "falls": falls,
            "town": town[0] if known else None}


@cache
def towns() -> list[list[Any]]:
    """Italian towns that most people here have heard of."""
    kept = json.loads((Path(__file__).parent / "towns.json").read_text("utf-8"))
    return [t for t in kept if t[3] >= 500]


def within_the_hour(db: Database, config: Config, pictures: list[tuple[int, list[str], Path]]
                    ) -> str:
    """Rain and storms over home, from the last pictures of the radar."""
    home, last = (config.lat, config.lon), int(db.get_state("forecasts.frame") or 0)
    fresh = [p for p in pictures if p[0] > last][-18:]
    if not fresh:
        return "no new picture"
    book, read = Book(db), {}

    def view(p: tuple[int, list[str], Path]) -> tuple[np.ndarray, float, float, float]:
        if p[0] not in read:
            read[p[0]] = picture(p[2], home)
        return read[p[0]]

    for p in fresh:
        field, row, col, pixel = view(p)
        with db.conn as conn:
            for kind, (floor, *_) in RAIN.items():
                part = nowcast.share(field, row, col, OVER, pixel, floor)
                if part is None:
                    return "home is outside the radar"
                conn.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?,?)",
                             (SOURCE, f"over/{kind}", p[0], round(part, 3)))
    ts, radars, _ = newest = fresh[-1]
    before = next((p for p in reversed(pictures)
                   if 15 * MINUTE <= ts - p[0] <= 25 * MINUTE and p[1] == radars), None)
    field, row, col, pixel = view(newest)
    move = nowcast.motion(view(before)[0], field, (ts - before[0]) / 60, pixel) if before else None
    empty = float((field >= nowcast.RAIN).mean()) < 0.002  # nothing around that could come
    now: dict[str, Any] = {"ts": ts, "kinds": {}}
    if move and move.speed >= 3:
        now |= {"kmh": round(move.speed),
                "from": round(math.degrees(math.atan2(-move.east, move.south)) % 360),
                "there": upstream(field, (row, col), move, pixel, home)}
    for kind, (floor, real, enough) in RAIN.items():
        over = series(db, SOURCE, f"over/{kind}", ts - 65 * MINUTE)
        judge(book, kind, real, ts, over)
        wet = over[-1][1] > real
        earlier = [v for t, v in over[:-1] if t >= ts - HOUR]
        dry = len(earlier) >= 6 and max(earlier) <= real
        ahead = nowcast.ahead(field, row, col, move, pixel, floor) if move else []
        best = max((v for _, v in ahead), default=0.0)
        now["kinds"][kind] = {
            "wet": wet, "chance": round(chance(best), 2) if move or empty else None,
            "ahead": [[lead, round(chance(v), 2)] for lead, v in ahead]}
        told = [f for f in book.rows("kind=? AND made>=?", kind, ts - 2 * HOUR)
                if f["outcome"] != "miss"]
        watching = last >= ts - 30 * MINUTE  # what came while the program was off is no fault
        if wet and dry and watching and not any(f["made"] < ts <= f["until"] for f in told):
            book.write(kind, ts, ts, ts, None, {}, "miss")
        elif not wet and dry and best >= enough and not book.open(kind):
            lead = next(lead for lead, v in ahead if v >= enough)
            book.write(kind, ts, ts + lead * MINUTE, ts + 65 * MINUTE, round(chance(best), 2),
                       {k: now[k] for k in ("kmh", "from") if k in now})
    db.set_state("forecasts.now", json.dumps(now))
    db.set_state("forecasts.frame", str(ts))
    return "rain in sight" if book.open("rain_hour") else "no rain in sight"


def judge(book: Book, kind: str, real: float, ts: int, over: list[tuple[int, float]]) -> None:
    for one in book.open(kind):
        seen = [(t, v) for t, v in over if one["made"] < t <= one["until"]]
        came = next((t for t, v in seen if v > real), None)
        if came:
            book.settle(one, "hit", came, late=round((came - one["due"]) / 60))
        elif ts >= one["until"]:
            # With half of the pictures missing nobody can say.
            whole = (one["until"] - one["made"]) / STEP
            book.settle(one, "false" if len(seen) >= whole / 2 else "unknown", one["until"])


def today(db: Database, config: Config, now: int) -> str:
    """Does it rain today? Said at six in the morning, judged by a rain gauge the day after."""
    book = Book(db)
    six = datetime.fromtimestamp(now, ROME).replace(hour=6, minute=0, second=0, microsecond=0)
    start, end = int(six.timestamp()), int((six + timedelta(days=1)).timestamp())
    for one in book.open("rain_day"):
        if now < one["until"] + 2 * HOUR:  # the gauges are more than an hour late
            continue
        found = gauge(db, config, one["until"])
        if found:
            fell, name = found
            said, came = one["data"]["mm"] >= WET_DAY, fell >= WET_DAY
            book.settle(one, {(True, True): "hit", (True, False): "false", (False, True): "miss"}
                        .get((said, came), "quiet"), one["until"], fell=fell, gauge=name)
        elif now > one["until"] + DAY:
            book.settle(one, "unknown", now)
    if not 0 <= now - start < 4 * HOUR or book.rows("kind='rain_day' AND made=?", start):
        return ""
    row = db.rows("SELECT data FROM snapshot WHERE source='rain_forecast' AND entity='home'")
    hours = [h for h in json.loads(row[0]["data"])["hours"] if start < h["ts"] <= end] \
        if row else []
    if len(hours) >= 18:  # a run of the model reaches 24 hours
        book.write("rain_day", start, start, end, None, {
            "mm": round(sum(h["mm"] for h in hours), 1), "hours": len(hours)})
    return ""


def gauge(db: Database, config: Config, at: int) -> tuple[float, str] | None:
    """Rain fallen in the 24 hours before, at the nearest gauge within 15 km."""
    near = sorted((distance_km(config.lat, config.lon, p["lat"], p["lon"]), p["series"], p["name"])
                  for p in db.rows("SELECT * FROM places WHERE source='arpa_rain' "
                                   "AND series LIKE 'rain_24h_mm/%'"))
    for km, name, called in near:
        if km > 15:
            break
        found = series(db, "arpa_rain", name, at - HOUR, at + HOUR)
        if found:
            return min(found, key=lambda x: abs(x[0] - at))[1], called
    return None


def waves(db: Database, now: int) -> str:
    """A rise seen upstream comes down in a few hours."""
    book = Book(db)
    places = {p["series"]: (p["source"], p["name"]) for p in db.rows(
        "SELECT source, series, name FROM places WHERE series LIKE 'level_m/%'")}
    for above, below, km in WAVES:
        if above not in places or below not in places:
            continue
        key = f"{above}>{below}|"
        for one in [o for o in book.open("wave") if o["data"]["key"] == key]:
            levels = series(db, places[below][0], below, one["made"], one["until"])
            came = next((t for t, v in levels if v >= one["data"]["level"] + ARRIVED), None)
            if came:
                book.settle(one, "hit", came, hours=round((came - one["made"]) / HOUR, 1))
            elif now > one["until"] + HOUR:
                book.settle(one, "false" if len(levels) >= 4 else "unknown", one["until"])
        recent = book.rows("kind='wave' AND made>?", now - 12 * HOUR)
        if any(o["data"]["key"] == key for o in recent):
            continue  # one wave, one forecast
        up = series(db, places[above][0], above, now - 2 * HOUR)
        down = series(db, places[below][0], below, now - 2 * HOUR)
        if len(up) >= 3 and down and up[-1][1] - min(v for _, v in up) >= RISE:
            made, (soon, late) = up[-1][0], travel(book, key, km)
            book.write("wave", made, made + soon, made + late, None, {
                "key": key, "above": places[above][1], "below": places[below][1],
                "rise": round(up[-1][1] - min(v for _, v in up), 2), "level": down[-1][1]}, key=key)
    return ""


def travel(book: Book, key: str, km: float) -> tuple[int, int]:
    """Seconds from one gauge to the next: from the waves already seen, when they are enough."""
    seen = [o["data"]["hours"] for o in book.rows("kind='wave' AND outcome='hit'")
            if o["data"]["key"] == key]
    if len(seen) >= 5:
        return int(min(seen) * 0.8 * HOUR), int(max(seen) * 1.3 * HOUR)
    return int(km * 1000 / FAST), int(km * 1000 / SLOW)


def run(db: Database, config: Config, now: int | None = None) -> tuple[str, list[str]]:
    from .collectors.arpa_radar import frames
    now, said, broken = now or int(time.time()), "", []
    for name, part in (
            ("radar", lambda: within_the_hour(db, config, frames(config.frames_dir))),
            ("today", lambda: today(db, config, now)), ("waves", lambda: waves(db, now))):
        try:
            said = part() or said
        except Exception as exc:  # one kind must not stop the others
            broken.append(f"{name}: {type(exc).__name__}: {exc}")
    return said, broken


def report(db: Database, now: int | None = None) -> dict[str, Any]:
    now, book = now or int(time.time()), Book(db)
    score: dict[str, dict[str, int]] = {}
    for r in db.rows("SELECT kind, outcome, count(*) AS many FROM forecasts WHERE outcome IS NOT "
                     "NULL AND made>? GROUP BY kind, outcome", (now - 365 * DAY,)):
        score.setdefault(r["kind"], {})[r["outcome"]] = r["many"]
    first = db.rows("SELECT min(made) AS first FROM forecasts")[0]["first"]
    here = json.loads(db.get_state("forecasts.now") or "null")
    if here and now - here["ts"] > 45 * MINUTE:  # the radar is late: say nothing of the next hour
        here = None
    keep = ("kind", "made", "due", "until", "chance", "data", "outcome", "settled")
    return {"now": here, "since": first, "score": score,
            "open": [{k: o[k] for k in keep} for o in book.rows("outcome IS NULL")],
            "recent": [{k: o[k] for k in keep} for o in book.rows(
                "outcome IS NOT NULL AND outcome NOT IN ('quiet', 'unknown')")[:14]]}

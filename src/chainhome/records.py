"""What the archives say: how today compares with the years before. Read once an hour."""

from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from .config import Config
from .db import Database
from .geo import distance_km


def _day(ts: int) -> date:
    return datetime.fromtimestamp(ts, UTC).date()


def rain(db: Database, now: int) -> dict[str, Any] | None:
    """This month so far, at the nearest gauge with ten years or more, against the same days."""
    today = _day(now)
    for place in sorted(db.rows("SELECT * FROM places WHERE source='arpa_archive' AND series LIKE "
                                "'rain/%'"), key=lambda r: _km(r)):
        rows = db.rows("SELECT ts, value FROM samples WHERE source='arpa_archive' AND series=? "
                       "ORDER BY ts", (place["series"],))
        if len(rows) < 3650:
            continue
        last = _day(rows[-1]["ts"])
        if (today - last).days > 7:
            continue
        months: dict[int, list[float]] = defaultdict(list)
        for r in rows:
            d = _day(r["ts"])
            if d.month == last.month and d.day <= last.day:
                months[d.year].append(r["value"])
        past = [sum(v) for y, v in months.items() if y != last.year and len(v) >= last.day * 0.9]
        top = max(rows, key=lambda r: r["value"])
        dry = 0
        for r in reversed(rows):
            if r["value"] >= 1:
                break
            dry += 1
        return {"name": place["name"], "since": _day(rows[0]["ts"]).year, "until": str(last),
                "month": round(sum(months[last.year]), 1),
                "usual": round(statistics.median(past), 1) if len(past) >= 8 else None,
                "years": len(past), "dry": dry,
                "most": {"mm": top["value"], "day": str(_day(top["ts"]))}}
    return None


def _km(place: Any) -> float:
    return json.loads(place["data"]).get("km", 1e9)


def rivers(db: Database) -> list[dict[str, Any]]:
    out = []
    for place in db.rows("SELECT * FROM places WHERE source='arpa_archive' AND series LIKE "
                         "'flow/%'"):
        top = db.rows("SELECT ts, value FROM samples WHERE source='arpa_archive' AND series=? "
                      "ORDER BY value DESC LIMIT 3", (place["series"],))
        span = db.rows("SELECT min(ts) a, max(ts) b, count(*) n FROM samples WHERE "
                       "source='arpa_archive' AND series=?", (place["series"],))[0]
        if not top or span["n"] < 1000:
            continue
        out.append({"name": place["name"], "lat": place["lat"], "lon": place["lon"],
                    "since": _day(span["a"]).year, "until": _day(span["b"]).year,
                    "highest": [{"flow": round(r["value"]), "day": str(_day(r["ts"]))}
                                for r in top]})
    return out


def quakes(db: Database, config: Config) -> dict[str, Any] | None:
    near = []
    for r in db.rows("SELECT ts, lat, lon, title, data FROM events WHERE source='ingv' "
                     "AND kind='earthquake'"):
        magnitude = json.loads(r["data"])["magnitude"]
        if magnitude >= 3 and distance_km(config.lat, config.lon, r["lat"], r["lon"]) <= 50:
            near.append((magnitude, r["ts"], r["title"]))
    if not near or not db.get_state("ingv.past"):
        return None
    top = max(near)
    return {"since": 1985, "km": 50, "count": len(near),
            "strongest": {"magnitude": top[0], "ts": top[1], "title": top[2]}}


def dust(db: Database, now: int) -> dict[str, Any] | None:
    """Days of the year above the limit for PM10, 50 µg/m³: the law allows 35."""
    kept = json.loads(db.get_state("piedmont.stations") or "null")
    if not kept:
        return None
    start = int(datetime(_day(now).year, 1, 1, tzinfo=UTC).timestamp())
    for key, s in sorted(kept["stations"].items(), key=lambda x: x[1]["km"]):
        rows = db.rows("SELECT value FROM samples WHERE source='air_piedmont' AND series=? AND "
                       "ts>=?", (f"pm10/{key}", start))
        elapsed = (now - start) // 86400
        if elapsed and len(rows) >= 0.7 * elapsed:
            return {"name": s["name"], "over": sum(r["value"] > 50 for r in rows),
                    "days": len(rows), "allowed": 35}
    return None


def look(db: Database, config: Config, now: int | None = None) -> dict[str, Any]:
    now = now or int(time.time())
    return {"rain": rain(db, now), "rivers": rivers(db), "quakes": quakes(db, config),
            "dust": dust(db, now)}


def easter(year: int) -> date:
    """The Gregorian computus of Meeus."""
    a, b, c = year % 19, year // 100, year % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(year, f // 31, f % 31 + 1)


FIXED = {(1, 1), (1, 6), (4, 25), (5, 1), (6, 2), (8, 15), (10, 4), (11, 1), (12, 8), (12, 25),
         (12, 26)}


def holiday(day: date) -> bool:
    """The national holidays of Italy. Saint Francis, 4 October, came back in 2026."""
    if (day.month, day.day) == (10, 4) and day.year < 2026:
        return False
    return (day.month, day.day) in FIXED or day == easter(day.year) + timedelta(days=1)

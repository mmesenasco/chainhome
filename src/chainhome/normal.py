"""Is it normal? What is measured now against the same hour of the days before.

The mean of the last hours is compared with the mean of the same hours of each earlier day, up to
eight weeks back: with their median, and with how much they usually move around it. Trains, roads
and airliners follow the week, so working days are compared with working days and weekends with
weekends. Until there are enough days nothing is judged.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass
from datetime import date
from typing import Any

from .db import Database
from .records import holiday

DAY = 86400
DAYS = 56


@dataclass(frozen=True)
class Measure:
    key: str
    source: str
    series: str
    least: float  # a smaller change is never worth telling
    hours: int = 2
    week: bool = False
    near: bool = False  # about the area of the installation, not about Europe
    share: float = 0.3  # nor is a change smaller than this part of the usual
    digits: int = 1


MEASURES = (
    Measure("airliners", "adsb_area", "count/airborne", 60, week=True, near=True),
    Measure("late_trains", "trains", "late", 4, week=True, near=True),
    Measure("no_power", "power_cuts", "fault/nw", 400, hours=2, near=True),
    Measure("queues", "roads", "count/queue", 4, week=True, near=True),
    Measure("dust", "air", "pm2_5/home", 15, hours=4, near=True),
    Measure("answer", "home_line", "ms", 15, near=True),
    Measure("probes", "atlas", "on/area", 5, near=True),
    Measure("traffic", "exchanges", "gbps/MINAP", 60, week=True, near=True),
    Measure("ships", "openwaters_ais", "vessels/ligurian_sea", 60, near=True),
    Measure("military", "adsb_military", "count/all", 12, week=True),
    Measure("tankers", "adsb_military", "count/tanker", 3, week=True),
    Measure("recon", "adsb_military", "count/recon", 3, week=True),
    Measure("awacs", "adsb_military", "count/awacs", 2, week=True),
    Measure("sirens", "sirens", "count/regions", 5, hours=3),
    Measure("war_news", "gdelt", "conflict/UP", 6, hours=6),
    Measure("baltic", "openwaters_ais", "military/baltic", 4),
    Measure("electricity", "entsoe", "load", 2500, hours=5, week=True, near=True, share=0.12),
    Measure("power_price", "entsoe", "price/north", 40, hours=3, week=True, near=True),
    Measure("power_import", "entsoe", "import", 2500, hours=5, week=True, near=True),
    Measure("petrol", "fuel", "petrol/home", 0.06, hours=24, near=True, share=0.04, digits=3),
    Measure("diesel", "fuel", "diesel/home", 0.06, hours=24, near=True, share=0.04, digits=3),
    Measure("heat", "fires", "count/new", 40, hours=12),
)


def _weekend(ts: float) -> bool:
    """Holidays count as weekends: the roads, the trains and the factories follow them."""
    day = time.gmtime(ts)
    return day.tm_wday >= 5 or holiday(date(day.tm_year, day.tm_mon, day.tm_mday))


def judge(measure: Measure, rows: list[tuple[int, float]], now: int) -> dict[str, Any] | None:
    """rows: (ts, value) of the same hours of today and of the days before."""
    days: dict[int, list[float]] = {}
    for ts, value in rows:
        days.setdefault((now - ts) // DAY, []).append(value)
    today = days.pop(0, None)
    if not today:
        return None  # the source is quiet now: nothing to compare
    past = [statistics.fmean(v) for k, v in days.items()
            if not measure.week or _weekend(now - k * DAY) == _weekend(now)]
    # Six weekend days are three weeks, eight working days a week and a half.
    needed = 10 if not measure.week else 6 if _weekend(now) else 8
    value = statistics.fmean(today)
    out = {"key": measure.key, "source": measure.source, "near": measure.near,
           "hours": measure.hours,
           "value": round(value, measure.digits),
           "days": len(past), "needed": needed, "level": None}
    if len(past) >= needed:
        usual = statistics.median(past)
        spread = 1.4826 * statistics.median(abs(v - usual) for v in past)
        room = max(3 * spread, measure.least, measure.share * abs(usual))
        out |= {"usual": round(usual, measure.digits),
                "level": 1 if value > usual + room else -1 if value < usual - room else 0}
    return out


def look(db: Database, now: int | None = None, source: str | None = None
         ) -> list[dict[str, Any]]:
    now = now or int(time.time())
    out = []
    for m in MEASURES:
        if source and m.source != source:
            continue
        rows = db.rows(
            "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts > ? AND ts <= ?"
            " AND (? - ts) % 86400 < ?",
            (m.source, m.series, now - DAYS * DAY, now, now, m.hours * 3600))
        if found := judge(m, [(r["ts"], r["value"]) for r in rows], now):
            out.append(found)
    return out

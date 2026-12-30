"""The recent past in one answer, light enough to be played back in the browser."""

from __future__ import annotations

import json
from typing import Any

from .db import Database

COARSE = 1800  # seconds between two positions when more than two days are asked for


def build(db: Database, since: int, until: int, hidden: set[str], gauges: tuple[str, ...]
          ) -> dict[str, Any]:
    step = COARSE if until - since > 2 * 86400 else 60
    movers: dict[tuple[str, str], dict[str, Any]] = {}
    # One row for each step: SQLite takes the other columns from the row of the MAX.
    for r in db.rows(
        "SELECT source, entity, MAX(ts) AS ts, lat, lon, "
        "COALESCE(json_extract(data, '$.track'), json_extract(data, '$.cog')) AS heading "
        "FROM tracks WHERE ts BETWEEN ? AND ? AND source != 'meshmonitor' "
        "GROUP BY source, entity, ts / ? ORDER BY source, entity, ts", (since, until, step)):
        if r["source"] in hidden:
            continue
        kind = "aircraft" if r["source"].startswith("adsb") else "ship"
        m = movers.setdefault((kind, r["entity"]), {"kind": kind, "entity": r["entity"],
                                                    "points": []})
        if r["source"] == "adsb_military":
            m["military"] = True
        m["points"].append([r["ts"], round(r["lon"], 4), round(r["lat"], 4), r["heading"]])
    for r in db.rows("SELECT source, entity, MAX(ts) AS ts, data FROM tracks "
                     "WHERE ts BETWEEN ? AND ? GROUP BY source, entity", (since, until)):
        kind = "aircraft" if r["source"].startswith("adsb") else "ship"
        m = movers.get((kind, r["entity"]))
        if m and r["ts"] >= m.get("ts", 0):
            m |= {"ts": r["ts"], "data": json.loads(r["data"])}
    for m in movers.values():  # the same aircraft can come from two sources
        m["points"].sort(key=lambda p: p[0])
        del m["ts"]

    # The round of Europe; for the days before it began, the aircraft around home.
    gnss, wide = [], 1.0
    for around, side in (("gnss_europe", 1.0), ("adsb_area", 0.5)):
        gnss, wide = db.rows(
            "SELECT ts, cell, degraded, rated FROM cells WHERE source=? "
            "AND ts BETWEEN ? AND ? AND rated > 0 AND "
            "cell IN (SELECT cell FROM cells WHERE source=? AND ts BETWEEN ? AND ? "
            "GROUP BY cell HAVING SUM(degraded) >= 3) ORDER BY ts",
            (around, since, until, around, since, until)), side
        if gnss:
            break

    # A summer day has hundreds of thousands of flashes: a longer period gets larger places.
    if until - since <= 21600:
        size, every = 0.1, 300
    else:
        size, every = (0.3, 1800) if step == 60 else (1, 7200)
    flashes: dict[tuple[int, float, float], int] = {}
    for r in db.rows("SELECT ts, cell, total FROM cells WHERE source='lightning' "
                     "AND ts BETWEEN ? AND ?", (since, until)):
        a, b = (round(round(float(v) / size) * size, 1) for v in r["cell"].split(","))
        key = (r["ts"] // every * every, a, b)
        flashes[key] = max(flashes.get(key, 0), r["total"])

    levels: dict[str, list] = {}
    marks = ",".join("?" * len(gauges))
    for r in db.rows(
        f"SELECT source, series, MAX(ts) AS ts, value FROM samples WHERE source IN ({marks}) "
        "AND series LIKE 'level_m/%' AND ts BETWEEN ? AND ? GROUP BY source, series, ts / 3600 "
        "ORDER BY ts", (*gauges, since - 3600, until)):
        levels.setdefault(f"{r['source']} {r['series']}", []).append([r["ts"], r["value"]])

    alerts: dict[str, list] = {}
    # Alerts are written only when they change: the last one before the window still holds.
    for r in db.rows(
        "SELECT series, MAX(ts) AS ts, value FROM samples WHERE source='sirens' AND "
        "series LIKE 'alert/%' AND ts < ? GROUP BY series UNION ALL "
        "SELECT series, ts, value FROM samples WHERE source='sirens' AND series LIKE 'alert/%' "
        "AND ts BETWEEN ? AND ? ORDER BY ts", (since, since, until)):
        alerts.setdefault(r["series"].split("/")[1], []).append([r["ts"], int(r["value"])])
    return {"since": since, "until": until, "movers": list(movers.values()),
            "gnss_size": wide,
            "gnss": [[r["ts"], r["cell"], r["degraded"], r["rated"]] for r in gnss],
            "lightning": {"every": every, "flashes": [[*k, n] for k, n in sorted(flashes.items())]},
            "levels": levels, "alerts": alerts}

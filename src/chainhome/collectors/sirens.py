"""Air raid alerts in Ukraine, by region.

Two unofficial services repeat the official alerts; the second one is asked only when the first
fails or stands still. No change for half a day is either a service that has stopped or a quiet
day, as in a truce: it is believed when both say the same and the first still writes its file.
Alerts are too frequent to list one by one: an event is written for the
regions next to NATO countries, and when most of the country is on alert at once, which often comes
with a large attack and with aircraft leaving bases in Poland and Romania.
"""

from __future__ import annotations

import json
import time
from email.utils import parsedate_to_datetime
from functools import cache
from pathlib import Path
from typing import Any

from ..collector import Collector, parse_utc
from ..db import Batch, Event, Sample, Track

FIRST = "https://vadimklimenko.com/map/statuses.json"
SECOND = "https://siren.pp.ua/api/v3/alerts"
STILL = 12 * 3600  # with no change anywhere for this long, the service has stopped
CALM = 7 * 86400  # the longest silence that two services together can explain
ALWAYS = 30 * 86400  # an alert older than this is the front line, not news
WEST = {"UA-46", "UA-07", "UA-56", "UA-21", "UA-26", "UA-61", "UA-77"}
WIDE = 15  # regions on alert at once
ORDER = {"red": 2, None: 2, "yellow": 1}


@cache
def regions() -> list[dict[str, Any]]:
    path = Path(__file__).parent.parent / "static" / "ukraine.json"
    return [f["properties"] for f in json.loads(path.read_text("utf-8"))["features"]]


State = dict[str, dict[str, Any]]  # code -> whole: bool, since, level, districts: number on alert


class Still(ValueError):
    """Nothing has changed for long: the service has stopped, or there is nothing to tell."""

    def __init__(self, state: State, newest: int, now: int) -> None:
        super().__init__(f"no change for {(now - newest) // 3600} h")
        self.state = state

    def recent(self, now: int) -> set[str]:
        return {code for code, s in self.state.items()
                if (s["whole"] or s["districts"]) and now - (s["since"] or now) <= ALWAYS}


def read_first(doc: dict[str, Any], now: int) -> State:
    out, newest = {}, 0
    for r in regions():
        s = doc["states"][r["uk"]]
        parts = [s, *s["districts"].values()]
        for p in parts:
            newest = max([newest, *(parse_utc(p[k]) for k in ("enabled_at", "disabled_at")
                                    if p.get(k))])
        on = [p for p in parts if p["enabled"]]
        out[r["code"]] = {
            "whole": bool(s["enabled"]), "districts": sum(p is not s for p in on),
            "since": min((parse_utc(p["enabled_at"]) for p in on if p["enabled_at"]), default=None),
            "level": max((p.get("alert_level") for p in on), key=lambda x: ORDER.get(x, 2),
                         default=None)}
    if now - newest > STILL:
        raise Still(out, newest, now)
    return out


def read_second(doc: list[dict[str, Any]], now: int) -> State:
    out = {r["code"]: {"whole": False, "districts": 0, "since": None, "level": None}
           for r in regions()}
    names = {r["uk"]: r["code"] for r in regions()} | {"Автономна Республіка Крим": "UA-43"}
    parents = {d: r["code"] for r in regions() for d in r["districts"]}
    newest = 0
    for x in doc:
        newest = max(newest, parse_utc(x["lastUpdate"]))
        alerts = [a for a in x["activeAlerts"] if a["type"] == "AIR"]
        code = (names if x["regionType"] == "State" else parents).get(x["regionName"])
        if not alerts or not code:
            continue
        levels = [v for a in alerts for v in a.get("activeAlertLevels") or []]
        since = min((parse_utc(v["createdAt"]) for v in levels),
                    default=parse_utc(alerts[0]["lastUpdate"]))
        level = max((v["alertLevel"].lower() for v in levels), key=lambda v: ORDER.get(v, 2),
                    default=None)
        o = out[code]
        o["whole"] |= x["regionType"] == "State"
        o["districts"] += x["regionType"] != "State"
        o["since"] = min(since, o["since"] or since)
        o["level"] = level if ORDER.get(level, 2) >= ORDER.get(o["level"], 0) or not o["level"] \
            else o["level"]
    if now - newest > STILL:
        raise Still(out, newest, now)
    return out


class Sirens(Collector):
    name = "sirens"
    interval = 180
    max_data_age = 900
    attribution = "Unofficial copies of the Ukrainian alerts: vadimklimenko.com, siren.pp.ua"

    async def collect(self) -> Batch:
        now = int(time.time())
        written = 0
        try:
            _, body, headers = await self.get(FIRST)
            if headers and headers.get("Last-Modified"):
                written = int(parsedate_to_datetime(headers["Last-Modified"]).timestamp())
            state, note = read_first(json.loads(body), now), ""
        except Exception as exc:
            _, body, _ = await self.get(SECOND)
            try:
                state = read_second(json.loads(body), now)
                note = f"; from the second service, the first gave {type(exc).__name__}"
            except Still as also:
                if not (isinstance(exc, Still) and now - written <= self.max_data_age
                        and exc.recent(now) == also.recent(now) and self.believable(now)):
                    raise
                state, note = exc.state, "; quiet for long, and both services agree"
        opened = json.loads(self.db.get_state("sirens.open") or "{}")
        batch, opened = self.build(state, opened, now)
        self.db.set_state("sirens.open", json.dumps(opened))
        batch.note += note
        return batch

    def believable(self, now: int) -> bool:
        """After a week without one change here, ask a person to look."""
        last = self.db.rows("SELECT MAX(ts) AS ts FROM samples WHERE source=? AND series LIKE "
                            "'alert/%'", (self.name,))[0]["ts"]
        return last is None or now - last <= CALM

    def build(self, state: State, opened: dict[str, int], now: int) -> tuple[Batch, dict]:
        batch = Batch(snapshot=[], data_ts=now)
        still: dict[str, int] = {}
        active = 0
        for r in regions():
            s = state[r["code"]]
            if not s["whole"] and not s["districts"]:
                continue
            always = bool(s["whole"] and s["since"] and now - s["since"] > ALWAYS)
            most = s["whole"] or s["districts"] * 2 >= len(r["districts"])
            batch.snapshot.append(Track(r["code"], now, r["lat"], r["lon"], {
                "name": r["name"], "whole": most, "districts": s["districts"],
                "of": len(r["districts"]), "since": s["since"], "level": s["level"] or "red",
                "always": always}))
            if always or not most or s["level"] == "yellow":
                continue
            active += 1
            if r["code"] in WEST:
                start = still[r["code"]] = opened.get(r["code"]) or s["since"] or now
                batch.events.append(Event(
                    uid=f"{r['code']}-{start}", kind="air_alert", ts=start, severity=1,
                    lat=r["lat"], lon=r["lon"], title=f"Air alert in {r['name']}, Ukraine",
                    data={"until": now}))
        if active >= WIDE:
            start = still["wide"] = opened.get("wide") or now
            batch.events.append(Event(
                uid=f"wide-{start}", kind="air_alert", ts=start, severity=2, lat=49.0, lon=31.4,
                title="Air alert in most of Ukraine", data={"until": now, "regions": active}))
        batch.samples = [Sample("count/regions", now, active)]
        # The history of each region, written only when it changes: 0 quiet, 1 partial, 2 alert,
        # 3 on alert for more than a month.
        for r in regions():
            entry = next((t.data for t in batch.snapshot if t.entity == r["code"]), None)
            value = (0 if entry is None else 3 if entry["always"]
                     else 2 if entry["whole"] and entry["level"] != "yellow" else 1)
            key = f"was {r['code']}"
            if opened.get(key) != value:
                batch.samples.append(Sample(f"alert/{r['code']}", now, value))
            still[key] = value
        batch.note = f"{active} of {len(regions())} regions on alert, front line left out"
        return batch, still

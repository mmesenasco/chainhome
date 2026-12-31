"""Where trains probably are, from the stops and delays on the boards of the stations.

Nobody publishes the position of Italian trains. A board gives, for each train, its next stops with
their times and the delay it has now: between two stops the train is placed by the clock.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .geo import distance_km
from .tracks import Point, Tracks

KEEP = 1800  # seconds after the last stop
STALE = 2 * 3600  # without news, a delay is no longer believed


def clock(at: str, near: datetime) -> datetime | None:
    """A time of the day as the moment closest to another one."""
    try:
        hour, minute = (int(x) for x in at.split(":"))
        moment = near.replace(hour=hour, minute=minute, second=0, microsecond=0)
    except ValueError:
        return None
    if moment - near > timedelta(hours=12):
        moment -= timedelta(days=1)
    elif near - moment > timedelta(hours=12):
        moment += timedelta(days=1)
    return moment


def stops_of(train: dict[str, Any], name: str, place: Point, read: datetime,
             stations: Any) -> list[list[Any]]:
    """The stops from this station on: name, latitude, longitude and scheduled time."""
    first = clock(train["at"], read)
    if first is None:
        return []
    stops, before = [[name, *place, int(first.timestamp())]], first
    for said, at in train["next"]:
        moment = clock(at, before)
        found = stations.near(said, (stops[-1][1], stops[-1][2]))
        if moment is None or moment < before:
            continue
        before = moment
        if found:
            stops.append([found[0], *found[1], int(moment.timestamp())])
    return stops


FAST = ("ALTA", "FRECCIA", "AV", "EC", "IC", "INTERCITY", "ITALO", "TGV")  # long distance


def believable(stops: list[list[Any]], kind: str) -> list[list[Any]]:
    """The stops a train can really reach in time.

    Boards shorten the names, and many towns share one: "VILLANOVA" near Asti once became the one
    near Pavia, and the train crossed Piedmont in six minutes. The first stop is the station whose
    board this is, so it is certain; of the others, the longest run without a leap is kept.
    """
    limit = (320 if str(kind).upper().startswith(FAST) else 190) / 3600  # km a second

    def reachable(a: list[Any], b: list[Any]) -> bool:
        # Times are in whole minutes, and a station is not a point.
        return distance_km(a[1], a[2], b[1], b[2]) - 2 <= (b[3] - a[3] + 60) * limit

    best: list[list[int]] = [[0]]
    for i in range(1, len(stops)):
        runs = [best[j] for j in range(i) if best[j] and reachable(stops[j], stops[i])]
        best.append([*max(runs, key=len), i] if runs else [])
    return [stops[i] for i in max(best, key=len)] if stops else []


def merge(known: dict[str, Any], boards: dict[str, Any], stations: Any, zone: Any,
          now: int) -> dict[str, Any]:
    """Join what several boards say of the same train, and forget those that have arrived."""
    fresh: dict[str, Any] = {}
    for name, (ts, trains) in boards.items():
        place = stations.find(name)
        if not place:
            continue
        read = datetime.fromtimestamp(ts, zone)
        for t in trains:
            stops = believable(stops_of(t, place[0], tuple(place[1]), read, stations), t["kind"])
            if len(stops) < 2:
                continue
            # The day tells apart today's train from tomorrow's with the same number.
            key = f"{t['n']}/{datetime.fromtimestamp(stops[-1][3], zone):%d}"
            got = fresh.get(key)
            if got is None:
                got = fresh[key] = {"n": t["n"], "kind": t["kind"], "to": t["to"], "stops": stops,
                                    "late": t["late"], "cancelled": t["cancelled"], "seen": ts}
            elif stops[0][3] < got["stops"][0][3]:
                got["stops"] = stops
                # The next station knows best; one farther ahead may not have heard yet.
                got["late"] = t["late"] if t["late"] is not None else got["late"]
            got["cancelled"] = got["cancelled"] or t["cancelled"]
    out = {}
    for key, t in fresh.items():
        old = known.get(key)
        if old and old["stops"][0][3] < t["stops"][0][3]:
            # It has left the first board: keep the beginning of its journey.
            first = t["stops"][0][3]
            t["stops"] = [s for s in old["stops"] if s[3] < first] + t["stops"]
            if t["late"] is None:
                t["late"] = old["late"]
        out[key] = t
    for key, t in known.items():
        if key not in out:
            end = t["stops"][-1][3] + (t["late"] or 0) * 60
            if end + KEEP > now and now - t["seen"] < STALE:
                out[key] = t
    return out


def journeys(trains: dict[str, Any], tracks: Tracks, now: int,
             origins: dict[str, Any] | None = None) -> dict[str, Any]:
    """For the page: each way once, and each train as places and times."""
    ways: list[list[list[float]]] = []
    number: dict[tuple[Point, Point], int] = {}
    out = []
    for t in trains.values():
        late = (t["late"] or 0) * 60
        if t["cancelled"] or t["stops"][0][3] + late > now + 900 \
                or t["stops"][-1][3] + late < now - 120:
            continue
        hops = []
        stops = believable(t["stops"], t["kind"])  # joined from several boards, or by old versions
        for a, b in zip(stops, stops[1:], strict=False):
            pair = ((a[1], a[2]), (b[1], b[2]))
            if pair[0] == pair[1]:
                continue
            if pair not in number:
                number[pair] = len(ways)
                # Empty where no rails are known: there the train is not drawn, as it would float.
                ways.append([[round(x, 5), round(y, 5)] for y, x in tracks.way(*pair) or ()])
            hops.append([number[pair], a[3] + late, b[3] + late])
        # Without an origin, the first station of ours where it was seen.
        start = (origins or {}).get(t["n"])
        out.append({"n": t["n"], "kind": t["kind"], "to": t["to"], "late": t["late"],
                    "from": start[0] if start else stops[0][0], "origin": bool(start),
                    "seen": t["seen"], "hops": hops,
                    "stops": [[s[0], s[3] + late] for s in stops]})
    return {"ways": ways, "trains": out}


def passes(train: dict[str, Any], lat: float, lon: float, reach: float) -> bool:
    return any(distance_km(lat, lon, s[1], s[2]) <= reach for s in train["stops"])

"""Read-only HTTP API and a plain status page."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import re
import time
from collections.abc import AsyncIterator, Iterable
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urlsplit

import aiohttp
from aiohttp import web

from . import (
    __version__,
    alerts,
    changes,
    drills,
    forecasts,
    health,
    here,
    infrastructure,
    names,
    normal,
    operators,
    radar,
    records,
    replay,
    settings,
    ships,
    situations,
    smoke,
    space,
)
from .collector import Collector, source_state
from .collectors import arpa_radar, cameras, fog, forecast, gnss, satellite, tomtom, weather
from .collectors.situations import deliver
from .config import Config
from .db import Database
from .geo import distance_km
from .running import journeys
from .situations import exceeded
from .tracks import Tracks

DB = web.AppKey("db", Database)
CONFIG = web.AppKey("config", Config)
COLLECTORS = web.AppKey("collectors", list)
SESSION = web.AppKey("session", object)  # an aiohttp session, or None in tests
ASKED = web.AppKey("asked", dict)
PICTURES = web.AppKey("pictures", space.Tiles)
TRACKS = web.AppKey("tracks", list)  # read when somebody first looks at the trains

log = logging.getLogger("chainhome")
PHOTOS = "https://api.planespotters.net/pub/photos/hex/"
VESSELS = "https://ais.openwaters.io/v1/vessels/"

CABLE = "https://www.submarinecablemap.com/api/v3/cable/"
STATIC = Path(__file__).parent / "static"
CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
STATUS_CSP = CSP + "; script-src 'self'; connect-src 'self'; font-src 'self'; img-src 'self'"
TILES = "https://tiles.openfreemap.org"
MAP_CSP = (
    f"default-src 'none'; script-src 'self'; worker-src 'self' blob:; style-src 'self'; "
    "font-src 'self'; manifest-src 'self'; "
    f"img-src 'self' data: blob: https://t.plnspttrs.net "
    "https://*.windy.com; "
    "frame-src https://webcams.windy.com; media-src https://video.autostrade.it "
    "https://www.satapweb.it https://www.sav-a5.it https://www.autostradadeifiori.it "
    "https://www.sitaf.it https://www.autoviapadana.it https://www.asticuneo.it "
    "https://www.concessionideltirreno.it https://www.serravalle.it blob:; "
    f"connect-src 'self' {TILES} https://tiles.maps.eox.at https://gibs.earthdata.nasa.gov "
    "https://www.serravalle.it https://s3.amazonaws.com/elevation-tiles-prod/; "
    "frame-ancestors 'self'"
)
RESTART = web.AppKey("restart", asyncio.Event)  # set when the settings have changed
TRAIL_GAP = 1800  # a longer silence starts a new line instead of joining distant points


def _int(request: web.Request, name: str, default: int, low: int, high: int) -> int:
    try:
        return min(max(int(request.query.get(name, default)), low), high)
    except ValueError:
        raise web.HTTPBadRequest(text=f"{name} must be an integer") from None


def status(app: web.Application) -> list[dict]:
    rows = {r["source"]: r for r in app[DB].rows("SELECT * FROM source_status")}
    out = []
    for c in app[COLLECTORS]:
        row = rows.get(c.name)
        out.append({
            "source": c.name, "state": source_state(c, row), "interval": c.interval,
            "last_ok": row["last_ok"] if row else None,
            "data_ts": row["data_ts"] if row else None,
            "failures": row["failures"] if row else 0,
            "error": row["error"] if row else None,
            "note": row["note"] if row else None,
            "private": c.private, "attribution": c.attribution,
        })
    return out


async def healthz(request: web.Request) -> web.Response:
    """Is the program itself alive? A dead source is not a reason to restart it."""
    request.app[DB].rows("SELECT 1")
    return web.json_response({"status": "ok", "version": __version__})


async def api_status(request: web.Request) -> web.Response:
    return web.json_response({"version": __version__, "sources": status(request.app)})


def _hidden(request: web.Request) -> set[str]:
    """Sources that must not leave this program."""
    if request.app[CONFIG].expose_private:
        return set()
    return {c.name for c in request.app[COLLECTORS] if c.private}


def _feature(row, properties: dict) -> dict:
    point = None
    if row["lat"] is not None and row["lon"] is not None:
        point = {"type": "Point", "coordinates": [row["lon"], row["lat"]]}
    return {"type": "Feature", "geometry": point, "properties": properties}


def _filters(request: web.Request) -> tuple[str, list]:
    since = _int(request, "since", int(time.time()) - 86400, 0, 1 << 40)
    where, params = "ts >= ?", [since]
    if source := request.query.get("source"):
        where += " AND source = ?"
        params.append(source)
    if not request.app[CONFIG].expose_private:
        where += " AND private = 0"
    return where, params


async def api_events(request: web.Request) -> web.Response:
    where, params = _filters(request)
    params += [_int(request, "min_severity", 0, 0, 4), _int(request, "limit", 1000, 1, 10000)]
    rows = request.app[DB].rows(
        f"SELECT * FROM events WHERE {where} AND severity >= ? ORDER BY ts DESC LIMIT ?", params
    )
    return web.json_response({"type": "FeatureCollection", "features": [
        _feature(r, json.loads(r["data"]) | {
            k: r[k] for k in ("source", "uid", "kind", "ts", "severity", "title")
        }) for r in rows
    ]})


async def api_tracks(request: web.Request) -> web.Response:
    """Latest known position of each aircraft or node."""
    where, params = _filters(request)
    rows = request.app[DB].rows(
        f"SELECT source, entity, MAX(ts) AS ts, lat, lon, data FROM tracks WHERE {where} "
        "GROUP BY source, entity ORDER BY ts DESC LIMIT ?",
        [*params, _int(request, "limit", 2000, 1, 10000)],
    )
    return web.json_response({"type": "FeatureCollection", "features": [
        _feature(r, data | {k: r[k] for k in ("source", "entity", "ts")} | (
            operators.who(request.app[DB], r["entity"], data.get("flight", ""))
            if r["source"].startswith("adsb") else {}))
        for r in rows for data in (json.loads(r["data"]),)
    ]})


async def api_trails(request: web.Request) -> web.Response:
    """Where each aircraft or ship has been, as lines. At most the last 24 hours."""
    where, params = _filters(request)
    rows = request.app[DB].rows(
        f"SELECT source, entity, ts, lat, lon FROM tracks WHERE {where} AND ts >= ? "
        "ORDER BY source, entity, ts", [*params, int(time.time()) - 86400],
    )
    lines: list[tuple[str, str, list]] = []
    last = None
    for r in rows:
        key = (r["source"], r["entity"])
        if last is None or last[0] != key or r["ts"] - last[1] > TRAIL_GAP:
            lines.append((*key, []))
        lines[-1][2].append([round(r["lon"], 4), round(r["lat"], 4)])
        last = (key, r["ts"])
    return web.json_response({"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "LineString", "coordinates": points},
         "properties": {"source": source, "entity": entity}}
        for source, entity, points in lines if len(points) > 1
    ]})


async def api_cells(request: web.Request) -> web.Response:
    """GNSS quality: how many of the aircraft that crossed each cell had trouble.

    From the round of Europe; before its first answers, from the aircraft around home.
    """
    since = _int(request, "since", int(time.time()) - 86400, 0, 1 << 40)
    db = request.app[DB]
    rows, size, first = [], gnss.SIZE, 0
    for source, side in (("gnss_europe", gnss.SIZE), ("adsb_area", 0.5)):
        size = side
        rows = db.rows(
            "SELECT cell, SUM(rated) AS rated, SUM(degraded) AS degraded, MIN(ts) AS first "
            "FROM cells WHERE source=? AND ts >= ? GROUP BY cell HAVING SUM(rated) > 0",
            (source, since))
        if rows:
            break
    first = min((r["first"] for r in rows), default=0)
    # In the first hours few aircraft have been counted: fewer are asked for.
    least = 3 if size == gnss.SIZE and time.time() - first < 6 * 3600 else 5
    features = []
    for r in rows:
        south, west = map(float, r["cell"].split(","))
        north, east = south + size, west + size
        ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
        features.append({
            "type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {"rated": r["rated"], "degraded": r["degraded"],
                           "level": gnss.disturbed(r["rated"], r["degraded"], least)},
        })
    return web.json_response({
        "type": "FeatureCollection", "features": features, "since": first,
        "whole": size == gnss.SIZE and bool(db.get_state("gnss.round"))})


NOMINATIM = "https://nominatim.openstreetmap.org/"
TURN = web.AppKey("turn", asyncio.Lock)
RECORDS = web.AppKey("records", list)
USUAL = web.AppKey("usual", list)  # when it was worked out, and what came out


async def _nominatim(request: web.Request, path: str, params: dict[str, str]) -> Any:
    """One question a second at most, as the service asks, and each answer kept for a month."""
    if not request.app[CONFIG].geocoder:
        raise web.HTTPNotFound(text="the geocoder is switched off")
    language = request.query.get("lang", "en")
    if not re.fullmatch(r"[a-z]{2}", language):
        language = "en"
    url = f"{NOMINATIM}{path}?" + urlencode(
        params | {"format": "jsonv2", "accept-language": language})
    if url not in request.app[ASKED]:
        async with request.app[TURN]:
            doc = await ask(request.app, url, 30 * 86400)
            await asyncio.sleep(1.1)
            return doc
    return await ask(request.app, url, 30 * 86400)


async def api_place(request: web.Request) -> web.Response:
    """The name of the place at a point, from OpenStreetMap."""
    lat, lon = _number(request, "lat", -90, 90), _number(request, "lon", -180, 180)
    doc = await _nominatim(request, "reverse", {
        "lat": f"{lat:.5f}", "lon": f"{lon:.5f}", "zoom": "17"}) or {}
    return web.json_response({"name": doc.get("display_name")})


async def api_search(request: web.Request) -> web.Response:
    """Places with a name, the likeliest first."""
    words = request.query.get("q", "").strip()
    if not 2 <= len(words) <= 120:
        raise web.HTTPBadRequest(text="q must have 2 to 120 characters")
    found = await _nominatim(request, "search", {"q": words, "limit": "6"})
    if found is None:
        raise web.HTTPBadGateway(text="the geocoder does not answer")
    return web.json_response([{"name": p["display_name"], "lat": float(p["lat"]),
                               "lon": float(p["lon"])} for p in found])


# For each kind of fact: the events and the situations that count as the same thing, and within how
# many kilometres they happened "here".
PAST = {
    "road": (("road",), ("road",), 4), "train": (("rail",), ("trains",), 10),
    "power": (("power_cut",), ("power",), 8), "quake": (("earthquake",), ("quake",), 25),
    "fire": (("heat",), ("fire",), 8), "water": ((), ("flood",), 15),
    "weather": ((), ("storm", "warning"), 20), "air": ((), ("air",), 30),
    "net": ((), ("line", "network"), 30), "sky": (("aircraft_nearby",), ("aircraft",), 20),
}


async def api_past(request: web.Request) -> web.Response:
    """What of the same kind was recorded around a point in the last thirty days."""
    lat, lon = _number(request, "lat", -90, 90), _number(request, "lon", -180, 180)
    kind = request.query.get("kind", "")
    if kind not in PAST:
        raise web.HTTPBadRequest(text=f"kind must be one of {', '.join(PAST)}")
    events, kinds, reach = PAST[kind]
    db, now = request.app[DB], int(time.time())
    since, tall = now - 30 * 86400, reach / 111.2
    wide = tall / max(0.1, math.cos(math.radians(lat)))
    box = (lat - tall, lat + tall, lon - wide, lon + wide)
    found = []
    if events:
        hidden = _hidden(request)
        for r in db.rows(
                "SELECT source, ts, lat, lon, data FROM events WHERE ts BETWEEN ? AND ? AND lat "
                f"BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND kind IN ({_marks(events)}) "
                "AND private = 0", (since, now, *box, *events)):
            what = json.loads(r["data"]).get("what")
            if (r["source"] not in hidden and what != "cleared"
                    and distance_km(lat, lon, r["lat"], r["lon"]) <= reach):
                found.append({"ts": r["ts"], "what": what})
    for r in db.rows("SELECT start, lat, lon FROM situations WHERE start > ? AND kind IN "
                     f"({_marks(kinds)})", (since, *kinds)):
        if distance_km(lat, lon, r["lat"], r["lon"]) <= reach:
            found.append({"ts": r["start"], "what": "situation"})
    first = db.rows("SELECT MIN(first_seen) AS ts FROM events")[0]["ts"] or now
    found.sort(key=lambda x: -x["ts"])
    return web.json_response({"since": max(since, first), "km": reach, "found": found[:200]})


def _marks(values: Iterable[Any]) -> str:
    return ",".join("?" for _ in values)


GAUGES = ("arpa_rivers", "omirl", "emilia_rivers", "lombardy_rivers")  # most direct first


async def api_stations(request: web.Request) -> web.Response:
    """Latest value of every series with a known place, its thresholds and its recent change."""
    hidden = _hidden(request)
    db, since = request.app[DB], int(time.time()) - 4 * 3600
    places = [p for p in db.rows("SELECT * FROM places") if p["source"] not in hidden]
    places.sort(key=lambda p: GAUGES.index(p["source"]) if p["source"] in GAUGES else 99)
    features, taken = [], []
    for p in places:
        kind = p["series"].split("/")[0]
        # Regions exchange data: the same gauge can come from two of them.
        if kind == "level_m" and any(
            abs(p["lat"] - a) < 0.004 and abs(p["lon"] - b) < 0.005 for a, b in taken
        ):
            continue
        values = db.rows(
            "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts>=? ORDER BY ts",
            (p["source"], p["series"], since),
        )
        if not values:
            continue
        if kind == "level_m":
            taken.append((p["lat"], p["lon"]))
        now = values[-1]
        before = [v for v in values if 3000 <= now["ts"] - v["ts"] <= 5400]
        extra = json.loads(p["data"])
        limits = extra.get("thresholds") or []
        features.append(_feature(p, {
            "source": p["source"], "series": p["series"], "kind": kind, "name": p["name"],
            "river": extra.get("river") or "", "thresholds": limits,
            "level": extra.get("level"), "span": extra.get("span"), "max_1h": extra.get("max_1h"),
            "usual": extra.get("usual"),
            "over": exceeded(now["value"], limits), "ts": now["ts"], "value": now["value"],
            "change_1h": round(now["value"] - before[-1]["value"], 3) if before else None,
        }))
    return web.json_response({"type": "FeatureCollection", "features": features})


async def api_cities(request: web.Request) -> web.Response:
    """The weather now in the cities around home."""
    return web.json_response({"type": "FeatureCollection", "features": [
        _feature(r, json.loads(r["data"]) | {"name": r["entity"], "ts": r["ts"]})
        for r in request.app[DB].rows("SELECT * FROM snapshot WHERE source='weather'")
    ]})


async def api_air(request: web.Request) -> web.Response:
    """Pictures of air pollution, where to lay them and the values at home."""
    state = json.loads(request.app[DB].get_state("air") or "null")
    if not state or not any(c.name == "air" for c in request.app[COLLECTORS]):
        return web.json_response({"active": False})
    c = request.app[CONFIG]
    return web.json_response({
        "active": True, "ts": state["ts"], "corners": state["corners"], "words": weather.WORDS,
        "colours": [f"#{bytes(x).hex()}" for x in weather.COLOURS],
        "substances": {key: {
            "name": label, "unit": unit, "limits": limits,
            "home": weather.value_at(state, key, c.lat, c.lon),
            "url": f"/api/air/{key}.png?{state['ts']}",
        } for key, (label, unit, limits) in weather.SUBSTANCES.items()},
    })


NOW = ("fires", "fires_now", "storm_cells", "fog", "sirens", "easa_airspace", "road_flow",
       "cameras", "webcams", "trains", "local_news", "home_line", "atlas", "networks", "exchanges",
       "services", "blocked", "cf_radar", "sigmet", "navarea", "travel_advice", "telecom",
       "overhead", "power_cuts", "rain_forecast", "meteoalarm", "emergencies", "my_webcams",
       "week", "home_station", "thermometers", "arpa_stations", "wind", "entsoe",
       "power_prices", "plants", "fuel", "air_measured", "wind_measured", "air_piedmont",
       "pollen", "charging", "national_stations")


async def api_now(request: web.Request) -> web.Response:
    """The present state of a source that has one."""
    source = request.match_info["source"]
    if source not in NOW:
        raise web.HTTPNotFound(text=f"one of {', '.join(NOW)}")
    rows = request.app[DB].rows("SELECT * FROM snapshot WHERE source=?", (source,))
    if source in ("arpa_stations", "thermometers", "wind_measured"):
        rows = _not_told_twice(request.app[DB], rows)
    return web.json_response({"type": "FeatureCollection", "features": [
        _feature(r, json.loads(r["data"]) | {"entity": r["entity"], "ts": r["ts"]})
        for r in rows]})


def _not_told_twice(db: Database, rows: list[Any]) -> list[Any]:
    """Leaves out the stations that the national source tells as well, and as completely."""
    since, cells = int(time.time()) - 5400, {}
    for r in db.rows("SELECT * FROM snapshot WHERE source='national_stations' AND ts>?", (since,)):
        cells.setdefault((round(r["lat"], 1), round(r["lon"], 1)), []).append(
            (r["lat"], r["lon"], json.loads(r["data"]).keys()))

    def told(r: Any) -> bool:
        mine = json.loads(r["data"])
        needs = {k for k in ("temp", "kmh", "snow") if mine.get(k) is not None}
        a, b = round(r["lat"], 1), round(r["lon"], 1)
        return any(needs <= has and distance_km(r["lat"], r["lon"], lat, lon) < 1
                   for i in (-.1, 0, .1) for j in (-.1, 0, .1)
                   for lat, lon, has in cells.get((round(a + i, 1), round(b + j, 1)), []))
    return [r for r in rows if not told(r)]


async def api_normal(request: web.Request) -> web.Response:
    """What is measured now against the same hour of the days before. Read once in five minutes."""
    kept = request.app[USUAL]
    if not kept or time.time() - kept[0] > 300:
        kept[:] = [int(time.time()), normal.look(request.app[DB])]
    return web.json_response({"ts": kept[0], "measures": kept[1]})


HISTORY = {"services": ("level/%", "max"), "grid": ("%", "avg"), "home_line": ("ms", "avg")}


async def api_history(request: web.Request) -> web.Response:
    """The series of a source over some days, in at most 400 steps: for the charts."""
    source, days = request.match_info["source"], _int(request, "days", 1, 1, 30)
    if source not in HISTORY:
        raise web.HTTPNotFound(text=f"one of {', '.join(HISTORY)}")
    pattern, how = HISTORY[source]
    now = int(time.time())
    step = max(60, days * 86400 // 400)
    out: dict[str, list] = {}
    for r in request.app[DB].rows(
            f"SELECT series, ts / ? * ? AS at, {how}(value) AS value FROM samples WHERE source=? "
            "AND series LIKE ? AND ts > ? GROUP BY series, at ORDER BY series, at",
            (step, step, source, pattern, now - days * 86400)):
        out.setdefault(r["series"], []).append([r["at"], round(r["value"], 4)])
    return web.json_response({"ts": now, "step": step, "series": out})


async def api_records(request: web.Request) -> web.Response:
    """How today compares with the archives."""
    kept = request.app[RECORDS]
    if not kept or time.time() - kept[0] > 3600:
        kept[:] = [int(time.time()), records.look(request.app[DB], request.app[CONFIG])]
    return web.json_response({"ts": kept[0], **kept[1]})


async def api_situations(request: web.Request) -> web.Response:
    """What is going on, with the proofs for and against."""
    app, now = request.app, int(time.time())
    blind = situations.blind_sources(app[DB], app[COLLECTORS], now)
    return web.json_response(situations.report(app[DB], blind, now))


async def api_forecasts(request: web.Request) -> web.Response:
    """What is expected, and how often the forecasts were right."""
    return web.json_response(forecasts.report(request.app[DB]))


async def api_rails(request: web.Request) -> web.Response:
    """The railway lines on which the trains are drawn: they come with the program."""
    return web.Response(text=railways(), content_type="application/json",
                        headers={"Cache-Control": "max-age=86400"})


@cache
def railways() -> str:
    raw = json.loads((Path(__file__).parent / "rails.json").read_text("utf-8"))
    return json.dumps({"type": "Feature", "properties": {}, "geometry": {
        "type": "MultiLineString", "coordinates": [
            [[lon, lat] for lat, lon in zip(x[::2], x[1::2], strict=True)] for x in raw]}})


async def api_smoke(request: web.Request) -> web.Response:
    """Where the smoke of the new fires near home would go."""
    return web.json_response(smoke.plumes(request.app[DB], request.app[CONFIG], int(time.time())))


async def api_energy(request: web.Request) -> web.Response:
    """The last day of electricity with the prices already set, and a year of fuel."""
    now, out = int(time.time()), {}
    for source, since, wanted in (
            ("entsoe", now - 26 * 3600, None),
            ("plants", now - 30 * 86400, None),
            ("fuel", now - 366 * 86400, ("petrol/home", "diesel/home", "petrol/italy",
                                         "diesel/italy"))):
        if not any(c.name == source for c in request.app[COLLECTORS]):
            continue
        found: dict[str, list[list[float]]] = {}
        for r in request.app[DB].rows(
                "SELECT series, ts, value FROM samples WHERE source=? AND ts>=? ORDER BY ts",
                (source, since)):
            if wanted is None or r["series"] in wanted:
                found.setdefault(r["series"], []).append([r["ts"], r["value"]])
        out[source] = found
    return web.json_response(out)


def _marine(app: web.Application) -> Path:
    return app[CONFIG].data_dir / "infrastructure.json"


async def api_infrastructure(request: web.Request) -> web.StreamResponse:
    """Cables, pipelines, platforms, wind farms, military areas and nuclear plants."""
    path = _marine(request.app)
    if not path.is_file():
        return web.json_response({"type": "FeatureCollection", "features": []})
    response = web.FileResponse(path, headers={"Content-Type": "application/json"})
    response.enable_compression()
    return response


async def api_cable(request: web.Request) -> web.Response:
    """Owners, length and landing points of a submarine cable."""
    doc = await ask(request.app, f"{CABLE}{request.match_info['id']}.json", 86400) or {}
    points = [p.get("name") for p in doc.get("landing_points") or []]
    return web.json_response({k: doc.get(k) for k in (
        "name", "length", "owners", "suppliers", "rfs", "is_planned", "url")} | {"points": points})


def _number(request: web.Request, name: str, low: float, high: float, default: Any = None) -> float:
    try:
        value = float(request.query.get(name, default))
    except (TypeError, ValueError):
        raise web.HTTPBadRequest(text=f"{name} must be a number") from None
    if not low <= value <= high:  # also refuses NaN
        raise web.HTTPBadRequest(text=f"{name} must be between {low:g} and {high:g}")
    return value


async def api_here(request: web.Request) -> web.Response:
    """What happened around a point, newest first, and what stands there."""
    lat, lon = _number(request, "lat", -90, 90), _number(request, "lon", -180, 180)
    km = _number(request, "km", 1, 300, 50)
    until = _int(request, "until", int(time.time()), 0, 1 << 40)
    since = until - int(_number(request, "hours", 1, 720, 24) * 3600)
    doc = here.look(request.app[DB], lat, lon, km, since, until, _hidden(request))
    count = len(doc["items"])
    doc["items"] = doc["items"][:200]
    around = await asyncio.to_thread(
        infrastructure.near, _marine(request.app), lat, lon, min(km, 50))
    return web.json_response(doc | {"count": count, "around": around[:40]})


async def api_replay(request: web.Request) -> web.Response:
    """Everything that moved or changed in the last hours, to play it back."""
    until = int(time.time())
    since = until - _int(request, "hours", 24, 1, 168) * 3600
    doc = replay.build(request.app[DB], since, until, _hidden(request), GAUGES)
    response = web.json_response(doc, dumps=lambda x: json.dumps(x, separators=(",", ":")))
    response.enable_compression()
    return response


async def api_lightning(request: web.Request) -> web.Response:
    """Flashes of the last hours: time, latitude, longitude and strength of each place."""
    since = int(time.time()) - _int(request, "hours", 1, 1, 24) * 3600
    rows = request.app[DB].rows("SELECT ts, cell, total FROM cells WHERE source='lightning' "
                                "AND ts >= ? ORDER BY ts LIMIT 100000", (since,))
    response = web.json_response({"flashes": [
        [r["ts"], *map(float, r["cell"].split(",")), r["total"]] for r in rows]})
    response.enable_compression()
    return response


async def api_clouds(request: web.Request) -> web.Response:
    """Satellite pictures of the clouds and where to lay them."""
    source = next((c for c in request.app[COLLECTORS] if c.name == "clouds"), None)
    if source is None:
        return web.json_response({"active": False})
    folder = request.app[CONFIG].data_dir / "clouds"
    return web.json_response({"active": True, "corners": source.corners(), "frames": [
        {"ts": ts, "url": f"/api/clouds/{ts}.png"} for ts, _ in satellite.cloud_frames(folder)]})


async def api_clouds_frame(request: web.Request) -> web.StreamResponse:
    path = request.app[CONFIG].data_dir / "clouds" / f"{request.match_info['ts']}.png"
    if not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    return web.FileResponse(path, headers={
        "Content-Type": "image/png", "Cache-Control": "public, max-age=86400, immutable"})


async def api_webcam(request: web.Request) -> web.Response:
    """The present picture of a Windy webcam. Its address expires, so it is asked for each time."""
    app, number = request.app, request.match_info["id"]
    known = app[DB].rows("SELECT 1 FROM snapshot WHERE source='webcams' AND entity=?", (number,))
    if not known or not app[CONFIG].windy_key or app[SESSION] is None:
        raise web.HTTPNotFound(text="unknown webcam")
    memory, now, key = app[ASKED], time.monotonic(), f"windy {number}"
    if key not in memory or memory[key][0] <= now:
        try:
            async with app[SESSION].get(
                f"{cameras.WINDY}/{number}", params={"include": "images,player,urls"},
                headers={"x-windy-api-key": app[CONFIG].windy_key},
                timeout=aiohttp.ClientTimeout(total=10)) as response:
                response.raise_for_status()
                memory[key] = (now + 300, cameras.windy_view(await response.json(), number))
        except (aiohttp.ClientError, TimeoutError, ValueError) as exc:
            log.info("no webcam %s: %s", number, type(exc).__name__)
            raise web.HTTPBadGateway(text="Windy does not answer") from None
    return web.json_response(memory[key][1], headers={"Cache-Control": "no-store"})


async def api_trains(request: web.Request) -> web.Response:
    """Trains on their way: estimated from boards and delays, not measured."""
    app = request.app
    trains = json.loads(app[DB].get_state("trains.running") or "{}")
    if app[TRACKS][0] is None:
        app[TRACKS][0] = await asyncio.to_thread(Tracks.bundled)
    origins = json.loads(app[DB].get_state("trains.origins") or "{}").get("from")
    doc = await asyncio.to_thread(journeys, trains, app[TRACKS][0], int(time.time()), origins)
    return web.json_response(doc)


async def api_wind(request: web.Request) -> web.Response:
    """Which hours of wind there are, and how to read their files."""
    grid = json.loads(request.app[DB].get_state("wind.grid") or "null")
    if not grid or not any(c.name == "wind" for c in request.app[COLLECTORS]):
        return web.json_response({"active": False})
    run = request.app[DB].get_state("wind.run")
    return web.json_response({"active": True, "run": run, **grid, "hours": [
        {"ts": ts, "url": f"/api/wind/{ts}.bin?{run}"}
        for ts in forecast.wind_hours(request.app[CONFIG].data_dir / "wind")]})


async def api_wind_hour(request: web.Request) -> web.StreamResponse:
    path = request.app[CONFIG].data_dir / "wind" / f"{request.match_info['ts']}.bin"
    if not path.is_file():
        raise web.HTTPNotFound(text="no wind for this hour")
    response = web.FileResponse(path, headers={
        "Content-Type": "application/octet-stream", "Cache-Control": "public, max-age=86400"})
    response.enable_compression()
    return response


ZONES = {"flood": "flood_zones", "slides": "slide_zones"}


async def api_zones(request: web.Request) -> web.Response:
    """The zones that water can reach, or where the ground can slide, and the level of home."""
    key = request.match_info["key"]
    state = json.loads(request.app[DB].get_state(key) or "null")
    if not state or not any(c.name == ZONES[key] for c in request.app[COLLECTORS]):
        return web.json_response({"active": False})
    return web.json_response({"active": True, **state, "url": f"/api/{key}.png?{state['ts']}"})


async def api_zones_picture(request: web.Request) -> web.StreamResponse:
    path = request.app[CONFIG].data_dir / f"{request.match_info['key']}.png"
    if not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    return web.FileResponse(path, headers={"Content-Type": "image/png"})


async def api_fog(request: web.Request) -> web.Response:
    """Where fog lies, the stretches of motorway inside it, and what the airports say."""
    state = json.loads(request.app[DB].get_state("fog") or "null")
    if not state or not any(c.name == "fog" for c in request.app[COLLECTORS]):
        return web.json_response({"active": False})
    return web.json_response({"active": True, **state, "url": f"/api/fog.png?{state['ts']}"})


async def api_fog_picture(request: web.Request) -> web.StreamResponse:
    path = request.app[CONFIG].data_dir / "fog.png"
    if not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    return web.FileResponse(path, headers={"Content-Type": "image/png"})


def _looks(state: dict[str, Any], kind: space.Kind, lat: float = 45.0,
           lon: float = 9.0) -> list[dict[str, Any]]:
    """The moments at which a way to look at the ground has a picture, newest first."""
    if kind.group == "paper":
        return [{"id": str(space.EDITION), "year": space.EDITION}]
    if kind.group == "now":
        newest = state.get("now", {}).get(kind.source)
        if not newest:
            return []
        hour = (newest - 3 * 3600) // 3600 * 3600  # further back, the full hours are enough
        moments = [*range(newest, newest - 3 * 3600, -600),
                   *range(hour, newest - 24 * 3600 - 1, -3600)]
        if kind.id == "now_fog":  # its colours tell fog from cloud only in the dark
            moments = [ts for ts in moments if fog.sun(ts, lat, lon) < -6]
        return [{"id": str(ts), "ts": ts} for ts in moments]
    return state.get(kind.group, {}).get(kind.source, [])


def _space(request: web.Request) -> dict[str, Any] | None:
    if not any(c.name == "scenes" for c in request.app[COLLECTORS]):
        return None
    return json.loads(request.app[DB].get_state("scenes") or "null")


async def api_changes(request: web.Request) -> web.Response:
    """What is new, over, worse or better in the north-west compared with some hours ago."""
    hours = _int(request, "hours", 3, 1, 24)
    if hours not in changes.HOURS:
        raise web.HTTPBadRequest(text=f"hours: one of {', '.join(map(str, changes.HOURS))}")
    return web.json_response(changes.changes(
        request.app[DB], request.app[CONFIG], int(time.time()), hours))


async def api_space(request: web.Request) -> web.Response:
    """The ways to look at the ground from space, and when each picture was taken."""
    state = _space(request)
    if state is None:
        return web.json_response({"active": False})
    here = request.app[CONFIG].lat, request.app[CONFIG].lon
    south, west, north, east = space.around(*here)
    return web.json_response({
        "active": True, "box": state["box"], "bounds": [west, south, east, north], "kinds": [
            {"id": k.id, "group": k.group, "metres": k.metres, "zooms": k.zooms,
             "credit": space.credit(k), "looks": [
                 {n: v for n, v in one.items() if n != "items"} for one in _looks(state, k, *here)]}
            for k in space.KINDS.values()]})


async def api_space_tile(request: web.Request) -> web.Response:
    """One tile. Only of a picture in the list, near home: this is no open door to the services."""
    app, m = request.app, request.match_info
    state, kind = _space(request), space.KINDS.get(m["kind"])
    z, x, y = int(m["z"]), int(m["x"]), int(m["y"])
    one = next((o for o in _looks(state, kind, app[CONFIG].lat, app[CONFIG].lon)
                if o["id"] == m["look"]), None) if (
        state and kind) else None
    if state and kind and kind.group == "now" and m["look"].isdigit():
        # The list moves on every ten minutes, while the page may still show the one before.
        ts, newest = int(m["look"]), state.get("now", {}).get(kind.source, 0)
        one = {"id": m["look"], "ts": ts} if (
            ts % 600 == 0 and newest - 26 * 3600 <= ts <= newest) else None
    if one is None or not kind.zooms[0] <= z <= kind.zooms[1] or app[PICTURES].session is None:
        raise web.HTTPNotFound(text="no such picture")
    here = space.degrees(z, x, y)
    asked = space.meets(here, space.around(app[CONFIG].lat, app[CONFIG].lon))
    if asked and kind.group == "paper":
        asked = space.meets(here, space.REGION_BOX)
    try:
        body = await app[PICTURES].get(kind, one, z, x, y) if asked else space.EMPTY
    except space.Missing as exc:
        raise web.HTTPBadGateway(text=str(exc), headers={"Cache-Control": "no-store"}) from exc
    return web.Response(body=body, headers={
        "Cache-Control": "private, max-age=21600",
        "Content-Type": "image/png" if body.startswith(b"\x89PNG") else "image/jpeg"})


async def _open_space(app: web.Application) -> AsyncIterator[None]:
    """A line of its own: the map asks for a dozen tiles at a time, the sources two at most."""
    if app[SESSION] is not None:
        app[PICTURES].session = aiohttp.ClientSession(
            headers=getattr(app[SESSION], "headers", None), trust_env=True,
            timeout=aiohttp.ClientTimeout(total=45, connect=15))
    yield
    await app[PICTURES].close()


async def api_flood_seen(request: web.Request) -> web.Response:
    """The water that the radar satellite saw around home in the last passes."""
    state = json.loads(request.app[DB].get_state("flood_seen") or "null")
    if not state or not any(c.name == "flood_seen" for c in request.app[COLLECTORS]):
        return web.json_response({"active": False})
    return web.json_response({"active": True, "corners": state["corners"], "days": [
        {k: v for k, v in one.items() if k not in ("digest", "read")}
        | {"day": day, "url": f"/api/flood_seen/{day}.png?{one['read']}"}
        for day, one in sorted(state["days"].items())]})


async def api_flood_seen_picture(request: web.Request) -> web.StreamResponse:
    path = request.app[CONFIG].data_dir / "flood_seen" / f"{request.match_info['day']}.png"
    if not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    return web.FileResponse(path, headers={"Content-Type": "image/png"})


async def api_air_picture(request: web.Request) -> web.StreamResponse:
    key = request.match_info["key"]
    path = request.app[CONFIG].data_dir / "air" / f"{key}.png"
    if key not in weather.SUBSTANCES or not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    return web.FileResponse(path, headers={"Content-Type": "image/png"})

async def ask(app: web.Application, url: str, keep: int) -> dict | None:
    """A detail fetched only when somebody opens it, remembered for a while. None if it fails."""
    memory, now = app[ASKED], time.monotonic()
    if url in memory and memory[url][0] > now:
        return memory[url][1]
    doc = None
    try:
        async with app[SESSION].get(url, timeout=aiohttp.ClientTimeout(total=8)) as response:
            if response.status == 200:
                doc = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError) as exc:
        log.info("no detail from %s: %s", url, type(exc).__name__)
    if len(memory) > 500:
        memory.clear()
    memory[url] = (now + (keep if doc else 60), doc)
    return doc


def _tomtom(request: web.Request) -> tuple[Any, Database, Config]:
    app = request.app
    if not tomtom.on(app[CONFIG]) or app[SESSION] is None:
        raise web.HTTPNotFound(text="no key for TomTom")
    return app[SESSION], app[DB], app[CONFIG]


async def api_traffic(request: web.Request) -> web.Response:
    """The speed of the roads as a picture. It passes through, so that the key stays here."""
    session, db, config = _tomtom(request)
    z, x, y = (int(request.match_info[k]) for k in "zxy")
    if not 5 <= z <= 16 or max(x, y) >= 1 << z:
        raise web.HTTPNotFound(text="no such picture")
    try:
        body, keep = await tomtom.ask(session, db, "tiles", f"{tomtom.FLOW}/{z}/{x}/{y}.png",
                                      {"key": config.tomtom_key, "tileSize": "512"})
    except tomtom.Refused as exc:
        return web.Response(status=exc.status, text=str(exc))
    if not body.startswith(b"\x89PNG"):
        raise web.HTTPBadGateway(text="this is not a picture")
    return web.Response(body=body, content_type="image/png", headers={"Cache-Control": keep})


async def api_live(request: web.Request) -> web.Response:
    """Queues, or times of the usual trips: asked now, for this page only."""
    try:
        if request.match_info["what"] == "trips":
            doc, keep = await tomtom.trips(*_tomtom(request)), "no-store"
        else:
            doc, keep = await tomtom.incidents(*_tomtom(request))
    except tomtom.Refused as exc:
        return web.json_response({"error": str(exc)}, status=exc.status)
    return web.json_response(doc, headers={"Cache-Control": keep})


async def api_ships(request: web.Request) -> web.Response:
    """Last position of every ship, with just enough to draw it."""
    features, c = [], request.app[CONFIG]
    near = _int(request, "near", 0, 0, 20000)  # km from home; 0 is everywhere
    for r in request.app[DB].rows("SELECT * FROM snapshot WHERE source='openwaters_ais'"):
        if near and distance_km(c.lat, c.lon, r["lat"], r["lon"]) > near:
            continue
        d = json.loads(r["data"])
        features.append(_feature(r, {
            "entity": r["entity"], "ts": r["ts"], "why": d["why"], "name": d.get("name", ""),
            "cog": d.get("cog", d.get("heading", 0)), "still": d.get("nav_status") in (1, 5),
        }))
    return web.json_response({"type": "FeatureCollection", "features": features})


async def api_ship(request: web.Request) -> web.Response:
    """All that is known about one ship, and where it has been."""
    mmsi, db = request.match_info["mmsi"], request.app[DB]
    rows = db.rows("SELECT * FROM snapshot WHERE source='openwaters_ais' AND entity=?", (mmsi,))
    if not rows:
        raise web.HTTPNotFound(text="unknown ship")
    d = json.loads(rows[0]["data"])
    d |= {"entity": mmsi, "ts": rows[0]["ts"], "type_name": ships.type_name(d.get("type")),
          "status": ships.NAV_STATUS.get(d.get("nav_status")),
          "port": ships.port(d.get("destination")),
          "listing": db.lookup("ship_lists", str(d["imo"])) if d.get("imo") else None}
    if d["listing"] and not ships.believable(d, d["listing"]):
        d["listing"] = None
    track = await ask(request.app, f"{VESSELS}{mmsi}/track", 300)
    geometry = (track or {}).get("geometry") or {}
    d["near"] = [x for x in await asyncio.to_thread(
        infrastructure.near, _marine(request.app), rows[0]["lat"], rows[0]["lon"], 3)
        if x["kind"] in ("surveyed", "pipeline", "platform", "wind", "military")][:4]
    d["path"] = geometry.get("coordinates") if geometry.get("type") == "LineString" else None
    return web.json_response(d)


async def api_aircraft(request: web.Request) -> web.Response:
    """Who flies an aircraft, and a photo if somebody took one."""
    address = request.match_info["hex"].lower()
    out = {"known": request.app[DB].lookup("aircraft_list", address), "photo": None}
    photos = ((await ask(request.app, PHOTOS + address, 86400)) or {}).get("photos") or []
    if photos:
        p = photos[0]
        out["photo"] = {"src": p["thumbnail"]["src"], "link": p["link"], "by": p["photographer"]}
    return web.json_response(out)


async def api_radar(request: web.Request) -> web.Response:
    """The radar pictures of the last hours and where to lay them."""
    active = any(c.name == "arpa_radar" for c in request.app[COLLECTORS])
    since = time.time() - _int(request, "hours", 3, 1, arpa_radar.FRAME_HOURS) * 3600
    found = arpa_radar.frames(request.app[CONFIG].frames_dir) if active else []
    return web.json_response({
        "active": active, "corners": arpa_radar.GRID.corners(),
        "scale": [[limit, f"#{bytes(colour).hex()}"] for limit, colour in radar.SCALE],
        "sites": {key: {"name": s[0], "point": [s[2], s[1]], "range_km": s[3]}
                  for key, s in arpa_radar.SITES.items()},
        "frames": [{"ts": ts, "radars": names, "url": f"/api/radar/{path.name}"}
                   for ts, names, path in found if ts >= since],
    })


async def api_radar_frame(request: web.Request) -> web.StreamResponse:
    name = request.match_info["name"]
    path = request.app[CONFIG].frames_dir / name
    if not arpa_radar.FRAME.fullmatch(name) or not path.is_file():
        raise web.HTTPNotFound(text="no such picture")
    # A picture never changes: when the second radar arrives, the name changes too.
    return web.FileResponse(path, headers={
        "Content-Type": "image/png", "Cache-Control": "public, max-age=86400, immutable"})


async def api_config(request: web.Request) -> web.Response:
    """What the map needs to draw itself."""
    c = request.app[CONFIG]
    return web.json_response({
        "version": __version__, "home": [c.lon, c.lat], "theatre": c.theatre, "tiles": TILES,
        "geocoder": c.geocoder, "traffic": tomtom.on(c),
    })


async def api_samples(request: web.Request) -> web.Response:
    """Without 'series', the list of series; with it, its values."""
    source, series = request.query.get("source"), request.query.get("series")
    if not source:
        raise web.HTTPBadRequest(text="source is required")
    db = request.app[DB]
    if any(c.name == source and c.private for c in request.app[COLLECTORS]) and not (
        request.app[CONFIG].expose_private
    ):
        raise web.HTTPNotFound(text="unknown source")
    if not series:
        rows = db.rows("SELECT DISTINCT series FROM samples WHERE source=?", (source,))
        return web.json_response({"source": source, "series": [r["series"] for r in rows]})
    since = _int(request, "since", int(time.time()) - 86400, 0, 1 << 40)
    rows = db.rows(
        "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts>=? ORDER BY ts LIMIT ?",
        (source, series, since, _int(request, "limit", 5000, 1, 50000)),
    )
    return web.json_response({
        "source": source, "series": series, "values": [[r["ts"], r["value"]] for r in rows],
    })


def _page(name: str, config: Config) -> web.Response:
    # The page may open pictures from the sites of the webcams in the settings, and no other.
    own = sorted({"{0.scheme}://{0.netloc}".format(urlsplit(w.picture)) for w in config.my_webcams})
    policy = MAP_CSP.replace("https://*.windy.com;", " ".join(["https://*.windy.com", *own]) + ";")
    return web.Response(
        text=(STATIC / name).read_text(encoding="utf-8"), content_type="text/html",
        headers={"Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff",
                 "Referrer-Policy": "no-referrer"},
    )


async def index(request: web.Request) -> web.Response:
    return _page("index.html", request.app[CONFIG])


async def desk(request: web.Request) -> web.Response:
    """The facts first, then the map: for who knows what to look for."""
    return _page("desk.html", request.app[CONFIG])


async def explore(request: web.Request) -> web.Response:
    """The same data as thematic paths, for people who do not want to choose layers."""
    return _page("explore.html", request.app[CONFIG])


async def status_page(request: web.Request) -> web.Response:
    """Every source, with what went wrong. In Italian or English, after the browser."""
    app = request.app
    private = "" if app[CONFIG].expose_private else "AND private = 0"
    events = app[DB].rows(
        f"SELECT * FROM events WHERE ts >= ? AND severity >= 2 {private} "
        "ORDER BY ts DESC LIMIT 100", (int(time.time()) - 86400,),
    )
    return web.Response(
        text=health.page(app[DB], app[CONFIG], app[COLLECTORS], status(app), events,
                         health.language(request.headers.get("Accept-Language", ""))),
        content_type="text/html",
        headers={"Content-Security-Policy": STATUS_CSP, "X-Content-Type-Options": "nosniff"},
    )


async def settings_page(request: web.Request) -> web.Response:
    return _page("settings.html", request.app[CONFIG])


async def api_settings(request: web.Request) -> web.Response:
    """What the page of the settings shows. Of the keys, only whether they are there."""
    app, c = request.app, request.app[CONFIG]
    lang = health.language(request.headers.get("Accept-Language", ""))
    states = {x.name: s["state"] for x, s in zip(app[COLLECTORS], status(app), strict=True)}
    waiting = {s for field, _, _, sources in names.KEYS if not getattr(c, field) for s in sources}
    pick = 0 if lang == "it" else 1
    return web.json_response({
        "version": __version__, "editable": c.settings, "saved": sorted(settings.saved()),
        "lat": c.lat, "lon": c.lon, "tiles": TILES, "geocoder": c.geocoder,
        "trips": [{"name": n, "lat": a, "lon": b} for n, a, b in c.trips],
        "stations": list(c.stations), "alerts": c.alerts, "night": c.alerts_night,
        "groups": [{"id": g, "name": words[pick], "sources": [
            {"id": s, "name": names.told(s, lang), "on": s not in c.disabled,
             "state": states.get(s), "key": s in waiting}
            for s, (group, *_) in names.NAMES.items()
            if group == g and s not in ("situations", "alerts")]}
            for g, words in names.GROUPS.items()],
        "keys": [{"variable": variable, "where": where, "present": bool(getattr(c, field)),
                  "opens": [names.told(s, lang) for s in sources]}
                 for field, variable, where, sources in names.KEYS],
    }, headers={"Cache-Control": "no-store"})


def _own_page(request: web.Request) -> None:
    """A page of another site, open in the same browser, must not be able to do this."""
    origin = request.headers.get("Origin")
    if request.content_type != "application/json" or (
            origin and urlsplit(origin).netloc != request.host):
        raise web.HTTPForbidden(text="only from the page of the settings")


async def api_alerts(request: web.Request) -> web.Response:
    db, c, now = request.app[DB], request.app[CONFIG], int(time.time())
    return web.json_response(alerts.report(db, now) | {
        "rule": c.alerts, "night": c.alerts_night, "channel": bool(c.alert_webhook),
        "rehearsal": {str(quiet).lower(): alerts.rehearse(db, quiet, now)
                      for quiet in (True, False)}}, headers={"Cache-Control": "no-store"})


async def api_drills(request: web.Request) -> web.Response:
    """Emergencies that never happened: the list, or one of them played from start to end."""
    italian = request.query.get("lang", "en") == "it"
    name = request.match_info.get("name")
    if not name:
        return web.json_response(drills.catalogue(italian))
    if name not in drills.DRILLS:
        raise web.HTTPNotFound(text=f"one of {', '.join(drills.DRILLS)}")
    rule = request.query.get("rule", "few")
    if rule not in alerts.RULES:
        raise web.HTTPBadRequest(text=f"rule must be one of {', '.join(alerts.RULES)}")
    zone = json.loads(request.app[DB].get_state("flood") or "{}").get("home", 0)
    done = await asyncio.to_thread(
        drills.play, name, request.app[CONFIG], rule, request.query.get("night") == "true",
        italian, zone=zone, hour=2 if request.query.get("at") == "night" else 15)
    return web.json_response(done, headers={"Cache-Control": "no-store"})


async def test_alert(request: web.Request) -> web.Response:
    """Sends a message that says it is a trial, at most one every ten seconds."""
    app, now = request.app, int(time.time())
    _own_page(request)
    if not app[CONFIG].alert_webhook:
        return web.json_response({"error": "no address"}, status=409)
    if now - int(app[DB].get_state("alerts.tried") or 0) < 10:
        raise web.HTTPTooManyRequests(text="wait ten seconds")
    app[DB].set_state("alerts.tried", str(now))
    italian = app[CONFIG].profile == "tortona"
    try:
        await deliver(app[SESSION], app[CONFIG].alert_webhook, alerts.Message(
            "chainhome-test", "test", "test", 0, 0,
            "Prova di Chainhome" if italian else "Trial of Chainhome",
            "Se leggi questo, gli avvisi arrivano." if italian
            else "If you read this, alerts arrive."))
    except RuntimeError as exc:
        return web.json_response({"error": str(exc)}, status=502)
    return web.json_response({"ok": True})


async def change_settings(request: web.Request) -> web.Response:
    """Saves, then the program starts again by itself with the new values."""
    app = request.app
    if not app[CONFIG].settings:
        raise web.HTTPForbidden(text="the settings are closed: CHAINHOME_SETTINGS=false")
    _own_page(request)
    try:
        values = settings.change(await request.json())
        config = Config.from_env(values)
        unknown = config.disabled - set(names.NAMES)
        if unknown:
            raise ValueError(f"unknown sources: {', '.join(sorted(unknown))}")
    except ValueError as exc:
        return web.json_response({"error": str(exc)}, status=400)
    settings.write(values)
    old = app[CONFIG]
    if (config.lat, config.lon) != (old.lat, old.lon):
        app[DB].set_state("version", "")  # every source is asked again, for here
        app[DB].move(distance_km(old.lat, old.lon, config.lat, config.lon))
    asyncio.get_running_loop().call_later(0.4, app[RESTART].set)  # after the answer has left
    return web.json_response({"ok": True})


async def api_help(request: web.Request) -> web.Response:
    """A request for help about one source, to paste into an assistant. Nothing private is in it."""
    app, name = request.app, request.match_info["source"]
    states = status(app)
    found = next(((c, s) for c, s in zip(app[COLLECTORS], states, strict=True)
                  if c.name == name), None)
    if not found:
        raise web.HTTPNotFound(text="no such source")
    return web.Response(text=health.request(
        *found, health.recent(health.trouble(app[DB], name), time.time()), states, app[CONFIG],
        health.language(request.headers.get("Accept-Language", "")),
        code=request.query.get("code") == "1"))


async def _revalidate(request: web.Request, response: web.StreamResponse) -> None:
    # Browsers must ask again after an update, or an old script would meet a new API.
    response.headers.setdefault("Cache-Control", "no-cache")
    # The larger answers travel packed: ten times less from a phone, or from outside home.
    if isinstance(response, web.Response) and response.content_type == "application/json" \
            and len(response.body or b"") > 4000:
        response.enable_compression()


def build_app(
    config: Config, db: Database, collectors: list[Collector], session: object = None
) -> web.Application:
    app = web.Application()
    app[CONFIG], app[DB], app[COLLECTORS] = config, db, collectors
    app[SESSION], app[ASKED], app[TRACKS] = session, {}, [None]
    app[TURN], app[RESTART] = asyncio.Lock(), asyncio.Event()
    app[USUAL] = []
    app[RECORDS] = []
    app[PICTURES] = space.Tiles()
    app.cleanup_ctx.append(_open_space)
    app.on_response_prepare.append(_revalidate)
    app.add_routes([
        web.get("/", explore), web.get("/explore", explore), web.get("/expert", index),
        web.get("/desk", desk),
        web.get("/status", status_page), web.get("/settings", settings_page),
        web.get("/api/settings", api_settings), web.put("/api/settings", change_settings),
        web.get("/api/drills", api_drills), web.get(r"/api/drills/{name:\w+}", api_drills),
        web.get("/api/alerts", api_alerts), web.post("/api/alerts/test", test_alert),
        web.get("/api/config", api_config),
        web.get("/api/trails", api_trails), web.get("/api/cells", api_cells),
        web.get("/api/stations", api_stations),
        web.get("/api/infrastructure", api_infrastructure), web.get("/api/here", api_here),
        web.get(r"/api/webcams/{id:\d{1,12}}", api_webcam),
        web.get("/api/trains", api_trains),
        web.get("/api/place", api_place), web.get("/api/past", api_past),
        web.get("/api/search", api_search),
        web.get("/api/normal", api_normal), web.get("/api/replay", api_replay),
        web.get("/api/situations", api_situations), web.get("/api/forecasts", api_forecasts),
        web.get("/api/live/{what:traffic|trips}", api_live),
        web.get(r"/api/traffic/{z:\d+}/{x:\d+}/{y:\d+}.png", api_traffic),
        web.get(r"/api/history/{source:\w+}", api_history),
        web.get("/api/energy", api_energy), web.get("/api/records", api_records),
        web.get("/api/replay", api_replay),
        web.get("/api/now/{source}", api_now),
        web.get("/api/lightning", api_lightning), web.get("/api/clouds", api_clouds),
        web.get(r"/api/clouds/{ts:\d+}.png", api_clouds_frame),
        web.get(r"/api/cables/{id:[a-z0-9-]+}", api_cable),
        web.get("/api/cities", api_cities), web.get("/api/air", api_air),
        web.get("/api/wind", api_wind), web.get("/api/rails", api_rails),
        web.get("/api/smoke", api_smoke),
        web.get(r"/api/wind/{ts:\d+}.bin", api_wind_hour),
        web.get("/api/{key:flood|slides}", api_zones),
        web.get("/api/flood_seen", api_flood_seen), web.get("/api/space", api_space),
        web.get("/api/changes", api_changes),
        web.get(r"/api/space/{kind:\w+}/{look:[\w-]+}/{z:\d+}/{x:\d+}/{y:\d+}.png",
                api_space_tile),
        web.get("/api/fog", api_fog), web.get("/api/fog.png", api_fog_picture),
        web.get(r"/api/flood_seen/{day:\d{4}-\d\d-\d\d}.png", api_flood_seen_picture),
        web.get("/api/{key:flood|slides}.png", api_zones_picture),
        web.get("/api/air/{key}.png", api_air_picture), web.get("/api/radar", api_radar),
        web.get("/api/ships", api_ships), web.get(r"/api/ships/{mmsi:\d{9}}", api_ship),
        web.get("/api/aircraft/{hex:[0-9a-fA-F]{6}}", api_aircraft),
        web.get("/api/radar/{name}", api_radar_frame), web.static("/static", STATIC),
        web.get("/healthz", healthz), web.get("/api/status", api_status),
        web.get(r"/api/status/{source:\w+}/help", api_help),
        web.get("/api/events", api_events), web.get("/api/tracks", api_tracks),
        web.get("/api/samples", api_samples),
    ])
    return app

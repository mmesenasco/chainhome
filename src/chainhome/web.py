"""Read-only HTTP API and a plain status page."""

from __future__ import annotations

import html
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web

from . import __version__, radar
from .collector import Collector, source_state
from .collectors import arpa_radar
from .config import Config
from .db import Database

DB = web.AppKey("db", Database)
CONFIG = web.AppKey("config", Config)
COLLECTORS = web.AppKey("collectors", list)

STATIC = Path(__file__).parent / "static"
CSP = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'self'"
TILES = "https://tiles.openfreemap.org"
MAP_CSP = (
    f"default-src 'none'; script-src 'self'; worker-src 'self' blob:; style-src 'self'; "
    f"img-src 'self' data: blob:; connect-src 'self' {TILES}; frame-ancestors 'self'"
)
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
        _feature(r, json.loads(r["data"]) | {k: r[k] for k in ("source", "entity", "ts")})
        for r in rows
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
    """GNSS quality: how many of the aircraft that crossed each 0.5 degree cell had trouble."""
    since = _int(request, "since", int(time.time()) - 86400, 0, 1 << 40)
    rows = request.app[DB].rows(
        "SELECT cell, SUM(rated) AS rated, SUM(degraded) AS degraded FROM cells WHERE ts >= ? "
        "GROUP BY cell HAVING SUM(rated) > 0", (since,),
    )
    features = []
    for r in rows:
        south, west = map(float, r["cell"].split(","))
        north, east = south + 0.5, west + 0.5
        ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
        features.append({
            "type": "Feature", "geometry": {"type": "Polygon", "coordinates": [ring]},
            "properties": {"rated": r["rated"], "degraded": r["degraded"]},
        })
    return web.json_response({"type": "FeatureCollection", "features": features})


async def api_stations(request: web.Request) -> web.Response:
    """Latest value of every series with a known place, and its change over the last hour."""
    private = [c.name for c in request.app[COLLECTORS] if c.private]
    hidden = set() if request.app[CONFIG].expose_private else set(private)
    since = int(time.time()) - 3 * 3600
    features = []
    for p in request.app[DB].rows("SELECT * FROM places"):
        if p["source"] in hidden:
            continue
        values = request.app[DB].rows(
            "SELECT ts, value FROM samples WHERE source=? AND series=? AND ts>=? ORDER BY ts",
            (p["source"], p["series"], since),
        )
        if not values:
            continue
        now = values[-1]
        before = [v for v in values if 3000 <= now["ts"] - v["ts"] <= 4200]
        features.append(_feature(p, {
            "source": p["source"], "series": p["series"], "kind": p["series"].split("/")[0],
            "name": p["name"], "ts": now["ts"], "value": now["value"],
            "change_1h": round(now["value"] - before[-1]["value"], 3) if before else None,
        }))
    return web.json_response({"type": "FeatureCollection", "features": features})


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


def _when(ts: int | None) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%d %b %H:%M:%S") if ts else "never"


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="60">
<title>Chainhome - sources</title><style>
body{{font:15px/1.5 system-ui,sans-serif;margin:2rem auto;max-width:70rem;padding:0 1rem;
background:#101418;color:#dde3e8}}h1{{font-size:1.4rem}}h2{{font-size:1.1rem;margin-top:2rem}}a{{color:#4cc9ba}}
.wrap{{overflow-x:auto}}table{{border-collapse:collapse;width:100%}}
th,td{{text-align:left;padding:.4rem .7rem;border-bottom:1px solid #2a323a;vertical-align:top}}
th{{color:#9aa7b2;font-weight:600}}.ok{{color:#6fd08c}}.stale{{color:#f0c052}}
.blind{{color:#ff8a80;font-weight:600}}.starting{{color:#9aa7b2}}td.t{{white-space:nowrap}}
small{{color:#9aa7b2}}</style></head><body><h1>Chainhome {version}</h1>
<p><a href="/">Map</a></p>
<p><small>Times are UTC. "Blind" means the source does not answer: no news from it is not good
news.</small></p>
<div class="wrap"><table><tr><th>Source</th><th>State</th><th>Last answer</th><th>Newest data</th>
<th>Last run</th></tr>{sources}</table></div>
<h2>Events in the last 24 hours, severity 2 and above</h2>
<div class="wrap"><table><tr><th>Time</th><th>Severity</th><th>Source</th><th>Event</th></tr>
{events}</table></div></body></html>"""


async def index(request: web.Request) -> web.Response:
    return web.Response(
        text=(STATIC / "index.html").read_text(encoding="utf-8"), content_type="text/html",
        headers={"Content-Security-Policy": MAP_CSP, "X-Content-Type-Options": "nosniff",
                 "Referrer-Policy": "no-referrer"},
    )


async def status_page(request: web.Request) -> web.Response:
    esc = html.escape
    sources = "".join(
        f"<tr><td>{esc(s['source'])}<br><small>{esc(s['attribution'])}</small></td>"
        f"<td class='{s['state']}'>{s['state']}</td><td class='t'>{_when(s['last_ok'])}</td>"
        f"<td class='t'>{_when(s['data_ts'])}</td>"
        f"<td>{esc(s['error'] or s['note'] or '')}</td></tr>"
        for s in status(request.app)
    )
    private = "" if request.app[CONFIG].expose_private else "AND private = 0"
    rows = request.app[DB].rows(
        f"SELECT * FROM events WHERE ts >= ? AND severity >= 2 {private} "
        "ORDER BY ts DESC LIMIT 100", (int(time.time()) - 86400,),
    )
    events = "".join(
        f"<tr><td class='t'>{_when(r['ts'])}</td><td>{r['severity']}</td>"
        f"<td>{esc(r['source'])}</td><td>{esc(r['title'])}</td></tr>" for r in rows
    ) or "<tr><td colspan='4'>None.</td></tr>"
    page = PAGE.format(version=__version__, sources=sources, events=events)
    return web.Response(
        text=page, content_type="text/html",
        headers={"Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff"},
    )


async def _revalidate(request: web.Request, response: web.StreamResponse) -> None:
    # Browsers must ask again after an update, or an old script would meet a new API.
    response.headers.setdefault("Cache-Control", "no-cache")


def build_app(config: Config, db: Database, collectors: list[Collector]) -> web.Application:
    app = web.Application()
    app[CONFIG], app[DB], app[COLLECTORS] = config, db, collectors
    app.on_response_prepare.append(_revalidate)
    app.add_routes([
        web.get("/", index), web.get("/status", status_page), web.get("/api/config", api_config),
        web.get("/api/trails", api_trails), web.get("/api/cells", api_cells),
        web.get("/api/stations", api_stations), web.get("/api/radar", api_radar),
        web.get("/api/radar/{name}", api_radar_frame), web.static("/static", STATIC),
        web.get("/healthz", healthz), web.get("/api/status", api_status),
        web.get("/api/events", api_events), web.get("/api/tracks", api_tracks),
        web.get("/api/samples", api_samples),
    ])
    return app

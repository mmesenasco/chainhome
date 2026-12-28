"""The page and the endpoints that feed it."""

import asyncio
import re
import time

from aiohttp.test_utils import TestClient, TestServer

from chainhome.collectors import ALL
from chainhome.collectors.meshmonitor import MeshMonitor
from chainhome.db import Batch, Cell, Place, Sample, Track
from chainhome.web import STATIC, build_app


def ask(config, db, *paths, collectors=()):
    async def scenario():
        out = []
        async with TestClient(TestServer(build_app(config, db, list(collectors)))) as client:
            for path in paths:
                response = await client.get(path)
                assert response.status == 200, path
                is_json = response.content_type == "application/json"
                out.append((response, await (response.json() if is_json else response.text())))
        return out

    return asyncio.run(scenario())


def test_page_loads_only_its_own_files(config, db):
    [(response, page), *_] = ask(
        config, db, "/", "/status", "/static/app.js", "/static/app.css", "/static/basemap.js",
        "/static/countries.json", "/static/vendor/maplibre-gl.mjs",
        "/static/vendor/maplibre-gl-worker.mjs",
    )
    policy = response.headers["Content-Security-Policy"]
    assert "script-src 'self';" in policy and "unsafe-inline" not in policy
    assert response.headers["Cache-Control"] == "no-cache"
    for link in re.findall(r'(?:src|href)="([^"]+)"', page):
        page_of_its_own = link in ("/status", "/explore")
        assert page_of_its_own or (STATIC / link.removeprefix("/static/")).is_file(), link


def test_the_guided_view_loads_only_its_own_files(config, db):
    files = ("explore.js", "explore.css", "themes.js", "relief.js", "vendor/archivo.woff2")
    [(response, page), *_] = ask(config, db, "/explore", *(f"/static/{f}" for f in files[:4]))
    policy = response.headers["Content-Security-Policy"]
    assert "font-src 'self';" in policy
    assert "https://s3.amazonaws.com/elevation-tiles-prod/;" in policy  # the relief
    for link in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert (STATIC / link.removeprefix("/static/")).is_file(), link
    assert all((STATIC / f).is_file() for f in files)


def test_every_stage_names_real_sources_and_is_used():
    text = (STATIC / "themes.js").read_text("utf-8")
    script = (STATIC / "explore.js").read_text("utf-8")
    known = {c.name for c in ALL}
    stages = re.findall(r"needs: \[([^]]*)\], sources: \[([^]]*)\]", text)
    assert len(stages) == 22
    urls = script[script.index("URLS = {"):script.index("const FIXED")]
    for needs, sources in stages:
        assert set(re.findall(r'"(\w+)"', sources)) <= known, sources
        for need in re.findall(r'"(\w+)"', needs):
            assert re.search(rf"\b{need}: \(\) =>", urls), need
    names = re.findall(r"^const (\w+) = \{\n  id:", text, re.M)
    listed = re.findall(r"stages: \[([^]]*)\]", text)
    assert sorted(names) == sorted(n for group in listed for n in group.split(", "))


def test_trails_are_cut_at_gaps_and_stay_private(config, db):
    now = int(time.time())
    times = [now - 9000, now - 8700, now - 600, now - 300, now]
    db.store("adsb_military", Batch(
        tracks=[Track("abc", t, 45 + i, 9.0) for i, t in enumerate(times)]
        + [Track("lone", now, 45.0, 9.0)],
    ), private=False)
    db.store("meshmonitor", Batch(
        tracks=[Track("!1", t, 44.9, 8.9) for t in times]), private=True)
    [(_, doc)] = ask(config, db, "/api/trails")
    lines = [f["geometry"]["coordinates"] for f in doc["features"]]
    assert lines == [[[9.0, 45], [9.0, 46]], [[9.0, 47], [9.0, 48], [9.0, 49]]]


def test_cells_add_up_over_the_window(config, db):
    now = int(time.time())
    db.store("adsb_area", Batch(cells=[
        Cell("44.5,-0.5", now, 9, 5, 1), Cell("44.5,-0.5", now - 900, 9, 5, 2),
        Cell("44.5,-0.5", now - 9000, 9, 5, 5), Cell("50,9", now, 3, 0, 0),
    ]), private=False)
    [(_, doc)] = ask(config, db, f"/api/cells?since={now - 3600}")
    [cell] = doc["features"]  # a cell with no judgement is not shown as good
    assert cell["properties"] == {"rated": 10, "degraded": 3}
    assert cell["geometry"]["coordinates"][0][2] == [0.0, 45.0]


def test_stations_show_the_last_value_and_its_change(config, db):
    now = int(time.time())
    db.store("omirl", Batch(
        samples=[Sample("level_m/A", now - 3600, 0.5), Sample("level_m/A", now, 0.8),
                 Sample("level_m/B", now - 5 * 3600, 1.0)],
        places=[Place("level_m/A", "Isola", 44.6, 8.9), Place("level_m/B", "Old", 44.6, 9.0)],
    ), private=False)
    db.store("meshmonitor", Batch(
        samples=[Sample("x", now, 1)], places=[Place("x", "home", 44.9, 8.9)]), private=True)
    [(_, doc)] = ask(
        config, db, "/api/stations", collectors=[MeshMonitor(config, db, None)])
    [station] = doc["features"]  # the silent station and the private one are left out
    assert station["properties"]["value"] == 0.8
    assert station["properties"]["change_1h"] == 0.3
    assert station["geometry"]["coordinates"] == [8.9, 44.6]

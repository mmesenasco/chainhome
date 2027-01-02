"""Webcams of Windy, which need a key that must never leave the server."""

import asyncio
import json
import time

from aiohttp import web as aio
from aiohttp.test_utils import TestClient, TestServer

from chainhome.collectors import cameras
from chainhome.collectors.cameras import Webcams, windy_view
from chainhome.config import Config
from chainhome.db import Batch, Track
from chainhome.geo import distance_km
from chainhome.web import build_app

KEY = "secret-key-of-the-test"


def webcam(number, status="active", updated="2026-12-28T16:00:00.000Z"):
    return {"webcamId": number, "title": f"Tortona {number}", "status": status,
            "lastUpdatedOn": updated, "categories": [{"id": "river", "name": "River"}],
            "location": {"latitude": 44.9, "longitude": 8.87, "city": "Tortona"}}


def test_off_without_a_key(monkeypatch, config, db):
    assert not Webcams(config, db, None).enabled()
    monkeypatch.setenv("CHAINHOME_WINDY_KEY", KEY)
    assert Webcams(Config.from_env(), db, None).enabled()


def test_only_working_webcams(config, db):
    now = 1_798_474_000
    batch = Webcams(config, db, None).build(
        [webcam(1), webcam(2, status="inactive"), webcam(3, updated="2026-12-20T16:00:00Z"),
         webcam(4) | {"location": None}], now)
    [camera] = batch.snapshot
    assert camera.entity == "1" and camera.data["about"] == ["river"]


def test_pages_are_read_within_the_limits_of_the_free_key(monkeypatch, config, db):
    monkeypatch.setenv("CHAINHOME_WINDY_KEY", KEY)
    source, asked = Webcams(Config.from_env(), db, None), []
    monkeypatch.setattr(cameras.time, "time", lambda: 1_798_474_000)

    async def get(url, headers, params):
        asked.append((params["nearby"].split(",")[2], int(params["offset"])))
        assert headers == {"x-windy-api-key": KEY}
        total = 70 if params["nearby"].endswith(",60") else 5000
        first = int(params["offset"])
        page = [webcam(i) for i in range(first, min(first + 50, total))]
        return 200, json.dumps({"total": total, "webcams": page}).encode(), {}

    async def no_wait(seconds):
        return None

    monkeypatch.setattr(source, "get", get)
    monkeypatch.setattr(cameras.asyncio, "sleep", no_wait)
    batch = asyncio.run(source.collect())
    assert [o for r, o in asked if r == "60"] == [0, 50]
    assert max(o for _, o in asked) == 1000 and len(batch.snapshot) == 1050
    # Windy answers 400 to a circle of 500 km: farther away there are six of 250, and shorter.
    assert [r for r, o in asked if not o] == ["60"] + ["250"] * 7
    assert len(asked) == 2 + 21 + 6 * 4


def test_far_areas_that_fail_do_not_lose_the_others(monkeypatch, config, db):
    monkeypatch.setenv("CHAINHOME_WINDY_KEY", KEY)
    source, asked = Webcams(Config.from_env(), db, None), []
    monkeypatch.setattr(cameras.time, "time", lambda: 1_798_474_000)

    async def circle(lat, lon, radius, most):
        asked.append((lat, lon))
        if len(asked) == 3:
            raise TimeoutError
        away = webcam(900) | {"location": {"latitude": 52.5, "longitude": 13.4}}  # Berlin
        return {len(asked): webcam(len(asked)), 900: away}

    monkeypatch.setattr(source, "circle", circle)
    batch = asyncio.run(source.collect())
    assert len(batch.snapshot) == 7 and "PARTIAL, 1 of 6" in batch.note
    home = source.config
    assert all(395 < distance_km(home.lat, home.lon, *one) < 405 for one in asked[2:])


def test_only_addresses_of_windy_are_opened():
    view = windy_view({
        "images": {"current": {"preview": "https://windy.com.evil.example/x.jpg"}},
        "player": {"day": "https://webcams.windy.com/webcams/public/embed/player/1/day"},
        "urls": {"detail": "javascript:alert(1)"}, "lastUpdatedOn": "2026-12-28T16:00:00Z"}, "1")
    assert view["picture"] is None and view["page"] == "https://www.windy.com/webcams/1"
    page = "https://windy.com/webcams/1"  # without "www": it used to be refused
    assert windy_view({"urls": {"detail": page}}, "1")["page"] == page
    assert view["day"].startswith("https://webcams.windy.com/")


def test_the_key_stays_on_the_server(monkeypatch, config, db):
    monkeypatch.setenv("CHAINHOME_WINDY_KEY", KEY)
    config = Config.from_env()
    now, seen = int(time.time()), []
    db.store("webcams", Batch(snapshot=[Track("7", now, 44.9, 8.9, {"name": "x"})]), private=False)

    async def windy(request):
        seen.append((request.path, request.headers["x-windy-api-key"]))
        return aio.json_response(webcam(7) | {
            "images": {"current": {"preview": "https://images-webcams.windy.com/7.jpg?token=t"}}})

    async def scenario():
        upstream = aio.Application()
        upstream.add_routes([aio.get("/{number}", windy)])
        async with TestServer(upstream) as fake:
            import aiohttp
            monkeypatch.setattr(cameras, "WINDY", str(fake.make_url("")).rstrip("/"))
            async with aiohttp.ClientSession() as session, TestClient(TestServer(
                    build_app(config, db, [Webcams(config, db, None)], session))) as client:
                texts = [await (await client.get(p)).text() for p in (
                    "/api/webcams/7", "/api/webcams/7", "/api/config", "/api/status", "/status")]
                return texts, (await client.get("/api/webcams/8")).status

    texts, unknown = asyncio.run(scenario())
    assert json.loads(texts[0])["picture"].endswith("token=t")
    assert seen == [("/7", KEY)]  # the second answer comes from memory
    assert unknown == 404
    assert not any(KEY in t for t in texts)

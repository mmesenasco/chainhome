"""Names of places, search, and what the page may load."""

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_map import ask

from chainhome import web
from chainhome.web import build_app


@pytest.fixture
def asked(monkeypatch):
    urls = []

    async def answer(app, url, keep):
        urls.append(url)
        app[web.ASKED][url] = (1e18, None)
        if "/reverse" in url:
            return {"display_name": "Baldissero d'Alba, Cuneo"}
        return [{"display_name": "Volpedo", "lat": "44.89", "lon": "8.98", "extra": 1}]

    async def no_wait(seconds):
        return None

    monkeypatch.setattr(web, "ask", answer)
    monkeypatch.setattr(web.asyncio, "sleep", no_wait)
    return urls


def test_place_and_search(config, db, asked):
    (_, place), (_, found) = ask(
        config, db, "/api/place?lat=44.7714512&lon=7.88694&lang=it", "/api/search?q=Volpedo")
    assert place == {"name": "Baldissero d'Alba, Cuneo"}
    assert found == [{"name": "Volpedo", "lat": 44.89, "lon": 8.98}]
    assert "lat=44.77145&" in asked[0] and "accept-language=it" in asked[0]
    assert "accept-language=en" in asked[1]


def statuses(config, db, *paths):
    async def scenario():
        async with TestClient(TestServer(build_app(config, db, []))) as client:
            return [(await client.get(p)).status for p in paths]

    return asyncio.run(scenario())


def test_search_text_cannot_change_the_question(config, db, asked):
    assert statuses(config, db, "/api/search?q=a%26limit%3D50%23x", "/api/search?q=a",
                    "/api/place?lat=99&lon=1", "/api/place?lat=1&lon=1&lang=x%26y") == [
        200, 400, 400, 200]
    assert "limit=6" in asked[0] and "%26limit%3D50%23x" in asked[0]
    assert "accept-language=en" in asked[1]


def test_the_geocoder_can_be_switched_off(monkeypatch, config, db, asked):
    monkeypatch.setenv("CHAINHOME_GEOCODER", "false")
    config = type(config).from_env()
    assert statuses(config, db, "/api/place?lat=44&lon=8", "/api/search?q=Volpedo") == [404, 404]
    assert asked == []


def test_the_page_may_load_pictures_only_from_known_hosts(config, db):
    [(response, _)] = ask(config, db, "/")
    policy = response.headers["Content-Security-Policy"]
    assert "https://tiles.maps.eox.at" in policy and "https://gibs.earthdata.nasa.gov" in policy
    assert "nominatim" not in policy  # asked by the server, never by the browser

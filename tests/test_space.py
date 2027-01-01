"""The pictures from space: which passes are listed, and which tiles are asked for."""

from __future__ import annotations

import asyncio
import io
import json

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer
from PIL import Image

from chainhome import space
from chainhome.collectors.scenes import Scenes, clouded, passes
from chainhome.web import build_app


def scene(name, when, sat="Sentinel-2A", tile=None):
    return {"id": name, "bbox": [8, 44, 9, 45],
            "properties": {"datetime": when, "platform": sat, "s2:mgrs_tile": tile}}


def test_scenes_are_joined_by_pass():
    found = passes("sentinel-2-l2a", [
        scene("A1_0900", "2026-12-28T10:23:41Z", tile="32TMQ"),
        scene("A1_1200", "2026-12-28T10:23:41Z", tile="32TMQ"),  # worked out again
        scene("A2", "2026-12-28T10:28:41Z", tile="32TMR"),
        scene("B", "2026-12-28T10:24:00Z", "Sentinel-2B", "32TMQ"),
        scene("C", "2026-12-31T10:23:00Z", tile="32TMQ")])
    assert [(p["sat"], p["items"]) for p in found] == [
        ("sentinel-2a", ["C"]), ("sentinel-2a", ["A1_1200", "A2"]), ("sentinel-2b", ["B"])]


def test_cloud_as_the_satellite_says_it():
    assert clouded("sentinel-2-l2a", np.array([4, 8, 9, 3, 6])).tolist() == [
        False, True, True, True, False]
    clear, cloud = 21824, 22280  # of Landsat: clear ground, high confidence of cloud
    assert clouded("landsat-c2-l2", np.array([clear, cloud])).tolist() == [False, True]


def test_a_pass_is_measured_on_the_area(config, db):
    source = Scenes(config, db, None)
    half = np.zeros((2, 80, 96), np.uint8)
    half[0, :, :48], half[1, :, :48] = 4, 255
    half[0, :20, :48] = 9

    async def crop(collection, item, draw):
        return half
    source.crop = crop
    assert asyncio.run(source.measure("sentinel-2-l2a", ["one"])) == {"cover": 0.5, "cloud": 0.25}
    assert asyncio.run(source.measure("sentinel-1-rtc", ["one"])) == {"cover": 0.5}


def test_the_empty_edge_of_landsat_is_not_seen(config, db):
    source = Scenes(config, db, None)
    edge = np.full((2, 80, 96), 255, np.uint16)
    edge[0] = 21824
    edge[0, :, :24] = 1  # the mark of an empty pixel

    async def crop(collection, item, draw):
        return edge
    source.crop = crop
    found = asyncio.run(source.measure("landsat-c2-l2", ["one"]))
    assert (found["cover"], found["cloud"]) == (0.75, 0.0)


def test_the_empty_tile_is_transparent():
    assert Image.open(io.BytesIO(space.EMPTY)).convert("RGBA").getpixel((0, 0))[3] == 0


@pytest.fixture
def tiles():
    made = space.Tiles()
    made.asked = []

    async def ask(url, body=None):
        made.asked.append((url, body))
        if body:
            return 200, json.dumps({"searchid": "abc"}).encode()
        return (404, b"nothing here") if "/9/1/1." in url else (200, b"\x89PNG....")
    made.ask = ask
    return made


def test_a_tile_is_asked_for_once(tiles):
    one = {"id": "sentinel-2a-20261228T1023", "items": ["A1", "A2"], "ts": 1}

    async def go():
        for _ in range(3):
            await tiles.get(space.KINDS["colour"], one, 9, 268, 184)
        return await tiles.get(space.KINDS["colour"], one, 9, 1, 1)
    assert asyncio.run(go()) == space.EMPTY
    assert len(tiles.asked) == 3  # the name of the set, one tile, one tile outside the strip
    assert tiles.asked[0][1]["filter"]["args"][1] == ["A1", "A2"]


def test_the_colours_of_heat_follow_the_day():
    kind = space.KINDS["heat"]
    assert ("rescale", "1,11") in space.drawn(kind, {"lo": 1, "hi": 11})


def test_only_listed_pictures_near_home(config, db):
    source = Scenes(config, db, None)
    db.set_state("scenes", json.dumps({"box": [44.5, 8.2, 45.3, 9.5], "now": {
        "mtg_fd:rgb_geocolour": 1798812600, "mtg_fd:rgb_fog": 1798812600}, "daily": {}, "sharp": {
        "sentinel-2-l2a": [{"id": "s", "sat": "sentinel-2a", "ts": 1, "items": ["A"],
                            "cover": 1, "cloud": 0.1}]}}))

    async def go():
        async with TestClient(TestServer(build_app(config, db, [source]))) as client:
            looks = await client.get("/api/space")
            return await looks.text(), await client.get("/api/space/colour/other/9/268/184.png")
    body, missing = asyncio.run(go())
    kinds = {k["id"]: k for k in json.loads(body)["kinds"]}
    assert kinds["colour"]["looks"] == [
        {"id": "s", "sat": "sentinel-2a", "ts": 1, "cover": 1, "cloud": 0.1}]
    assert len(kinds["now_fog"]["looks"]) < len(kinds["now"]["looks"])  # only those in the dark
    assert missing.status == 404

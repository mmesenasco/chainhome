"""Public road cameras."""

import asyncio
import json
from datetime import datetime
from email.utils import formatdate

import pytest
from aiohttp.test_utils import TestClient, TestServer
from test_map import ask

from chainhome.collectors.cameras import ROME, Cameras, MyWebcams, italian
from chainhome.config import Config
from chainhome.web import build_app

NOW = int(datetime(2026, 12, 28, 17, 30, tzinfo=ROME).timestamp())


def webcam(uuid, clip="dt1/a-0.mp4", hour="17:25", lat=44.85):
    return {"c_uuid": uuid, "t_day": "28-12-2026", "t_time": hour, "n_crd_lat": lat,
            "n_crd_lon": 8.8, "t_des_pub": "A07 Km.  068,900 Sud",
            "frames": {"V": {"t_url": clip}}}


def test_italian_cameras_that_work():
    [camera] = italian({"webcams": [
        webcam("a"), webcam("old", hour="14:28"), webcam("nowhere", lat=None),
        webcam("odd", clip="//evil.example/x.mp4"), webcam("up", clip="../x.mp4"),
        webcam("none") | {"frames": None}]}, NOW)
    assert camera.entity == "it-a" and camera.ts == NOW - 300
    assert camera.data["name"] == "A07 Km. 068,900 Sud"
    assert camera.data["video"] == "https://video.autostrade.it/video-mp4_hq/dt1/a-0.mp4"


def test_the_list_becomes_a_map(config, db, monkeypatch):
    source = Cameras(config, db, None)
    monkeypatch.setattr("chainhome.collectors.cameras.time.time", lambda: NOW)

    listed = [webcam("a"), webcam("old", hour="14:28")]

    async def get(url, **kwargs):
        if "serravalle" in url:
            asked.append(url)
            return 200, b'<a href="/index.php/pagine/videowall/4/tortona">', {}
        return 200, json.dumps({"webcams": listed}).encode(), {}
    asked = []

    class Head:
        """A site where one clip is fresh, one is old, and the others are gone."""

        def __init__(self, url):
            self.status = 200 if url.endswith(("a4/1147.mp4", "webcam/1000.mp4")) else 404
            self.headers = {"Last-Modified": formatdate(NOW - (300 if "a4" in url else 9000))}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

    class Session:
        def head(self, url, timeout=None):
            return Head(url)

    async def at_once(_):
        return None
    monkeypatch.setattr("chainhome.collectors.cameras.asyncio.sleep", at_once)
    monkeypatch.setattr(source, "session", Session())
    monkeypatch.setattr(source, "get", get)
    batch = asyncio.run(source.collect())
    assert batch.note.startswith("1 working of 2 listed, 1 of the others, 1 live; PARTIAL")
    assert len(asked) == 4 and not any("stream" in url for url in asked)  # never a stream
    gate = batch.snapshot[2]
    assert gate.entity == "ms-tortona" and gate.data["live"].endswith("/get_stream/tortona")
    assert batch.snapshot[1].entity == "a4-1147" and batch.snapshot[1].data["operator"] == "SATAP"
    db.store("cameras", batch, private=False)
    (page, _), (_, doc) = ask(config, db, "/", "/api/now/cameras")
    places = [f["geometry"]["coordinates"] for f in doc["features"]]
    assert sorted(places) == [[7.73, 45.132], [8.8, 44.85], [8.844, 44.909]]
    policy = page.headers["Content-Security-Policy"]
    assert "media-src https://video.autostrade.it https://www.satapweb.it" in policy
    listed.pop(0)
    with pytest.raises(ValueError, match="no working camera of 1 listed"):
        asyncio.run(source.collect())


def test_own_webcams_come_from_the_settings(monkeypatch, config, db):
    monkeypatch.setenv("CHAINHOME_MY_WEBCAMS", (
        "Antola|44.57|9.15|https://cams.example/live/a.jpg|Parco Antola|https://parco.example/ ;\n"
        "Old|44.8|9.3|http://old.example:8080/get.php?webcam=x|Somebody;"
        "Gone|44.8|9.4|https://gone.example/a.jpg|Nobody"))
    config = Config.from_env()

    class Answer:
        def __init__(self, status, headers):
            self.status, self.headers = status, headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

    class Session:
        def head(self, url, **_):
            if "gone" in url:
                return Answer(200, {"Content-Type": "text/html"})  # a page that says "not found"
            return Answer(200, {"Content-Type": "image/jpeg"} | (
                {"Last-Modified": "Thu, 24 Aug 2023 19:07:00 GMT"} if "old" in url else {}))

    own = MyWebcams(config, db, Session())
    batch = asyncio.run(own.collect())
    assert [t.data["name"] for t in batch.snapshot] == ["Antola", "Old"]
    assert batch.snapshot[0].data["taken"] is None  # not said: nothing is claimed
    assert batch.snapshot[1].data["taken"] == 1692904020
    assert "Gone" in batch.note
    app = build_app(config, db, [own])

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            return (await client.get("/explore")).headers["Content-Security-Policy"]

    policy = asyncio.run(scenario())
    assert "https://*.windy.com http://old.example:8080 https://cams.example;" in policy.replace(
        " https://gone.example", "")


@pytest.mark.parametrize("wrong", [
    "Antola|44.57|9.15|https://cams.example/a.jpg", "A|north|9|https://x.example/a.jpg|B",
    "A|44|9|javascript:alert(1)|B", "A|44|9|https://x.example;script-src *|B",
    "A|44|9|https://x.example/a.jpg|B|ftp://x.example/"])
def test_a_wrong_webcam_is_explained(monkeypatch, config, wrong):
    monkeypatch.setenv("CHAINHOME_MY_WEBCAMS", wrong)
    with pytest.raises(ValueError, match="CHAINHOME_MY_WEBCAMS"):
        Config.from_env()


def test_without_own_webcams_nothing_is_asked(config, db):
    assert not MyWebcams(config, db, None).enabled()

"""Public road cameras."""

import json
from datetime import datetime

from test_map import ask

from chainhome.collectors.cameras import ROME, Cameras, finnish, italian

NOW = int(datetime(2026, 12, 28, 17, 30, tzinfo=ROME).timestamp())


def webcam(uuid, clip="dt1/a-0.mp4", hour="17:25", lat=44.85):
    return {"c_uuid": uuid, "t_day": "28-12-2026", "t_time": hour, "n_crd_lat": lat,
            "n_crd_lon": 8.8, "t_des_pub": "A07 Km.  068,900 Sud",
            "frames": {"V": {"t_url": clip}}}


def station(name, status="GATHERING", updated="2026-12-28T16:20:00Z"):
    return {"geometry": {"coordinates": [23.9, 60.0, 0]}, "properties": {
        "id": name, "name": "kt51_Inkoo", "collectionStatus": status, "dataUpdatedTime": updated,
        "presets": [{"id": "C0150301", "inCollection": True},
                    {"id": "C0150302", "inCollection": False},
                    {"id": "../x", "inCollection": True}]}}


def test_italian_cameras_that_work():
    [camera] = italian({"webcams": [
        webcam("a"), webcam("old", hour="14:28"), webcam("nowhere", lat=None),
        webcam("odd", clip="//evil.example/x.mp4"), webcam("up", clip="../x.mp4"),
        webcam("none") | {"frames": None}]}, NOW)
    assert camera.entity == "it-a" and camera.ts == NOW - 300
    assert camera.data["name"] == "A07 Km. 068,900 Sud"
    assert camera.data["video"] == "https://video.autostrade.it/video-mp4_hq/dt1/a-0.mp4"


def test_finnish_cameras_that_work():
    [camera] = finnish({"features": [station("C01"), station("C02", status="REMOVED"),
                                     station("C03", updated="2026-12-28T10:00:00Z")]}, NOW)
    assert (camera.lat, camera.lon) == (60.0, 23.9)
    assert camera.data["pictures"] == ["https://weathercam.digitraffic.fi/C0150301.jpg"]


def test_one_country_is_enough(config, db, monkeypatch):
    import asyncio

    source = Cameras(config, db, None)
    monkeypatch.setattr("chainhome.collectors.cameras.time.time", lambda: NOW)

    async def get(url, **kwargs):
        if "digitraffic" in url:
            raise TimeoutError
        return 200, json.dumps({"webcams": [webcam("a")]}).encode(), {}

    monkeypatch.setattr(source, "get", get)
    batch = asyncio.run(source.collect())
    assert batch.note == "1 in Italy; PARTIAL, missing Finland TimeoutError"
    db.store("cameras", batch, private=False)
    (page, _), (_, doc) = ask(config, db, "/", "/api/now/cameras")
    assert doc["features"][0]["geometry"]["coordinates"] == [8.8, 44.85]
    assert "media-src https://video.autostrade.it;" in page.headers["Content-Security-Policy"]

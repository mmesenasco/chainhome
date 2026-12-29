"""TomTom, from the shape in its guide: a real key is never used in the tests."""

import asyncio
import json
from dataclasses import replace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome.collectors.tomtom import (
    DAY,
    MONTH,
    POINTS,
    TomTom,
    box,
    readable,
    spend,
    thin,
    used,
)
from chainhome.db import Batch, Sample, Track
from chainhome.web import build_app

KEY, NOW = "not-a-real-key", 1798560000


def incident(icon, points, delay=0, roads=("A7",), uid="1", **more):
    kind = "LineString" if len(points) > 1 else "Point"
    return {"type": "Feature", "geometry": {
        "type": kind, "coordinates": points if len(points) > 1 else points[0]}, "properties": {
        "id": uid, "iconCategory": icon, "magnitudeOfDelay": 2, "delay": delay, "length": 2300,
        "from": "Tortona", "to": "Casei Gerola", "roadNumbers": list(roads),
        "events": [{"description": "Coda", "code": 101, "iconCategory": icon}],
        "startTime": "2026-12-29T15:00:00Z", "endTime": None, **more}}


class Answer:
    def __init__(self, status=200, body=b"{}", headers=None):
        self.status, self.body, self.headers = status, body, headers or {}
        self.asked = []

    def get(self, url, **kwargs):
        self.asked.append((url, kwargs))
        return self

    async def read(self):
        return self.body

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def keyed(config):
    return replace(config, tomtom_key=KEY)


def test_off_without_a_key(config, keyed, db):
    assert not TomTom(config, db, None).enabled() and TomTom(keyed, db, None).enabled()


def test_the_area_is_within_the_limit():
    west, south, east, north = map(float, box(44.9, 8.87).split(","))
    assert (north - south) * 111.2 * (east - west) * 78.85 <= 10_000
    assert west < 8.87 < east and south < 44.9 < north


def test_incidents(keyed):
    lon, lat = keyed.lon, keyed.lat
    jam = incident(6, [[lon + i / 1000, lat + 0.05] for i in range(200)], delay=840)
    far = incident(1, [[lon + 0.55, lat]], uid="2")
    first, second = [f["properties"] for f in readable({"incidents": [jam, far]}, keyed, NOW)[
        "features"]]
    assert first["what"] == "jam" and first["minutes"] == 14
    assert first["length"] == 2.3 and len(first["path"]) <= POINTS + 1
    assert first["closest"] < 6 < second["closest"] and second["path"] is None


def test_a_line_keeps_its_ends():
    line = [[i, i] for i in range(1001)]
    assert thin(line)[0] == [0, 0] and thin(line)[-1] == [1000, 1000]


def asked(settings, db, answer, *paths):
    async def scenario():
        app = build_app(settings, db, [], answer)
        async with TestClient(TestServer(app)) as client:
            out = []
            for p in paths:
                response = await client.get(p)
                out.append((response.status, await response.read(),
                            response.headers.get("Cache-Control")))
            return out
    return asyncio.run(scenario())


def test_nothing_is_kept_and_everyone_gets_an_answer_of_his_own(keyed, db):
    lon, lat = keyed.lon, keyed.lat
    body = json.dumps({"incidents": [incident(6, [[lon, lat], [lon, lat + 0.1]], 900)]}).encode()
    answer = Answer(body=body, headers={"Cache-Control": "max-age=60"})
    first, second = asked(keyed, db, answer, "/api/live/traffic", "/api/live/traffic")
    assert first[0] == second[0] == 200 and len(answer.asked) == 2  # no copy for the second
    assert first[2] == "max-age=60" and b"Casei Gerola" in first[1]
    for table in ("snapshot", "samples", "events", "situations"):
        assert not db.rows(f"SELECT * FROM {table}")  # noqa: S608
    assert "Casei" not in "".join(r["value"] for r in db.rows("SELECT value FROM state"))


def test_pictures_pass_through(config, keyed, db):
    path = "/api/traffic/9/268/183.png"
    answer = Answer(body=b"\x89PNG picture", headers={"Cache-Control": "max-age=30"})
    assert [r[::2] for r in asked(keyed, db, answer, path, path)] == [(200, "max-age=30")] * 2
    assert len(answer.asked) == 2
    assert asked(keyed, db, Answer(body=b"\x89PNG"), path)[0][2] == "no-store"
    assert asked(keyed, db, answer, "/api/traffic/2/1/1.png")[0][0] == 404
    assert asked(config, db, answer, path)[0][0] == 404
    assert asked(config, db, answer, "/api/live/trips")[0][0] == 404


def test_the_key_never_shows(keyed, db):
    for status, body, _ in asked(keyed, db, Answer(403), "/api/live/traffic", "/api/live/trips",
                                 "/api/traffic/9/268/183.png", "/api/config"):
        assert KEY.encode() not in body and status in (200, 502)
    with pytest.raises(RuntimeError, match="refuses the key"):  # the list of the sources says so
        asyncio.run(TomTom(keyed, db, None).collect())


def test_trips(keyed, db):
    body = json.dumps({"routes": [{"summary": {
        "lengthInMeters": 71000, "travelTimeInSeconds": 4200,
        "historicTrafficTravelTimeInSeconds": 3300, "noTrafficTravelTimeInSeconds": 3000}}]})
    answer = Answer(body=body.encode())
    [(status, said, keep)] = asked(keyed, db, answer, "/api/live/trips")
    trips = json.loads(said)["trips"]
    assert status == 200 and keep == "no-store" and len(trips) == len(keyed.trips) == 4
    assert trips[0] == {"name": "Milano", "lat": 45.464, "lon": 9.19, "km": 71, "minutes": 70,
                        "usual": 55}
    assert all(KEY not in url for url, _ in answer.asked)


def test_the_month_has_an_end(keyed, db):
    for _ in range(DAY["incidents"]):
        spend(db, "incidents")
    [(status, _, _)] = asked(keyed, db, Answer(), "/api/live/traffic")
    assert status == 429 and MONTH["incidents"] < 2500 and MONTH["routes"] < 20_000
    spend(db, "tiles")  # each kind has its own count
    assert sum(used(db).values()) == 2 * (DAY["incidents"] + 1)


def test_what_the_first_version_kept_goes_away(keyed, db):
    db.store("tomtom", Batch(samples=[Sample("count/jam", NOW, 3)],
                             snapshot=[Track("1", NOW, 44.9, 8.8, {})]), private=False, now=NOW)
    db.conn.execute("INSERT INTO situations VALUES ('a','road','tomtom-1',1,1,NULL,1,1,1,1,1,1,"
                    "'{}'), ('b','road','road-1',1,1,NULL,1,1,1,1,1,1,'{}')")
    batch = asyncio.run(TomTom(keyed, db, None).collect())
    assert "0 of 2,400 incidents" in batch.note
    assert not db.rows("SELECT * FROM snapshot") and not db.rows("SELECT * FROM samples")
    assert [r["id"] for r in db.rows("SELECT id FROM situations")] == ["b"]

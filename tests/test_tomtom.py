"""TomTom, from the shape in its guide: a real key is never used in the tests."""

import asyncio
import json
from dataclasses import replace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import situations
from chainhome.collector import RateLimited
from chainhome.collectors.tomtom import MONTH, POINTS, TomTom, box, thin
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


def test_incidents(keyed, db):
    lon, lat = keyed.lon, keyed.lat
    jam = incident(6, [[lon + i / 1000, lat + 0.05] for i in range(200)], delay=840)
    far = incident(1, [[lon + 0.55, lat]], uid="2")
    batch = TomTom(keyed, db, None).build({"incidents": [jam, far]}, NOW)
    first, second = batch.snapshot
    assert first.data["what"] == "jam" and first.data["minutes"] == 14
    assert first.data["length"] == 2.3 and len(first.data["path"]) <= POINTS + 1
    assert first.data["closest"] < 6 < second.data["closest"] and "path" not in second.data
    assert {s.series: s.value for s in batch.samples} == {
        "count/jam": 1, "count/accident": 0, "minutes/jam": 14}
    assert not batch.events  # they belong to TomTom: no archive


def test_a_line_keeps_its_ends():
    line = [[i, i] for i in range(1001)]
    assert thin(line)[0] == [0, 0] and thin(line)[-1] == [1000, 1000]


@pytest.mark.parametrize(("status", "said"), [(403, "refuses the key"), (500, "answers 500")])
def test_the_key_never_shows_in_an_error(keyed, db, status, said):
    with pytest.raises(RuntimeError, match=said) as caught:
        asyncio.run(TomTom(keyed, db, Answer(status)).collect())
    assert KEY not in str(caught.value)


def test_the_month_has_an_end(keyed, db):
    answer = Answer(body=b'{"incidents": []}')
    batch = asyncio.run(TomTom(keyed, db, answer).collect())
    assert "1 readings this month" in batch.note
    month = next(iter(json.loads(db.get_state("tomtom.used"))))
    db.set_state("tomtom.used", json.dumps({month: MONTH}))
    with pytest.raises(RateLimited):
        asyncio.run(TomTom(keyed, db, answer).collect())
    assert len(answer.asked) == 1
    assert 2500 >= 31 * 86400 / TomTom.interval


def test_the_pictures_are_kept_and_the_key_stays_here(config, keyed, db):
    def ask(settings, answer, *paths):
        async def scenario():
            app = build_app(settings, db, [], answer)
            async with TestClient(TestServer(app)) as client:
                out = []
                for p in paths:
                    response = await client.get(p)
                    out.append((response.status, await response.read()))
                return out
        return asyncio.run(scenario())
    answer = Answer(body=b"\x89PNG picture")
    path = "/api/traffic/9/268/183.png"
    assert ask(keyed, answer, path, path) == [(200, answer.body)] * 2 and len(answer.asked) == 1
    assert ask(keyed, answer, "/api/traffic/2/1/1.png")[0][0] == 404
    assert ask(config, answer, path)[0][0] == 404
    [(status, body)] = ask(keyed, Answer(403), path)
    assert status == 502 and KEY.encode() not in body
    [(_, body)] = ask(keyed, answer, "/api/config")
    assert json.loads(body)["traffic"] is True and KEY.encode() not in body


def test_a_long_queue_is_a_situation_and_joins_the_bulletin(keyed, db):
    lon, lat = keyed.lon, keyed.lat
    collector = TomTom(keyed, db, None)
    queue = incident(6, [[lon, lat + 0.05], [lon, lat + 0.07]], delay=2000)
    short = incident(6, [[lon, lat - 0.1]], delay=120, uid="2")
    db.store("tomtom", collector.build({"incidents": [queue, short]}, NOW), private=False, now=NOW)
    [(case, sure)] = [x for x in situations.examine(situations.View(db, keyed, NOW), [])[0]]
    assert (case.kind, case.level, case.house, sure) == ("road", 2, 1, situations.LIKELY)
    assert case.facts["minutes"] == 33 and case.facts["what"] == "queue"

"""Messages on the phone: few, certain, never twice."""

import asyncio
import json
from dataclasses import replace
from datetime import datetime

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from chainhome import alerts, words
from chainhome.collectors.situations import Alerts
from chainhome.config import Config
from chainhome.situations import EYES, ROME
from chainhome.web import build_app

NOON = int(datetime(2026, 11, 10, 12, 0, tzinfo=ROME).timestamp())
HOUR = 3600
PUT = "INSERT OR REPLACE INTO situations VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)"


@pytest.fixture
def world(db):
    def put(id="a", kind="flood", house=2, level=2, sure=2, start=NOON - 600, closed=None,
            facts=None, **data):
        facts = facts or {"river": "Scrivia", "name": "Guazzora", "over": 2, "metres": 8.1}
        with db.conn:
            db.conn.execute(PUT, (
                id, kind, id, start, start, closed, level, level, house, sure, 44.9, 8.9,
                json.dumps({"facts": facts, "quiet": 3 * HOUR} | data)))
    return put


def tell(db, now=NOON, rule="few", night=True, sent=True):
    found = alerts.due(db, rule, night, now, True, sent)
    for m in found:
        alerts.note(db, m, sent, now)
    return [(m.what, m.title) for m in found]


def test_a_story_from_its_beginning_to_its_end(db, world):
    world()
    assert tell(db) == [("start", "Scrivia sopra la soglia di guardia")]
    assert tell(db, NOON + 60) == []
    world(level=3, facts={"river": "Scrivia", "name": "Guazzora", "over": 3, "metres": 9})
    assert tell(db, NOON + 120) == [("worse", "Più grave: Scrivia sopra la soglia di pericolo")]
    world(level=2)
    assert tell(db, NOON + 180) == []  # better is no news
    world(closed=NOON + 200)
    assert tell(db, NOON + 200 + 3 * HOUR) == [
        ("over", "Finita: Scrivia sopra la soglia di guardia")]
    assert tell(db, NOON + 260 + 3 * HOUR) == []


@pytest.mark.parametrize(("rule", "how", "rings"), [
    ("few", {"house": 1, "level": 3}, False), ("more", {"house": 1, "level": 3}, True),
    ("more", {"house": 1, "level": 1}, False), ("more", {"house": 0, "level": 4}, False),
    ("more", {"sure": 0, "house": 1, "level": 4}, False), ("few", {"sure": 1}, True),
    ("off", {"house": 3, "level": 4}, False), ("few", {"fading": True}, False)])
def test_what_is_worth_a_message(db, world, rule, how, rings):
    world(**how)
    assert bool(tell(db, rule=rule)) is rings


def test_the_night_waits_unless_it_is_serious(db, world):
    late = NOON + 12 * HOUR
    world(start=late - 60)
    assert tell(db, late) == []
    assert tell(db, late, night=False)
    world("b", start=late - 60, level=3)
    assert [w for w, _ in tell(db, late)] == ["start"]
    world("c", start=late)
    assert [w for w, _ in tell(db, late + 7 * HOUR)] == ["start"]  # still open in the morning


def test_what_was_only_noted_is_told_once_there_is_a_channel(db, world):
    world()
    assert tell(db, sent=False) and not tell(db, NOON + 60, sent=False)
    assert tell(db, NOON + 120)
    world("b", closed=NOON)
    alerts.note(db, alerts.Message("b", "start", "flood", 2, 2, "x", "y"), False, NOON - 60)
    assert tell(db, NOON + 180) == []  # the end of something the phone never heard of


def test_a_flood_of_messages_is_held_but_not_what_is_urgent(db, world):
    for i in range(9):
        world(f"s{i}")
    assert len(tell(db)) == alerts.MOST
    assert tell(db, NOON + 60) == []
    world("u", house=3)
    assert len(tell(db, NOON + 120)) == 1


def test_a_blind_source_does_not_tell_that_it_is_over(db, world):
    world()
    tell(db)
    world(closed=NOON, unseen=True)
    [m] = alerts.due(db, "few", True, NOON + HOUR, True)
    assert "potrebbe non essere finita" in m.text


def test_every_kind_has_words():
    facts = {"magnitude": 4.2, "km": 9, "river": "R", "name": "N", "over": 1, "metres": 1.5,
             "customers": 200, "where": "area", "level": 2, "zone": "Z", "scale": "G",
             "road": "A7", "what": "accident", "flash_km": 4}
    for kind in EYES:
        for italian in (True, False):
            s = {"kind": kind, "facts": facts, "house": 2, "sure": 1}
            text = words.title(s, italian) + words.detail(s, italian)
            assert text and "None" not in text and "{" not in text
    assert words.title({"kind": "quake", "facts": {"magnitude": 4.2}}, True).endswith("4,2")


def test_it_leaves_and_a_refusal_never_tells_the_address(config, db, world, monkeypatch):
    got, answer = [], [200]
    monkeypatch.setattr("chainhome.collectors.situations.time.time", lambda: NOON)

    async def hook(request):
        got.append(await request.json())
        return web.Response(status=answer[0])

    async def scenario():
        app = web.Application()
        app.add_routes([web.post("/api/webhook/secret", hook)])
        async with TestServer(app) as server, ClientSession() as session:
            c = replace(config, alert_webhook=str(server.make_url("/api/webhook/secret")))
            world()
            answer[0] = 500
            with pytest.raises(RuntimeError, match="HTTP 500") as refused:
                await Alerts(c, db, session).collect()
            answer[0] = 200
            await Alerts(c, db, session).collect()  # what did not leave is tried again
            await Alerts(c, db, session).collect()
            return str(refused.value)
    assert "secret" not in asyncio.run(scenario())
    assert len(got) == 2 and got[1]["title"].startswith("Scrivia") and got[1]["what"] == "start"


def test_the_page(config, db, world):
    async def scenario():
        app = build_app(config, db, [])
        async with TestClient(TestServer(app)) as client:
            world(start=int(datetime.now().timestamp()) - 60)
            doc = await (await client.get("/api/alerts")).json()
            no = await client.post("/api/alerts/test", json={})
            other = await client.post("/api/alerts/test", json={}, headers={"Origin": "http://x"})
            return doc, no.status, other.status
    doc, no, other = asyncio.run(scenario())
    assert not doc["channel"] and doc["rehearsal"]["false"]["few"] == 1
    assert (no, other) == (409, 403)


@pytest.mark.parametrize(("name", "value"), [("ALERTS", "all"), ("ALERT_WEBHOOK", "ha.local/x")])
def test_wrong_settings_are_told(monkeypatch, name, value):
    monkeypatch.setenv(f"CHAINHOME_{name}", value)
    with pytest.raises(ValueError, match=name) as error:
        Config.from_env({})
    assert "ha.local" not in str(error.value)

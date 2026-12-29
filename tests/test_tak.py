"""The feed for ATAK, read as a phone would."""

import asyncio
import json
import time
import xml.etree.ElementTree as ET
from dataclasses import replace

import pytest

from chainhome import tak
from chainhome.db import Batch, Event, Track

PING = b'<event version="2.0" uid="me-ping" type="t-x-c-t" how="m-g"><detail/></event>'


@pytest.fixture
def near(config, db):
    now = int(time.time())

    def put(source, *tracks, **more):
        db.store(source, Batch(**{more.pop("into", "snapshot"): [
            Track(e, now - ago, config.lat + north, config.lon, data)
            for e, ago, north, data in tracks]}), private=more.pop("private", False), now=now)
    return put


def read(db, config, now=None):
    return {uid: ET.fromstring(x) for uid, x in  # noqa: S314
            tak.picture(db, config, now or int(time.time())).items()}


def test_aircraft_and_ships(config, db, near):
    near("adsb_military", ("4b8392", 60, 0.5, {"flight": "KR07", "type": "C130", "alt": 10000,
                                              "gs": 100.0, "track": 370.0}), into="tracks")
    near("adsb_area", ("39ac18", 60, 0.1, {"flight": "SAMU26", "role": "rescue", "heli": True,
                                          "alt": "ground"}),
         ("old", 3000, 0.1, {}), ("far", 60, 9, {}), into="tracks")
    near("openwaters_ais", ("247", 60, -0.5, {"name": "A & B <\x07>", "why": "listed", "sog": 8}),
         ("248", 60, -0.5, {"why": "traffic"}))
    seen = read(db, config)
    assert set(seen) == {"chainhome.air.4b8392", "chainhome.air.39ac18", "chainhome.sea.247"}
    army = seen["chainhome.air.4b8392"]
    assert army.get("type") == "a-u-A-M-F" and army.find("point").get("hae") == "3048"
    assert army.find("detail/track").attrib == {"speed": "51.4", "course": "10.0"}
    rescue = seen["chainhome.air.39ac18"]
    assert rescue.get("type") == "a-n-A-C-H" and rescue.find("detail/track") is None
    assert seen["chainhome.sea.247"].find("detail/contact").get("callsign") == "A & B <>"


def test_a_situation_and_an_earthquake_told_twice(config, db):
    now = int(time.time())
    with db.conn:
        db.conn.execute(
            "INSERT INTO situations VALUES ('s','fire','k',?,?,NULL,3,3,1,2,44.8,8.9,?)",
            (now, now, json.dumps({"facts": {"km": 9}, "quiet": 1})))
    for source, lat in (("ingv", 44.5), ("emsc", 44.52)):
        db.store(source, Batch(events=[Event("q", "earthquake", now - 60, "M 3 X", 1, lat, 8.9,
                                             {"magnitude": 3.0, "depth_km": 9})]),
                 private=False, now=now)
    seen = read(db, config)
    assert set(seen) == {"chainhome.situation.s", "chainhome.quake.ingv.q"}
    fire = seen["chainhome.situation.s"]
    assert fire.find("detail/color").get("argb") == "-45747"  # 0xFFFF4D4D with its sign
    assert "9 km" in fire.find("detail/remarks").text


def test_private_tracks_stay_home(config, db, near):
    near("adsb_area", ("x", 60, 0.1, {}), into="tracks", private=True)
    near("meshmonitor", ("node", 60, 0.1, {}), into="tracks", private=True)
    assert read(db, config) == {}


def test_a_phone_on_the_line(config, db, near, monkeypatch):
    near("fires", ("f", 60, 0.2, {"mw": 9.0, "familiar": False}))

    async def scenario():
        bridge = tak.Bridge(db, replace(config, host="127.0.0.1"))
        server = await asyncio.start_server(bridge.meet, "127.0.0.1", 0)
        async with server:
            reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
            first = await reader.readline()
            writer.write(b"<event type='a-f-G-U-C'><point lat='1' lon='2'/></event>" + PING[:40])
            await writer.drain()
            await asyncio.sleep(0.05)
            writer.write(PING[40:])
            answer = await asyncio.wait_for(reader.readline(), 5)
            now = int(time.time())
            bridge.round(now)
            again = await reader.readline()
            db.store("fires", Batch(snapshot=[]), private=False, now=now)
            bridge.round(now + 30)
            last = await asyncio.wait_for(reader.readline(), 5)
            writer.write(b"x" * (tak.LONGEST + 1))  # never an end: it is let go
            assert await asyncio.wait_for(reader.read(), 5) == b""
            await asyncio.sleep(0.05)
            assert not bridge.clients
            return [ET.fromstring(x) for x in (first, answer, again, last)]  # noqa: S314
    first, answer, again, last = asyncio.run(scenario())
    assert first.get("uid") == again.get("uid") == "chainhome.fire.f"
    assert answer.get("type") == "t-x-c-t-r"
    assert last.get("type") == "t-x-d-d"
    assert last.find("detail/link").get("uid") == "chainhome.fire.f"


def test_it_is_off_unless_asked(config):
    assert not config.tak

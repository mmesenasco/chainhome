"""Who is who: ships and aircraft matched with the public lists."""

import asyncio

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import ships
from chainhome.collector import first_delay
from chainhome.collectors.adsb import AdsbMilitary, role
from chainhome.collectors.lists import ShipLists, parse_aircraft, parse_ships
from chainhome.collectors.openwaters import SLOW_FOR, OpenWaters
from chainhome.db import Batch
from chainhome.web import build_app

NOW = 1_798_455_660  # 28 December 2026, 11:01 UTC
SHIPS = """"type","caption","imo","risk","countries","flag","mmsi","id","url","datasets","aliases"
"VESSEL","HAMGAM","IMO9226956","sanction","ir","","","a","https://x/a","us_ofac_sdn;us_trade_csl",""
"VESSEL","SECRETO","IMO9226956","mare.shadow;poi","","","","b","https://x/b","ua_war_sanctions",""
"VESSEL","TUG","IMO1111111","mare.detained;reg.warn","","","","c","https://x/c","tokyo_mou",""
"VESSEL","FINE","IMO2222222","","","","","d","https://x/d","ext_tokyo_mou_psc",""
"ORGANIZATION","OWNER","IMO3333333","sanction","","","","e","https://x/e","us_ofac_sdn",""
"""
AIRCRAFT = """$ICAO,$Operator,$Type,$Tag 1,$#Tag 2,$#Tag 3,Category,$#Link
33FDC2,Italian Air Force,Gulfstream G550 CAEW,Eye In The Sky,,,Other Air Forces,https://x
"""


def vessel(mmsi, lat=43.0, lon=8.0, **extra):
    return {"geometry": {"coordinates": [lon, lat]}, "properties": {
        "kind": "vessel", "mmsi": mmsi, "position_at": "2026-12-28T11:00:00Z", "type": 80,
        "name": f"S{mmsi}", "length": 200, "nav_status": 0, "sog": 12.0} | extra}


def test_ship_list_joins_the_sources_of_one_ship():
    found = parse_ships(SHIPS)
    assert set(found) == {"9226956", "1111111"}
    ship = found["9226956"]
    assert ship["status"] == ["sanctioned", "shadow fleet", "of interest"]
    assert ship["names"] == ["HAMGAM", "SECRETO"]
    assert ship["lists"] == ["United States", "Ukraine"] and ship["url"] == "https://x/a"


def test_broken_download_keeps_the_old_list(config, db):
    collector = ShipLists(config, db, None)

    async def get(url):
        return 200, SHIPS.encode(), {}

    collector.get = get
    with pytest.raises(ValueError, match="previous list"):
        asyncio.run(collector.collect())


def test_the_list_knows_better_than_the_type():
    known = parse_aircraft(AIRCRAFT)["33fdc2"]
    assert role("GLF5") == "other" and role("GLF5", known) == "awacs"

    def entry(model="", category="", *tags):
        return {"model": model, "category": category, "tags": list(tags)}

    assert role("A332", entry("Airbus A330", "Governments")) == "government"
    assert role("AT76", entry("ATR 72", "Coastguard", "Maritime Patrol")) == "police"
    assert role("H60", entry("Pave Hawk", "USAF", "Search And Rescue")) == "rescue"
    assert role("C17", entry("Mystery", "USAF", "Danger Zone")) == "transport"  # back to the type


def test_military_aircraft_keep_operator_only_if_unknown(config, db):
    db.store("aircraft_list", Batch(reference=parse_aircraft(AIRCRAFT)), private=False)
    batch = AdsbMilitary(config, db, None).build(
        b'{"now": 1798455660, "ac": [{"hex": "33fdc2", "t": "GLF5", "lat": 45, "lon": 9,'
        b'"desc": "G550", "squawk": "1234"}, {"hex": "32004c", "t": "A169", "lat": 45, "lon": 9,'
        b'"flight": "VOLPE00 ", "desc": "AGUSTA AW-169", "ownOp": "GDF"}]}')
    radar, helicopter = (t.data for t in batch.tracks)
    assert radar == {"type": "GLF5", "role": "awacs", "squawk": "1234"}
    assert helicopter["heli"] is True and helicopter["role"] == "police"
    assert helicopter["owner"] == "GDF"


@pytest.mark.parametrize(("text", "name"), [
    ("ITGOA", "Genova"), ("IT GOA", "Genova"), ("RUPRI>ITGOA", "Genova"), ("ITGOA ANCH", "Genova"),
    ("FOR ORDERS", None), ("GALVESTON", None), ("", None), (None, None)])
def test_destination(text, name):
    assert (ships.port(text) or {}).get("name") == name


def test_ship_categories(config, db):
    db.store("ship_lists", Batch(reference=parse_ships(SHIPS)), private=False)
    batch, _ = OpenWaters(config, db, None).build({"a": {"features": [
        vessel(1, imo=9226956), vessel(2, type=35, imo=1111111), vessel(3, type=0, name="NAVY 12"),
        vessel(4, type=55, length=20),
        vessel(12, type=51, length=20, sog=0), vessel(5, type=33), vessel(6, type=33, nav_status=5),
        vessel(7),
        vessel(8, type=37), vessel(9, imo=1111111),
        vessel(10, type=37, length=18, imo=9226956),  # a yacht with the number of a tanker
        vessel(11, type=37, length=18, imo=9226956, name="Hamgam"),
    ]}}, NOW)
    kinds = {t.entity: t.data["why"] for t in batch.snapshot}
    assert kinds == {"1": "listed", "2": "military", "3": "military", "4": "authority",
                     "5": "works", "6": "traffic", "7": "traffic", "9": "traffic",
                     "11": "listed", "12": "traffic"}
    assert {t.entity for t in batch.tracks} == {"1", "2", "3", "4", "5", "11"}
    assert {s.series: s.value for s in batch.samples}["vessels/a"] == 12


def test_only_unexplained_slowness_counts(config, db):
    anchored = [vessel(100 + i, 43.0, 8.0, nav_status=1, sog=0) for i in range(3)]
    docs = {"a": {"features": [
        vessel(1, 43.1, 8.1, sog=1.0),  # among ships at anchor
        vessel(2, 44.0, 8.9, sog=1.0, destination="ITGOA"),  # in front of its port
        vessel(3, 43.6, 9.5, sog=1.0, destination="EGPSD"),
        vessel(4, 43.6, 9.5, sog=9.0), vessel(5, 43.6, 9.5, sog=1.0, length=20), *anchored]}}
    collector = OpenWaters(config, db, None)
    batch, seen = collector.build(docs, NOW)
    assert list(seen) == ["3"] and batch.tracks == []  # the first time is not enough
    batch, seen = collector.build(docs, NOW + 600, {"3": NOW + 600 - SLOW_FOR})
    [ship] = batch.tracks
    assert ship.entity == "3" and ship.data["why"] == "slow"


def test_snapshot_and_reference_are_replaced(config, db):
    build = OpenWaters(config, db, None).build
    for mmsi in (1, 2):
        batch, _ = build({"a": {"features": [vessel(mmsi)]}}, NOW)
        db.store("openwaters_ais", batch, private=False)
        db.store("ship_lists", Batch(reference={str(mmsi): {}}), private=False)
    assert [r["entity"] for r in db.rows("SELECT * FROM snapshot")] == ["2"]
    assert db.lookup("ship_lists", "1") is None and db.lookup("ship_lists", "2") == {}
    db.store("openwaters_ais", Batch(), private=False)  # a run without a picture keeps the last
    assert len(db.rows("SELECT * FROM snapshot")) == 1


class Session:
    """Answers like the two services that give details."""

    def __init__(self):
        self.asked = []

    def get(self, url, **_):
        self.asked.append(url)
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    @property
    def status(self):
        return 200 if "track" in self.asked[-1] else 503

    async def json(self, **_):
        return {"geometry": {"type": "LineString", "coordinates": [[8, 43], [8.1, 43]]}}


def test_details(config, db):
    db.store("ship_lists", Batch(reference=parse_ships(SHIPS)), private=False)
    db.store("aircraft_list", Batch(reference=parse_aircraft(AIRCRAFT)), private=False)
    batch, _ = OpenWaters(config, db, None).build({"a": {"features": [
        vessel(123456789, imo=9226956, destination="IT GOA")]}}, NOW)
    db.store("openwaters_ais", batch, private=False)
    session = Session()

    async def scenario():
        async with TestClient(TestServer(build_app(config, db, [], session))) as client:
            [ship] = (await (await client.get("/api/ships")).json())["features"]
            assert ship["properties"]["why"] == "listed" and "imo" not in ship["properties"]
            for _ in range(2):
                ship = await (await client.get("/api/ships/123456789")).json()
            assert ship["port"]["name"] == "Genova" and ship["type_name"] == "tanker"
            assert ship["listing"]["lists"] == ["United States", "Ukraine"]
            assert len(ship["path"]) == 2
            assert len(session.asked) == 1  # the second time it was remembered
            plane = await (await client.get("/api/aircraft/33FDC2")).json()
            assert plane["known"]["operator"] == "Italian Air Force" and plane["photo"] is None
            for bad in ("/api/ships/000000000", "/api/ships/x", "/api/aircraft/..%2f..%2fxy"):
                assert (await client.get(bad)).status == 404

    asyncio.run(scenario())


def test_an_update_asks_every_source_once(config, db):
    collector = ShipLists(config, db, None)
    db.store("ship_lists", Batch(), private=False, now=NOW)
    assert first_delay(collector, NOW + 60) == 86340
    assert first_delay(collector, NOW + 60, updated=True) == 0
    db.fail("ship_lists", "x", now=NOW)  # a daily source is tried again within the hour
    assert first_delay(collector, NOW + 60) == 3540
    db.set_state("ship_lists.wait_until", str(NOW + 1000))
    assert first_delay(collector, NOW, updated=True) == 1000

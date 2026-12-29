"""The second network of aircraft receivers, used with a key."""

import asyncio
import json
import time
from dataclasses import replace

import aiohttp
import pytest

from chainhome.collector import RateLimited
from chainhome.collectors import adsb

KEY = "secret-key"


def plane(hex_="abc123", **more):
    return {"hex": hex_, "type": "adsb_icao", "lat": 45.0, "lon": 9.0, "alt_baro": 30000,
            "gs": 400, "seen_pos": 1, "flight": "RYR12AB "} | more


def answer(*rows, now=None):
    return json.dumps({"now": now or time.time(), "ac": list(rows)}).encode()


def refused(status):
    return aiohttp.ClientResponseError(None, (), status=status, message="no")


class Net:
    """Answers in place of the two networks; an exception is raised."""

    def __init__(self, source, fly, lol):
        self.fly, self.lol, self.asked = fly, lol, []
        source.get = self.get

    async def get(self, url, headers=None, params=None):
        fly = url.startswith(adsb.FLYITALY)
        assert (headers == {"X-Api-Key": KEY}) if fly else headers is None
        self.asked.append("fly" if fly else "lol")
        found = self.fly if fly else self.lol
        if isinstance(found, Exception):
            raise found
        return 200, found, {}


@pytest.fixture
def keyed(config):
    return replace(config, flyitaly_key=KEY)


def test_two_answers_are_one_sky():
    seen, now = adsb.merge((
        answer(plane(seen_pos=9, desc="BOEING 737"), plane("b", lat=None), now=1000),
        answer(plane("ABC123", lat=45.1, dbFlags=1), plane("c"), now=1001)))
    found = {ac["hex"]: (ac, at) for ac, at in seen}
    assert set(found) == {"abc123", "b", "c"}
    ac = found["abc123"][0]
    assert (ac["lat"], ac["desc"], ac["dbFlags"]) == (45.1, "BOEING 737", 1)
    assert now == 1001


def test_adsb_lol_keeps_its_pace_and_counts_need_both(keyed, db):
    source = adsb.AdsbArea(keyed, db, None)
    assert source.interval == 120
    net = Net(source, answer(plane()), answer(plane(), plane("d")))
    batch = asyncio.run(source.collect())
    assert net.asked == ["fly", "lol"]
    assert {s.series: s.value for s in batch.samples}["count/airborne"] == 2
    batch = asyncio.run(source.collect())
    assert net.asked == ["fly", "lol", "fly"]
    assert batch.samples == [] and batch.cells == []
    again = adsb.AdsbArea(keyed, db, None)  # a restart does not ask adsb.lol sooner
    net = Net(again, answer(plane()), answer())
    asyncio.run(again.collect())
    assert net.asked == ["fly"]


def test_a_wrong_key_leaves_things_as_they_were(keyed, db):
    source = adsb.AdsbMilitary(keyed, db, None)
    net = Net(source, refused(401), answer(plane(t="K35R")))
    batch = asyncio.run(source.collect())
    assert "check the key" in batch.note and KEY not in batch.note
    assert batch.samples  # adsb.lol alone, as without a key
    assert source.interval == 720
    db.set_state("adsb_military.adsb_lol", "0")
    asyncio.run(source.collect())
    assert net.asked == ["fly", "lol", "lol"]  # not asked again for an hour


def test_one_network_down_is_not_a_quiet_sky(keyed, db):
    source = adsb.AdsbMilitary(keyed, db, None)
    Net(source, TimeoutError(), answer(plane()))
    batch = asyncio.run(source.collect())
    assert len(batch.tracks) == 1 and batch.samples == []
    Net(source, TimeoutError(), answer())
    with pytest.raises(RuntimeError, match="FlyItalyADSB"):
        asyncio.run(source.collect())


def test_without_a_key_nothing_changes(config, db):
    source = adsb.AdsbMilitary(config, db, None)
    net = Net(source, None, answer(plane()))
    asyncio.run(source.collect())
    assert net.asked == ["lol"] and source.interval == 720
    Net(source, None, RateLimited(5000))
    with pytest.raises(RateLimited):
        asyncio.run(source.collect())
    assert not adsb.Overhead(config, db, None).enabled()


def test_the_key_fits_its_monthly_quota(keyed, db):
    sources = [c(keyed, db, None) for c in (adsb.AdsbArea, adsb.AdsbMilitary, adsb.Overhead)]
    assert sum(31 * 86400 / s.interval for s in sources) < 100_000  # of 300,000


def test_airliners_overhead(keyed, db):
    route = {"from": "LIME", "to": "EGSS", "from_iata": "BGY", "to_iata": "STN"}
    batch = adsb.Overhead(keyed, db, None).build(answer(
        plane(route=route), plane("b", flight="ITEST"), plane("c", dbFlags=8),
        plane("d", dbFlags=1), plane("e", alt_baro="ground"), plane("f", flight="AFR1"),
        plane("g", flight="DLH5", route=route | {"to": "ZZZZ"}), plane("h", flight=None)))
    found = {t.entity: t.data for t in batch.snapshot}
    assert set(found) == {"abc123", "f", "g"}
    assert (found["abc123"]["from"], found["abc123"]["to"]) == ("Bergamo", "London Stansted")
    assert "from" not in found["f"]
    assert found["g"]["to"] == "ZZZZ"


def test_a_position_worked_out_on_the_ground_says_nothing_of_the_gps():
    assert adsb.navigation_quality(plane(type="mlat", version=2, nic=0, nac_p=0)) is None

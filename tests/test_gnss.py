import asyncio
import json
import time

from chainhome import health
from chainhome.collector import unreached
from chainhome.collectors.gnss import Gnss, circles, disturbed


def plane(hex_, lat=55.4, lon=20.2, nic=8, nacp=10):
    return {"hex": hex_, "type": "adsb_icao", "version": 2, "lat": lat, "lon": lon,
            "alt_baro": 30000, "nic": nic, "nac_p": nacp, "seen_pos": 1}


def test_an_aircraft_counts_once_per_cell_and_hour(config, db):
    source, hour = Gnss(config, db, None), int(time.time()) // 3600 * 3600 + 3600
    source.started = 0
    first = source.build(json.dumps({"aircraft": [
        plane("a", nic=0, nacp=0), plane("b"), plane("c", lat=10.0)]}).encode(), hour + 60)
    assert [(c.cell, c.ts, c.rated, c.degraded) for c in first.cells] == [("55,20", hour, 2, 1)]
    again = source.build(json.dumps({"ac": [plane("a"), plane("d")]}).encode(), hour + 900)
    # Once in trouble it stays so for the hour, and it is not counted twice.
    assert [(c.rated, c.degraded) for c in again.cells] == [(3, 1)]
    later = source.build(json.dumps({"ac": [plane("a")]}).encode(), hour + 3700)
    assert [(c.ts, c.rated, c.degraded) for c in later.cells] == [(hour + 3600, 1, 0)]
    assert "hex" not in later.note and later.tracks == []


def test_a_few_faulty_transponders_are_not_jamming():
    assert disturbed(90, 2) == disturbed(200, 6) == disturbed(0, 0) == 0
    assert (disturbed(100, 8), disturbed(67, 18)) == (1, 2)


def test_the_round_goes_on_after_a_failure(config, db):
    source, asked = Gnss(config, db, None), []

    async def get(url, **_):
        asked.append(url)
        if len(asked) == 1:
            raise TimeoutError
        return 200, b'{"ac": []}', None
    source.get = get
    for _ in range(2):
        try:
            asyncio.run(source.collect())
        except TimeoutError:
            pass
    assert asked[0] != asked[1] and 25 <= len(circles()) <= 40
    assert 86400 / Gnss.interval <= 1440  # of the 86,400 that adsb.fi allows


def test_good_data_with_a_failure_on_top_are_not_ok():
    state = {"state": "ok", "error": None, "note": "fine"}
    assert health.shown(state) == "ok"
    assert health.shown(state | {"error": "RuntimeError: ENTSO-E answers 599"}) == "shaky"
    assert health.shown(state | {"error": "x", "failures": 1}) == "ok"  # it happens
    assert health.shown(state | {"note": "3 of 4; PARTIAL x"}) == "shaky"
    assert health.shown(state | {"state": "blind", "error": "x"}) == "blind"
    assert health.plainly(state | {"error": "ENTSO-E answers 599"}, "it").startswith("Il sito")


def test_the_first_round_is_quick_and_the_page_says_so(config, db):
    source = Gnss(config, db, None)
    assert source.interval == 10
    db.set_state("gnss.round", str(int(time.time())))
    source.set_pace()
    assert source.interval == 60


def test_a_connection_never_made_is_not_an_answer():
    assert unreached(RuntimeError("ENTSO-E does not answer: ConnectionTimeoutError"))
    assert not unreached(RuntimeError("ENTSO-E answers 599"))

"""Heat sources, air alerts in Ukraine and airspace bulletins."""

import asyncio
import json
from datetime import UTC, datetime
from email.utils import formatdate

import pytest
from test_map import ask

from chainhome.collectors.easa import Easa
from chainhome.collectors.fires import Fires, group
from chainhome.collectors.sirens import Sirens, read_first, read_second, regions
from chainhome.db import Batch, Sample
from chainhome.here import look

NOW = int(datetime(2026, 12, 28, 15, 0, tzinfo=UTC).timestamp())


def pixel(lat, lon, day="2026-12-28", hour="1200", mw="5", satellite="N20"):
    return {"latitude": str(lat), "longitude": str(lon), "acq_date": day, "acq_time": hour,
            "satellite": satellite, "confidence": "nominal", "frp": str(mw)}


def test_pixels_close_together_are_one_source_with_the_power_of_one_pass():
    one, two = group([pixel(45.0, 9.0), pixel(45.004, 9.004), pixel(45.0, 9.0, hour="130", mw=3),
                      pixel(45.2, 9.0)])
    assert (one.pixels, one.power, two.pixels) == (3, 10, 1)
    assert one.last - one.first == 10.5 * 3600


def test_a_steelworks_is_familiar_and_a_fire_is_news(config, db):
    fires = Fires(config, db, None)
    rows = [pixel(45.145, 9.94, day) for day in ("2026-12-22", "2026-12-28")]
    batch, known = fires.build([*rows, pixel(44.8, 9.0, mw=30), pixel(60, 20, mw=30)], [], NOW)
    assert {t.data["familiar"] for t in batch.snapshot if t.lon == 9.94} == {True}
    [event] = batch.events  # the far one is not strong enough
    assert (event.kind, event.severity, event.lat) == ("heat", 1, 44.8)
    again, known = fires.build([pixel(44.803, 9.003, hour="1330", mw=40)], known, NOW)
    assert again.events[0].uid == event.uid  # the same fire, a little moved
    db.store("fires", again, private=False)
    [seen] = look(db, 44.8, 9.0, 10, NOW - 86400, NOW, set())["items"]
    assert seen["title"] == "New heat source, 40 MW"  # once, not also as a snapshot


def test_places_seen_once_are_forgotten_soon(config, db):
    fires = Fires(config, db, None)
    _, known = fires.build([], [[45, 9, "2026-12-10", ["2026-12-10"]],
                                [46, 9, "2026-12-01", ["2026-12-01", "2026-12-10"]],
                                [47, 9, "2026-09-01", ["2026-09-01", "2026-09-10"]]], NOW)
    assert [k[0] for k in known] == [46]


def quiet():
    return {"states": {r["uk"]: {"enabled": False, "enabled_at": None,
                                 "disabled_at": "2026-12-28T14:00:00+00:00", "districts": {
                                     d: {"enabled": False, "enabled_at": None} for d in
                                     r["districts"]}} for r in regions()}}


def on(at="2026-12-28T14:30:00+00:00"):
    return {"enabled": True, "enabled_at": at, "alert_level": "red"}


def test_alerts_of_the_west_and_of_the_whole_country(config, db):
    doc = quiet()
    doc["states"]["Львівська область"] |= on()
    doc["states"]["Луганська область"] |= on("2022-04-04T16:45:39+00:00")
    doc["states"]["Полтавська область"] |= on()
    source = Sirens(config, db, None)
    batch, opened = source.build(read_first(doc, NOW), {}, NOW)
    [event] = batch.events
    assert event.title == "Air alert in Lviv, Ukraine" and event.ts == NOW - 1800
    assert batch.samples[0].value == 2  # Luhansk has been on alert for years
    for r in regions():
        doc["states"][r["uk"]] |= on()
    batch, opened = source.build(read_first(doc, NOW), opened, NOW)
    batch, opened = source.build(read_first(doc, NOW), opened, NOW + 180)
    [wide] = [e for e in batch.events if e.severity == 2]
    assert wide.ts == NOW and wide.data == {"until": NOW + 180, "regions": 27}


def test_half_of_the_districts_make_a_region(config, db):
    doc = quiet()
    lviv = doc["states"]["Львівська область"]["districts"]
    for i, name in enumerate(lviv):
        if i == 0:
            lviv[name] = on()
    batch, _ = Sirens(config, db, None).build(read_first(doc, NOW), {}, NOW)
    assert batch.events == [] and batch.snapshot[0].data["whole"] is False


def test_a_service_that_stands_still_is_refused():
    with pytest.raises(ValueError, match="no change for 25 h"):
        read_first(quiet(), NOW + 86400)


def test_second_service():
    def row(kind, name, alert="AIR"):
        return {"regionType": kind, "regionName": name, "lastUpdate": "2026-12-28T14:30:00Z",
                "activeAlerts": [{"type": alert, "lastUpdate": "2026-12-28T14:30:00Z",
                                  "activeAlertLevels": [{"alertLevel": "Yellow",
                                                         "createdAt": "2026-12-28T14:10:00Z"}]}]}
    lviv = next(r for r in regions() if r["name"] == "Lviv")
    state = read_second([row("State", "м. Київ"), row("District", lviv["districts"][0]),
                         row("Community", "x"), row("State", "Одеська область", "ARTILLERY")], NOW)
    assert state["UA-30"] == {"whole": True, "districts": 0, "since": NOW - 3000,
                              "level": "yellow"}
    assert state["UA-46"]["districts"] == 1 and not state["UA-51"]["whole"]


def zone(nid, name, status="Active", updated="2026-12-20T10:00:00+0200"):
    return {"Nid": nid, "name": name, "status": status, "country": "x",
            "issued_date": "2026-12-01T00:00:00+0200", "valid_until_date": "31/01/2027",
            "updated": f'<time datetime="{updated}">x</time>'}


def test_airspace_bulletins(config, db):
    batch = Easa(config, db, None).build({"conflict_zones": [
        zone("1", "Airspace of Ukraine"), zone("2", "Airspace of Atlantis"),
        zone("3", "Airspace of Iran", "Withdrawn"),
        zone("4", "Airspace of Iraq", updated="2025-01-01T10:00:00+0200")]}, NOW)
    assert [t.entity for t in batch.snapshot] == ["1", "4"]
    assert batch.snapshot[0].data["until"] == "2027-01-31"
    assert [(e.severity, e.lat is None) for e in batch.events] == [(1, False), (1, True),
                                                                  (0, False)]
    with pytest.raises(ValueError, match="no active"):
        Easa(config, db, None).build({"conflict_zones": []}, NOW)


def test_present_state(config, db):
    batch, _ = Fires(config, db, None).build([pixel(45, 9)], [], NOW)
    db.store("fires", batch, private=False)
    db.store("sirens", Batch(snapshot=[]), private=False)
    [(_, fires), (_, sirens)] = ask(config, db, "/api/now/fires", "/api/now/sirens")
    assert fires["features"][0]["properties"]["mw"] == 5
    assert sirens["features"] == []
    with pytest.raises(AssertionError):
        ask(config, db, "/api/now/meshmonitor")


def test_a_truce_is_not_a_fault(config, db, monkeypatch):
    now, luhansk = NOW + 86400, "Луганська область"
    first, second = quiet(), [{
        "regionType": "State", "regionName": luhansk, "lastUpdate": "2026-11-01T22:11:31Z",
        "activeAlerts": [{"type": "AIR", "lastUpdate": "2022-04-04T16:45:39Z"}]}]
    first["states"][luhansk] |= on("2022-04-04T16:45:39+00:00")
    written = [now - 30]
    monkeypatch.setattr("chainhome.collectors.sirens.time.time", lambda: now)
    source = Sirens(config, db, None)

    async def get(url, **_):
        if "siren.pp" in url:
            return 200, json.dumps(second).encode(), {}
        dated = {"Last-Modified": formatdate(written[0], usegmt=True)}
        return 200, json.dumps(first).encode(), dated
    source.get = get
    batch = asyncio.run(source.collect())
    assert batch.samples[0].value == 0 and "both services agree" in batch.note
    written[0] = now - 7200  # the first does not write any more: nobody knows
    with pytest.raises(ValueError, match="no change"):
        asyncio.run(source.collect())
    written[0] = now
    first["states"]["Львівська область"] |= on()  # they tell different stories
    with pytest.raises(ValueError, match="no change"):
        asyncio.run(source.collect())
    del first["states"]["Львівська область"]["enabled_at"]
    first["states"]["Львівська область"]["enabled"] = False
    db.store("sirens", Batch(samples=[Sample("alert/UA-46", now - 8 * 86400, 0)]), private=False)
    with pytest.raises(ValueError, match="no change"):  # a week is too long to believe
        asyncio.run(source.collect())

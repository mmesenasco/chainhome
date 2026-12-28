"""Rescue, police and circling aircraft around home."""

import json

from chainhome.collectors.adsb import AdsbArea, circling, identify, near_airfield
from chainhome.here import look

NOW = 1_800_000_000
WILD = (44.68, 9.32)  # in the Apennines, far from any airfield


def body(now, *rows):
    return json.dumps({"now": now, "ac": list(rows)}).encode()


def plane(**over):
    return {"hex": "300001", "flight": "ITEST ", "r": "I-TEST", "t": "C172", "category": "A1",
            "lat": WILD[0], "lon": WILD[1], "alt_baro": 3000, "gs": 90, "seen_pos": 1} | over


def fly(source, points, **over):
    for i, (lat, lon) in enumerate(points):
        batch = source.build(body(NOW + 330 * i, plane(lat=lat, lon=lon, **over)))
    return batch


AROUND = [(WILD[0] + a, WILD[1] + b) for a, b in ((0, 0.04), (0.03, 0), (0, -0.04), (-0.03, 0))]


def test_circling_needs_time_and_distance():
    square = [(NOW + 330 * i, *p, 90) for i, p in enumerate(AROUND)]
    assert circling(square)["minutes"] == 16
    assert circling(square[:3]) is None
    crossing = [(NOW + 330 * i, 44.5 + 0.13 * i, 9.0, 90) for i in range(4)]
    assert circling(crossing) is None
    waiting = [(NOW + 330 * i, 44.5, 9.0, 2) for i in range(4)]  # barely moving
    assert circling(waiting) is None


def test_a_circling_civil_aircraft_is_one_event_and_no_track(config, db):
    batch = fly(AdsbArea(config, db, None), AROUND)
    [event] = batch.events
    assert (event.kind, event.severity, event.data["reg"]) == ("aircraft_circling", 1, "I-TEST")
    assert len(event.data["path"]) == 4
    assert batch.tracks == []


def test_lessons_and_gliders_are_left_out(config, db):
    field = (44.96, 9.02)  # Rivanazzano
    assert near_airfield(*field) and not near_airfield(*WILD)
    lesson = [(field[0] + a - WILD[0], field[1] + b - WILD[1]) for a, b in AROUND]
    assert fly(AdsbArea(config, db, None), lesson).events == []
    assert fly(AdsbArea(config, db, None), AROUND, category="B1").events == []


def test_who_asked_not_to_be_followed_stays_nameless(config, db):
    [event] = fly(AdsbArea(config, db, None), AROUND, dbFlags=8).events
    assert "300001" not in event.uid + json.dumps(event.data)
    assert "TEST" not in event.title + json.dumps(event.data)


def test_rescue_and_possible_ambulances_are_followed(config, db):
    batch = AdsbArea(config, db, None).build(body(
        NOW, plane(hex="a", flight="DRAGO67 ", t="EC45"), plane(hex="b", t="A139"),
        plane(hex="c", t="A139", lat=47.0), plane(hex="d", t="A139", dbFlags=8),
        plane(hex="e", t="EUFI", dbFlags=1, lat=46.5), plane(hex="f")))
    assert {t.entity: t.data["role"] for t in batch.tracks} == {
        "a": "rescue", "b": "helicopter", "e": "combat"}
    assert {e.data["hex"] for e in batch.events} == {"a", "b"}
    assert {e.kind for e in batch.events} == {"aircraft_nearby"}


def test_callsigns():
    assert identify({"flight": "FIAMMA12"}, None) == "police"
    assert identify({"flight": "PEGASO1 "}, None) == "rescue"
    assert identify({"flight": "POLISH1"}, None) == "other"


def test_cells_keep_their_quarter_of_an_hour(config, db):
    source = AdsbArea(config, db, None)
    stored = [bool(source.build(body(NOW + 330 * i, plane())).cells) for i in range(6)]
    assert stored == [True, False, False, True, False, False]


def test_two_sources_are_one_passage(config, db):
    source = AdsbArea(config, db, None)
    batch = source.build(body(NOW, plane(flight="DRAGO1", dbFlags=1)))
    for name in ("adsb_area", "adsb_military"):
        db.store(name, batch, private=False)
    found = look(db, *WILD, 20, NOW - 60, NOW + 60, set())["items"]
    assert [x["title"] for x in found if x["kind"] == "aircraft"] == ["DRAGO1"]

"""Fires and storms of Meteosat, and the water that Sentinel-1 sees on the ground."""

import json
import time

import numpy as np
import pytest

from chainhome import words
from chainhome.collectors.exposed import SIDE
from chainhome.collectors.floodmap import FloodMap
from chainhome.collectors.meteosat import QuickFires, StormCells, heading_home
from chainhome.db import Batch, Cell
from chainhome.situations import View, fires, floods, storms

NOW = int(time.time()) // 600 * 600


def hot(lat, lon, mw, sure=90):
    return {"properties": {"Lat": lat, "Lon": lon, "FRP": mw, "Confidence": sure}}


def storm(lat, lon, to, kmh, phase="Mature"):
    ring = [[lon - .1, lat - .1], [lon + .1, lat - .1], [lon + .1, lat + .1], [lon - .1, lat - .1]]
    return {"id": f"rdt.{lat}", "geometry": {"coordinates": [[ring]]}, "properties": {
        "PhaseLife": phase, "MvtDirecti": to, "MvtSpeed": kmh, "CRainRate": 3, "Duration": 60,
        "BTmin": -50.4}}


def test_a_fire_counts_when_it_is_seen_twice(config, db):
    source = QuickFires(config, db, None)
    lat, lon = config.lat + .3, config.lon
    batch, found = source.build([(NOW - 600, [hot(lat, lon, 40), hot(lat, lon + .02, 20),
                                              hot(lat - 1, lon, 9, sure=1)])], [], NOW - 600)
    assert not batch.events and len(found) == 1  # a reflection on a lake is not even kept
    batch, found = source.build([(NOW, [hot(lat + .01, lon, 90)])], found, NOW)
    [event] = batch.events
    assert event.data["first"] == NOW - 600 and event.data["mw"] == 90 and event.severity == 1
    assert batch.snapshot[0].entity == event.uid
    _, later = source.build([], found, NOW + 4 * 3600)
    assert later == []


def test_a_steelworks_is_no_fire(config, db):
    lat, lon = config.lat + .3, config.lon
    db.set_state("fires.sites", json.dumps([[lat, lon, "2026-12-01",
                                             ["2026-12-01", "2026-12-20"]]]))
    source = QuickFires(config, db, None)
    batch, _ = source.build([(NOW - 600, [hot(lat, lon, 40)]), (NOW, [hot(lat, lon, 40)])], [],
                            NOW)
    assert batch.snapshot[0].data["familiar"] and not batch.events


def test_the_two_satellites_tell_one_fire(config, db):
    lat, lon = config.lat + .2, config.lon
    source = QuickFires(config, db, None)
    batch, _ = source.build([(NOW - 600, [hot(lat, lon, 40)]), (NOW, [hot(lat, lon, 60)])], [],
                            NOW)
    db.store("fires_now", batch, private=False)
    [alone] = fires(View(db, config, NOW + 60))
    event = batch.events[0]
    other = Batch(events=[type(event)("n", "heat", NOW, "x", 1, lat + .01, lon, {
        "mw": 12, "first": NOW - 300})])
    db.store("fires", other, private=False)
    [both] = fires(View(db, config, NOW + 60))
    assert [p.source for p in alone.proofs][:1] == ["fires_now"]
    assert {p.source for p in both.proofs} >= {"fires", "fires_now"} and both.facts["mw"] == 60


@pytest.mark.parametrize(("lat", "to", "kmh", "expected"), [
    (44.0, 0, 50, 120), (44.0, 180, 50, None),  # towards home, and away from it
    (44.0, 60, 50, None), (44.0, 0, 3, None),  # aside, and standing still
    (45.0, 180, 3, 0), (45.5, 180, 40, 67)])  # already here, and from the north
def test_does_a_storm_come_this_way(lat, to, kmh, expected):
    ring = storm(lat, 9.0, to, kmh)["geometry"]["coordinates"][0][0]
    due = heading_home(ring, to, kmh, (45.0, 9.0))
    assert due == (None if expected is None else pytest.approx(expected, abs=2))


def test_only_storms_with_lightning_are_told(config, db):
    source = StormCells(config, db, None)
    lat, lon = config.lat - .5, config.lon
    batch, coming = source.build([storm(lat, lon, 0, 50)], None, NOW)
    assert "home" in batch.snapshot[0].data and not batch.events and coming is None
    db.store("lightning", Batch(cells=[Cell(f"{lat:.1f},{lon:.1f}", NOW, 7, 0, 0)]), private=False)
    batch, coming = source.build([storm(lat, lon, 0, 50)], None, NOW)
    [event] = batch.events
    assert event.kind == "storm_coming" and "ring" not in event.data
    again, _ = source.build([storm(lat + .2, lon, 0, 50)], coming, NOW + 900)
    assert not again.events or again.events[0].uid == event.uid
    assert not source.build([storm(lat, lon, 0, 50, "Decaying")], None, NOW)[0].events
    db.store("storm_cells", batch, private=False)
    [case] = storms(View(db, config, NOW + 60))
    assert case.facts["due"] == event.data["due"] and case.level == 1


def test_rice_fields_are_no_flood(config, db):
    source = FloodMap(config, db, None)
    zones = np.zeros((SIDE, SIDE), np.uint8)
    zones[:, 900:1000] = 3  # a river
    nothing, all_ = np.zeros((SIDE, SIDE), bool), np.ones((SIDE, SIDE), bool)
    river, rice = nothing.copy(), nothing.copy()
    river[100:200, 900:990] = True
    rice[300:900, 100:400] = True
    flood = source.measure(river, nothing, all_, zones)
    assert flood["flood"] and flood["rivers"] == flood["km2"] > 15 and flood["seen"] == 100
    assert flood["places"][0]["km2"] > 1
    both = source.measure(river | rice, nothing, all_, zones)
    assert not both["flood"] and both["rivers"] == flood["rivers"]
    assert source.measure(river, zones > 0, all_, zones)["seen"] == 0


def test_water_seen_is_a_situation_of_its_own(config, db):
    source = FloodMap(config, db, None)
    event = QuickFires(config, db, None).build(
        [(NOW - 600, [hot(config.lat, config.lon, 40)]), (NOW, [hot(config.lat, config.lon, 40)])],
        [], NOW)[0].events[0]
    db.store(source.name, Batch(events=[type(event)(
        "flood-x", "water_seen", NOW - 3600, "x", 2, config.lat + .2, config.lon,
        {"km2": 12.5, "towns": ["Bassignana"]})]), private=False)
    [case] = floods(View(db, config, NOW))
    assert case.key == "seen" and case.facts["km2"] == 12.5 and case.proofs[0].weight == 3


def test_what_is_seen_from_space_has_words_for_the_phone():
    seen = {"kind": "flood", "sure": 2, "house": 1, "facts": {
        "seen": True, "km": 9, "km2": 12.5, "towns": "Solero, Bassignana"}}
    assert words.title(seen, True) == "Campi allagati lungo i fiumi"
    assert "12 km² visti dal satellite, Solero, Bassignana" in words.detail(seen, True)
    coming = {"kind": "storm", "sure": 1, "house": 1, "facts": {
        "flash_km": None, "mm": None, "due": 1798801200}}
    assert words.title(coming, True) == "Temporale in arrivo"
    assert words.detail(coming, True) == "Qui intorno alle 12:00, situazione probabile."

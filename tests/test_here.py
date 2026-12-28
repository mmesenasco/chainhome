"""Infrastructure at sea and the question "what happened around here"."""

import json
import os
import time

import numpy as np
import pytest
from test_map import ask

from chainhome import here, infrastructure
from chainhome.collectors.infrastructure import PARTS, convert
from chainhome.collectors.meshmonitor import MeshMonitor
from chainhome.db import Batch, Cell, Event, Track

SQUARE = [[9.0, 44.0], [9.2, 44.0], [9.2, 44.2], [9.0, 44.2], [9.0, 44.0]]
HOLE = [[9.05, 44.05], [9.15, 44.05], [9.15, 44.15], [9.05, 44.15], [9.05, 44.05]]


def feature(kind, geometry_type, coordinates, **properties):
    return {"type": "Feature", "properties": {"kind": kind, "name": kind} | properties,
            "geometry": {"type": geometry_type, "coordinates": coordinates}}


def write(config, *features):
    path = config.data_dir / "infrastructure.json"
    path.write_text(json.dumps({"features": features}))
    return path


def test_simplify_keeps_the_corner():
    line = [[0, 0], [1, 0.0001], [2, 0], [2, 1], [2, 2]]
    assert infrastructure.simplify(line, 0.01) == [[0, 0], [2, 0], [2, 2]]
    assert len(infrastructure.simplify(SQUARE, 0.01)) == 5  # a closed ring stays a ring


def test_distance_to_lines_and_areas(config):
    path = write(config,
                 feature("pipeline", "MultiLineString", [[[8.0, 44.0], [10.0, 44.0]]]),
                 feature("military", "MultiPolygon", [[SQUARE, HOLE]]),
                 feature("platform", "Point", [15.0, 44.0]))
    # The ends of the pipeline are 80 km away, its middle is 11.
    found = {x["kind"]: x["km"] for x in infrastructure.near(path, 44.1, 9.01, 20)}
    assert found == {"military": 0.0, "pipeline": pytest.approx(11.1, abs=0.1)}
    hole = {x["kind"]: x["km"] for x in infrastructure.near(path, 44.1, 9.1, 20)}
    assert hole["military"] == pytest.approx(4.0, abs=0.2)  # inside the hole is outside
    assert infrastructure.near(config.data_dir / "none", 44, 9, 20) == []


def test_a_new_download_is_noticed(config):
    path = write(config, feature("platform", "Point", [9.0, 44.0], name="old"))
    assert infrastructure.near(path, 44, 9, 5)[0]["name"] == "old"
    write(config, feature("platform", "Point", [9.0, 44.0], name="new"))
    os.utime(path, (1, 1))
    assert infrastructure.near(path, 44, 9, 5)[0]["name"] == "new"


def test_convert_keeps_europe_and_one_row_for_each_plant():
    describe = {p[0]: p[2] for p in PARTS}
    cables = {"features": [
        {"properties": {"id": i, "name": i, "color": "#fff"}, "geometry": {
            "type": "MultiLineString", "coordinates": [[[x, 40.0], [x + 1, 40.0]]]}}
        for i, x in (("near", 9.0), ("far", 120.0))]}
    [cable] = convert("cable", cables, describe["cable"], 0.005)
    assert cable["properties"] == {"kind": "cable", "id": "near", "name": "near"}
    plants = {"features": [
        {"properties": {"name": "CAORSO", "status": s, "country": "Italy"},
         "geometry": {"type": "Point", "coordinates": [9.87, 45.07]}}
        for s in ("Permanently shut down", "Operational")]}
    [plant] = convert("nuclear", plants, describe["nuclear"], 0)
    assert plant["properties"]["status"] == "Operational"


def test_country_of_a_point():
    assert here.country_of(45.0, 8.5) == "IT"
    assert here.country_of(43.0, 8.0) is None  # at sea
    assert here.contains([np.array(SQUARE)], 44.1, 9.1)


def test_here_joins_everything_in_time_order(config, db):
    now = int(time.time())
    db.store("ingv", Batch(events=[
        Event("near", "earthquake", now - 300, "M 2.1", 1, 44.91, 8.9),
        Event("far", "earthquake", now - 300, "M 5", 3, 40.0, 15.0),
        Event("old", "earthquake", now - 90000, "M 3", 1, 44.9, 8.9)]), private=False)
    db.store("ioda", Batch(events=[
        Event(f"o{i}", "internet_outage", now - i, "Outage in Italy", 2, 42.8, 12.6,
              {"country": "IT"}) for i in (100, 200)]
        + [Event("fr", "internet_outage", now, "Outage in France", 2, 46, 2, {"country": "FR"})]),
        private=False)
    db.store("adsb_military", Batch(tracks=[
        Track("abc", now - 1200, 44.95, 8.9, {"flight": "IAM1 ", "role": "tanker"}),
        Track("abc", now - 600, 45.2, 8.9, {"flight": "IAM1 ", "role": "tanker"})]), private=False)
    db.store("adsb_area", Batch(cells=[Cell("44.5,8.5", now - 50, 9, 4, 9)]), private=False)
    db.store("meshmonitor", Batch(tracks=[Track("node", now, 44.9, 8.9, {})]), private=True)
    write(config, feature("nuclear", "Point", [8.95, 44.95]))
    path = "/api/here?lat=44.9&lon=8.9&km=50&hours=24"
    [(_, doc)] = ask(config, db, path, collectors=[MeshMonitor(config, db, None)])
    assert doc["country"] == "IT"
    assert [x["kind"] for x in doc["items"]] == [
        "gnss", "internet_outage", "earthquake", "aircraft"]
    outage, plane = doc["items"][1], doc["items"][3]
    assert (outage["times"], outage["where"]) == (2, "whole country")
    assert (plane["title"], plane["ts"] - plane["since"]) == ("IAM1", 600)
    assert plane["km"] == pytest.approx(5.6, abs=0.1)  # at its nearest, not at its last
    assert [x["name"] for x in doc["around"]] == ["nuclear"]


@pytest.mark.parametrize("query", ["", "lat=91&lon=8", "lat=nan&lon=8", "lat=x&lon=8",
                                   "lat=44&lon=8&km=9999"])
def test_here_refuses_nonsense(config, db, query):
    with pytest.raises(AssertionError):  # ask() wants a 200
        ask(config, db, f"/api/here?{query}")


def test_infrastructure_is_empty_until_downloaded(config, db):
    [(_, doc)] = ask(config, db, "/api/infrastructure")
    assert doc["features"] == []
    write(config, feature("platform", "Point", [9.0, 44.0]))
    [(_, doc)] = ask(config, db, "/api/infrastructure")
    assert len(doc["features"]) == 1

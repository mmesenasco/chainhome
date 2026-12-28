"""Parsers against real answers saved on 28 December 2026."""

import io
import json
import zipfile
from datetime import UTC, datetime

import pytest
from conftest import FIXTURES

from chainhome.collectors.adsb import AdsbArea, AdsbMilitary, navigation_quality, role
from chainhome.collectors.dpc import DpcBulletin, bulletin_id, level, parse_zones
from chainhome.collectors.gdelt import latest_stamp, parse_export, pending
from chainhome.collectors.ingv import Ingv
from chainhome.collectors.ioda import Ioda
from chainhome.collectors.meshmonitor import MeshMonitor
from chainhome.collectors.noaa import NoaaScales
from chainhome.collectors.omirl import Omirl
from chainhome.collectors.openwaters import OpenWaters, loitering

NOW = int(datetime(2026, 12, 28, 11, 1, tzinfo=UTC).timestamp())


def read(name):
    return (FIXTURES / name).read_bytes()


def aircraft(**extra):
    return {"hex": "abc123", "type": "adsb_icao", "version": 2, "lat": 45.1, "lon": 9.1,
            "alt_baro": 30000, "nic": 8, "nac_p": 10, "flight": "TEST1 "} | extra


def adsb(*rows):
    return json.dumps({"ac": list(rows), "now": NOW * 1000}).encode()


@pytest.mark.parametrize(("change", "expected"), [
    ({}, False),
    ({"nic": 5}, True),
    ({"nac_p": 6}, True),
    ({"nic": 0, "nac_p": 10}, False),  # NIC 0 means unknown here
    ({"gpsOkBefore": 1}, True),
    ({"version": 0}, None),
    ({"alt_baro": "ground"}, None),
    ({"nic": None, "nac_p": None}, None),
])
def test_navigation_quality(change, expected):
    assert navigation_quality(aircraft(**change)) is expected


def test_military_counts_include_zeros_and_skip_the_rest_of_the_world(config, db):
    batch = AdsbMilitary(config, db, None).build(adsb(
        aircraft(t="K35R"), aircraft(hex="b", t="GLF5"), aircraft(hex="c", lat=20.0, t="C17"),
        aircraft(hex="d", lat=None),
    ))
    counts = {s.series: s.value for s in batch.samples}
    assert counts["count/tanker"] == 1 and counts["count/all"] == 2
    assert counts["count/awacs"] == 0  # a Gulfstream is not an AWACS
    assert batch.data_ts == NOW


def test_role_defaults_to_other():
    assert role("") == "other"


def test_area_stores_counts_not_flights(config, db):
    batch = AdsbArea(config, db, None).build(adsb(
        aircraft(), aircraft(hex="b", nic=3), aircraft(hex="c", alt_baro="ground"),
        aircraft(hex="d", squawk="7700"),
    ))
    assert batch.tracks == []
    [cell] = batch.cells
    assert (cell.cell, cell.total, cell.rated, cell.degraded) == ("45,9", 3, 3, 1)
    assert [e.kind for e in batch.events] == ["aircraft_emergency"]


def test_adsb_error_page_is_an_error(config, db):
    with pytest.raises(KeyError):
        AdsbMilitary(config, db, None).build(b'{"detail": "slow down"}')


def gdelt_zip(text):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("x.export.CSV", text)
    return buffer.getvalue()


def test_gdelt_export():
    stamp = datetime(2026, 12, 28, 11, tzinfo=UTC)
    batch = parse_export(gdelt_zip(read("gdelt.export.tsv").decode()), stamp)
    values = {s.series: s.value for s in batch.samples}
    assert sum(values[f"events/{c}"] for c in ("IT", "UP", "FR")) > 0
    assert values["events/IC"] == 0  # quiet countries are recorded as zero
    assert all(e.severity == 0 for e in batch.events)


def test_gdelt_format_change_is_an_error():
    with pytest.raises(ValueError, match="columns"):
        parse_export(gdelt_zip("a\tb\n"), datetime(2026, 12, 28, tzinfo=UTC))


def test_gdelt_catches_up_after_a_gap():
    latest = latest_stamp("1 x http://data.gdeltproject.org/gdeltv2/20261228110000.export.CSV.zip")
    assert latest == datetime(2026, 12, 28, 11, tzinfo=UTC)
    assert pending(latest, None) == [latest]
    assert pending(latest, latest.isoformat()) == []
    gap = pending(latest, "2026-12-28T10:15:00+00:00")
    assert [f"{d:%H%M}" for d in gap] == ["1030", "1045", "1100"]
    assert len(pending(latest, "2026-12-01T00:00:00+00:00")) == 12


def test_ioda(config, db):
    batch = Ioda(config, db, None).build(read("ioda.json"), NOW)
    assert {e.data["country"] for e in batch.events} <= {"DE", "GE", "SM"}  # Nigeria is out
    assert batch.events
    assert next(s for s in batch.samples if s.series == "methods/IT").value == 0


def test_noaa(config, db):
    def doc(g):
        off = {"Scale": "0"}
        return json.dumps({"0": {"DateStamp": "2026-12-28", "TimeStamp": "10:16:00",
                                 "R": off, "S": {"Scale": None}, "G": {"Scale": g}}}).encode()
    collector = NoaaScales(config, db, None)
    assert collector.build(doc("0")).events == []
    [storm] = collector.build(doc("3")).events
    assert storm.title == "G3 geomagnetic storm" and storm.severity == 3


def test_ingv(config, db):
    events = Ingv(config, db, None).parse(read("ingv.txt").decode())
    predosa = next(e for e in events if "Predosa" in e.title)
    assert predosa.title == "M 1.6 2 km NE Predosa (AL)"
    assert predosa.data["km"] < 25 and predosa.severity == 0
    assert predosa.ts == int(datetime(2026, 12, 26, 14, 4, 23, tzinfo=UTC).timestamp())


def test_omirl_skips_stations_stuck_in_the_past(config, db):
    docs = json.loads(read("omirl.json"))
    batch = Omirl(config, db, None).build(docs, NOW)
    names = {s.series.split("/")[-1] for s in batch.samples}
    assert {"Montoggio", "Vobbietta"} <= names
    assert "Sanremo" not in names  # outside the area
    for station in docs["Idro"] + docs["Pluvio"]:
        station["refDate"] = "2026-01-29T10:30:00"
    with pytest.raises(ValueError, match="no fresh station"):
        Omirl(config, db, None).build(docs, NOW)


def test_alert_level_never_guesses_green():
    assert level("Ordinaria criticità / ALLERTA GIALLA") == 1
    assert level("Assenza di fenomeni significativi prevedibili / NESSUNA ALLERTA") == 0
    with pytest.raises(ValueError, match="unknown alert level"):
        level("Dati non disponibili")


def topology(text):
    green = "Assenza / NESSUNA ALLERTA"
    return {
        "transform": {"scale": [0.1, 0.1], "translate": [8, 44]}, "arcs": [[[0, 0], [10, 10]]],
        "objects": {"z": {"geometries": [{"type": "Polygon", "arcs": [[-1]], "properties": {
            "Nome zona": "Scrivia", "Per rischio idraulico": text,
            "Per rischio temporali": green, "Per rischio idrogeologico": green,
        }}]}},
    }


def test_dpc_zone_and_withdrawal(db, config):
    events, samples = parse_zones(topology("x / ALLERTA ARANCIONE"), "20261227_1406", "tomorrow")
    [event] = events
    assert event.severity == 2 and event.data["risks"]["hydraulic"] == 2
    assert event.title == "Allerta arancione: Scrivia (2026-12-28)"
    assert (event.lat, event.lon) == (44.5, 8.5)
    assert samples[0].value == 2

    from chainhome.db import Batch
    collector = DpcBulletin(config, db, None)
    db.store("dpc_bulletin", Batch(events=events), private=False)
    collector.withdraw("20261228_1400", set())
    assert db.rows("SELECT * FROM events") == []


def test_dpc_bulletin_id():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("README.txt", "")
        zf.writestr("20261227_1406_today.shp", "")
    assert bulletin_id(buffer.getvalue()) == "20261227_1406"


def test_openwaters(config, db):
    doc = json.loads(read("openwaters.json"))
    template = json.loads(json.dumps(doc["features"][0]))
    template["properties"] |= {"mmsi": 1, "type": 35, "position_at": "2026-12-28T10:59:00Z"}
    old = json.loads(json.dumps(template))
    old["properties"] |= {"mmsi": 2, "position_at": "2026-12-27T10:59:00Z"}
    batch = OpenWaters(config, db, None).build({"a": {"features": [template, old]}}, NOW)
    assert [t.entity for t in batch.tracks] == ["1"]
    assert {s.series: s.value for s in batch.samples}["vessels/a"] == 1


def test_loitering_ignores_moored_and_small_ships():
    ship = {"nav_status": 0, "length": 200, "sog": 1.5}
    assert loitering(ship)
    assert not loitering(ship | {"nav_status": 5})
    assert not loitering(ship | {"length": 20})
    assert not loitering(ship | {"sog": 14})


def test_meshmonitor_is_off_without_a_token_and_private(config, db):
    collector = MeshMonitor(config, db, None)
    assert not collector.enabled() and collector.private
    nodes = [
        {"nodeId": "!1", "longName": "Roof", "lastHeard": NOW - 60, "latitude": 44.9,
         "longitude": 8.9},
        {"nodeId": "mc:2", "lastHeard": (NOW - 60) * 1000, "latitude": 0, "longitude": 0},
        {"nodeId": "!3", "lastHeard": None},
    ]
    batch = collector.build(json.dumps({"success": True, "data": nodes}).encode(), NOW)
    assert [t.entity for t in batch.tracks] == ["!1"]
    assert batch.samples[0].value == 2

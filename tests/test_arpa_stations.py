"""Weather stations of Piedmont, with answers cut from real ones of 30 December 2026."""

import asyncio
import json
from datetime import UTC, datetime

import pytest

from chainhome.collectors.arpa_stations import KINDS, ArpaStations, last, spread

NOW = int(datetime(2026, 12, 30, 12, 15, tzinfo=UTC).timestamp())


def one(kind, *values):
    return {"properties": {kind: {when: {"value": v, "valid_type": ok, "flag_type": "0"}
                                  for when, v, ok in values}}}


def test_the_newest_good_reading():
    doc = one("terma", ("2026-12-30T09:00", 4.7, "OK"), ("2026-12-30T10:00", 4.8, "OK"),
              ("2026-12-30T11:00", 0, "VTA"))
    assert last(doc, "terma", NOW) == (NOW - 8100, 4.8)  # 10:00 UTC
    assert last(one("velv", ("2026-12-30T11:00", 10, "OK")), "velv", NOW)[1] == 36  # m/s, km/h
    for wrong in (one("terma", ("2026-12-30T11:00", None, "MMM")),
                  one("terma", ("2026-12-30T11:00", 999, "OK")),
                  one("terma", ("2026-12-30T05:00", 4, "OK")), {"properties": {}}):
        assert last(wrong, "terma", NOW) is None


def test_only_the_stations_near_home_are_asked(config, db, monkeypatch):
    asked = []

    def site(sensor, lat):
        return {"geometry": {"coordinates": [config.lon, lat, 320.0]},
                "properties": {"sensor": sensor, "name": "SARDIGLIANO", "quote": 320.0}}

    async def get(self, url, **_):
        asked.append(url.rsplit("/", 2)[1:])
        kind, name = asked[-1][0], asked[-1][1].removesuffix(".geojson")
        if name == kind:
            doc = {"features": [site("006157900", config.lat + 0.1), site("far", 47.5),
                                site("../x", config.lat)]}
        elif kind == "igro":
            raise TimeoutError
        else:
            doc = one(kind, ("2026-12-30T11:00", 4.6, "OK"))
        return 200, json.dumps(doc).encode(), {}
    async def at_once(_):
        return None
    monkeypatch.setattr(ArpaStations, "get", get)
    monkeypatch.setattr("chainhome.collectors.arpa_stations.asyncio.sleep", at_once)
    monkeypatch.setattr("chainhome.collectors.arpa_stations.time.time", lambda: NOW)
    batch = asyncio.run(ArpaStations(config, db, None).collect())
    assert len(asked) == 4 + len(KINDS)
    [seen] = batch.snapshot
    assert seen.data == {"layer": "thermometer", "name": "Sardigliano", "alt": 320.0, "temp": 4.6,
                         "kmh": 16.6, "gust": 16.6, "from": 4.6}
    assert "PARTIAL, 1 files" in batch.note


def test_far_stations_are_spread_out():
    near = [(5.0 + i, f"n{i}", 44.9, 8.9 + i / 1000) for i in range(3)]  # crowded, but near home
    far = [(90.0, "a", 45.5, 8.0), (91.0, "b", 45.51, 8.0), (150.0, "c", 44.4, 7.5)]
    assert spread(near + far, 12) == ["n0", "n1", "n2", "a", "c"]


def test_no_reading_is_told(config, db):
    with pytest.raises(ValueError, match="no fresh"):
        ArpaStations(config, db, None).build({}, {})

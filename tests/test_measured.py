import asyncio
import io
import json

import numpy as np
from PIL import Image

from chainhome.collectors.exposed import SLIDE_LEVELS, SLIDES, SlideZones
from chainhome.collectors.measured import AirMeasured, WindMeasured
from chainhome.db import Batch, Sample

NOW = 1798560000
SENSORS = {"1": {"what": "Benzene", "station": "70", "name": "Refinery", "lat": 45.1, "lon": 8.9},
           "2": {"what": "PM10 (SM2005)", "station": "70", "name": "Refinery", "lat": 45.1,
                 "lon": 8.9},
           "3": {"what": "Biossido di Azoto", "station": "71", "name": "Town", "lat": 45.0,
                 "lon": 9.0}}


def test_only_what_is_seldom_seen_is_a_peak(config, db):
    source = AirMeasured(config, db, None)
    rows = [("1", NOW - 3600, 14.0, "1"), ("2", NOW - 40 * 3600, 50.0, "1"),
            ("3", NOW - 3600, 30.0, "1"), ("3", NOW - 9 * 3600, 90.0, "1")]
    assert not source.build(SENSORS, rows, NOW).events  # nothing to compare with yet
    db.store("air_measured", Batch(samples=[
        Sample("benzene/70", NOW - 86400 * k, 1 + k % 3) for k in range(1, 40)]), private=False)
    batch = source.build(SENSORS, rows, NOW)
    [peak] = batch.events
    assert peak.kind == "air_peak" and peak.title == \
        "Benzene at Refinery: 14 µg/m³, seldom above 3"
    refinery, town = (t.data for t in batch.snapshot)
    assert refinery["level"] == 2 and refinery["worst"] == "pm10"  # benzene has no index
    assert refinery["peaks"] == ["benzene"] and town["values"] == {"no2": [NOW - 3600, 30.0]}


def test_the_regional_clock_is_solar(config, db):
    class Fake(AirMeasured):
        async def get(self, url, params=None, **_):
            self.asked = params
            return 200, json.dumps([
                {"idsensore": "1", "data": "2026-07-01T12:00:00.000", "valore": "2", "stato": "VA"},
                {"idsensore": "1", "data": "2026-07-01T13:00:00.000", "valore": "-9999"},
            ]).encode(), {}

    source = Fake(config, db, None)
    assert asyncio.run(source.values("x", ["1"], 1782898000)) == [("1", 1782903600, 2.0, "1")]
    assert "stato = 'VA'" in source.asked["$where"]


def test_wind_of_two_regions(config, db):
    source = WindMeasured(config, db, None)
    here = {"lat": config.lat, "lon": config.lon, "refDate": "2026-12-29T16:00:00"}
    rows = source.liguria([
        {**here, "shortCode": "A", "name": "Ridge", "value": 70.0, "increment": 180, "alt": 900},
        {**here, "shortCode": "B", "name": "Old", "value": 9.0, "increment": 1,
         "refDate": "2023-04-19T14:40:00"},
        {**here, "shortCode": "C", "name": "Far", "value": 9.0, "increment": 1, "lat": 42.0}],
        NOW)
    assert [r["id"] for r in rows] == ["A"]
    rows.append({"id": "L1", "name": "Plain", "lat": 45.0, "lon": 9.0, "ts": NOW - 600,
                 "kmh": 20.0, "gust": 95.0, "from": 270})
    rows.append({**rows[-1], "id": "L2", "late": True})
    batch = source.build(rows, NOW)
    assert [(e.kind, e.severity) for e in batch.events] == [("strong_wind", 1), ("strong_wind", 2)]
    assert [t.entity for t in batch.snapshot] == ["A", "L1"]  # the late one is only for the past
    assert "kmh/L2" in {s.series for s in batch.samples}
    assert batch.snapshot[1].data["gust"] == 95.0 and batch.data_ts == NOW


def test_landslide_colours(config, db):
    rgba = np.zeros((1, 6, 4), np.uint8)
    rgba[0, :5, :3], rgba[0, :5, 3] = SLIDES, 180
    out = io.BytesIO()
    Image.fromarray(rgba).save(out, "PNG")
    grid, _ = SlideZones(config, db, None).read(out.getvalue())
    assert grid.tolist() == [[*SLIDE_LEVELS.tolist(), 0]]

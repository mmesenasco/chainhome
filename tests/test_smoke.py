"""Smoke carried by a wind that is known: a field made by hand."""

import json

import numpy as np
import pytest

from chainhome import smoke
from chainhome.db import Batch, Track
from chainhome.situations import View

NOW = 1798560000 - 1798560000 % 3600
GRID = {"rows": 80, "cols": 80, "unit": 0.3, "south": 43.0, "tall": 0.06, "west": 6.5,
        "broad": 0.06}


@pytest.fixture
def blow(config, db):
    def put(east, north, hours=8, late=None):
        folder = config.data_dir / "wind"
        folder.mkdir(parents=True, exist_ok=True)
        for h in range(hours):
            u, v = late if late and h >= 3 else (east, north)
            cells = np.stack([np.full((80, 80), round(x / 0.3), np.int8) for x in (u, v)])
            (folder / f"{NOW + h * 3600}.bin").write_bytes(cells.tobytes())
        db.set_state("wind.grid", json.dumps(GRID))
    return put


def fire(db, lat, lon, ts=NOW - 3600, **data):
    db.store("fires", Batch(snapshot=[Track("a", ts, lat, lon, {
        "mw": 20.0, "familiar": False} | data)]), private=False, now=NOW)


def test_it_goes_where_the_wind_goes(config, db, blow):
    blow(3, 0)  # 10.8 km/h towards the east
    path = smoke.trace(smoke.field(db, config), 44.9, 8.0, NOW)
    lat, lon, gone = path[-1]
    assert len(path) == 37 and gone == pytest.approx(64.8, abs=0.1)
    assert lat == pytest.approx(44.9) and lon == pytest.approx(8.823, abs=0.01)


def test_it_turns_with_the_hours(config, db, blow):
    blow(3, 0, late=(0, 3))
    path = smoke.trace(smoke.field(db, config), 44.9, 8.0, NOW)
    assert path[-1][0] > 45.1 and path[12][0] == pytest.approx(44.9)


def test_the_house_downwind_is_told_when(config, db, blow):
    blow(3, 0)
    fire(db, config.lat, config.lon - 0.4)  # some 31 km to the west
    area, end = smoke.plumes(db, config, NOW)["features"]
    p = area["properties"]
    assert 120 <= p["home"] <= 180 and not p["calm"] and len(p["path"]) == 7
    ring = area["geometry"]["coordinates"][0]
    assert ring[0] == ring[-1] and end["geometry"]["coordinates"] == p["path"][-1]
    fire(db, config.lat, config.lon + 0.4)
    assert smoke.plumes(db, config, NOW)["features"][0]["properties"]["home"] is None


def test_still_air_and_what_is_left_out(config, db, blow):
    blow(0.3, 0)
    fire(db, config.lat + 0.3, config.lon)
    assert smoke.plumes(db, config, NOW)["features"][0]["properties"]["calm"]
    for more in ({"familiar": True}, {"ts": NOW - 20 * 3600}):
        fire(db, config.lat + 0.3, config.lon, **more)
        assert not smoke.plumes(db, config, NOW)["features"]
    fire(db, 48.9, 8.0)  # far, and outside the field
    assert not smoke.plumes(db, config, NOW)["features"]


def test_without_a_forecast_there_is_no_smoke(config, db, blow):
    fire(db, config.lat, config.lon)
    assert smoke.plumes(db, config, NOW) == {
        "type": "FeatureCollection", "active": False, "features": []}
    assert smoke.reaches_home(db, config, config.lat, config.lon, NOW) is None
    blow(3, 0)
    assert not smoke.plumes(db, config, NOW + 3 * 86400)["features"]


def test_the_engine_uses_the_path(config, db, blow):
    blow(3, 0)
    v = View(db, config, NOW)
    assert v.smoke(config.lat, config.lon - 0.2) and not v.smoke(config.lat, config.lon + 0.2)

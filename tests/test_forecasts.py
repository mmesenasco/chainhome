"""Forecasts are written before and judged after: rain that comes, that does not, that surprises."""

import json
from datetime import datetime

import numpy as np
import pytest

from chainhome import forecasts, nowcast, radar
from chainhome.collectors.arpa_radar import GRID
from chainhome.db import Batch, Place, Sample, Track

T0 = 1798560000


def scene(folder, ts, east_km, home, size=22, dbz=38.0):
    """A shower whose middle is so many kilometres east of home; west is negative."""
    away_x = (np.arange(GRID.width) + 0.5) * radar.PIXEL + GRID.west - radar.mercator_x(home[1])
    away_y = GRID.north - (np.arange(GRID.height) + 0.5) * radar.PIXEL - radar.mercator_y(home[0])
    k = np.cos(np.radians(home[0]))
    x, y = np.meshgrid(away_x * k - east_km, away_y * k)
    rough = 4 * np.sin(x / 3) * np.cos(y / 4)  # a real shower is not a disc
    field = np.where(np.hypot(x, y) < size, dbz + rough, 0.0)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{ts}_bric-sett.png").write_bytes(radar.png(field))


def play(config, db, places, start=T0):
    """The radar picture by picture, with the place of the shower at each."""
    home = (config.lat, config.lon)
    for i, km in enumerate(places):
        scene(config.frames_dir, start + 300 * i, km, home)
        forecasts.run(db, config, start + 300 * i + 60)
    return forecasts.report(db, start + 300 * len(places))


def test_the_motion_of_a_shower():
    field = np.zeros((200, 200))
    field[60:90, 40:75] = 35 + np.random.default_rng(1).normal(0, 4, (30, 35))
    moved = np.roll(np.roll(field, 20, 1), -10, 0)
    move = nowcast.motion(field, moved, 20, 0.5)
    assert move.east == pytest.approx(30, abs=2) and move.south == pytest.approx(-15, abs=2)
    assert nowcast.motion(np.zeros((200, 200)), moved, 20, 0.5) is None


def test_rain_that_comes_is_foretold(config, db):
    # Forty kilometres an hour from the west, its edge over home after an hour and a quarter.
    out = play(config, db, [-75 + 40 / 12 * i for i in range(18)])
    [one] = [f for f in out["recent"] if f["kind"] == "rain_hour"]
    assert one["outcome"] == "hit" and one["chance"] > 0.5
    assert 10 * 60 <= one["settled"] - one["made"] <= 65 * 60 and abs(one["data"]["late"]) <= 10
    assert 240 <= one["data"]["from"] <= 300 and 34 <= one["data"]["kmh"] <= 46
    assert out["score"]["rain_hour"] == {"hit": 1} and out["now"]["kinds"]["rain_hour"]["wet"]
    assert "storm_hour" not in out["score"]


def test_rain_that_stops_on_the_way_is_a_false_alarm(config, db):
    out = play(config, db, [-60 + 40 / 12 * i for i in range(8)] + [-160] * 16)
    assert out["score"]["rain_hour"] == {"false": 1} and not out["open"]


def test_rain_out_of_nowhere_is_a_miss(config, db):
    assert play(config, db, [-160] * 13 + [0])["score"] == {"rain_hour": {"miss": 1}}


def test_missing_pictures_judge_nobody(config, db):
    play(config, db, [-60 + 40 / 12 * i for i in range(8)])
    assert forecasts.Book(db).open("rain_hour")
    later = play(config, db, [-160], T0 + 3 * 3600)
    assert "false" not in later["score"].get("rain_hour", {})


def test_a_day_of_rain(config, db):
    six = int(datetime(2026, 12, 29, 6, tzinfo=forecasts.ROME).timestamp())
    hours = [{"ts": six + 3600 * i, "mm": 0.5} for i in range(1, 22)]
    db.store("rain_forecast", Batch(snapshot=[Track("home", six, config.lat, config.lon, {
        "hours": hours})]), private=False, now=six)
    name = "rain_24h_mm/1"
    db.store("arpa_rain", Batch(
        samples=[Sample(name, six + 86400 - 600, 7.2)],
        places=[Place(name, "Castellar Ponzano", config.lat, config.lon + 0.05)]), private=False)
    forecasts.run(db, config, six + 600)
    forecasts.run(db, config, six + 1200)  # said once
    [one] = forecasts.report(db, six + 1300)["open"]
    assert one["data"]["mm"] == 10.5
    forecasts.run(db, config, six + 86400 + 3 * 3600)
    [one] = forecasts.report(db, six + 86400 + 3 * 3600)["recent"]
    assert one["outcome"] == "hit" and one["data"]["fell"] == 7.2


def test_a_wave_comes_down_the_scrivia(config, db):
    above, below, _ = forecasts.WAVES[0]

    def level(name, source, values, start):
        db.store(source, Batch(samples=[Sample(name, start + 1800 * i, v)
                                        for i, v in enumerate(values)],
                               places=[Place(name, name[-5:], 44.6, 8.9)]), private=False)
    level(above, "omirl", [0.8, 1.0, 1.3, 1.6], T0)
    level(below, "arpa_rivers", [-1.1] * 4, T0)
    forecasts.run(db, config, T0 + 5500)
    [one] = forecasts.report(db, T0 + 5500)["open"]
    assert one["data"]["rise"] == 0.8 and one["due"] - one["made"] == 9000
    level(below, "arpa_rivers", [-1.0, -0.9, -0.7], T0 + 5 * 3600)
    forecasts.run(db, config, T0 + 6.5 * 3600)
    [one] = forecasts.report(db)["recent"]
    assert one["outcome"] == "hit" and one["data"]["hours"] == 4.5
    assert forecasts.run(db, config, T0 + 6.6 * 3600)[1] == []


def test_a_late_radar_says_nothing_of_the_next_hour(config, db):
    play(config, db, [-160] * 8)
    assert forecasts.report(db, T0 + 2 * 3600)["now"] is None
    assert json.loads(db.get_state("forecasts.now"))["ts"] == T0 + 2100


def test_what_falls_upwind_is_told(config):
    field = np.zeros((200, 200))
    field[95:106, 45:66] = 35  # rain 45 km to the west of home
    move = nowcast.Motion(45.0, 0.0, 0.9)
    home = (44.9, 8.87)
    there = forecasts.upstream(field, (100, 100), move, 1.0, home)
    assert there["falls"] == "rain" and there["lon"] < 8.4 and there["town"]
    calm = nowcast.Motion(0.0, 45.0, 0.9)
    assert forecasts.upstream(field, (100, 100), calm, 1.0, home)["falls"] == "dry"
    fast = nowcast.Motion(105.0, 0.0, 0.9)
    assert forecasts.upstream(field, (100, 100), fast, 1.0, home)["falls"] == "unknown"

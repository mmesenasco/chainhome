"""Grid frequency, with invented measurements."""

import json

import pytest

from chainhome.collectors.grid import Grid

T = 1_798_480_020 // 60 * 60


def answer(*spans):
    data = [v for v, seconds in spans for _ in range(seconds)]
    return json.dumps({"unix_seconds": [T + i for i in range(len(data))], "data": data}).encode()


def build(config, *spans, episode=None):
    return Grid(config, None, None).build(answer(*spans), episode)


def test_a_quiet_grid(config):
    batch, episode = build(config, (50.01, 600), (None, 60), (49.98, 600))
    assert not batch.events and episode is None
    assert batch.data_ts == T + 1259 and batch.note.startswith("49.980 Hz")
    assert batch.samples[0].series == "mean" and batch.samples[0].value == 50.01


def test_one_wrong_reading_is_not_a_jump(config):
    assert not build(config, (50.0, 300), (49.0, 1), (50.0, 300))[0].events


def test_a_sudden_fall(config):
    batch, episode = build(config, (50.0, 300), (49.74, 40), (49.9, 200))
    [e] = batch.events
    assert e.severity == 2 and "low: 49.740 Hz" in e.title and e.lat is None
    again, _ = build(config, (49.4, 60), (49.9, 200), episode=episode)
    assert again.events[0].uid == e.uid and again.events[0].severity == 3


def test_a_long_small_deviation(config):
    assert not build(config, (49.94, 780), (50.0, 600))[0].events
    assert build(config, (49.94, 960), (50.0, 600))[0].events[0].severity == 1
    assert build(config, (50.11, 360), (50.0, 600))[0].events[0].severity == 1
    assert not build(config, (49.94, 480), (50.06, 480), (50.0, 300))[0].events


def test_nothing_measured_is_an_error(config):
    with pytest.raises(ValueError, match="no recent"):
        build(config, (None, 900))

"""Grid frequency, with invented measurements."""

import asyncio
import json
import time
from datetime import UTC, datetime

import pytest

from chainhome.collectors.grid import RESERVE, URL, Grid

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


def reserve(*values, start=None):
    start = start or int(time.time()) // 60 * 60 - 60 * len(values)
    stamp = [datetime.fromtimestamp(start + 60 * i, UTC).isoformat() for i in range(len(values))]
    return json.dumps({"areas": [
        {"area": "NSA", "samples": [{"t": stamp[0], "hz": 49.0}]},
        {"area": "CESA", "samples": [{"t": t, "hz": v} for t, v in zip(
            stamp, values, strict=True)]}]}).encode()


def test_the_reserve_judges_minutes(config):
    source = Grid(config, None, None)
    batch, episode = source.build_reserve(reserve(*[50.01] * 60), None)
    assert not batch.events and episode is None
    assert len(batch.samples) == 30 * 3  # the last half hour only
    batch, _ = source.build_reserve(reserve(*[50.0] * 10, 49.75, 49.9), None)
    assert batch.events[0].severity == 2
    batch, _ = source.build_reserve(reserve(*[49.94] * 16), None)
    assert batch.events[0].severity == 1
    with pytest.raises(ValueError, match="no recent"):
        source.build_reserve(reserve(50.0, None, None), None)


def test_the_reserve_is_asked_only_when_the_first_is_away(config, db):
    source, asked, now = Grid(config, db, None), [], int(time.time())
    first = json.dumps({"unix_seconds": list(range(now - 600, now)), "data": [50.0] * 600}).encode()
    answers = {URL: first, RESERVE: reserve(*[50.02] * 30)}

    async def get(url, **_):
        asked.append(url)
        if isinstance(answers[url], Exception):
            raise answers[url]
        return 200, answers[url], {}

    source.get = get
    asyncio.run(source.collect())
    assert asked == [URL]
    answers[URL] = TimeoutError()
    batch = asyncio.run(source.collect())
    assert asked == [URL, URL, RESERVE] and "from the reserve" in batch.note
    asyncio.run(source.collect())
    assert asked[3:] == [RESERVE]  # not again before a quarter of an hour
    db.set_state("grid.first_again", "0")
    answers[RESERVE] = TimeoutError()
    with pytest.raises(RuntimeError, match=r"Energy-Charts: TimeoutError.*reserve: TimeoutError"):
        asyncio.run(source.collect())

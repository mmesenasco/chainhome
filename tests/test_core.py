import asyncio
import time

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import collector as core
from chainhome.__main__ import make_collectors
from chainhome.collector import Collector, RateLimited, retry_after, run_forever, source_state
from chainhome.config import Config
from chainhome.db import Batch, Event, Sample, Track
from chainhome.geo import cell, distance_km
from chainhome.web import build_app


class Fake(Collector):
    name, interval, max_data_age = "fake", 60, 600

    async def collect(self):
        return Batch()


class Secret(Fake):
    name, private = "secret", True


def test_config_rejects_bad_values(monkeypatch, config):
    monkeypatch.setenv("CHAINHOME_THEATRE_BBOX", "72,0,34,10")
    with pytest.raises(ValueError, match="south,west,north,east"):
        Config.from_env()


def test_config_reads_secret_files(monkeypatch, tmp_path):
    (tmp_path / "token").write_text("mm_v1_x\n")
    monkeypatch.setenv("CHAINHOME_MESHMONITOR_TOKEN_FILE", str(tmp_path / "token"))
    assert Config.from_env().meshmonitor_token == "mm_v1_x"  # noqa: S105


def test_unknown_disabled_source_is_refused(monkeypatch, db, config):
    monkeypatch.setenv("CHAINHOME_DISABLED", "ingv,typo")
    with pytest.raises(ValueError, match="typo"):
        make_collectors(Config.from_env(), db, None)
    monkeypatch.setenv("CHAINHOME_DISABLED", "ingv")
    names = [c.name for c in make_collectors(Config.from_env(), db, None)]
    assert "ingv" not in names and "gdelt" in names


def test_geo():
    assert cell(44.9, 8.87) == "44.5,8.5" and cell(-0.1, -0.1) == "-0.5,-0.5"
    assert distance_km(44.9, 8.87, 45.46, 9.19) == pytest.approx(67, abs=2)


def test_event_update_keeps_first_seen(db):
    db.store("a", Batch(events=[Event("1", "k", 100, "old")]), private=False, now=1000)
    db.store("a", Batch(events=[Event("1", "k", 100, "new")]), private=False, now=2000)
    [row] = db.rows("SELECT * FROM events")
    assert (row["title"], row["first_seen"], row["last_seen"]) == ("new", 1000, 2000)


def test_prune(db):
    old, now = 1_000_000, 1_000_000 + 800 * 86400
    db.store("a", Batch(samples=[Sample("s", old, 1), Sample("s", now, 2)]), private=False)
    db.prune(730, 180, now)
    assert [r["value"] for r in db.rows("SELECT * FROM samples")] == [2]


def test_source_states(db, config):
    fake = Fake(config, db, None)

    def state(now):
        [row] = db.rows("SELECT * FROM source_status") or [None]
        return source_state(fake, row, now)

    assert state(0) == "starting"
    db.fail("fake", "boom", now=1000)
    assert state(1000) == "blind"
    db.store("fake", Batch(data_ts=1000), private=False, now=1000)
    assert state(1100) == "ok"
    db.store("fake", Batch(), private=False, now=2000)  # answers, but nothing new since 1000
    assert state(2000) == "stale"
    assert state(9000) == "blind"


def test_rate_limit_wait_is_bounded():
    assert retry_after({"Retry-After": "120"}) == 120
    assert retry_after({"x-ratelimit-reset": "46733"}) == 46733
    assert retry_after({"Retry-After": "1"}) == 60
    assert retry_after({}) == 900


def test_loop_survives_failures_and_backs_off(db, config, monkeypatch):
    outcomes = [ValueError("bad"), ValueError("bad"), RateLimited(5000), None]
    waits = []

    class Flaky(Fake):
        async def collect(self):
            result = outcomes.pop(0)
            if result:
                raise result
            return Batch(note="fine")

    async def fake_sleep(seconds):
        waits.append(seconds)
        if len(waits) == 5:
            raise asyncio.CancelledError

    monkeypatch.setattr(core.asyncio, "sleep", fake_sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run_forever(Flaky(config, db, None)))
    assert 59 <= waits[1] < 64 and 119 <= waits[2] < 127 and waits[3] >= 4999 and waits[4] < 64
    [row] = db.rows("SELECT * FROM source_status")
    assert row["failures"] == 0 and row["note"] == "fine"


def test_api_escapes_and_hides_private_data(db, config):
    now = int(time.time())
    event = Event("1", "k", now, "<script>alert(1)</script>", severity=3, lat=45.0, lon=9.0)
    db.store("fake", Batch(events=[event]), private=False)
    db.store("secret", Batch(
        events=[Event("2", "k", now, "home", severity=3)], samples=[Sample("s", now, 1)],
        tracks=[Track("!1", now, 44.9, 8.9)],
    ), private=True)

    async def scenario():
        app = build_app(config, db, [Fake(config, db, None), Secret(config, db, None)])
        async with TestClient(TestServer(app)) as client:
            page = await (await client.get("/status")).text()
            assert "<script>" not in page and "&lt;script&gt;" in page and ">home<" not in page
            events = await (await client.get("/api/events")).json()
            assert [f["properties"]["uid"] for f in events["features"]] == ["1"]
            assert events["features"][0]["geometry"]["coordinates"] == [9.0, 45.0]
            assert (await (await client.get("/api/tracks")).json())["features"] == []
            assert (await client.get("/api/samples?source=secret")).status == 404
            assert (await client.get("/api/events?since=x")).status == 400
            assert (await client.get("/healthz")).status == 200
            states = (await (await client.get("/api/status")).json())["sources"]
            assert [s["source"] for s in states] == ["fake", "secret"]

    asyncio.run(scenario())


LOCAL = {"arpa_rivers", "emilia_rivers", "lombardy_rivers", "arpa_radar", "omirl",
         "dpc_bulletin", "ingv", "roads", "road_flow", "rail", "strikes",
         "trains", "local_news", "networks", "exchanges", "cyber", "power_cuts", "fuel",
         "seismograph", "arpa_rain", "rain_forecast", "wind", "air_measured", "wind_measured",
         "air_piedmont", "national_stations",
         "arpa_archive", "charging",
         "slide_zones", "flood_zones", "flood_seen", "fog", "thermometers",
         "forecasts", "arpa_stations"}


def names(db):
    return {c.name for c in make_collectors(Config.from_env(), db, None)}


def test_europe_profile_leaves_out_local_sources(monkeypatch, db, config):
    everything = names(db)
    assert everything >= LOCAL
    monkeypatch.setenv("CHAINHOME_PROFILE", "europe")
    monkeypatch.setenv("CHAINHOME_LAT", "52.52")
    monkeypatch.setenv("CHAINHOME_LON", "13.40")
    assert names(db) == everything - LOCAL
    monkeypatch.setenv("CHAINHOME_ENABLED", "ingv,omirl")
    monkeypatch.setenv("CHAINHOME_DISABLED", "omirl,gdelt")
    assert names(db) == (everything - LOCAL - {"gdelt"}) | {"ingv"}
    monkeypatch.setenv("CHAINHOME_ENABLED", "typo")
    with pytest.raises(ValueError, match="ENABLED.*typo"):
        names(db)


def test_europe_profile_needs_a_position(monkeypatch, config):
    monkeypatch.setenv("CHAINHOME_PROFILE", "europe")
    monkeypatch.setenv("CHAINHOME_LAT", "52.52")
    with pytest.raises(ValueError, match="CHAINHOME_LON"):
        Config.from_env()


def test_unknown_profile_is_refused(monkeypatch, config):
    monkeypatch.setenv("CHAINHOME_PROFILE", "mars")
    with pytest.raises(ValueError, match="tortona, europe"):
        Config.from_env()

"""How often sources are asked, also when the program restarts."""

import asyncio

from chainhome.collector import RateLimited, first_delay, run_forever
from chainhome.collectors import ALL
from chainhome.collectors.ingv import Ingv


def test_adsb_stays_well_below_the_daily_quota():
    used = sum(86400 / c.interval for c in ALL if c.name.startswith("adsb_"))
    assert used <= 400  # of 500 a day per address


def test_a_restart_does_not_repeat_requests(db, config):
    collector = Ingv(config, db, None)
    now = 1_800_000_000
    assert first_delay(collector, now) == 0  # never asked before
    db.fail("ingv", "x", now=now - 100)
    assert first_delay(collector, now) == collector.interval - 100
    assert first_delay(collector, now + 9999) == 0
    db.fail("ingv", "x", now=now + 9999)  # the clock went back
    assert first_delay(collector, now) == collector.interval
    db.set_state("ingv.wait_until", str(now + 40000))
    assert first_delay(collector, now) == 40000


def test_rate_limit_is_remembered(db, config, monkeypatch):
    collector = Ingv(config, db, None)

    async def collect():
        raise RateLimited(5000)

    monkeypatch.setattr(collector, "collect", collect)
    monkeypatch.setattr("chainhome.collector.random.uniform", lambda a, b: a)

    async def run():
        task = asyncio.create_task(run_forever(collector))
        await asyncio.sleep(0.2)
        task.cancel()

    asyncio.run(run())
    assert 4990 < first_delay(collector) <= 5000

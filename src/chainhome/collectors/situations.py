"""Runs the forecasts and the rules that join signals into situations. It asks nobody anything."""

from __future__ import annotations

import time

import aiohttp

from .. import alerts, forecasts, normal, situations
from ..collector import Collector
from ..db import Batch


class Forecasts(Collector):
    name = "forecasts"
    interval = 150
    max_data_age = 3600
    sample_days = 60
    attribution = "Worked out by this installation from the radar, the model and the gauges"
    local = True

    async def collect(self) -> Batch:
        said, broken = forecasts.run(self.db, self.config)
        score = self.db.rows("SELECT outcome, count(*) AS n FROM forecasts WHERE outcome IN "
                             "('hit', 'false', 'miss') GROUP BY outcome")
        note = ", ".join([said or "nothing new", *(f"{r['n']} {r['outcome']}" for r in score)])
        if broken:
            note += "; PARTIAL " + "; ".join(broken)
        return Batch(data_ts=int(time.time()), note=note)


class Situations(Collector):
    name = "situations"
    interval = 60
    max_data_age = 600
    attribution = "Worked out by this installation from the other sources"

    usual: tuple[int, list] | None = None  # slow to compute and slow to change

    async def collect(self) -> Batch:
        from . import ALL
        now = int(time.time())
        if not self.usual or now - self.usual[0] >= 600:
            self.usual = (now, normal.look(self.db, now))
        others = [c for c in ALL if c is not type(self)]
        rows, broken = situations.run(self.db, self.config, others, now, self.usual[1])
        live = [r for r in rows if r["closed"] is None]
        house = max((r["house"] for r in live if not r["data"].get("fading")), default=0)
        note = f"{len(live)} open, house {house}"
        if broken:
            note += "; PARTIAL " + "; ".join(broken)
        return Batch(data_ts=now, note=note)


class Alerts(Collector):
    """Tells Home Assistant, or whoever listens at the address, what is worth a message."""

    name = "alerts"
    interval = 60
    max_data_age = 600
    attribution = "From the situations of this installation"

    async def collect(self) -> Batch:
        c, now = self.config, int(time.time())
        if not self.db.get_state("alerts.since"):
            self.db.set_state("alerts.since", str(now))
        ready = alerts.due(self.db, c.alerts, c.alerts_night, now, c.profile == "tortona",
                           bool(c.alert_webhook))
        for m in ready:
            if c.alert_webhook:
                await deliver(self.session, c.alert_webhook, m)
            alerts.note(self.db, m, bool(c.alert_webhook), now)
        how = "off" if c.alerts == "off" else c.alerts if c.alert_webhook \
            else f"{c.alerts}, only written down: no address"
        return Batch(data_ts=now, note=f"{how}; {len(ready)} now")


async def deliver(session: aiohttp.ClientSession, address: str, m: alerts.Message) -> None:
    """One message. The address is a secret: errors tell what went wrong, never where."""
    try:
        async with session.post(address, json=m.payload(), allow_redirects=False,
                                timeout=aiohttp.ClientTimeout(total=15)) as response:
            status = response.status
    except (aiohttp.ClientError, TimeoutError) as exc:
        raise RuntimeError(f"the alert has not left: {type(exc).__name__}") from None
    if status >= 300:
        raise RuntimeError(f"the alert was refused: HTTP {status}")

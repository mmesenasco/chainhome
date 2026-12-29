"""Runs the rules that join signals into situations. It asks nothing of anybody."""

from __future__ import annotations

import time

from .. import normal, situations
from ..collector import Collector
from ..db import Batch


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

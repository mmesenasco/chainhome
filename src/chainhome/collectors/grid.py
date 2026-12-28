"""The frequency of the European power grid: it is the same from Lisbon to Istanbul.

It falls when power is missing and rises when there is too much. A large jump is the first sign,
within seconds, that a power station, a line or a whole country has gone.
"""

from __future__ import annotations

import json
import statistics
import time
from typing import Any

from ..collector import Collector
from ..db import Batch, Event, Sample

URL = "https://api.energy-charts.info/frequency"
WINDOW = 1800  # seconds asked for each time: enough to judge a quarter of an hour
# Minutes on end beyond a deviation, in hertz, that put the grid in the "alert state" of the
# European rules (Commission Regulation 2017/1485, article 18 and annex III).
ALERT = ((0.05, 15), (0.10, 5))
LARGE, GRAVE = 0.2, 0.5
CALM = 900


def longest(minutes: dict[int, float], limit: float) -> int:
    """The longest run of minutes on one side of 50 Hz, beyond a limit."""
    best = run = 0
    last: tuple[int, bool] | None = None
    for m in sorted(minutes):
        off = minutes[m] - 50
        if abs(off) < limit:
            run, last = 0, None
            continue
        run = run + 1 if last == (m - 1, off > 0) else 1
        last, best = (m, off > 0), max(best, run)
    return best


class Grid(Collector):
    name = "grid"
    interval = 180  # the limit is two requests a minute
    max_data_age = 1800
    sample_days = 60
    attribution = "energy-charts.info, Fraunhofer ISE, CC BY 4.0"

    async def collect(self) -> Batch:
        now = int(time.time())
        _, body, _ = await self.get(URL, params={
            "region": "DE-Freiburg", "start": str(now - WINDOW), "end": str(now)})
        episode = json.loads(self.db.get_state("grid.episode") or "null")
        batch, episode = self.build(body, episode)
        self.db.set_state("grid.episode", json.dumps(episode))
        return batch

    def build(self, body: bytes, episode: dict[str, Any] | None
              ) -> tuple[Batch, dict[str, Any] | None]:
        doc = json.loads(body)
        values = [(t, v) for t, v in zip(doc["unix_seconds"], doc["data"], strict=True)
                  if v is not None and 45 < v < 55]
        if len(values) < 60:
            raise ValueError("no recent measurement")
        ts = values[-1][0]
        # The median of five seconds: one wrong reading is not a jump.
        smooth = [(values[i][0], statistics.median(v for _, v in values[i - 2:i + 3]))
                  for i in range(2, len(values) - 2)]
        groups: dict[int, list[float]] = {}
        for t, v in smooth:
            groups.setdefault(t // 60, []).append(v)
        # A minute that has just begun would be judged on a few seconds.
        minutes = {m: v for m, v in groups.items() if len(v) >= 40}
        batch = Batch(data_ts=ts)
        for m, v in minutes.items():
            batch.samples += [Sample("mean", m * 60, round(statistics.fmean(v), 4)),
                              Sample("low", m * 60, min(v)), Sample("high", m * 60, max(v))]
        at, worst = max(smooth, key=lambda x: abs(x[1] - 50))
        means = {m: statistics.fmean(v) for m, v in minutes.items()}
        off, slow = abs(worst - 50), any(longest(means, a) >= n for a, n in ALERT)
        if off >= LARGE or slow:
            if not episode or at - episode["last"] > CALM:
                episode = {"start": at, "last": at, "worst": worst}
            if off > abs(episode["worst"] - 50):
                episode["worst"] = worst
            episode["last"] = max(episode["last"], at)
            off = abs(episode["worst"] - 50)
            word = "low" if episode["worst"] < 50 else "high"
            batch.events.append(Event(
                uid=f"grid-{episode['start']}", kind="grid_frequency", ts=episode["start"],
                severity=3 if off >= GRAVE else 2 if off >= LARGE else 1,
                title=f"European grid frequency {word}: {episode['worst']:.3f} Hz",
                data={"worst": round(episode["worst"], 4), "until": episode["last"]}))
        batch.note = f"{values[-1][1]:.3f} Hz, between {min(v for _, v in smooth):.3f} and " \
                     f"{max(v for _, v in smooth):.3f} in the last half hour"
        return batch, episode

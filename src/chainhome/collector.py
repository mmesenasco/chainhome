"""Collector base class and the loop that keeps each one running."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

import aiohttp

from . import health
from .config import Config
from .db import Batch, Database

log = logging.getLogger("chainhome")
MAX_BACKOFF = 3600


class RateLimited(Exception):
    """The provider asked us to wait."""

    def __init__(self, seconds: float):
        super().__init__(f"rate limited, waiting {int(seconds)} s")
        self.seconds = seconds


class Collector(ABC):
    name: str
    interval: int  # seconds between runs
    max_data_age: int  # beyond this the source is "stale" even if it answers
    keep: bool = False  # its events and series are never deleted: it is an archive
    cell_days: int | None = None  # the same for its cells
    sample_days: int | None = None  # keep its series for less than the general limit
    private: bool = False  # never served by the API unless explicitly allowed
    attribution: str = ""
    local: bool = False  # only useful in one part of Europe: off in the "europe" profile

    def __init__(self, config: Config, db: Database, session: aiohttp.ClientSession):
        self.config = config
        self.db = db
        self.session = session

    def enabled(self) -> bool:
        c = self.config
        if self.name in c.disabled:
            return False
        return not self.local or c.profile == "tortona" or self.name in c.enabled

    @abstractmethod
    async def collect(self) -> Batch: ...

    async def get(self, url: str, **kwargs: Any) -> tuple[int, bytes, Any]:
        """GET a small document. Raises on HTTP errors, honours rate limits."""
        async with self.session.get(url, **kwargs) as resp:
            if resp.status == 429:
                raise RateLimited(retry_after(resp.headers))
            if resp.status not in (204, 304):
                resp.raise_for_status()
            return resp.status, await resp.read(), resp.headers


def retry_after(headers: Any) -> float:
    for key in ("Retry-After", "x-ratelimit-reset"):
        value = headers.get(key, "")
        if value.isdigit():
            return min(max(int(value), 60), 86400)
    return 900.0


def parse_utc(text: str) -> int:
    """ISO 8601 to epoch seconds; a time without an offset is UTC."""
    value = datetime.fromisoformat(text)
    return int((value if value.tzinfo else value.replace(tzinfo=UTC)).timestamp())


def first_delay(
    collector: Collector, now: int | None = None, *, updated: bool = False
) -> float:
    """Seconds to wait after a start, so that restarts never add requests.

    Without this a container that keeps restarting would use up a daily quota in minutes.
    """
    now = now or int(time.time())
    rows = collector.db.rows(
        "SELECT last_attempt, failures FROM source_status WHERE source=?", (collector.name,)
    )
    due = 0
    # After an update every source is asked once: the new version may keep what the old one dropped.
    if rows and rows[0]["last_attempt"] and not updated:
        wait = collector.interval
        if rows[0]["failures"]:
            wait = min(wait, MAX_BACKOFF)
        due = min(rows[0]["last_attempt"] + wait - now, wait)
    asked = int(collector.db.get_state(f"{collector.name}.wait_until") or 0) - now
    return max(due, min(asked, 86400), 0)


def unreached(exc: BaseException) -> bool:
    """The connection was never made: a hiccup of a line, most of the times."""
    names = ("ConnectionTimeoutError", "ClientConnectorError", "ClientConnectorDNSError")
    return type(exc).__name__ in names or any(n in str(exc) for n in names)


async def run_forever(collector: Collector, *, updated: bool = False) -> None:
    failures = 0
    # Spread the first requests so a restart does not hit every source at once.
    delay = first_delay(collector, updated=updated)
    # After an update they all are due: seventy connections in a few seconds are too many for a
    # home line, and some would fail for no fault of the source.
    await asyncio.sleep(delay + random.uniform(0, 60 if updated else 5))  # noqa: S311
    while True:
        started = time.monotonic()
        try:
            batch = await collector.collect()
            collector.db.store(collector.name, batch, private=collector.private)
            health.worked(collector.db, collector.name)
            failures = 0
            delay = collector.interval
            # A source read every minute would fill the log.
            level = logging.DEBUG if collector.interval <= 60 else logging.INFO
            log.log(level, "%s: ok %s", collector.name, batch.note)
        except asyncio.CancelledError:
            raise
        except RateLimited as exc:
            collector.db.fail(collector.name, str(exc))
            health.failed(collector.db, collector.name, exc)
            delay = max(exc.seconds, collector.interval)
            wait_until = int(time.time() + delay)
            collector.db.set_state(f"{collector.name}.wait_until", str(wait_until))
            log.warning("%s: %s", collector.name, exc)
        except Exception as exc:  # one broken source must never stop the others
            failures += 1
            error = f"{type(exc).__name__}: {exc}"
            collector.db.fail(collector.name, error)
            health.failed(collector.db, collector.name, exc)
            delay = min(collector.interval * 2 ** min(failures - 1, 6), MAX_BACKOFF)
            # Never faster than usual, but a daily source is not left for a whole day.
            delay = max(delay, min(collector.interval, MAX_BACKOFF))
            if failures == 1 and unreached(exc):
                delay = min(delay, 120)  # no request has reached the source: once, it is soon
            log.warning("%s: failed (%d in a row), %s", collector.name, failures, error)
        elapsed = time.monotonic() - started
        await asyncio.sleep(max(delay - elapsed, 1) * random.uniform(1.0, 1.05))  # noqa: S311


def source_state(collector: Collector, row: Any, now: int | None = None) -> str:
    """starting, ok, stale (answers with old data) or blind (does not answer)."""
    now = now or int(time.time())
    if row is None or row["last_ok"] is None:
        return "blind" if row is not None and row["failures"] else "starting"
    if now - row["last_ok"] > 3 * collector.interval + 60:
        return "blind"
    if row["data_ts"] is not None and now - row["data_ts"] > collector.max_data_age:
        return "stale"
    return "ok"

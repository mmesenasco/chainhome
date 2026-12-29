"""Entry point: run every enabled collector and the web server in one process."""

from __future__ import annotations

import argparse
import asyncio
import logging
import signal
import sys
import urllib.request

import aiohttp
from aiohttp import web

from . import __version__
from .collector import Collector, run_forever
from .collectors import ALL
from .collectors.tomtom import forget
from .config import Config
from .db import Database
from .web import build_app

log = logging.getLogger("chainhome")
USER_AGENT = f"chainhome/{__version__} (+https://github.com/mmesenasco/chainhome)"


def open_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(
        headers={"User-Agent": USER_AGENT},
        timeout=aiohttp.ClientTimeout(total=120, connect=20),
        connector=aiohttp.TCPConnector(limit_per_host=2),
        trust_env=True,
    )


def make_collectors(config: Config, db: Database, session) -> list[Collector]:
    known = {c.name for c in ALL}
    for variable, names in (("DISABLED", config.disabled), ("ENABLED", config.enabled)):
        if unknown := names - known:
            raise ValueError(
                f"CHAINHOME_{variable} names unknown sources: {', '.join(sorted(unknown))}"
            )
    return [c for cls in ALL if (c := cls(config, db, session)).enabled()]


async def housekeeping(config: Config, db: Database) -> None:
    while True:
        await asyncio.sleep(3600)
        db.prune(config.retention_days, config.track_retention_days,
                 sample_days={c.name: c.sample_days for c in ALL if c.sample_days},
                 keep=[c.name for c in ALL if c.keep],
                 cell_days={c.name: c.cell_days for c in ALL if c.cell_days})


async def serve(config: Config) -> None:
    config.data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(config.db_path)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    try:
        async with open_session() as session:
            collectors = make_collectors(config, db, session)
            runner = web.AppRunner(build_app(config, db, collectors, session), access_log=None)
            await runner.setup()
            await web.TCPSite(runner, config.host, config.port).start()
            log.info("chainhome %s on port %d: %s", __version__, config.port,
                     ", ".join(c.name for c in collectors))
            # Noted at once, so that a program that keeps crashing does this only the first time.
            updated = db.get_state("version") != __version__
            if updated:
                forget(db)
            db.set_state("version", __version__)
            tasks = [
                asyncio.create_task(run_forever(c, updated=updated), name=c.name)
                for c in collectors
            ]
            tasks.append(asyncio.create_task(housekeeping(config, db), name="housekeeping"))
            waiter = asyncio.create_task(stop.wait())
            # A task that ends is a bug: exit so the container is restarted, never run half dead.
            done, _ = await asyncio.wait([waiter, *tasks], return_when=asyncio.FIRST_COMPLETED)
            for task in [waiter, *tasks]:
                task.cancel()
            await asyncio.gather(waiter, *tasks, return_exceptions=True)
            await runner.cleanup()
            for task in done - {waiter}:
                raise RuntimeError(f"task {task.get_name()} stopped") from task.exception()
    finally:
        db.close()


async def run_once(config: Config, names: list[str]) -> int:
    """Run collectors once and print the outcome: for checking a source by hand."""
    config.data_dir.mkdir(parents=True, exist_ok=True)
    db = Database(config.db_path)
    failed = 0
    async with open_session() as session:
        for c in make_collectors(config, db, session):
            if names and c.name not in names:
                continue
            try:
                batch = await c.collect()
                db.store(c.name, batch, private=c.private)
                print(f"ok    {c.name}: {batch.note}")
            except Exception as exc:
                failed += 1
                db.fail(c.name, f"{type(exc).__name__}: {exc}")
                print(f"FAIL  {c.name}: {type(exc).__name__}: {exc}")
    db.close()
    return 1 if failed else 0


def healthcheck(config: Config) -> int:
    try:
        url = f"http://127.0.0.1:{config.port}/healthz"
        with urllib.request.urlopen(url, timeout=5) as resp:  # noqa: S310
            return 0 if resp.status == 200 else 1
    except OSError:
        return 1


def main() -> None:
    parser = argparse.ArgumentParser(prog="chainhome", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="run collectors and web server (default)")
    once = sub.add_parser("once", help="run collectors once and exit")
    once.add_argument("source", nargs="*", help="only these sources")
    sub.add_parser("healthcheck", help="exit 0 if the running server is healthy")
    args = parser.parse_args()

    config = Config.from_env()
    if args.command == "healthcheck":
        sys.exit(healthcheck(config))
    logging.basicConfig(
        level=config.log_level, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stdout
    )
    if args.command == "once":
        sys.exit(asyncio.run(run_once(config, args.source)))
    asyncio.run(serve(config))


if __name__ == "__main__":
    main()

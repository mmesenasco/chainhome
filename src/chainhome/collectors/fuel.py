"""Fuel prices at every pump of Italy, from the open data of the Ministry (MIMIT), IODL 2.0.

Two files each morning: the pumps, and the prices their managers must report at every change and at
least once a week. Pumps nearby, and those of the province of home, are kept one by one; of the
others the middle price of each province and of the country, those of the provinces without the
motorways. The Ministry also keeps all the past files, a quarter in each archive: the last ones are
read once, so that there is something to compare with from the first day.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import tarfile
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import aiohttp

from ..collector import Collector, log
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km as km

FILES = "https://www.mimit.gov.it/images/exportCSV"
PUMPS, PRICES = "anagrafica_impianti_attivi.csv", "prezzo_alle_8.csv"
ARCHIVE = "https://opendatacarburanti.mise.gov.it/categorized/prezzo_alle_8"
FUELS = {"Benzina": "petrol", "Gasolio": "diesel", "GPL": "lpg", "Metano": "cng"}
NEAR = 25  # km: these make the middle price "around home"
KEPT = "province"  # what is kept one by one: when this changes, the file of today is read again
PROVINCES: dict[str, list[Any]] = json.loads(
    (Path(__file__).parent.parent / "provinces.json").read_text("utf-8"))
QUARTERS = 4  # of the past, one at each run
OLD = 10 * 86400  # a price must be told again every week: older ones are of pumps that keep silent
SANE = (0.3, 4.0)
MOVED = 0.05  # a pump that changes by more than this in a week is out of the ordinary
AWAY = 0.08  # and one so far from the middle price around it
APART = 0.025  # a province that moves in a week by so much more, or less, than Italy
JUMP = 0.03  # the middle price around home, in a week
Rows = Iterator[list[str]]


def table(lines: Iterable[str]) -> tuple[date, Rows]:
    """The day of a file, and its rows. The separator changed in February 2026."""
    source = iter(lines)
    day = date.fromisoformat(next(source).strip().rsplit(" ", 1)[-1])
    split = "|" if "|" in next(source) else ";"
    return day, (line.rstrip("\r\n").split(split) for line in source)


def moment(day: date) -> int:
    return int(datetime(day.year, day.month, day.day, 6, tzinfo=UTC).timestamp())


def told(text: str) -> date:
    return date(int(text[6:10]), int(text[3:5]), int(text[:2]))


def best(day: date, rows: Rows) -> dict[str, dict[str, tuple[float, int]]]:
    """For each pump and fuel, the self-service price, or the served one if it has no other."""
    out: dict[str, dict[str, tuple[float, int]]] = {}
    served: dict[tuple[str, str], bool] = {}
    first = day - timedelta(seconds=OLD)
    for row in rows:
        if len(row) != 5 or row[1] not in FUELS:
            continue
        try:
            price, on = float(row[2]), told(row[4])
        except ValueError:
            continue
        if not SANE[0] < price < SANE[1] or on < first:
            continue
        key, alone = (row[0], FUELS[row[1]]), row[3] == "1"
        if key in served and not (served[key] and alone):
            continue
        served[key] = not alone
        out.setdefault(key[0], {})[key[1]] = (price, moment(on))
    return out


def middle(prices: dict[str, dict[str, tuple[float, int]]], ids: Iterable[str]
           ) -> dict[str, float]:
    found: dict[str, list[float]] = {}
    for one in ids:
        for fuel, (price, _) in prices.get(one, {}).items():
            found.setdefault(fuel, []).append(price)
    return {f: round(statistics.median(v), 4) for f, v in found.items() if len(v) >= 5}


Groups = dict[str, list[str]]  # the pumps of "home", and of "p/AL" and so on


def samples(day: date, prices: dict[str, dict[str, tuple[float, int]]], groups: Groups
            ) -> list[Sample]:
    at = moment(day)
    return [Sample(f"{fuel}/{where}", at, value)
            for where, ids in (("italy", prices.keys()), *groups.items())
            for fuel, value in middle(prices, ids).items()
            if not where.startswith("p/") or fuel in ("petrol", "diesel")] + [
        Sample("pumps/home", at, sum(1 for i in groups["home"] if i in prices))]


def quarters(day: date) -> list[str]:
    """The last complete quarters, newest first."""
    year, q, out = day.year, (day.month - 1) // 3 + 1, []
    for _ in range(QUARTERS):
        year, q = (year, q - 1) if q > 1 else (year - 1, 4)
        out.append(f"{year}/{year}_{q}_tr.tar.gz")
    return out


def unpack(path: Path, groups: Groups) -> list[Sample]:
    """The middle prices of every day of an archive. Nothing is written to disk."""
    out: list[Sample] = []
    with tarfile.open(path, "r|gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".csv"):
                continue
            body = archive.extractfile(member)
            if body is None:
                continue
            try:
                day, rows = table(line.decode("utf-8", "replace") for line in body)
                out += samples(day, best(day, rows), groups)
            except (ValueError, StopIteration) as exc:
                log.warning("fuel: %s left out, %s", member.name, exc)
    return out


class Fuel(Collector):
    name = "fuel"
    interval = 6 * 3600
    max_data_age = 3 * 86400
    attribution = "Ministero delle Imprese e del Made in Italy, IODL 2.0"
    local = True

    async def file(self, name: str) -> str:
        _, body, _ = await self.get(f"{FILES}/{name}")
        return body.decode("utf-8", "replace")

    async def collect(self) -> Batch:
        _, body, _ = await self.get(f"{FILES}/{PRICES}", headers={"Range": "bytes=0-63"})
        day = body.split(b"\n", 1)[0].decode().strip().rsplit(" ", 1)[-1]
        if f"{day} {KEPT}" == self.db.get_state("fuel.day"):
            batch = Batch(note=f"still the file of {day}")
        else:
            batch = self.build(await self.file(PUMPS), await self.file(PRICES))
            self.db.store(self.name, batch, private=self.private)
            self.db.set_state("fuel.day", f"{day} {KEPT}")
        await self.past(date.fromisoformat(day))
        return batch

    async def past(self, day: date) -> None:
        """One archive for each run, until the last quarters are all here."""
        done = json.loads(self.db.get_state("fuel.past") or "[]")
        groups = json.loads(self.db.get_state("fuel.groups") or "{}")
        path = self.config.data_dir / "fuel.part"
        for name in quarters(day):
            if name in done or not groups:
                continue
            try:
                async with self.session.get(f"{ARCHIVE}/{name}", timeout=aiohttp.ClientTimeout(
                        total=1800, connect=20)) as resp:
                    if resp.status == 404:
                        continue  # the last quarter comes some days late
                    resp.raise_for_status()
                    with path.open("wb") as out:
                        async for part in resp.content.iter_chunked(1 << 16):
                            out.write(part)
                rows = await asyncio.to_thread(unpack, path, groups)
                self.db.store(self.name, Batch(samples=rows), private=self.private)
                self.db.set_state("fuel.past", json.dumps([*done, name]))
                log.info("fuel: %d values from the archive %s", len(rows), name)
            except (aiohttp.ClientError, TimeoutError, tarfile.TarError, OSError) as exc:
                log.warning("fuel: archive %s, %s: again next time", name, type(exc).__name__)
            finally:
                path.unlink(missing_ok=True)
            return

    def build(self, pumps: str, prices: str) -> Batch:
        _, rows = table(pumps.splitlines())
        groups: Groups = {}
        every: dict[str, tuple[float, list[str]]] = {}
        for row in rows:
            if len(row) == 10 and row[7] in PROVINCES and row[3] == "Stradale":
                groups.setdefault(f"p/{row[7]}", []).append(row[0])
            try:
                far = km(self.config.lat, self.config.lon, float(row[8]), float(row[9]))
            except (ValueError, IndexError):
                continue
            every[row[0]] = far, row
        # The province of home is that of the closest pump: nobody has to write it in the settings.
        ours = min(every.values(), key=lambda x: x[0])[1][7] if every else ""
        around = {i: row for i, (far, row) in every.items() if far <= NEAR or row[7] == ours}
        day, rows = table(prices.splitlines())
        found = best(day, rows)
        near, at = {i for i in around if every[i][0] <= NEAR}, moment(day)
        groups["home"] = sorted(near)
        batch = Batch(data_ts=at, samples=samples(day, found, groups), snapshot=[])
        usual = middle(found, near)
        wider = middle(found, groups.get(f"p/{ours}", []))
        # What each pump asked in the last week, to tell the ones that move.
        week: dict[str, dict[str, dict[str, float]]] = json.loads(
            self.db.get_state("fuel.week") or "{}")
        week = {d: v for d, v in week.items()
                if d < str(day) and date.fromisoformat(d) >= day - timedelta(days=7)}
        before = week[min(week)] if week else {}
        for one in sorted(around.keys() & found.keys()):
            row, mine = around[one], found[one]
            here = usual if one in near else wider
            data: dict[str, Any] = {
                "layer": "fuel", "name": row[4].strip() or row[1].strip(),
                "brand": row[2].strip(), "address": row[5].strip(), "town": row[6].title(),
                "motorway": row[3].startswith("Autostradale"),
                "told": max(ts for _, ts in mine.values())}
            why = []
            for fuel, (price, _) in mine.items():
                data[fuel] = price
                was = before.get(one, {}).get(fuel)
                if was and abs(price / was - 1) > MOVED:
                    why.append({"fuel": fuel, "was": was})
                elif (fuel in ("petrol", "diesel") and fuel in here and not data["motorway"]
                      and abs(price / here[fuel] - 1) > AWAY):
                    why.append({"fuel": fuel, "usual": here[fuel]})
            if why:
                data["why"] = why
            batch.snapshot.append(Track(one, at, float(row[8]), float(row[9]), data))
        week[str(day)] = {i: {f: p for f, (p, _) in found[i].items()}
                          for i in around.keys() & found.keys()}
        self.db.set_state("fuel.week", json.dumps(week))
        self.db.set_state("fuel.groups", json.dumps(groups))
        batch.snapshot += self.provinces(day, {s.series: s.value for s in batch.samples})
        batch.events = self.jumps(day, usual)
        batch.note = f"{len(near & found.keys())} pumps within {NEAR} km,"\
            f" {len(around.keys() & found.keys())} with the province, file of {day}"
        return batch

    def before(self, day: date, series: str) -> float | None:
        """A value of about a week before."""
        rows = self.db.rows(
            "SELECT value FROM samples WHERE source='fuel' AND series=? AND ts BETWEEN ? AND ?"
            " ORDER BY ts LIMIT 1",
            (series, moment(day - timedelta(days=8)), moment(day - timedelta(days=5))))
        return rows[0]["value"] if rows else None

    def provinces(self, day: date, now: dict[str, float]) -> list[Track]:
        out = []
        was = {f: self.before(day, f"{f}/italy") for f in ("petrol", "diesel")}
        for code, (name, lat, lon) in PROVINCES.items():
            data: dict[str, Any] = {"layer": "fuel", "area": code, "name": name}
            why = []
            for fuel in ("petrol", "diesel"):
                if (value := now.get(f"{fuel}/p/{code}")) is None:
                    continue
                data[fuel] = round(value, 3)
                data[f"{fuel}_italy"] = now[f"{fuel}/italy"]
                here = self.before(day, f"{fuel}/p/{code}")
                if here and was[fuel] and abs(
                        value / here - now[f"{fuel}/italy"] / was[fuel]) > APART:
                    why.append({"fuel": fuel, "was": here})
            if why:
                data["why"] = why
            if "petrol" in data or "diesel" in data:
                out.append(Track(f"p/{code}", moment(day), lat, lon, data))
        return out

    def jumps(self, day: date, usual: dict[str, float]) -> list[Event]:
        out = []
        for fuel in ("petrol", "diesel"):
            was = self.before(day, f"{fuel}/home")
            if was is None or fuel not in usual:
                continue
            now = usual[fuel]
            if abs(now / was - 1) >= JUMP:
                year, week, _ = day.isocalendar()
                out.append(Event(
                    uid=f"{fuel}-{year}-{week}", kind="fuel_jump", ts=moment(day), severity=1,
                    lat=self.config.lat, lon=self.config.lon,
                    title=f"{fuel.title()} {'up' if now > was else 'down'} "
                          f"{abs(now / was - 1) * 100:.0f}% in a week around here",
                    data={"fuel": fuel, "was": was, "now": now}))
        return out

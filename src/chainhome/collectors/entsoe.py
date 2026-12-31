"""Electricity in Italy from the ENTSO-E Transparency Platform: use, sources, exchanges, price.

It needs a free token. The token travels in the address of each request, so an error is always
told in our own words: those of aiohttp repeat the address, and would show it on the status page.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import aiohttp

from .. import normal
from ..collector import Collector, RateLimited, parse_utc, retry_after
from ..db import Batch, Event, Sample, Track
from ..geo import COUNTRY_POINTS

API = "https://web-api.tp.entsoe.eu/api"
ITALY, NORTH = "10YIT-GRTN-----B", "10Y1001A1001A73I"
NEIGHBOURS = {  # and the Italian zone at the other end of the line
    "FR": ("10YFR-RTE------C", NORTH), "CH": ("10YCH-SWISSGRIDZ", NORTH),
    "AT": ("10YAT-APG------L", NORTH), "SI": ("10YSI-ELES-----O", NORTH),
}
KINDS = {
    "B01": "biomass", "B02": "coal", "B03": "gas", "B04": "gas", "B05": "coal", "B06": "oil",
    "B07": "oil", "B08": "coal", "B09": "geothermal", "B10": "pumped", "B11": "hydro",
    "B12": "hydro", "B13": "sea", "B14": "nuclear", "B15": "other", "B16": "solar",
    "B17": "waste", "B18": "wind", "B19": "wind", "B20": "other", "B25": "battery",
}
CLEAN = {"biomass", "geothermal", "hydro", "sea", "solar", "wind"}
log = logging.getLogger("chainhome")
PAST = 56 * 86400  # asked once, to know at once what is usual
SPAN = 30 * 3600  # figures come one or two hours late, sometimes more
STEP = {"PT15M": 900, "PT30M": 1800, "PT60M": 3600, "PT1H": 3600}
# The newest figures of Italy come one zone at a time: until all are in, the sum is far too low. A
# reading so far below the forecast is not believed until it has stayed so for hours.
MISSING = 0.75
SETTLED = 4 * 3600
CENTRE = (42.5, 12.5)
ROME = ZoneInfo("Europe/Rome")
NAMES = {"electricity": ("Electricity used in Italy:", ("GW", 1000)),
         "power_import": ("Electricity from the north:", ("GW", 1000)),
         "power_price": ("Price of electricity in the north:", ("€/MWh", 1))}


def bare(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def child(node: ET.Element, *names: str) -> ET.Element | None:
    for name in names:
        found = next((c for c in node if bare(c.tag) == name), None)
        if found is None:
            return None
        node = found
    return node


def text(node: ET.Element, *names: str) -> str:
    found = child(node, *names)
    return (found.text or "").strip() if found is not None else ""


def series(body: bytes) -> Iterator[tuple[ET.Element, dict[int, float]]]:
    """Every series of a document, with its values by time. Nothing, if there are no data."""
    if re.search(rb"<!(DOCTYPE|ENTITY)", body[:2000]):
        raise ValueError("unexpected document")
    root = ET.fromstring(body)  # noqa: S314
    if bare(root.tag).startswith("Acknowledgement"):
        why = next((text(n, "text") for n in root if bare(n.tag) == "Reason"), "")
        if "No matching data" in why:
            return
        raise ValueError(f"ENTSO-E: {why[:120] or 'request refused'}")
    for one in (n for n in root if bare(n.tag) == "TimeSeries"):
        values: dict[int, float] = {}
        # In a curve of type A03 a point stands until the next one: those left out are equal.
        held = text(one, "curveType") == "A03"
        for period in (n for n in one if bare(n.tag) == "Period"):
            start = parse_utc(text(period, "timeInterval", "start").replace("Z", "+00:00"))
            end = parse_utc(text(period, "timeInterval", "end").replace("Z", "+00:00"))
            step = STEP[text(period, "resolution")]
            points = {int(text(p, "position")): float(text(p, "quantity") or text(
                p, "price.amount")) for p in period if bare(p.tag) == "Point"}
            last = None
            for i in range(1, (end - start) // step + 1):
                last = points.get(i, last if held else None)
                if last is not None:
                    values[start + (i - 1) * step] = last
        yield one, values


def total(body: bytes) -> dict[int, float]:
    out: dict[int, float] = {}
    for _, values in series(body):
        out.update(values)
    return out


def generation(body: bytes) -> dict[str, dict[int, float]]:
    out: dict[str, dict[int, float]] = {}
    for one, values in series(body):
        kind = KINDS.get(text(one, "MktPSRType", "psrType"), "other")
        # What a plant takes, as pumps do at night, is a series of its own: it has only a buyer.
        sign = -1 if child(one, "outBiddingZone_Domain.mRID") is not None else 1
        mine = out.setdefault(kind, {})
        for ts, v in values.items():
            mine[ts] = mine.get(ts, 0) + sign * v
    return out


class Entsoe(Collector):
    name = "entsoe"
    interval = 1800  # 12 requests each time; the limit is 400 a minute
    max_data_age = 6 * 3600
    attribution = "ENTSO-E Transparency Platform"
    local = True

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.entsoe_token)

    async def ask(self, since: int, until: int, **what: str) -> bytes:
        times = {k: datetime.fromtimestamp(t, UTC).strftime("%Y%m%d%H00")
                 for k, t in (("periodStart", since), ("periodEnd", until))}
        try:
            async with self.session.get(API, params={
                    "securityToken": self.config.entsoe_token, **what, **times}) as resp:
                if resp.status == 429:
                    raise RateLimited(retry_after(resp.headers))
                body = await resp.read()
                status = resp.status
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise RuntimeError(f"ENTSO-E does not answer: {type(exc).__name__}") from None
        if status == 401:
            raise RuntimeError("ENTSO-E refuses the token: check CHAINHOME_ENTSOE_TOKEN")
        if status != 200 and b"Acknowledgement" not in body[:300]:
            raise RuntimeError(f"ENTSO-E answers {status}")
        return body

    async def collect(self) -> Batch:
        now = int(time.time())
        batch = await self.latest(now)
        self.db.store(self.name, batch, private=self.private)
        batch.events += self.unusual(now)
        self.withdraw({e.uid for e in batch.events}, now)
        return batch

    def withdraw(self, current: set[str], now: int) -> None:
        """What was said on figures that later changed is taken back."""
        for r in self.db.rows("SELECT uid FROM events WHERE source=? AND ts > ? AND kind IN "
                              "('power_missing', 'power_odd')", (self.name, now - 86400)):
            if r["uid"] not in current:
                with self.db.conn:
                    self.db.conn.execute("DELETE FROM events WHERE source=? AND uid=?",
                                         (self.name, r["uid"]))

    def unusual(self, now: int) -> list[Event]:
        """What is far from the same hours of the last weeks, told once a day."""
        out = []
        for m in normal.look(self.db, now, self.name):
            if m["level"]:
                what, unit = NAMES[m["key"]]
                out.append(Event(
                    uid=f"{m['key']}-{datetime.fromtimestamp(now, UTC):%Y%m%d}", kind="power_odd",
                    ts=now, severity=1, title=f"{what} {m['value'] / unit[1]:.1f} {unit[0]}, "
                    f"usually {m['usual'] / unit[1]:.1f}", data={"measure": m["key"]}))
        return out

    async def latest(self, now: int) -> Batch:
        if not self.db.get_state("entsoe.past"):
            # Tried once: if so long a period is refused, the usual one goes on as always.
            self.db.set_state("entsoe.past", str(now))
            try:
                return await self.fetch(now, PAST)
            except (RuntimeError, ValueError) as exc:
                log.warning("entsoe: the past weeks did not come, %s", exc)
        return await self.fetch(now, SPAN)

    async def fetch(self, now: int, span: int) -> Batch:
        since, until = now - span, now + 3600
        used = {"documentType": "A65", "outBiddingZone_Domain": ITALY}
        docs = {
            "load": await self.ask(since, until, processType="A16", **used),
            "plan": await self.ask(since, now + 86400, processType="A01", **used),
            "made": await self.ask(since, until, documentType="A75", processType="A16",
                                   in_Domain=ITALY),
            "price": await self.ask(since, now + 86400, documentType="A44", in_Domain=NORTH,
                                    out_Domain=NORTH),
        }
        for code, (abroad, zone) in NEIGHBOURS.items():
            docs[f"in/{code}"] = await self.ask(since, until, documentType="A11",
                                                out_Domain=abroad, in_Domain=zone)
            docs[f"out/{code}"] = await self.ask(since, until, documentType="A11",
                                                 out_Domain=zone, in_Domain=abroad)
            await asyncio.sleep(0)
        return self.build(docs, now)

    def build(self, docs: dict[str, bytes], now: int) -> Batch:
        load, plan, price = (total(docs[k]) for k in ("load", "plan", "price"))
        made = generation(docs["made"])
        whole_day = dict(load)
        load = {t: v for t, v in load.items() if now - t > SETTLED
                or v >= MISSING * self.planned(plan, t)}
        if not load:
            raise ValueError("ENTSO-E has no recent figures for Italy")
        for t in whole_day.keys() - load.keys():  # kept by an earlier version
            with self.db.conn:
                self.db.conn.execute("DELETE FROM samples WHERE source=? AND series='load' "
                                     "AND ts=?", (self.name, t))
        batch = Batch(data_ts=max(load))
        for key, rows in (("load", load), ("plan", plan), ("price/north", price)):
            batch.samples += [Sample(key, t, round(v, 2)) for t, v in rows.items()]
        for kind, rows in made.items():
            batch.samples += [Sample(f"made/{kind}", t, round(v, 1)) for t, v in rows.items()]
        abroad: dict[str, float] = {}
        whole: dict[int, list[float]] = {}
        for code in NEIGHBOURS:
            come, gone = total(docs[f"in/{code}"]), total(docs[f"out/{code}"])
            net = {t: come.get(t, 0) - gone.get(t, 0) for t in come.keys() | gone.keys()}
            batch.samples += [Sample(f"from/{code}", t, round(v, 1)) for t, v in net.items()]
            for t, v in net.items():
                whole.setdefault(t, []).append(v)
            if net:
                abroad[code] = round(net[max(net)])
        batch.samples += [Sample("import", t, round(sum(v), 1)) for t, v in whole.items()
                          if len(v) == len(abroad)]
        at = max(load)
        data: dict[str, Any] = {"load": round(load[at]), "from": abroad}
        # The last moment told by most kinds of plant: some are later than others.
        told = Counter(t for rows in made.values() for t in rows)
        if told:
            def enough(t: int) -> bool:
                """Not only most kinds of plant, but most of the zones too."""
                sent = sum(rows.get(t, 0) for rows in made.values()) + sum(whole.get(t, [0]))
                return sent >= 0.6 * self.planned(plan, t)
            many = [t for t, n in told.items() if n >= 0.8 * max(told.values())]
            full = max([t for t in many if enough(t)] or many)
            mix = {k: round(rows[full]) for k, rows in made.items() if rows.get(full)}
            supply = sum(v for v in mix.values() if v > 0)
            data |= {"mix": mix, "mix_ts": full, "clean": round(
                100 * sum(v for k, v in mix.items() if k in CLEAN and v > 0) / supply)
                if supply else None}
        if plan_now := self.planned(plan, at):
            data["plan"] = round(plan_now)
        now_price = [t for t in price if t <= now]
        if now_price:
            data["price"] = round(price[max(now_price)], 1)
        ahead = {t: v for t, v in price.items() if t >= now - now % 3600}
        if ahead:
            low = min(ahead, key=lambda t: (ahead[t], t))
            data |= {"cheapest": low, "cheapest_price": round(ahead[low], 1)}
        batch.snapshot = [Track("italy", at, *CENTRE, data)]
        last = sorted(load)[-4:]
        if len(last) == 4 and all((p := self.planned(plan, t)) and load[t] < MISSING * p
                                  for t in last):
            batch.events.append(Event(
                uid=f"load-{datetime.fromtimestamp(at, UTC):%Y%m%d}", kind="power_missing",
                ts=last[0], severity=2, lat=CENTRE[0], lon=CENTRE[1],
                title=f"Italy uses {100 - 100 * load[at] / plan_now:.0f}% less electricity "
                      "than forecast", data={"load": round(load[at]), "plan": round(plan_now)}))
        batch.note = f"Italy uses {load[at] / 1000:.1f} GW"
        return batch

    @staticmethod
    def planned(plan: dict[int, float], ts: int) -> float:
        """The forecast in force at a time: it may have longer steps than the readings."""
        return next((plan[t] for t in range(ts - ts % 900, ts - 3600, -900) if t in plan), 0)


PRICE_ZONES = {  # one zone speaks for a country that has several
    "IT": NORTH, "FR": "10YFR-RTE------C", "DE": "10Y1001A1001A82H", "AT": "10YAT-APG------L",
    "CH": "10YCH-SWISSGRIDZ", "SI": "10YSI-ELES-----O", "HR": "10YHR-HEP------M",
    "ES": "10YES-REE------0", "PT": "10YPT-REN------W", "BE": "10YBE----------2",
    "NL": "10YNL----------L", "PL": "10YPL-AREA-----S", "CZ": "10YCZ-CEPS-----N",
    "SK": "10YSK-SEPS-----K", "HU": "10YHU-MAVIR----U", "RO": "10YRO-TEL------P",
    "BG": "10YCA-BULGARIA-R", "GR": "10YGR-HTSO-----Y", "DK": "10YDK-1--------W",
    "NO": "10YNO-2--------T", "SE": "10Y1001A1001A46L", "FI": "10YFI-1--------U",
    "EE": "10Y1001A1001A39I", "LV": "10YLV-1001A00074", "LT": "10YLT-1001A0008Q",
}


class PowerPrices(Entsoe):
    """What electricity costs today on the exchanges of Europe, country by country."""

    name = "power_prices"
    interval = 3 * 3600
    max_data_age = 36 * 3600
    local = False

    async def collect(self) -> Batch:
        now, found, silent = int(time.time()), {}, {}
        start = now - now % 86400 - 2 * 3600
        # Out of some twenty-five questions one often meets a fault of the site: it is asked again,
        # once, after the others.
        for code in (again := list(PRICE_ZONES)):
            zone, second = PRICE_ZONES[code], code in silent
            if second:
                await asyncio.sleep(2)
            try:
                found[code] = total(await self.ask(start, now + 86400, documentType="A44",
                                                   in_Domain=zone, out_Domain=zone))
            except RateLimited:
                raise
            except (RuntimeError, ValueError) as exc:
                if "token" in str(exc):
                    raise
                if not second and ("answers 5" in str(exc) or "not answer" in str(exc)):
                    again.append(code)
                silent[code] = str(exc)
            else:
                silent.pop(code, None)
            await asyncio.sleep(0.3)
        if not self.day(found.get("IT", {}), now):
            # The other collector asks for the same price every half hour: what it has is good.
            found["IT"] = {r["ts"]: r["value"] for r in self.db.rows(
                "SELECT ts, value FROM samples WHERE source='entsoe' AND series='price/north' "
                "AND ts >= ?", (start,))}
        batch = self.prices(found, now)
        told = {t.entity for t in batch.snapshot}
        silent |= {c: "no price for today" for c in found if c not in told and c not in silent}
        # The prices of a day are set the day before: those read this morning are still good.
        kept = self.earlier(set(silent) - told, now)
        batch.snapshot += kept
        if kept:
            batch.note += f"; {', '.join(t.entity for t in kept)} from an earlier reading"
        missing = [f"{c} ({why})" for c, why in silent.items()
                   if c not in told | {t.entity for t in kept}]
        if missing:
            batch.note += f"; PARTIAL, missing {', '.join(missing)}"
        return batch

    def earlier(self, codes: set[str], now: int) -> list[Track]:
        today = datetime.fromtimestamp(now, ROME).date()
        return [Track(r["entity"], r["ts"], r["lat"], r["lon"], json.loads(r["data"]))
                for r in self.db.rows("SELECT * FROM snapshot WHERE source=?", (self.name,))
                if r["entity"] in codes
                and datetime.fromtimestamp(r["ts"], ROME).date() == today]

    @staticmethod
    def day(rows: dict[int, float], now: int) -> dict[int, float]:
        """The prices of today in Rome, if there are enough of them to speak of a day."""
        today = datetime.fromtimestamp(now, ROME).date()
        out = {t: v for t, v in rows.items() if datetime.fromtimestamp(t, ROME).date() == today}
        return out if len(out) >= 12 else {}

    def prices(self, found: dict[str, dict[int, float]], now: int) -> Batch:
        batch = Batch(snapshot=[])
        for code, rows in found.items():
            day = self.day(rows, now)
            if not day:
                continue
            here = max((t for t in day if t <= now), default=min(day))
            mean = round(sum(day.values()) / len(day), 1)
            batch.snapshot.append(Track(code, here, *COUNTRY_POINTS.get(code, CENTRE), {
                "country": code, "mean": mean, "now": round(day[here], 1),
                "low": round(min(day.values()), 1), "high": round(max(day.values()), 1)}))
            batch.samples.append(Sample(f"day/{code}", min(day), mean))
        if not batch.snapshot:
            raise ValueError("ENTSO-E has no price for today")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = f"prices of today in {len(batch.snapshot)} countries"
        return batch

"""Documents written after the ENTSO-E guide: a real token is never used in the tests."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from chainhome.collectors.entsoe import (
    NEIGHBOURS,
    Entsoe,
    PowerPrices,
    generation,
    series,
    total,
)
from chainhome.db import Batch, Event, Sample

T0 = 1798545600  # 2026-12-29 12:00 UTC
TOKEN = "not-a-real-token"  # noqa: S105
NONE = b"""<Acknowledgement_MarketDocument xmlns="urn:x"><Reason><code>999</code>
<text>No matching data found for Data item</text></Reason></Acknowledgement_MarketDocument>"""


def doc(*rows, step="PT60M", end="15:00", curve="A01", value="quantity"):
    """Rows of (extra tags, {position: value}), three hours from noon."""
    return ("<GL_MarketDocument xmlns='urn:y'>" + "".join(
        f"<TimeSeries>{extra}<curveType>{curve}</curveType><Period><timeInterval>"
        f"<start>2026-12-29T12:00Z</start><end>2026-12-29T{end}Z</end></timeInterval>"
        f"<resolution>{step}</resolution>" + "".join(
            f"<Point><position>{p}</position><{value}>{v}</{value}></Point>"
            for p, v in points.items()) + "</Period></TimeSeries>"
        for extra, points in rows) + "</GL_MarketDocument>").encode()


def kind(code, buyer=False):
    way = "outBiddingZone_Domain.mRID" if buyer else "inBiddingZone_Domain.mRID"
    return f"<{way}>Z</{way}><MktPSRType><psrType>{code}</psrType></MktPSRType>"


def docs(load):
    flows = {f"{way}/{c}": NONE for way in ("in", "out") for c in NEIGHBOURS}
    return flows | {
        "load": doc(("", load)), "plan": doc(("", {1: 40000, 2: 40000, 3: 40000})),
        "made": doc((kind("B04"), {1: 9000, 2: 9000}), (kind("B16"), {1: 6000, 2: 6000}),
                    (kind("B10"), {1: 100, 2: 100}), (kind("B10", True), {1: 600, 2: 600})),
        "price": doc(("", {1: 120, 3: 80}), curve="A03", value="price.amount"),
        "in/FR": doc(("", {1: 2000, 2: 2500})), "out/FR": doc(("", {1: 0, 2: 100}))}


def test_values_left_out_of_a_stepped_curve_are_equal():
    assert total(doc(("", {1: 120, 3: 80}), curve="A03")) == {
        T0: 120, T0 + 3600: 120, T0 + 7200: 80}
    assert total(doc(("", {1: 120, 3: 80}))) == {T0: 120, T0 + 7200: 80}


def test_no_data_is_not_an_error_but_a_refusal_is():
    assert total(NONE) == {}
    with pytest.raises(ValueError, match="too long"):
        list(series(NONE.replace(b"No matching data found", b"The period is too long")))
    with pytest.raises(ValueError, match="unexpected"):
        list(series(b"<!DOCTYPE x [<!ENTITY a 'b'>]><x/>"))


def test_pumps_at_work_are_taken_away():
    assert generation(docs({})["made"])["pumped"][T0] == -500


def test_the_picture_of_italy(config, db):
    batch = Entsoe(config, db, None).build(docs({1: 38000, 2: 39000}), T0 + 3700)
    data = batch.snapshot[0].data
    assert data["load"] == 39000 and data["plan"] == 40000 and data["from"] == {"FR": 2400}
    assert data["mix"] == {"gas": 9000, "solar": 6000, "pumped": -500} and data["clean"] == 40
    assert data["price"] == 120 and data["cheapest"] == T0 + 7200
    assert batch.events == []


def test_figures_that_are_still_incomplete_are_not_believed(config, db):
    """Seen on 29 December 2026: the newest sum held a part of the zones, 75% below the forecast."""
    db.store("entsoe", Batch(samples=[Sample("load", T0 + 7200, 9300)], events=[Event(
        "load-20261229", "power_missing", T0 + 7200, "x")]), private=False)
    collector = Entsoe(config, db, None)
    batch = collector.build(docs({1: 39000, 2: 38000, 3: 9300}), T0 + 9000)
    assert batch.snapshot[0].data["load"] == 38000 and not batch.events
    assert not db.rows("SELECT * FROM samples WHERE series='load'")
    collector.withdraw(set(), T0 + 9000)
    assert not db.rows("SELECT * FROM events")
    # Hours later the same reading has settled: now it is what Italy used.
    late = collector.build(docs({1: 39000, 2: 38000, 3: 9300}), T0 + 7 * 3600)
    assert late.snapshot[0].data["load"] == 9300


def test_a_long_and_settled_fall_is_an_event(config, db):
    low = docs({})
    low["load"] = doc(("", {1: 20000, 2: 20000, 3: 20000, 4: 20000}), end="16:00")
    low["plan"] = doc(("", {i: 40000 for i in range(1, 5)}), end="16:00")
    [event] = Entsoe(config, db, None).build(low, T0 + 9 * 3600).events
    assert event.kind == "power_missing" and "50% less" in event.title


def test_prices_of_europe(config, db):
    config = replace(config, entsoe_token=TOKEN)
    day = {T0 - 13 * 3600 + i * 3600: 100 + i for i in range(24)}
    batch = PowerPrices(config, db, None).prices({"IT": day, "FR": {T0: 5}}, T0)
    [italy] = batch.snapshot  # a day with one price is not a day
    assert italy.data == {"country": "IT", "mean": 111.5, "now": 113, "low": 100, "high": 123}


@pytest.mark.parametrize("status", [401, 503, None])
def test_the_token_never_shows_in_an_error(config, db, status):
    import aiohttp

    class Answer:
        headers = {}

        def __init__(self):
            self.status = status

        async def __aenter__(self):
            if status is None:
                raise aiohttp.ClientConnectionError(f"securityToken={TOKEN}")
            return self

        async def __aexit__(self, *_):
            return False

        async def read(self):
            return b""

    class Session:
        def get(self, *_, **__):
            return Answer()

    source = Entsoe(replace(config, entsoe_token=TOKEN), db, Session())
    assert source.enabled()
    with pytest.raises(RuntimeError) as told:
        asyncio.run(source.collect())
    assert TOKEN not in str(told.value)


def test_without_a_token_it_is_off(config, db):
    assert not Entsoe(config, db, None).enabled()


def test_the_price_of_italy_is_borrowed_when_it_does_not_come(config, db, monkeypatch):
    now = int(datetime(2026, 12, 30, 12, 0, tzinfo=UTC).timestamp())
    monkeypatch.setattr("chainhome.collectors.entsoe.time.time", lambda: now)
    monkeypatch.setattr("chainhome.collectors.entsoe.PRICE_ZONES", {"IT": "north", "FR": "fr"})
    prices = PowerPrices(replace(config, entsoe_token="x"), db, None)  # noqa: S106

    async def ask(since, until, **what):
        raise ValueError("ENTSO-E: refused")
    monkeypatch.setattr(prices, "ask", ask)
    with pytest.raises(ValueError, match="no price for today"):
        asyncio.run(prices.collect())
    db.store("entsoe", Batch(samples=[Sample("price/north", now - h * 3600, 100 + h)
                                      for h in range(12)]), private=False, now=now)
    batch = asyncio.run(prices.collect())
    [italy] = batch.snapshot
    assert italy.entity == "IT" and italy.data["now"] == 100
    assert "missing" in batch.note and "FR (ENTSO-E: refused)" in batch.note


def test_a_country_that_fails_is_asked_again_then_kept(config, db, monkeypatch):
    now = int(datetime(2026, 12, 31, 8, 0, tzinfo=UTC).timestamp())
    monkeypatch.setattr("chainhome.collectors.entsoe.time.time", lambda: now)
    monkeypatch.setattr("chainhome.collectors.entsoe.PRICE_ZONES", {"NL": "nl", "IT": "it"})
    monkeypatch.setattr("chainhome.collectors.entsoe.total",
                        lambda _: {now - h * 3600: 90 for h in range(-14, 6)})
    prices, asked, broken = PowerPrices(replace(config, entsoe_token="x"), db, None), [], [1]  # noqa: S106

    async def ask(since, until, **what):
        asked.append(what["in_Domain"])
        if what["in_Domain"] == "nl" and asked.count("nl") <= broken[0]:
            raise RuntimeError("ENTSO-E answers 599")
        return b""

    async def sleep(_):
        return None
    monkeypatch.setattr(prices, "ask", ask)
    monkeypatch.setattr("chainhome.collectors.entsoe.asyncio.sleep", sleep)
    batch = asyncio.run(prices.collect())
    assert asked == ["nl", "it", "nl"] and "PARTIAL" not in batch.note
    db.store("power_prices", batch, private=False, now=now)
    asked.clear()
    broken[0] = 9
    batch = asyncio.run(prices.collect())
    assert asked == ["nl", "it", "nl"] and "NL from an earlier reading" in batch.note
    assert {t.entity for t in batch.snapshot} == {"NL", "IT"}

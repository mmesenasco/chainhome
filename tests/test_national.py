import asyncio
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_map import ask

from chainhome.collectors.national import NationalStations
from chainhome.db import Batch, Track

NOW = 1798822800  # on the hour


def stat(net, name, lat=45.0, lon=9.1):
    return {"lat": lat, "lon": lon, "net": net, "details": [{"var": "B01019", "val": name}]}


def prod(var, *values, trange="254,0,0"):
    return {"var": var, "trange": trange, "val": [
        {"ref": f"{datetime.fromtimestamp(NOW - ago, UTC):%Y-%m-%dT%H:%M:%S}", "val": v, "rel": rel}
        for ago, v, rel in values]}


def rain(step, *values):
    return prod("B13011", *values, trange=f"1,0,{step}")


def test_readings_become_ours(config, db):
    source = NationalStations(config, db, None)
    seen = [{"stat": stat("dpcn-lombardia", "Voghera"), "prod": [
        prod("B12101", (1800, 275.15, 1), (600, 276.15, 1), (300, 290.0, 0)),  # the last is doubted
        prod("B11002", (600, 20.0, 1)), prod("B11001", (600, 180, 1)),
        prod("B13003", (600, 0, 1))]},  # a broken hygrometer
        {"stat": stat("mnw", "lmb015", 45.19, 9.16), "prod": [
            prod("B12101", (600, 274.15, 1)), prod("B13013", (600, 0.02, 1)),
            prod("B11002", (600, 30.0, 1))]},
        {"stat": stat("dpcn-lombardia", "Stopped", 45.1), "prod": [
            prod("B12101", (9000, 280, 1))]}]
    batch, _ = source.build(seen, [], {}, NOW)
    one, amateur = (t.data for t in batch.snapshot)
    assert (one["name"], one["temp"], one["kmh"], one["from"]) == ("Voghera", 3.0, 72.0, 180)
    assert "humidity" not in one and one["strong"]
    assert amateur["name"] == "Pavia" and amateur["snow"] == 2  # cold enough for it to lie
    [wind] = batch.events  # an amateur anemometer never raises an alarm
    assert wind.title == "Strong wind at Voghera: 72 km/h" and wind.severity == 1
    with pytest.raises(ValueError, match="no fresh station"):
        source.build([], [], {}, NOW)


def test_rain_of_an_hour_and_of_a_day(config, db):
    source = NationalStations(config, db, None)
    ten = [(600 * k, 6.0, 1) for k in range(6)]
    doc = [
        {"stat": stat("dpcn-lombardia", "Storm"), "prod": [
            rain(600, *ten), rain(3600, (0, 99, 1))]},
        {"stat": stat("dpcn-lombardia", "Gaps", 45.01), "prod": [rain(600, *ten[:3])]},
        {"stat": stat("dpcn-piemonte", "Told elsewhere", 44.9, 8.6), "prod": [rain(600, *ten)]},
        {"stat": stat("mnw", "x", 45.02), "prod": [rain(3600, (0, 50.0, 1))]}]
    day = {str(NOW // 3600 - k): 1.0 for k in range(1, 30)}
    code = "dpcn-lombardia-450000-91000"
    batch, hours = source.build([], doc, {code: day}, NOW)
    found = {t.entity: t.data for t in batch.snapshot}
    assert found[code]["mm_1h"] == 36.0 and len(found) == 3  # the intervals of an hour repeat it
    assert [(e.kind, e.severity, e.data["name"]) for e in batch.events] == [
        ("heavy_rain", 1, "Storm")]
    [total] = [s for s in batch.samples if s.series.startswith("rain_24h")]
    assert total.value == 23 + 36 and min(map(int, hours[code])) >= NOW // 3600 - 25


def test_the_first_time_a_whole_day_is_asked(config, db, monkeypatch):
    monkeypatch.setattr("chainhome.collectors.national.time.time", lambda: NOW)
    source, asked = NationalStations(config, db, None), []

    async def get(url, params):
        asked.append(params["q"])
        doc = [] if "B13011" in params["q"] else [
            {"stat": stat("simnpr", "Bobbio", 44.75, 9.38),
             "prod": [prod("B12101", (600, 280, 1))]}]
        return 200, json.dumps({"data": doc}).encode(), {}
    monkeypatch.setattr(source, "get", get)
    asyncio.run(source.collect())
    assert sum("B13011" in q for q in asked) == 4
    asked.clear()
    asyncio.run(source.collect())
    assert sum("B13011" in q for q in asked) == 1


def test_no_station_is_shown_twice(config, db, monkeypatch):
    monkeypatch.setattr("chainhome.web.time.time", lambda: NOW)
    db.store("national_stations", Batch(snapshot=[
        Track("n", NOW - 600, 44.9, 8.6, {"temp": 3, "name": "N"})]), private=False)
    db.store("arpa_stations", Batch(snapshot=[
        Track("same", NOW - 3600, 44.901, 8.601, {"temp": 4, "name": "A"}),
        Track("more", NOW - 3600, 44.901, 8.601, {"temp": 4, "snow": 30, "name": "B"}),
        Track("far", NOW - 3600, 44.95, 8.6, {"temp": 4, "name": "C"})]), private=False)
    [(_, doc)] = ask(config, db, "/api/now/arpa_stations")
    assert sorted(f["properties"]["entity"] for f in doc["features"]) == ["far", "more"]


def test_each_piece_of_data_has_its_own_name():
    """Two with the same name: the second hides the first, and nobody says so."""
    script = (Path(__file__).parents[1] / "src/chainhome/static/feed.js").read_text("utf-8")
    names = re.findall(r"(\w+): \(\) =>", script)
    assert len(names) > 60 and sorted(names) == sorted(set(names))

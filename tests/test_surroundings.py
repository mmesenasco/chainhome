"""Rivers with thresholds, weather in cities and air pollution."""

import asyncio
import json
import math
import time

import numpy as np
import pytest
from test_map import ask

from chainhome.collectors import omirl, weather
from chainhome.collectors.rivers import ArpaRivers, EmiliaRivers, LombardyRivers, levels
from chainhome.db import Batch, Database, Place, Sample

NOW = 1_798_470_000  # 28 December 2026, 15:00 UTC


def gauge(code, value, limits, at=(8.88, 44.92), date="2026-12-28T14:30:00Z"):
    keys = ("pre_alarm_threshold", "warning__threshold", "danger_threshold")
    return {"geometry": {"coordinates": [*at, 100]}, "properties": {
        "code": code, "name": "GUAZZORA SCRIVIA", "river": "SCRIVIA", "last_value": value,
        "last_value_date": date} | dict(zip(keys, limits, strict=True))}


def test_missing_thresholds():
    assert levels([9999, 100, 140], 0.01) == [None, 1.0, 1.4]
    assert levels([0, 0, 0]) == []


def test_arpa_rivers_are_in_metres_with_thresholds(config, db):
    batch = ArpaRivers(config, db, None).build({"features": [
        gauge("A", 812, (720, 800, 910)), gauge("B", 9999, (1, 2, 3)),
        gauge("C", 10, (1, 2, 3), at=(20, 50)),  # far away
        gauge("D", 10, (1, 2, 3), date="2026-12-27T14:30:00Z"),  # old
    ]}, NOW)
    [sample], [place] = batch.samples, batch.places
    assert (sample.series, sample.value) == ("level_m/A", 8.12)
    assert place.name == "Guazzora Scrivia"
    assert place.data == {"river": "Scrivia", "thresholds": [7.2, 8.0, 9.1]}
    assert batch.note == "1 gauges, 1 over a threshold"


def test_emilia_rivers(config, db):
    def row(i, value, limits):
        return {"idstazione": i, "nomestaz": i, "lat": 4500000, "lon": 890000, "value": value,
                "soglia1": limits[0], "soglia2": limits[1], "soglia3": limits[2]}
    batch = EmiliaRivers(config, db, None).build(
        [{"time": 1}, row("a", 1.234, (0, 2, 3)), row("b", None, (1, 2, 3)),
         row("dam", 312.5, (0, 0, 0))], NOW)
    assert [(s.series, s.value) for s in batch.samples] == [("level_m/a", 1.23)]
    assert batch.places[0].data["thresholds"] == [None, 2.0, 3.0]


VOGHERA = {"name": "Voghera v. Cambiaso", "lat": 44.990, "lon": 9.018,
           "usual": {"since": "2026-06-02", "low": 0.9, "mean": 1.1, "high": 3.0}}


def hub(name, lat, lon, *values, net="dpcn-lombardia"):
    return {"stat": {"lat": lat, "lon": lon, "net": net, "details": [
        {"var": "B01019", "val": name}]}, "prod": [{"var": "B13215", "trange": "254,0,0", "val": [
            {"ref": f"2026-07-01T12:{m:02}:00", "val": v, "rel": r} for m, v, r in values]}]}


def test_lombardy_now_keeps_the_number_of_each_gauge(config, db):
    known = {"8192": VOGHERA | {"last": [NOW, 0.5]},
             "7": {"name": "Mezzana Bigli Passerella", "lat": 45.06, "lon": 8.88,
                   "last": [NOW - 20000, 0.2]}}
    batch = LombardyRivers(config, db, None).build(known, [
        hub("Voghera v. Camb", 44.9901, 9.0179, (0, 1.1, 1), (10, 1.15, 1), (20, 1.2, 1),
            (30, 9, 0)),
        hub("New one", 45.2, 9.3, (20, -2.0, 1))])
    found = {p.series: (p.name, p.data["river"], "usual" in p.data) for p in batch.places}
    assert found == {"level_m/8192": ("Voghera v. Cambiaso", "Staffora", True),
                     "level_m/mh452000-93000": ("New one", "", False),
                     "level_m/7": ("Mezzana Bigli Passerella", "Agogna", False)}
    values = [s.value for s in batch.samples if s.series == "level_m/8192"]
    assert sorted(values) == [1.1, 1.2]  # the last one, and one each half hour
    assert batch.note == "3 gauges, 2 of them now"


def test_lombardy_months_and_solar_time(config, db):
    source, asked = LombardyRivers(config, db, None), []

    async def get(url, params=None):
        asked.append(params)
        if params is None:
            rows = [{"idsensore": "1", "nomestazione": "A", "lat": "45", "lng": "9"}]
        elif "$group" in params:
            rows = [{"idsensore": "1", "since": "2026-06-02T00:10:00.000", "low": "-90",
                     "mean": "110.4", "high": "300", "many": "30000"}]
        else:
            rows = [{"idsensore": "1", "data": "2026-07-01T13:20:00.000", "valore": "114"},
                    {"idsensore": "1", "data": "2026-07-01T13:10:00.000", "valore": "90"}]
        return 200, json.dumps(rows).encode(), {}
    source.get = get
    one = asyncio.run(source.region(NOW))["1"]
    assert one["usual"] == {"since": "2026-06-02", "low": -0.9, "mean": 1.1, "high": 3.0}
    assert one["last"][1] == 1.14 and time.gmtime(one["last"][0])[3:5] == (12, 20)
    asyncio.run(source.region(NOW + 60))
    assert len(asked) == 3  # again in an hour
    asyncio.run(source.region(NOW + 4000))
    assert len(asked) == 4  # the months only once a day


def test_no_gauge_is_an_error(config, db):
    with pytest.raises(ValueError, match="no fresh gauge"):
        ArpaRivers(config, db, None).build({"features": []}, NOW)


def test_omirl_threshold_names():
    doc = {"horizontalLines": [{"name": "Soglia Arancione", "value": 1.6},
                               {"name": "Soglia Rossa", "value": 2.7}, {"name": "x", "value": 9}]}
    assert omirl.read_thresholds(doc) == [None, 1.6, 2.7]
    assert omirl.read_thresholds({"horizontalLines": None}) == []


def test_the_same_gauge_from_two_regions_appears_once(config, db):
    now = int(time.time())
    for source, limits in (("emilia_rivers", []), ("arpa_rivers", [None, 1.0, 1.4])):
        db.store(source, Batch(samples=[Sample("level_m/1", now, 1.2)], places=[
            Place("level_m/1", source, 45.0, 8.9, {"river": "Po", "thresholds": limits})]),
            private=False)
    [(_, doc)] = ask(config, db, "/api/stations")
    [station] = [f["properties"] for f in doc["features"]]
    assert station["name"] == "arpa_rivers"
    assert (station["over"], station["thresholds"]) == (2, [None, 1.0, 1.4])


def test_old_databases_gain_the_new_column(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.execute("CREATE TABLE places (source TEXT, series TEXT, name TEXT, lat REAL, lon REAL, "
                "PRIMARY KEY (source, series)) WITHOUT ROWID")
    old.execute("INSERT INTO places VALUES ('omirl', 'level_m/A', 'Isola', 44.6, 8.9)")
    old.commit()
    old.close()
    db = Database(path)
    assert db.rows("SELECT data FROM places")[0]["data"] == "{}"
    db.store("omirl", Batch(places=[Place("level_m/A", "Isola", 44.6, 8.9, {"river": "S"})]),
             private=False)
    db.conn.close()
    assert Database(path).rows("SELECT data FROM places")[0]["data"] == '{"river": "S"}'


def test_a_source_can_keep_its_series_for_less_time(db):
    old = NOW - 100 * 86400
    for source in ("arpa_rivers", "noaa"):
        db.store(source, Batch(samples=[Sample("x", old, 1)]), private=False)
    db.prune(730, 180, now=NOW, sample_days={"arpa_rivers": 90})
    assert [r["source"] for r in db.rows("SELECT source FROM samples")] == ["noaa"]


def test_cities_are_near_and_few():
    cities = weather.around(44.9, 8.87)
    assert cities[0][0] == "Tortona"
    assert len(cities) <= weather.MOST
    assert {"Milano", "Genova", "Nice"} <= {c[0] for c in cities}
    assert "London" not in {c[0] for c in cities}


def current(**over):
    return {"current": {
        "time": "2026-12-28T14:45", "temperature_2m": 3.1, "relative_humidity_2m": 90,
        "precipitation": 0.4, "weather_code": 61, "pressure_msl": 1009.0, "wind_speed_10m": 5.0,
        "wind_direction_10m": 200, "wind_gusts_10m": 12.0} | over}


def airport(**over):
    return {"name": "Milan/Linate Arpt, LM, IT", "lat": 45.45, "lon": 9.28, "temp": 5,
            "altim": 1012, "wspd": 10, "wdir": "VRB", "obsTime": NOW - 600} | over


CITIES = [("Milano", 45.46, 9.19), ("Tortona", 44.9, 8.87)]


def test_an_airport_nearby_replaces_the_model(config, db):
    batch = weather.Weather(config, db, None).build(
        CITIES, [current(), current()], [airport()], NOW)
    milan, tortona = (t.data for t in batch.snapshot)
    assert (milan["temp"], milan["wind"], milan["station"]) == (5, 19, "Milan/Linate Arpt")
    assert "wind_from" not in milan  # variable wind has no direction
    assert milan["rain"] == 0.4
    assert tortona["temp"] == 3.1
    assert "station" not in tortona


def test_weather_works_with_half_of_the_data(config, db):
    source = weather.Weather(config, db, None)
    [milan] = source.build(CITIES, None, [airport()], NOW).snapshot
    assert milan.entity == "Milano"
    assert len(source.build(CITIES, [current(), current()], [], NOW).snapshot) == 2
    with pytest.raises(ValueError, match="no weather"):
        source.build(CITIES, None, [airport(obsTime=NOW - 9000)], NOW)


def test_air_pictures_and_values(config, db):
    source = weather.Air(config, db, None)
    lats, lons = source.axes()
    docs = [{"current": {"time": "2026-12-28T15:00"} | dict.fromkeys(weather.SUBSTANCES, lat)}
            for lat in lats for _ in lons]
    batch, state = source.build(docs)
    assert len(batch.samples) == 4
    # A plane is interpolated exactly: the value at home is its latitude.
    assert batch.samples[0].value == pytest.approx(config.lat, abs=0.06)
    db.set_state("air", json.dumps(state))
    replies = ask(config, db, "/api/air", collectors=[source])
    doc = replies[0][1]
    assert doc["substances"]["pm10"]["home"] == batch.samples[0].value
    assert doc["corners"][0] == pytest.approx([lons[0], lats[-1]], abs=1e-3)
    with pytest.raises(ValueError, match="points instead of"):
        source.build(docs[:-1])


def test_interpolation_stops_at_the_edge():
    grid = np.array([[0, 2], [4, 6]], np.float32)
    out = weather.interpolate(grid, np.array([0.5, 1.2]), np.array([0.5, 0.5]))
    assert out[0] == 3
    assert math.isnan(out[1])

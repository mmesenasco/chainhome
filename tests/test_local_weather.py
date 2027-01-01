import asyncio
from dataclasses import replace

import pytest

from chainhome.collectors.local_weather import DAILY, HOURLY, HomeStation, Thermometers, Week

NOW = 1798560000


def test_the_week(config, db):
    hours = [NOW - 7200 + i * 3600 for i in range(168)]
    days = [NOW - 3600 * 17 + i * 86400 for i in range(7)]
    doc = {"hourly": {"time": hours} | {f: [5.0] * 167 + [None] for f in HOURLY.values()},
           "daily": {"time": days} | {f: [3.0] * 7 for f in DAILY.values()}}
    doc["hourly"]["snowfall"] = [None] * 168
    doc["daily"]["temperature_2m_max"] = [1, 2, 3, 4, 5, 6, None]
    batch = Week(config, db, None).build(doc, NOW)
    data = batch.snapshot[0].data
    assert data["hours"][0]["ts"] == NOW and len(data["hours"]) == 49
    assert "snow" not in data["hours"][0] and len(data["days"]) == 6
    assert {(s.series, s.value) for s in batch.samples if s.series.startswith("max")} == {
        ("max/1", 2), ("max/2", 3), ("max/3", 4)}
    with pytest.raises(ValueError, match="empty"):
        Week(config, db, None).build({"hourly": {"time": []}, "daily": {"time": []}}, NOW)


def station(code, value, lat=44.6, when="2026-12-29T16:00:00"):
    return {"alt": 400, "lat": lat, "lon": 8.95, "name": code, "refDate": when,
            "shortCode": code, "value": value}


def test_thermometers(config, db):
    batch = Thermometers(config, db, None).build({
        "Termo": [station("BUSAL", 1.26), station("FAR", 9, lat=42.5), station("BAD", -99),
                  station("OLD", 3, when="2026-12-28T16:00:00")],
        "Igro": [station("BUSAL", 92)], "Neve": [station("CAPAN", 34)]}, NOW)
    seen = {t.entity: t.data for t in batch.snapshot}
    assert set(seen) == {"BUSAL", "CAPAN"}
    assert seen["BUSAL"]["temp"] == 1.3 and seen["BUSAL"]["humidity"] == 92
    assert seen["CAPAN"]["snow"] == 34 and "1 with snow" in batch.note
    with pytest.raises(ValueError, match="no fresh"):
        Thermometers(config, db, None).build({"Termo": []}, NOW)


def reading(**metric):
    return {"observations": [{
        "stationID": "IXXXX1", "neighborhood": "Somewhere", "lat": 44.1, "lon": 8.1,
        "epoch": NOW - 60, "humidity": 91.0, "winddir": 200, "uv": 0.0, "solarRadiation": None,
        "metric": {"temp": 3.44, "dewpt": 2.0, "windSpeed": 1.0, "windGust": None,
                   "pressure": 1021.3, "precipRate": 0.0, "precipTotal": 0.0} | metric}]}


def test_the_station_of_the_house_tells_neither_name_nor_place(config, db):
    batch = HomeStation(config, db, None).build(reading(), NOW)
    [seen] = batch.snapshot
    assert seen.data["temp"] == 3.4 and seen.data["humidity"] == 91 and "gust" not in seen.data
    assert (seen.lat, seen.lon) == (config.lat, config.lon)
    assert "IXXXX1" not in str(batch) and "Somewhere" not in str(batch)
    assert {s.series for s in batch.samples} >= {"temp", "pressure", "today"}
    assert "temp" not in HomeStation(config, db, None).build(
        reading(temp=-99.0), NOW).snapshot[0].data


@pytest.mark.parametrize(("status", "said"), [
    (401, "refuses the key"), (204, "sent nothing"), (500, "answers 500")])
def test_the_station_says_what_is_wrong(config, db, status, said):
    own = replace(config, wunderground_key="secret", wunderground_station="IXXXX1")
    assert HomeStation(own, db, None).enabled() and not HomeStation(config, db, None).enabled()

    class Answer:
        def get(self, *_, **__):
            return self

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def read(self):
            return b""
    Answer.status = status
    with pytest.raises(RuntimeError, match=said) as caught:
        asyncio.run(HomeStation(own, db, Answer()).collect())
    assert "secret" not in str(caught.value)

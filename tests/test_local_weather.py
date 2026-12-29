import pytest

from chainhome.collectors.local_weather import DAILY, HOURLY, Thermometers, Week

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
        "Termo": [station("BUSAL", 1.26), station("FAR", 9, lat=43.8), station("BAD", -99),
                  station("OLD", 3, when="2026-12-28T16:00:00")],
        "Igro": [station("BUSAL", 92)], "Neve": [station("CAPAN", 34)]}, NOW)
    seen = {t.entity: t.data for t in batch.snapshot}
    assert set(seen) == {"BUSAL", "CAPAN"}
    assert seen["BUSAL"]["temp"] == 1.3 and seen["BUSAL"]["humidity"] == 92
    assert seen["CAPAN"]["snow"] == 34 and "1 with snow" in batch.note
    with pytest.raises(ValueError, match="no fresh"):
        Thermometers(config, db, None).build({"Termo": []}, NOW)

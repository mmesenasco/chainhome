import asyncio
import io
import json
import tarfile
from datetime import UTC, date, datetime, timedelta

from chainhome import records
from chainhome.collectors.archive import PER_RUN, ArpaArchive, noon
from chainhome.collectors.charging import price, read
from chainhome.collectors.ingv import Ingv
from chainhome.collectors.piedmont import AirPiedmont, stamp
from chainhome.collectors.pollen import STEPS, Pollen
from chainhome.db import Batch, Place, Sample


def test_a_price_is_read_only_when_it_is_one():
    assert [price(x) for x in ("0,40 €/kWh", "0.45", "0,50€/KWh", "€0.30/kWh")] == [
        0.4, 0.45, 0.5, 0.3]
    for text in ("15€ for 3months", "free", "€0,04/min", "0,45 €/kWh; altre tariffe", "", "45"):
        assert price(text) is None, text


def test_the_export_is_read_without_being_unpacked(tmp_path, config):
    def place(number, **over):
        return {"ID": number, "DataProviderID": 1, "OperatorID": 80, "StatusTypeID": 50,
                "UsageCost": "0,40 €/kWh", "DateCreated": "2021-10-27T00:00:00Z",
                "AddressInfo": {"Title": "Square", "Latitude": config.lat,
                                "Longitude": config.lon},
                "Connections": [{"ConnectionTypeID": 33, "PowerKW": 50, "Quantity": 1},
                                {"ConnectionTypeID": 25, "PowerKW": 22}]} | over

    files = {"x/data/IT/1.json": place(1), "x/data/IT/2.json": place(2, StatusTypeID=200),
             "x/data/IT/3.json": place(3, DataProviderID=26), "x/data/FR/4.json": place(4),
             "x/data/referencedata.json": {"Operators": [{"ID": 80, "Title": "EnelX"}]}}
    path = tmp_path / "o.tgz"
    with tarfile.open(path, "w:gz") as out:
        for name, doc in files.items():
            info = tarfile.TarInfo(name)
            body = json.dumps(doc).encode()
            info.size = len(body)
            out.addfile(info, io.BytesIO(body))
    [one] = read(path, config.lat, config.lon)
    assert one.entity == "1" and one.data["operator"] == "EnelX" and one.data["kw"] == 50
    assert one.data["plugs"] == [["CCS", 50, 1], ["Type 2", 22, 1]] and one.data["euro"] == 0.4


def test_the_archive_is_read_a_piece_at_a_time_and_goes_on(config, db, monkeypatch):
    monkeypatch.setattr("chainhome.collectors.archive.PAUSE", 0)
    asked = []

    class Fake(ArpaArchive):
        async def ask(self, what, **q):
            if what.startswith("stazione"):
                kind = "meteo" if "meteo" in what else "idro"
                return {"results": [{
                    "latitudine_n_wgs84_d": config.lat, "longitudine_e_wgs84_d": config.lon,
                    "denominazione": "SERRAVALLE", "data_fine": None,
                    f"fk_id_punto_misura_{kind}": f"https://x/punti/PIE-{kind}/?format=json"}]}
            asked.append(q)
            row = {"data": "2020-01-01", "ptot": 1.5, "tmax": 9, "portatamedia": 3.0}
            return {"results": [row], "next": "more" if q["page"] < 50 else None}

    source = Fake(config, db, None)
    first = asyncio.run(source.collect())
    assert len(asked) == PER_RUN and "1 still to read" in first.note and first.data_ts is None
    assert {s.series for s in first.samples} >= {"rain/PIE-meteo", "tmax/PIE-meteo"}
    second = asyncio.run(source.collect())
    assert "all the past is here" in second.note
    assert asked[-1]["page"] == 1 and "data_min" in asked[-1]  # then only the last days


def test_an_archive_is_never_deleted(db):
    for source in ("arpa_archive", "weather"):
        db.store(source, Batch(samples=[Sample("x", 1000, 1)]), private=False)
    db.prune(730, 180, keep=["arpa_archive"])
    assert [r["source"] for r in db.rows("SELECT source FROM samples")] == ["arpa_archive"]


def test_past_earthquakes_are_asked_once(config, db):
    head = "#EventID|Time|Latitude|Longitude|Depth/Km|Author|Catalog|Contributor|ContributorID|" \
           "MagType|Magnitude|MagAuthor|EventLocationName|EventType\n"
    asked = []

    class Fake(Ingv):
        async def get(self, url, params=None, **_):
            asked.append(params["starttime"])
            if params["starttime"] != "1985-01-01":
                return 204, b"", {}
            return 200, (head + "7|2003-04-11T09:26:57|44.8|8.9|10|A|||| ML|4.8|--|Here|earthquake"
                         ).encode(), {}

    source = Fake(config, db, None)
    batch = asyncio.run(source.collect())
    assert [e.uid for e in batch.events] == ["7"] and batch.data_ts is None
    db.store("ingv", batch, private=False)
    assert not asyncio.run(source.collect()).events and asked.count("1985-01-01") == 1
    assert records.quakes(db, config)["strongest"]["magnitude"] == 4.8


def test_a_day_of_piedmont():
    def row(code, value, hour, state="P"):
        return {"data": "28/12/2026", "ora": hour, "id_parametro": code, "valore": value,
                "id_stazione": "11-006174-800", "stato": state}

    rows = [row("04", 10 + h, f"{h:02}:00") for h in range(1, 24)]
    rows += [row("PM10_B", 32, "23:59", "V"), row("HF", 5, "01:00"), row("04", 900, "x", "E")]
    found = AirPiedmont.days(rows)
    day = date(2026, 12, 28)
    assert found == {("006174.800", "no2", day): 22, ("006174.800", "pm10", day): 32}


def test_an_instrument_that_was_not_there_does_not_stop_the_rest(config, db):
    import aiohttp

    class Fake(AirPiedmont):
        async def values(self, stations, first, last):
            if any("HF" in s["codes"] for s in stations.values()):
                raise aiohttp.ClientResponseError(None, (), status=500)
            return {(k, c, first): 1.0 for k, s in stations.items() for c in s["codes"]}

    day = date(2025, 1, 1)
    found = asyncio.run(Fake(config, db, None).pieces(
        {"a": {"codes": ["04"]}, "b": {"codes": ["HF", "HCL"]}}, day, day))
    assert set(found) == {("a", "04", day), ("b", "HCL", day)}


def test_acid_beside_the_chemical_site_is_told(config, db):
    today = date(2026, 12, 29)
    source = AirPiedmont(config, db, None)
    db.store("air_piedmont", Batch(samples=[
        Sample("hf/a", stamp(today - timedelta(days=k)), 0.5) for k in range(2, 90)]),
        private=False)
    where = {"a": {"name": "Spinetta", "lat": 44.9, "lon": 8.7}}
    batch = source.build(where, {("a", "hf", today - timedelta(days=1)): 6.0,
                                 ("a", "hf", today): 9.0}, today)  # today is not over
    [event] = batch.events
    assert event.title == "Hydrogen fluoride at Spinetta: 6 µg/m³, seldom above 0"
    assert batch.snapshot[0].data["day"] and batch.snapshot[0].data["peaks"] == ["hf"]


def test_the_month_against_the_years_before(db):
    now = noon("2026-12-29") + 3600
    start = date(2010, 1, 1)
    rows = [Sample("rain/a", noon(str(start + timedelta(days=k))), 2.0)
            for k in range((date(2026, 12, 28) - start).days + 1)]
    rows[-1] = Sample("rain/a", rows[-1].ts, 60.0)
    db.store("arpa_archive", Batch(samples=rows, places=[Place("rain/a", "Hill", 44.9, 8.9,
                                                              {"km": 3})]), private=False)
    found = records.rain(db, now)
    assert found["month"] == 27 * 2 + 60 and found["usual"] == 56 and found["years"] == 16
    assert found["most"] == {"mm": 60.0, "day": "2026-12-28"} and found["dry"] == 0


def test_holidays():
    assert records.easter(2027) == date(2027, 3, 28) and records.easter(2025) == date(2025, 4, 20)
    assert records.holiday(date(2027, 3, 29)) and records.holiday(date(2026, 10, 4))
    assert not records.holiday(date(2025, 10, 4)) and not records.holiday(date(2026, 12, 29))


def test_pollen_ahead(config, db):
    now = int(datetime(2026, 5, 10, 12, tzinfo=UTC).timestamp())
    hourly = {"time": [now - 3600, now + 3600, now + 90000]} | {
        f"{k}_pollen": [0, 0, 0] for k in STEPS} | {"grass_pollen": [5, 39.2, 80]}
    batch = Pollen(config, db, None).build(hourly, now)
    assert batch.snapshot[0].data == {"plants": {"grass": {"grains": 39.2, "level": 3}}}

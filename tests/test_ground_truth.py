"""Power cuts, the seismograph, rain fallen and to come, flood zones, warnings and disasters."""

import asyncio
import io
import json
import struct
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer
from conftest import FIXTURES
from PIL import Image

from chainhome.collectors import forecast
from chainhome.collectors.alerts import Emergencies, MeteoAlarm
from chainhome.collectors.exposed import FloodZones
from chainhome.collectors.forecast import RainForecast, Wind, header
from chainhome.collectors.outages import PowerCuts, clock, town_name
from chainhome.collectors.rainfall import ArpaRain, over
from chainhome.collectors.seismograph import Seismograph, records
from chainhome.config import Config
from chainhome.web import build_app

NOW = 1798550000  # 29 December 2026, 13:13 UTC


def cut(town, customers, cause="Guasto", lat=44.71, lon=8.86, back="Intervento in corso"):
    return {"comune": town, "causa_disalimentazione": cause, "num_cli_disalim": customers,
            "descrizione_territoriale": "SAN CRISTOFORO", "provincia": "Alessandria",
            "data_interruzione": "29/12/2026 12:02", "data_prev_ripristino": back,
            "dataultimoaggiornamento": "29/12/2026 13:31", "latitudine": lat, "longitudine": lon}


def test_power_cuts_are_added_up_by_town(config, db):
    batch = PowerCuts(config, db, None).build([
        cut(1, 39, lat=44.71234), cut(1, 21, back="29/12/2026 16:00"),
        cut(1, 5, "Lavoro Programmato"), cut(2, 900, lat=41, lon=14)], NOW)
    first = batch.snapshot[0]
    assert first.data["customers"] == 60 and first.data["fault"]
    assert first.data["until"] is None  # one of the two repairs has no time yet
    assert (first.lat, first.lon) == (44.71, 8.86)  # never the house of a single customer
    assert [e.title for e in batch.events] == ["Power cut at San Cristoforo: 60 customers"]
    assert {s.series: s.value for s in batch.samples} == {
        "fault/italy": 960, "fault/near": 60, "works/italy": 5, "works/near": 5,
        "fault/home": 60, "fault/nw": 60}
    assert batch.data_ts == clock("29/12/2026 13:31") == NOW - 2540
    with pytest.raises(ValueError, match="empty"):  # a dead map is not a quiet day
        PowerCuts(config, db, None).build([], NOW)


def test_names_that_arrive_broken_are_mended():
    for said, lat, lon, name in (
            ("RICC\ufffd DEL GOLFO DI SPEZIA", 44.15, 9.76, "Riccò del Golfo di Spezia"),
            ("CITT\ufffd DELLA PIEVE", 42.95, 12.0, "Città della Pieve"),
            ("CITTA'DI CASTELLO", 43.46, 12.24, "Città di Castello"),
            ("RONCOLEVA'", 45.3, 10.9, "Roncolevà"), ("TORTONA", 44.9, 8.86, "Tortona"),
            ("LA SPEZIA OCCIDENTALE", 44.1, 9.8, "La Spezia Occidentale")):
        assert town_name(said, lat, lon) == name


def test_each_cut_keeps_how_it_went(config, db):
    source = PowerCuts(config, db, None)

    def read(at, customers):
        rows = [cut(1, customers) | {"dataultimoaggiornamento": f"29/12/2026 {at}"}]
        batch = source.build(rows, NOW)
        db.store("power_cuts", batch, private=False)
        return [n for _, n in batch.snapshot[0].data["trend"]]

    assert read("12:31", 596) == [596] and read("13:01", 300) == [596, 300]
    assert read("13:01", 300) == [596, 300]  # the same reading twice counts once
    assert read("13:31", 45) == [596, 300, 45]
    kept = db.rows("SELECT value FROM samples WHERE series='fault/home' ORDER BY ts")
    assert [r["value"] for r in kept] == [596, 300, 45]


def test_the_seismograph_feels_a_real_quake(config, db):
    """Montalto Pavese, 3 October 2025, magnitude 3.3, at 18:57:00."""
    blob = (FIXTURES / "montalto.mseed").read_bytes()
    [(begin, rate, values)] = records(blob)
    assert rate == 100 and len(values) > 29_000
    place = {"lat": 44.867, "lon": 8.914, "gain": 1474290000.0}
    station = Seismograph(config, db, None)
    batch = station.build(blob, place)
    [event] = batch.events
    assert datetime.fromtimestamp(event.ts, UTC).strftime("%H:%M:%S") == "18:57:07"
    assert event.severity == 0 and event.data["times_noise"] > 100  # felt by few, seen by all
    db.store("seismograph", batch, private=False)
    assert station.build(blob, place).events[0].uid == event.uid  # read twice, told once
    calm = blob[:len(blob) // 2 // 512 * 512]
    assert not Seismograph(config, db, None).build(calm, place).events
    broken = bytearray(blob)
    broken[200] ^= 0x55
    with pytest.raises(ValueError, match="broken"):
        records(bytes(broken))


def test_the_station_is_checked(monkeypatch, config):
    monkeypatch.setenv("CHAINHOME_SEISMIC_STATION", "gu.pcp")
    assert Config.from_env().seismic_station == "GU.PCP"
    monkeypatch.setenv("CHAINHOME_SEISMIC_STATION", "SARZ")
    with pytest.raises(ValueError, match="IV.SARZ"):
        Config.from_env()


def gauge(code, last="2026-12-29T11:50:00+00:00", rain=(1, 2, 3, 4), **more):
    p = {"code": code, "name": "GAVI", "basin": "TANARO", "last_date": last,
         "day_0": "2026-12-29T00:00:00", "max_h24_1h": 5.0, "threshold_h24_1h_cod2": 40.0,
         "threshold_h24_1h_cod3": 60.0, "threshold_h24_1h_cod4": 9999.0}
    p |= {f"rain_h24_p{i}": v for i, v in zip((1, 3, 5, 7), rain, strict=True)}
    return {"geometry": {"coordinates": [8.8, 44.7, 200]}, "properties": p | more}


def test_rain_against_its_thresholds(config, db):
    doc = {"features": [
        gauge("a"), gauge("b", max_h24_1h=61.0), gauge("old", last="2026-12-28T11:50:00+00:00"),
        # A gauge out of order writes 9999 everywhere: once a red alert, had nobody looked.
        gauge("broken", rain=(9999.0,) * 4, max_h24_1h=9999.0)]}
    batch = ArpaRain(config, db, None).build(doc, NOW)
    assert [(s.series, s.value) for s in batch.samples] == [
        ("rain_24h_mm/a", 10), ("rain_24h_mm/b", 10)]
    assert [(e.severity, e.data["span"]) for e in batch.events] == [(2, "1h")]
    assert over(doc["features"][3]["properties"]) == (0, None)


TODAY = datetime.now(UTC)  # the wind of days ago is no longer served


def grib(run, hour, values, low=0.0):
    """One small message in the form of the ItaliaMeteo files."""
    rows, cols = values.shape
    valid = datetime(TODAY.year, TODAY.month, TODAY.day, run, tzinfo=UTC) + timedelta(hours=hour)
    s1 = struct.pack(">IB7sH5B2x", 21, 1, bytes(7), TODAY.year, TODAY.month,
                     TODAY.day, run, 0, 0)
    s3 = bytearray(72)
    s3[:5] = struct.pack(">IB", 72, 3)
    s3[30:38] = struct.pack(">II", cols, rows)
    s3[46:54] = struct.pack(">II", 44_000_000, 8_000_000)
    s3[63:71] = struct.pack(">II", 25_000, 20_000)
    s3[71] = 0x40
    s4 = bytearray(58)
    s4[:5] = struct.pack(">IB", 58, 4)
    s4[7:9] = struct.pack(">H", 8)
    s4[34:41] = struct.pack(">H5B", valid.year, valid.month, valid.day, valid.hour, 0, 0)
    flat = not values.any()
    # Steps of 1/16: the binary scale is -4, with the sign in the first bit.
    s5 = struct.pack(">IBIHfHHBB", 21, 5, rows * cols, 0, low, 0x8004, 0, 0 if flat else 16, 0)
    s6 = struct.pack(">IBB", 6, 6, 255)
    data = b"" if flat else (values * 16).astype(">u2").tobytes()
    s7 = struct.pack(">IB", 5 + len(data), 7) + data
    body = s1 + bytes(s3) + bytes(s4) + s5 + s6 + s7 + b"7777"
    return b"GRIB" + bytes(2) + b"\x00\x02" + struct.pack(">Q", 16 + len(body)) + body


def test_only_the_rows_around_home_are_downloaded(config, db, monkeypatch):
    monkeypatch.setattr(forecast, "LATE", 10 ** 6)  # the run of the test is that of midnight
    fields = [np.zeros((60, 60))] + [np.full((60, 60), float(h)) for h in range(1, 25)]
    fields[3][45, 34] += 8  # a shower in one cell near home, in the third hour only
    for f in fields[4:]:
        f[45, 34] += 8
    blob = b"".join(grib(0, h, f) for h, f in enumerate(fields))
    assert header(blob)["valid"] == header(blob)["run"]
    asked = []

    class Fake(RainForecast):
        async def get(self, url, headers=None, **_):
            if url.endswith("RUC/"):
                return 200, f'<a href="/nwp/ICON_2I_RUC/{TODAY:%Y%m%d}00/">'.encode(), {}
            first, last = (int(x) for x in headers["Range"][6:].split("-"))
            asked.append(last - first + 1)
            return 206, blob[first:last + 1], {}

        def boxes(self):
            return {"home": super().boxes()["home"]}

    batch = asyncio.run(Fake(config, db, None).collect())
    hours = batch.snapshot[0].data["hours"]
    assert len(hours) == 24 and [h["mm"] for h in hours[:2]] == [1.0, 1.0]
    assert hours[2]["most"] == 9.0 and 1 < hours[2]["mm"] < 2  # the sums become hourly amounts
    assert hours[3]["most"] == 1.0
    assert sum(asked) < 2 * len(blob) / 4
    assert asyncio.run(Fake(config, db, None).collect()).note.startswith("still")


def test_when_the_model_stops_another_one_stands_in(config, db):
    now = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    main = {"run": f"{now - timedelta(hours=12):%Y%m%d%H}"}
    asked = []

    class Fake(RainForecast):
        async def get(self, url, headers=None, params=None, **_):
            if url.endswith("RUC/"):
                return 200, f'<a href="{now - timedelta(hours=20):%Y%m%d%H}/">'.encode(), {}
            if url.endswith("LEVELS/"):
                return 200, f'<a href="{main["run"]}/">'.encode(), {}
            asked.append(params)
            return 200, json.dumps({"properties": {"timeseries": [
                {"time": f"{now + timedelta(hours=h):%Y-%m-%dT%H:%M:%SZ}", "data": {
                    "next_1_hours": {"details": {"precipitation_amount": max(h, 0) / 10}}}}
                for h in range(-3, 40)]}}).encode(), {}

    rain = Fake(config, db, None)
    model, run = asyncio.run(rain.choose(now.timestamp()))
    assert model is forecast.SECOND and run == main["run"]
    assert forecast.mark(model, run, 0) != forecast.mark(model, run, 4 * 3600)
    main["run"] = f"{now - timedelta(hours=40):%Y%m%d%H}"  # both have stopped
    batch = asyncio.run(rain.collect())
    home = batch.snapshot[0]
    assert home.data["model"] == "norway" and len(home.data["hours"]) == 24
    assert [h["mm"] for h in home.data["hours"][:4]] == [0.0, 0.0, 0.1, 0.2]
    assert "gust" not in home.data["hours"][0] and "MET Norway" in batch.note
    assert all(len(p["lat"].split(".")[1]) == 2 for p in asked)  # never the exact place of home
    assert asyncio.run(rain.collect()).note == "still MET Norway"


def test_wind_is_joined_and_told_for_home(config, db, monkeypatch):
    monkeypatch.setattr(forecast, "LATE", 10 ** 6)
    calm = np.zeros((61, 62))
    east, north = calm + 10, calm + 0.0625  # the smallest step of the test files
    blobs = {name: b"".join(grib(0, h, f) for h in range(13))
             for name, f in (("U_10M", east), ("V_10M", north))}

    class Fake(Wind):
        async def get(self, url, headers=None, **_):
            if url.endswith("RUC/"):
                return 200, f'<a href="/nwp/ICON_2I_RUC/{TODAY:%Y%m%d}00/">'.encode(), {}
            first, last = (int(x) for x in headers["Range"][6:].split("-"))
            return 206, blobs[url.split("/")[-2]][first:last + 1], {}

    old = config.data_dir / "wind"
    old.mkdir()
    (old / "1700000000.bin").write_bytes(b"x")
    wind = Fake(config, db, None)
    batch = asyncio.run(wind.collect())
    [home] = batch.snapshot
    assert len(home.data["hours"]) == 13 and home.data["hours"][0]["kmh"] == 36
    assert home.data["hours"][0]["from"] == 270  # it blows eastward: a west wind
    assert asyncio.run(wind.collect()).note.startswith("still")
    app = build_app(config, db, [wind])

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            doc = await (await client.get("/api/wind")).json()
            answer = await client.get(doc["hours"][0]["url"])
            missing = await client.get("/api/wind/1700000000.bin")
            return doc, await answer.read(), missing.status

    doc, blob, missing = asyncio.run(scenario())
    assert (doc["rows"], doc["cols"], doc["south"], doc["west"]) == (20, 20, 44.02, 8.025)
    cells = np.frombuffer(blob, np.int8).reshape(2, 20, 20)
    assert (cells[0] == 33).all() and (cells[1] == 0).all() and missing == 404


def test_flood_zones_stay_a_secret_about_home(config, db):
    picture = np.zeros((2048, 2048, 4), np.uint8)
    picture[:, 900:1100] = (0, 112, 255, 255)
    picture[:, 1000:1040] = (0, 38, 115, 255)
    out, seen = io.BytesIO(), {}
    Image.fromarray(picture).save(out, "PNG")

    class Fake(FloodZones):
        async def get(self, url, params=None, **_):
            seen.update(params)
            return 200, out.getvalue(), {"Content-Type": "image/png"}

    zones = Fake(config, db, None)
    db.store("flood_zones", asyncio.run(zones.collect()), private=False)
    west, _, east, _ = (float(x) for x in seen["bbox"].split(","))
    assert (west + east) / 2 == pytest.approx(8.9 * 111319.49, abs=2)  # rounded, not home
    app = build_app(config, db, [zones])

    async def scenario():
        async with TestClient(TestServer(app)) as client:
            doc = await (await client.get("/api/flood")).json()
            answer = await client.get(doc["url"])
            return doc, answer.status, await answer.read()

    doc, status, blob = asyncio.run(scenario())
    assert doc["active"] and doc["home"] == 2 and status == 200  # possible, not frequent
    drawn = np.asarray(Image.open(io.BytesIO(blob)))
    assert drawn[5, 1020] == 3 and drawn[5, 950] == 2 and drawn[5, 10] == 0


def warning(area, level, kind="1; Wind", hours=5, language="en-GB"):
    at = datetime.fromtimestamp(NOW, UTC).isoformat()
    end = datetime.fromtimestamp(NOW + hours * 3600, UTC).isoformat()
    return {"alert": {"info": [{"language": language, "onset": at, "effective": at,
        "expires": end, "area": [{"areaDesc": area}], "parameter": [
            {"valueName": "awareness_level", "value": f"{level}; x; y"},
            {"valueName": "awareness_type", "value": kind}]}]}}


def test_only_orange_and_red_weather(config, db):
    batch = MeteoAlarm(config, db, None).build({
        "DE": [warning("Harz", 3), warning("Harz", 3), warning("Borkum", 4),
               warning("Cham", 4, "3; Thunderstorm", hours=-1)],
        "IT": [warning("Piemonte", 2)]}, NOW)
    [country] = batch.snapshot
    assert country.entity == "DE" and country.data["level"] == 4
    assert country.data["areas"] == ["Borkum"] and country.data["kinds"] == ["wind"]


def test_disasters_of_the_world_and_of_europe(config, db):
    def event(code, lat, lon, **more):
        return {"geometry": {"coordinates": [lon, lat]}, "properties": {
            "eventtype": code, "eventid": 7, "alertlevel": "Red", "name": "Flood in Greece",
            "country": "Greece", "fromdate": "2026-12-28T00:00:00",
            "todate": "2026-12-29T00:00:00", "url": {"report": "https://evil.example/"}, **more}}

    batch = Emergencies(config, db, None).build(
        {"features": [event("FL", 39, 22), event("DR", 10, 10),
                      event("TC", -15, 50, todate="2026-12-20T00:00:00")]},
        {"results": [
            {"code": "EMSR943", "countries": ["Ecuador"], "name": "Flood", "category": "Flood",
             "centroid": "POINT (-79.65 0.93)", "activationTime": "2026-12-26T13:18:00"},
            {"code": "EMSR900", "countries": ["Italy"], "name": "Old", "category": "Flood",
             "centroid": "POINT (9 44)", "activationTime": "2026-10-26T13:18:00"}]}, NOW)
    assert [t.entity for t in batch.snapshot] == ["FL7", "EMSR943"]
    assert batch.snapshot[0].data["url"] == ""  # only links to GDACS itself
    assert [e.uid for e in batch.events] == ["FL7"]


def test_the_list_of_dangerous_plants():
    path = FIXTURES.parent.parent / "src/chainhome/static/seveso.json"
    plants = json.loads(path.read_text("utf-8"))["features"]
    assert len(plants) > 900
    assert all(35 < p["geometry"]["coordinates"][1] < 48 for p in plants)
    assert len({p["properties"]["id"] for p in plants}) == len(plants)
    # The pole of Spinetta Marengo, not the namesake at Castellazzo that a search had found.
    arkema = next(p for p in plants if p["properties"]["id"] == "NA031")
    assert arkema["properties"]["exact"] and arkema["geometry"]["coordinates"] == [8.668, 44.8837]

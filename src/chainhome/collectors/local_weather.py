"""The weather of home beyond rain and wind: the week ahead, and what thermometers read nearby.

The week comes from Open-Meteo for one point: one request an hour. Thermometers, humidity,
pressure and lying snow come from OMIRL, which covers Liguria and the ridge; Arpa Piemonte does
not publish today's temperatures to everybody, and Arpa Lombardia is a day late.
"""

from __future__ import annotations

import json
import time
from typing import Any

import aiohttp

from ..collector import Collector, RateLimited, parse_utc
from ..db import Batch, Place, Sample, Track
from ..geo import distance_km
from .weather import FORECAST

HOURLY = {"temp": "temperature_2m", "feels": "apparent_temperature",
          "humidity": "relative_humidity_2m", "dew": "dew_point_2m",
          "chance": "precipitation_probability", "mm": "precipitation", "snow": "snowfall",
          "code": "weather_code", "cloud": "cloud_cover", "visibility": "visibility",
          "pressure": "pressure_msl", "freezing": "freezing_level_height",
          "gust": "wind_gusts_10m"}
DAILY = {"code": "weather_code", "max": "temperature_2m_max", "min": "temperature_2m_min",
         "mm": "precipitation_sum", "chance": "precipitation_probability_max",
         "snow": "snowfall_sum", "gust": "wind_gusts_10m_max", "sunrise": "sunrise",
         "sunset": "sunset", "uv": "uv_index_max"}
AHEAD = 48  # hours told one by one
OMIRL = "https://omirl.regione.liguria.it/Omirl/rest/stations"
# What to ask, under which name to keep it, and what a working instrument can read.
SHEETS = {"Termo": ("temp", -40, 50), "Igro": ("humidity", 1, 100),
          "Press": ("pressure", 900, 1080), "Neve": ("snow", 0, 900)}
REACH = 80  # km


class Week(Collector):
    name = "week"
    interval = 3600
    max_data_age = 6 * 3600
    sample_days = 400
    attribution = "Open-Meteo, CC BY 4.0"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(FORECAST, params={
            "latitude": f"{self.config.lat:.2f}", "longitude": f"{self.config.lon:.2f}",
            "hourly": ",".join(HOURLY.values()), "daily": ",".join(DAILY.values()),
            "timeformat": "unixtime", "timezone": "auto", "forecast_days": "7"})
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        def rows(table: dict[str, list[Any]], fields: dict[str, str]) -> list[dict[str, Any]]:
            out = []
            for i, ts in enumerate(table["time"]):
                row = {k: table[f][i] for k, f in fields.items() if f in table}
                out.append({"ts": ts} | {k: v for k, v in row.items() if v is not None})
            return out

        hours = [h for h in rows(doc["hourly"], HOURLY)
                 if now - 3600 < h["ts"] <= now + AHEAD * 3600 and "temp" in h]
        days = [d for d in rows(doc["daily"], DAILY) if "max" in d and "min" in d]
        if not hours or not days:
            raise ValueError("the forecast is empty")
        batch = Batch(data_ts=now, snapshot=[Track(
            "home", now, self.config.lat, self.config.lon, {"hours": hours, "days": days})])
        # What was expected one, two and three days before: to tell later how often it was right.
        for lead, day in enumerate(days[1:4], start=1):
            batch.samples += [Sample(f"{k}/{lead}", day["ts"], day[k])
                              for k in ("max", "min", "mm") if k in day]
        batch.note = (f"today {days[0]['min']:.0f} to {days[0]['max']:.0f} degrees, "
                      f"{len(days)} days ahead")
        return batch


STATION = "https://api.weather.com/v2/pws/observations/current"
# Field of the answer, and what a working instrument can read.
READ = {"temp": ("temp", -40, 55), "dew": ("dewpt", -60, 40), "wind": ("windSpeed", 0, 250),
        "gust": ("windGust", 0, 300), "pressure": ("pressure", 900, 1080),
        "rate": ("precipRate", 0, 500), "today": ("precipTotal", 0, 900)}


class HomeStation(Collector):
    """The weather station of the house, through Weather Underground.

    Whoever sends the readings of a station there gets a free key. The station gives its place and
    its name too: neither is kept, the map shows it where home is.
    """

    name = "home_station"
    interval = 300
    max_data_age = 3600
    attribution = "Your own station, through Weather Underground"

    def enabled(self) -> bool:
        c = self.config
        return super().enabled() and bool(c.wunderground_key and c.wunderground_station)

    async def collect(self) -> Batch:
        c = self.config
        try:
            async with self.session.get(STATION, params={
                    "stationId": c.wunderground_station, "format": "json", "units": "m",
                    "numericPrecision": "decimal", "apiKey": c.wunderground_key}) as resp:
                status, body = resp.status, await resp.read()
        except (aiohttp.ClientError, TimeoutError) as exc:  # the address holds the key
            raise RuntimeError(
                f"Weather Underground does not answer: {type(exc).__name__}") from None
        if status == 429:
            raise RateLimited(3600)
        if status == 401:
            raise RuntimeError("Weather Underground refuses the key: "
                               "check CHAINHOME_WUNDERGROUND_KEY")
        if status == 204:
            raise RuntimeError("the station has sent nothing to Weather Underground for an hour, "
                               "or CHAINHOME_WUNDERGROUND_STATION is wrong")
        if status != 200:
            raise RuntimeError(f"Weather Underground answers {status}")
        return self.build(json.loads(body), int(time.time()))

    def build(self, doc: dict[str, Any], now: int) -> Batch:
        if not doc.get("observations"):
            raise ValueError("no reading from the station")
        seen = doc["observations"][0]
        ts, values = int(seen["epoch"]), seen.get("metric") or {}
        data = {k: round(float(values[f]), 1) for k, (f, low, high) in READ.items()
                if values.get(f) is not None and low <= values[f] <= high}
        for k, f, high in (("humidity", "humidity", 100), ("from", "winddir", 360),
                           ("uv", "uv", 20), ("sun", "solarRadiation", 1500)):
            if seen.get(f) is not None and 0 <= seen[f] <= high:
                data[k] = round(float(seen[f]), 1)
        if not data:
            raise ValueError("the station sends no usable value")
        batch = Batch(data_ts=ts, snapshot=[Track(
            "home", ts, self.config.lat, self.config.lon, data)])
        if ts <= now + 600:
            batch.samples = [Sample(k, ts, v) for k, v in data.items()]
        batch.note = ", ".join(f"{k} {v}" for k, v in data.items())
        return batch


class Thermometers(Collector):
    name = "thermometers"
    interval = 1200
    max_data_age = 3 * 3600
    sample_days = 400
    local = True
    attribution = "OMIRL, Regione Liguria and ARPAL"

    async def collect(self) -> Batch:
        sheets, problems = {}, []
        for sheet in SHEETS:
            try:
                _, body, _ = await self.get(f"{OMIRL}/{sheet}")
                sheets[sheet] = json.loads(body)
            except (aiohttp.ClientError, TimeoutError, ValueError, RateLimited) as exc:
                problems.append(f"{sheet}: {type(exc).__name__}")
        if "Termo" not in sheets:
            raise RuntimeError("; ".join(problems))
        batch = self.build(sheets, int(time.time()))
        if problems:
            batch.note += "; PARTIAL " + "; ".join(problems)
        return batch

    def build(self, sheets: dict[str, list[dict[str, Any]]], now: int) -> Batch:
        batch, found = Batch(snapshot=[]), {}
        for sheet, stations in sheets.items():
            what, low, high = SHEETS[sheet]
            for s in stations:
                ts = parse_utc(s["refDate"]) if s.get("refDate") else 0
                if (s.get("value") is None or not low <= s["value"] <= high
                        or not -600 < now - ts < 3 * 3600 or distance_km(
                            self.config.lat, self.config.lon, s["lat"], s["lon"]) > REACH):
                    continue
                one = found.setdefault(s["shortCode"], {
                    "layer": "thermometer", "name": s["name"], "alt": s.get("alt"), "ts": ts,
                    "at": (s["lat"], s["lon"])})
                one[what] = round(s["value"], 1)
                one["ts"] = max(one["ts"], ts)
                batch.samples.append(Sample(f"{what}/{s['shortCode']}", ts, one[what]))
                batch.places.append(Place(f"{what}/{s['shortCode']}", s["name"], s["lat"],
                                          s["lon"]))
        for code, one in found.items():
            lat, lon = one.pop("at")
            batch.snapshot.append(Track(code, one.pop("ts"), lat, lon, one))
        temps = [t.data["temp"] for t in batch.snapshot if "temp" in t.data]
        if not temps:
            raise ValueError("no fresh thermometer nearby")
        batch.data_ts = max(t.ts for t in batch.snapshot)
        batch.note = (f"{len(temps)} thermometers, {min(temps):.0f} to {max(temps):.0f} degrees, "
                      f"{sum(t.data.get('snow', 0) >= 1 for t in batch.snapshot)} with snow")
        return batch

"""Rain and gusts expected in the next hours, at home and over the valleys that drain past it.

ICON-2I RUC is the model of ItaliaMeteo that starts again every three hours, with cells of two
kilometres. Its files hold the whole of Italy: only the rows of our area are downloaded, a few
kilobytes for each hour instead of thirty megabytes.

Runs are missing now and then: from the evening of 1 January 2027 to the next morning there were
none. Then the main ICON-2I is read, the same cells twice a day for three days, and for the rain
MET Norway, which depends on nobody here, when that is old too.
"""

from __future__ import annotations

import json
import math
import re
import struct
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from ..collector import Collector
from ..db import Batch, Sample, Track
from ..geo import distance_km

ROOT = "https://meteohub.agenziaitaliameteo.it/nwp"
# Folder and first words of the files: the model of every three hours, then the one that stands in.
FIRST = ("ICON_2I_RUC", "ICON_2I_RUC")
SECOND = ("ICON-2I_SURFACE_PRESSURE_LEVELS", "ICON_2I_SURFACE_PRESSURE_LEVELS")
LATE, OLD = 8 * 3600, 30 * 3600  # from here on a run is late, and the second one too old
NORWAY = "https://api.met.no/weatherapi/locationforecast/2.0/complete"
RAIN, GUST = ("TOT_PREC", "surface-0"), ("VMAX_10M", "heightAboveGround-10")
HOURS = 24
AHEAD = 72  # hours the second model holds
AROUND = 0.06  # degrees: a shower is rarely in the exact cell the model puts it in
# South, west, north, east of the upper valleys whose water comes down near Tortona.
BASINS = {"Scrivia": (44.50, 8.87, 44.74, 9.18), "Curone": (44.68, 9.02, 44.87, 9.22),
          "Orba": (44.48, 8.50, 44.72, 8.80)}
HEAD = 400  # bytes: more than all that comes before the values


def signed(raw: bytes, form: str) -> int:
    """GRIB writes the sign in the first bit, not as a complement."""
    value, = struct.unpack(f">{form}", raw)
    top = 1 << len(raw) * 8 - 1
    return -(value - top) if value & top else value


def header(blob: bytes) -> dict[str, Any]:
    """Everything of a GRIB2 message but its values."""
    if blob[:4] != b"GRIB" or blob[7] != 2:
        raise ValueError("not a GRIB2 message")
    out: dict[str, Any] = {"length": struct.unpack(">Q", blob[8:16])[0]}
    at = 16
    while True:
        size, section = struct.unpack(">IB", blob[at:at + 5])
        s = blob[at:at + size]
        if section == 1:
            out["run"] = int(datetime(*struct.unpack(">H5B", s[12:19]), tzinfo=UTC).timestamp())
        elif section == 3:
            out["size"] = struct.unpack(">II", s[30:38])  # columns, rows
            out["first"] = (signed(s[46:50], "I") / 1e6, signed(s[50:54], "I") / 1e6)
            out["step"] = struct.unpack(">II", s[63:71])[1] / 1e6, \
                struct.unpack(">II", s[63:71])[0] / 1e6
            if struct.unpack(">H", s[12:14])[0] or s[71] != 0x40:
                raise ValueError("the grid of the model has changed")
        elif section == 4:
            template, = struct.unpack(">H", s[7:9])
            if template == 8:  # a sum or a maximum: valid at the end of its span
                valid = datetime(*struct.unpack(">H5B", s[34:41]), tzinfo=UTC)
                out["valid"] = int(valid.timestamp())
            else:
                unit = {0: 60, 1: 3600}[s[17]]
                out["valid"] = out["run"] + struct.unpack(">I", s[18:22])[0] * unit
        elif section == 5:
            if struct.unpack(">H", s[9:11])[0]:
                raise ValueError("the values of the model are packed in another way")
            out["low"], = struct.unpack(">f", s[11:15])
            out["scale"] = 2.0 ** signed(s[15:17], "H") / 10.0 ** signed(s[17:19], "H")
            out["low"] /= 10.0 ** signed(s[17:19], "H")
            out["bits"] = s[19]
        elif section == 6 and s[5] != 255:
            raise ValueError("the model has holes")
        elif section == 7:
            out["values"] = at + 5
            return out
        at += size


def began(run: str) -> int:
    return int(datetime.strptime(run[:10], "%Y%m%d%H").replace(tzinfo=UTC).timestamp())


def mark(model: tuple[str, str], run: str, now: float) -> str:
    """What was read last. The second model is read again as the hours go by."""
    return run if model is FIRST else f"{run}-{int(now // 10800)}"


class _Icon(Collector):
    """What the two readers of the model have in common."""

    interval = 1800
    max_data_age = 15 * 3600
    sample_days = 90
    local = True
    attribution = "Agenzia ItaliaMeteo, ICON-2I, CC BY 4.0"

    async def part(self, url: str, start: int, length: int) -> bytes:
        status, body, _ = await self.get(
            url, headers={"Range": f"bytes={start}-{start + length - 1}"})
        if status != 206:
            raise RuntimeError("the server no longer sends parts of a file")
        return body

    async def newest(self, model: tuple[str, str]) -> str:
        _, body, _ = await self.get(f"{ROOT}/{model[0]}/")
        runs = re.findall(rb'href="(?:[^"]*/)?(\d{10})/"', body)
        if not runs:
            raise ValueError("no run of the model is listed")
        return max(runs).decode()

    async def choose(self, now: float) -> tuple[tuple[str, str], str]:
        """The model of every three hours, or the main one when its runs have stopped."""
        run = await self.newest(FIRST)
        if now - began(run) <= LATE:
            return FIRST, run
        other = await self.newest(SECOND)
        if now - began(other) > OLD:
            raise LookupError(f"the last runs are of {run} and {other}")
        return SECOND, other

    async def values(self, url: str, start: int, h: dict[str, Any], low: int, high: int
                     ) -> np.ndarray:
        """Some rows of a message whose header is known, from the south."""
        cols = h["size"][0]
        if h["bits"] == 0:
            return np.full((high - low + 1, cols), h["low"])
        if h["bits"] != 16:
            raise ValueError("the values of the model are packed in another way")
        raw = await self.part(url, start + h["values"] + low * cols * 2,
                              (high - low + 1) * cols * 2)
        return np.frombuffer(raw, ">u2").reshape(-1, cols) * h["scale"] + h["low"]


class RainForecast(_Icon):
    name = "rain_forecast"
    attribution = ("Agenzia ItaliaMeteo, ICON-2I, CC BY 4.0; when it stops, MET Norway, "
                   "CC BY 4.0")

    def boxes(self) -> dict[str, tuple[float, float, float, float]]:
        lat, lon = self.config.lat, self.config.lon
        found = {"home": (lat - AROUND, lon - AROUND, lat + AROUND, lon + AROUND)}
        for name, (s, w, n, e) in BASINS.items():
            if distance_km(lat, lon, (s + n) / 2, (w + e) / 2) < 80:
                found[name] = (s, w, n, e)
        return found

    async def field(self, model: tuple[str, str], run: str, what: tuple[str, str],
                    boxes: dict[str, tuple[float, float, float, float]], since: float
                    ) -> dict[int, dict[str, np.ndarray]]:
        """For each hour from `since`, the cells of each box."""
        url = f"{ROOT}/{model[0]}/{run}/{what[0]}/{model[1]}_{run}_{what[1]}.grib"
        out: dict[int, dict[str, np.ndarray]] = {}
        start = 0
        for _ in range((HOURS if model is FIRST else AHEAD) + 1):
            h = header(await self.part(url, start, HEAD))
            if h["valid"] < since:
                start += h["length"]
                continue
            cols, rows = h["size"]
            south, west = h["first"]
            tall, broad = h["step"]
            cell = {name: (round((s - south) / tall), round((n - south) / tall),
                           round((w - west) / broad), round((e - west) / broad))
                    for name, (s, w, n, e) in boxes.items()}
            low, high = min(c[0] for c in cell.values()), max(c[1] for c in cell.values())
            if low < 0 or high >= rows or any(c[2] < 0 or c[3] >= cols for c in cell.values()):
                raise ValueError("home is outside the model: it covers Italy")
            part = await self.values(url, start, h, low, high)
            out[h["valid"]] = {name: part[c[0] - low:c[1] - low + 1, c[2]:c[3] + 1]
                               for name, c in cell.items()}
            start += h["length"]
            if len(out) > HOURS:
                break
        return out

    async def collect(self) -> Batch:
        now, had = time.time(), self.db.get_state("forecast.run") or ""
        try:
            model, run = await self.choose(now)
            if (seen := mark(model, run, now)) == had:
                return Batch(note=f"still the run of {run[8:]}:00 UTC")
            boxes = self.boxes()
            since = 0 if model is FIRST else now - 7200  # the sums of an hour need the one before
            batch = self.build(run, boxes, await self.field(model, run, RAIN, boxes, since),
                               await self.field(model, run, GUST, {"home": boxes["home"]}, since),
                               model is SECOND)
        except Exception as exc:
            # A stumble is no reason to change: what was read a few hours ago still holds.
            if had[:10].isdigit() and now - began(had) <= LATE:
                raise
            if (seen := f"norway-{int(now // 3600)}") == had:
                return Batch(note="still MET Norway")
            batch = await self.norway(now)
            batch.note += f"; ICON-2I: {exc or type(exc).__name__}"
        self.db.store(self.name, batch, private=self.private)
        self.db.set_state("forecast.run", seen)
        return batch

    async def norway(self, now: float) -> Batch:
        """One point for home and one for each valley: no gusts, and no spread inside them."""
        batch = Batch(snapshot=[], data_ts=int(now))
        for name, (s, w, n, e) in self.boxes().items():
            lat, lon = (s + n) / 2, (w + e) / 2
            _, body, _ = await self.get(NORWAY, params={"lat": f"{lat:.2f}", "lon": f"{lon:.2f}"})
            rows = []
            for step in json.loads(body)["properties"]["timeseries"]:
                ts = int(datetime.fromisoformat(step["time"]).timestamp()) + 3600
                if (hour := step["data"].get("next_1_hours")) and now - 3600 < ts:
                    mm = round(float(hour["details"]["precipitation_amount"]), 1)
                    rows.append({"ts": ts, "mm": mm, "most": mm})
                    batch.samples.append(Sample(f"rain/{name}", ts, mm))
                if len(rows) == HOURS:
                    break
            if not rows:
                raise ValueError("MET Norway gives no hours")
            batch.snapshot.append(Track(name, int(now), round(lat, 3), round(lon, 3), {
                "layer": "forecast", "model": "norway", "hours": rows}))
        total = sum(r["mm"] for r in batch.snapshot[0].data["hours"])
        batch.note = f"MET Norway in reserve, {total:.1f} mm at home"
        return batch

    def build(self, run: str, boxes: dict[str, tuple[float, float, float, float]],
              rain: dict[int, dict[str, np.ndarray]],
              gust: dict[int, dict[str, np.ndarray]], reserve: bool = False) -> Batch:
        start = began(run)
        batch = Batch(snapshot=[], data_ts=start)
        hours = sorted(rain)
        for name, (s, w, n, e) in boxes.items():
            rows = []
            for before, ts in zip(hours, hours[1:], strict=False):  # sums from the start
                cells = np.maximum(rain[ts][name] - rain[before][name], 0)
                row = {"ts": ts, "mm": round(float(cells.mean()), 1),
                       "most": round(float(cells.max()), 1)}
                if name == "home" and ts in gust:
                    row["gust"] = round(float(gust[ts]["home"].max()) * 3.6)
                rows.append(row)
                batch.samples.append(Sample(f"rain/{name}", ts, row["mm"]))
                if "gust" in row:
                    batch.samples.append(Sample("gust/home", ts, row["gust"]))
            batch.snapshot.append(Track(
                name, int(time.time()) if reserve else start, round((s + n) / 2, 3),
                round((w + e) / 2, 3), {"layer": "forecast", "hours": rows}
                | ({"model": "main"} if reserve else {})))
        now = time.time()
        home = [r for r in batch.snapshot[0].data["hours"] if r["ts"] > now]
        gusts = max((r.get("gust", 0) for r in home), default=0)
        batch.note = ("main ICON-2I in reserve, " if reserve else "") + (
            f"run of {run[8:]}:00 UTC, {sum(r['mm'] for r in home):.1f} mm at home in "
                      f"the next {len(home)} h, gusts up to {gusts} km/h")
        return batch


WIND_HOURS = 12
EVERY = 3  # cells joined into one, about six kilometres: enough for the eye, a ninth of the weight
UNIT = 0.3  # metres a second for each step of a byte: up to 137 km/h
KEEP = 26 * 3600


class Wind(_Icon):
    """Wind ten metres above the ground over the whole of Italy, hour by hour, for the map.

    One small file for each hour: the eastward part of every cell, then the northward one, a
    signed byte each, row by row from the south. The hours gone by stay for a day.
    """

    name = "wind"

    async def collect(self) -> Batch:
        now = time.time()
        model, run = await self.choose(now)
        if (seen := mark(model, run, now)) == self.db.get_state("wind.run"):
            return Batch(note=f"still the run of {run[8:]}:00 UTC")
        folder = self.config.data_dir / "wind"
        folder.mkdir(parents=True, exist_ok=True)
        rows, grid = [], {}
        urls = [f"{ROOT}/{model[0]}/{run}/{v}/{model[1]}_{run}_heightAboveGround-10.grib"
                for v in ("U_10M", "V_10M")]
        start = [0, 0]
        for _ in range((WIND_HOURS if model is FIRST else AHEAD) + 1):
            both = []
            for i, url in enumerate(urls):
                h = header(await self.part(url, start[i], HEAD))
                if model is SECOND and h["valid"] < now - 3600:
                    start[i] += h["length"]
                    continue
                both.append(await self.values(url, start[i], h, 0, h["size"][1] - 1))
                start[i] += h["length"]
            if not both:
                continue
            u, v = both
            row, col = (round((x - o) / s) for x, o, s in zip(
                (self.config.lat, self.config.lon), h["first"], h["step"], strict=True))
            if not (0 <= row < h["size"][1] and 0 <= col < h["size"][0]):
                raise ValueError("home is outside the model: it covers Italy")
            here = float(u[row, col]), float(v[row, col])
            rows.append({"ts": h["valid"], "kmh": round(math.hypot(*here) * 3.6, 1),
                         "from": round(math.degrees(math.atan2(-here[0], -here[1])) % 360)})
            small = [join(part) for part in both]
            part = folder / f"{h['valid']}.part"
            part.write_bytes(b"".join(
                np.clip(np.rint(s / UNIT), -127, 127).astype(np.int8).tobytes() for s in small))
            part.replace(folder / f"{h['valid']}.bin")
            south, west = h["first"]
            tall, broad = h["step"]
            grid = {"rows": small[0].shape[0], "cols": small[0].shape[1], "unit": UNIT,
                    # The middle of the first joined cell, and how far apart they are.
                    "south": round(south + tall * (EVERY - 1) / 2, 4), "tall": tall * EVERY,
                    "west": round(west + broad * (EVERY - 1) / 2, 4), "broad": broad * EVERY}
            if len(rows) > WIND_HOURS:
                break
        for old in folder.glob("*.bin"):
            if int(old.stem) < time.time() - KEEP:
                old.unlink()
        batch = self.build(run, rows)
        if model is SECOND:
            batch.note = f"main ICON-2I in reserve, {batch.note}"
        self.db.store(self.name, batch, private=self.private)
        self.db.set_state("wind.grid", json.dumps(grid))
        self.db.set_state("wind.run", seen)
        return batch

    def build(self, run: str, rows: list[dict[str, Any]]) -> Batch:
        start = began(run)
        batch = Batch(data_ts=start, snapshot=[Track("home", start, self.config.lat,
                                                     self.config.lon, {"hours": rows})])
        for r in rows:
            batch.samples += [Sample("kmh/home", r["ts"], r["kmh"]),
                              Sample("from/home", r["ts"], r["from"])]
        most = max(rows, key=lambda r: r["kmh"])
        batch.note = f"run of {run[8:]}:00 UTC, at home up to {most['kmh']:.0f} km/h"
        return batch


def join(cells: np.ndarray) -> np.ndarray:
    """The mean of each square of cells."""
    rows, cols = (n // EVERY for n in cells.shape)
    return cells[:rows * EVERY, :cols * EVERY].reshape(rows, EVERY, cols, EVERY).mean((1, 3))


def wind_hours(folder: Path) -> list[int]:
    return sorted(int(p.stem) for p in folder.glob("*.bin") if p.stem.isdigit())

"""The ground under us, second by second, from the nearest station of the Italian seismic network.

A bulletin of an earthquake needs minutes; the station feels it at once, and it also feels what no
bulletin tells: an explosion, a collapse, a heavy landslide. It feels lorries and steps too, so
a single station can only say that the ground shook, never why.

The records are miniSEED with Steim compression, decoded here: the usual library for them would
weigh more than the whole application.
"""

from __future__ import annotations

import asyncio
import struct
import time
from datetime import UTC, datetime
from typing import Any

import numpy as np

from ..collector import Collector
from ..db import Batch, Event, Sample

DATA = "https://webservices.ingv.it/fdsnws/dataselect/1/query"
STATION = "https://webservices.ingv.it/fdsnws/station/1/query"
LATE = 60  # seconds before the newest records are complete
WINDOW, MOST = 330, 900
BAND = (2.0, 15.0)  # Hz: nearby quakes and blasts, without the slow swell of the sea
HOLD = 3  # seconds on end above the noise: a step or a door lasts less
RATIO, FLOOR = 25.0, 2.0  # times the noise of the window, and micrometres a second
SAME = 120  # seconds: closer shakes are one
# Peak velocity in micrometres a second, after Worden and others (2012): felt by some, by all,
# and enough to damage weak buildings.
FELT = (215.0, 14_100.0, 96_400.0)
PACKING = {(2, 1): (1, 30), (2, 2): (2, 15), (2, 3): (3, 10),
           (3, 0): (5, 6), (3, 1): (6, 5), (3, 2): (7, 4)}


def steim(block: bytes, count: int, version: int) -> np.ndarray:
    """Differences packed in words of 32 bits; the first and the last value come in clear."""
    steps: list[int] = []
    words = struct.unpack(f">{len(block) // 4}I", block)
    first, last = struct.unpack(">2i", block[4:12])
    for at in range(0, len(words) - 15, 16):
        control = words[at]
        for i in range(1, 16):
            code = control >> (30 - 2 * i) & 3
            if code == 0:
                continue
            word = words[at + i]
            if code == 1:
                many, bits = 4, 8
            elif version == 1:
                many, bits = (2, 16) if code == 2 else (1, 32)
            else:
                many, bits = PACKING[code, word >> 30]
            for k in range(many - 1, -1, -1):
                v = word >> k * bits & (1 << bits) - 1
                steps.append(v - (1 << bits) if v >> bits - 1 else v)
    values = first + np.cumsum(np.array([0, *steps[1:count]], np.int64))
    if len(values) != count or values[-1] != last:
        raise ValueError("a seismic record is broken")
    return values


def records(blob: bytes) -> list[tuple[float, float, np.ndarray]]:
    """(start, samples a second, counts) of every stretch without a gap, in order."""
    found = []
    at = 0
    while at + 48 <= len(blob):
        head = blob[at:at + 48]
        year, day, hour, minute, second, _, part = struct.unpack(">HHBBBBH", head[20:30])
        count, factor, times = struct.unpack(">Hhh", head[30:36])
        start, link = struct.unpack(">HH", head[44:48])
        encoding = length = 0
        rate = float(factor if factor > 0 else -1 / factor) * (times if times > 0 else -1 / times)
        while link:
            kind, following = struct.unpack(">HH", blob[at + link:at + link + 4])
            if kind == 1000:
                encoding, length = blob[at + link + 4], 1 << blob[at + link + 6]
            link = following
        if encoding not in (10, 11) or not length:
            raise ValueError(f"seismic records in an unknown form ({encoding})")
        begin = datetime(year, 1, 1, tzinfo=UTC).timestamp() + (
            (day - 1) * 86400 + hour * 3600 + minute * 60 + second + part / 10_000)
        if count:
            found.append((begin, rate, steim(blob[at + start:at + length], count, encoding - 9)))
        at += length
    joined: list[tuple[float, float, list[np.ndarray]]] = []
    for begin, rate, values in sorted(found, key=lambda r: r[0]):
        if joined and abs(joined[-1][0] + sum(map(len, joined[-1][2])) / rate - begin) < 0.02:
            joined[-1][2].append(values)
        else:
            joined.append((begin, rate, [values]))
    return [(b, r, np.concatenate(v)) for b, r, v in joined]


def seconds(values: np.ndarray, rate: float, gain: float) -> tuple[np.ndarray, np.ndarray]:
    """Strength and peak of each second, in micrometres a second, in the band that matters."""
    n, step = len(values), round(rate)
    spectrum = np.fft.rfft(values - values.mean())
    pitch = np.fft.rfftfreq(n, 1 / rate)
    spectrum[(pitch < BAND[0]) | (pitch > BAND[1])] = 0
    clean = np.fft.irfft(spectrum, n)[:n // step * step].reshape(-1, step) / gain * 1e6
    return np.sqrt((clean ** 2).mean(1)), np.abs(clean).max(1)


class Seismograph(Collector):
    name = "seismograph"
    interval = 300
    max_data_age = 3600
    sample_days = 60
    local = True
    attribution = "INGV, Italian National Seismic Network (IV), CC BY 4.0"

    place: dict[str, Any] | None = None

    async def about(self) -> dict[str, Any]:
        """Where the station stands and what its counts are worth. Asked once after each start."""
        network, code = self.config.seismic_station.split(".")
        _, body, _ = await self.get(STATION, params={
            "network": network, "station": code, "channel": "HHZ", "level": "channel",
            "format": "text", "endafter": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S")})
        rows = [x.split("|") for x in body.decode().splitlines() if x and not x.startswith("#")]
        if not rows:
            raise ValueError(f"no station {self.config.seismic_station}")
        r = rows[-1]
        return {"lat": float(r[4]), "lon": float(r[5]), "gain": float(r[11])}

    async def collect(self) -> Batch:
        network, code = self.config.seismic_station.split(".")
        now = int(time.time())
        self.place = self.place or await self.about()
        last = int(self.db.get_state("seismograph.until") or 0)
        end = now - LATE
        # A little of what was already read, so that a shake across two readings is seen whole.
        start = max(min(last - 30, end - WINDOW), end - MOST)
        _, blob, _ = await self.get(DATA, params={
            "network": network, "station": code, "channel": "HHZ", "location": "*",
            "starttime": f"{datetime.fromtimestamp(start, UTC):%Y-%m-%dT%H:%M:%S}",
            "endtime": f"{datetime.fromtimestamp(end, UTC):%Y-%m-%dT%H:%M:%S}"})
        batch = await asyncio.to_thread(self.build, blob, self.place)
        self.db.set_state("seismograph.until", str(batch.data_ts))
        return batch

    def build(self, blob: bytes, place: dict[str, Any]) -> Batch:
        batch, parts = Batch(), []
        for begin, rate, values in records(blob):
            if len(values) >= 20 * rate:
                parts.append((begin, *seconds(values, rate, place["gain"])))
        if not parts:
            raise ValueError("no recent record of the station")
        noise = float(np.median(np.concatenate([p[1] for p in parts])))
        minutes: dict[int, list[tuple[float, float]]] = {}
        shakes: list[dict[str, Any]] = []
        for begin, strength, peak in parts:
            for i, (s, p) in enumerate(zip(strength, peak, strict=True)):
                minutes.setdefault(int(begin + i) // 60 * 60, []).append((float(s), float(p)))
            held = np.array([strength[i:i + HOLD].min() for i in range(len(strength) - HOLD + 1)])
            for i in np.flatnonzero(held >= max(RATIO * noise, FLOOR)):
                at, top = int(begin + i), float(peak[i:i + HOLD].max())
                if shakes and at - shakes[-1]["until"] < SAME:
                    shakes[-1] |= {"until": at + HOLD, "peak": max(shakes[-1]["peak"], top)}
                else:
                    shakes.append({"at": at, "until": at + HOLD, "peak": top})
        for minute, values in minutes.items():
            if len(values) >= 40:
                batch.samples += [
                    Sample("strength", minute, round(float(np.median([v[0] for v in values])), 4)),
                    Sample("peak", minute, round(max(v[1] for v in values), 3))]
        code = self.config.seismic_station
        for s in shakes:
            level = sum(s["peak"] >= v for v in FELT)
            uid = self.known(s["at"]) or f"{code}-{s['at']}"
            batch.events.append(Event(
                uid=uid, kind="ground_shake", ts=s["at"], severity=level,
                lat=place["lat"], lon=place["lon"],
                title=f"The ground shook at the station {code}",
                data={"peak": round(s["peak"], 1), "seconds": s["until"] - s["at"],
                      "times_noise": round(s["peak"] / noise), "felt": level > 0}))
        batch.data_ts = int(max(b + len(s) for b, s, _ in parts))
        batch.note = f"{code}: noise {noise:.2f} µm/s, {len(shakes)} shakes in " \
                     f"{sum(len(p[1]) for p in parts) // 60} minutes"
        return batch

    def known(self, at: int) -> str | None:
        """The readings overlap: the same shake keeps its name."""
        rows = self.db.rows("SELECT uid FROM events WHERE source=? AND abs(ts - ?) < ?",
                            (self.name, at, SAME))
        return rows[0]["uid"] if rows else None

"""From a raw volume to the picture on the map."""

import asyncio
import os
import struct
import time
import zlib

import h5py
import numpy as np
import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import radar
from chainhome.collectors.arpa_radar import GRID, SITES, ArpaRadar, draw_frames, frames
from chainhome.db import Batch
from chainhome.web import build_app

NOW = 1_798_463_400
HOME = (44.897, 8.866)


def volume(path, site, echoes, when=NOW):
    """A small ODIM volume. Echoes: elevation, azimuths, km range, dBZ, RHOHV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _, lat, lon, _ = SITES[site]
    with h5py.File(path, "w") as f:
        f.create_group("where").attrs.update({"lat": lat, "lon": lon, "height": 0.0})
        for n, elevation in enumerate((-0.3, 0.5, 4.0), 1):
            dbz, rho = np.zeros((360, 400), np.uint8), np.zeros((360, 400), np.uint8)
            for at, (a0, a1), (r0, r1), value, correlation in echoes:
                if at == elevation:
                    dbz[a0:a1, int(r0 * 2):int(r1 * 2)] = round((value + 32) * 2)
                    rho[a0:a1, int(r0 * 2):int(r1 * 2)] = round(correlation * 250)
            sweep = f.create_group(f"dataset{n}")
            sweep.create_group("where").attrs.update(
                {"elangle": elevation, "rscale": 500.0, "rstart": 0.0})
            for i, (name, raw, gain, offset) in enumerate(
                (("DBZH", dbz, 0.5, -32.0), ("URHOHV", rho, 1 / 250, 0.0)), 1
            ):
                data = sweep.create_group(f"data{i}")
                data.create_dataset("data", data=raw)
                data.create_group("what").attrs.update({
                    "quantity": np.bytes_(name), "gain": gain, "offset": offset,
                    "nodata": 255.0, "undetect": 0.0})
    os.utime(path, (when, when))
    return path


def place(picture):
    """Mean latitude and longitude of what is drawn."""
    rows, cols = np.nonzero(np.isfinite(picture))
    lat, lon = GRID.coordinates()
    return np.degrees(lat[rows].mean()), np.degrees(lon[cols].mean())


@pytest.mark.parametrize(("azimuth", "north", "east"), [
    (0, 60, 0), (90, 0, 60), (180, -60, 0), (270, 0, -60)])
def test_echo_lands_in_the_right_place(tmp_path, azimuth, north, east):
    spread = (azimuth, azimuth + 6)
    path = volume(tmp_path / "v.h5", "bric", [(0.5, spread, (57, 63), 40, 0.99)])
    lat, lon = place(radar.despeckle(radar.column_maximum(path, GRID)))
    _, lat0, lon0, _ = SITES["bric"]
    assert (lat - lat0) * 111.2 == pytest.approx(north, abs=4)
    assert (lon - lon0) * 111.2 * np.cos(np.radians(lat)) == pytest.approx(east, abs=4)


def test_only_weather_is_kept_and_the_strongest_wins(tmp_path):
    path = volume(tmp_path / "v.h5", "bric", [
        (0.5, (80, 90), (40, 50), 30, 0.98), (4.0, (80, 90), (40, 50), 45, 0.98),  # rain
        (0.5, (170, 180), (40, 50), 50, 0.60),  # a hill
        (-0.3, (260, 270), (40, 50), 50, 0.99),  # a sweep into the ground
        (0.5, (350, 351), (60, 60.5), 50, 0.99),  # one gate: a plane
    ])
    picture = radar.despeckle(radar.column_maximum(path, GRID))
    # The higher beam is longer for the same ground distance, so a thin edge stays at 30.
    assert np.nanmedian(picture) == np.nanmax(picture) == 45 and np.nanmin(picture) == 30
    _, lon = GRID.coordinates()
    drawn = np.degrees(lon[np.isfinite(picture).any(axis=0)])
    assert drawn.min() > SITES["bric"][2] + 0.4  # nothing but the rain to the east
    assert radar.peak(picture) == 45


def test_peak_needs_an_area():
    picture = np.full((50, 50), np.nan)
    assert radar.peak(picture) == 0
    picture[:10, :10] = 25
    picture[0, :3] = 60
    assert radar.peak(picture) == 25


def test_png_is_valid():
    picture = np.array([[np.nan, 9.9, 10, 39.9, 40, 75]], np.float32)
    blob = radar.png(picture)
    assert struct.unpack(">II", blob[16:24]) == (6, 1)
    start = blob.index(b"IDAT") + 4
    row = zlib.decompress(blob[start:])
    assert list(row) == [0, 0, 0, 1, 6, 7, len(radar.SCALE)]


def test_frames_wait_for_both_radars_and_expire(tmp_path):
    root, folder = tmp_path / "radar", tmp_path / "frames"
    echo = [(0.5, (80, 100), (60, 110), 42, 0.99)]
    volume(root / "bric/a.h5", "bric", echo)
    batch = Batch()
    assert draw_frames(root, folder, HOME, batch, NOW + 60) == (1, 0)
    assert [(ts, names) for ts, names, _ in frames(folder)] == [(NOW, ["bric"])]
    assert {s.series: s.value for s in batch.samples} == {"max_dbz/10km": 42, "max_dbz/50km": 42}
    assert draw_frames(root, folder, HOME, Batch(), NOW + 60) == (0, 0)

    volume(root / "sett/b.h5", "sett", [], NOW + 4)  # the second radar arrives later
    (root / "sett/broken.h5").write_bytes(b"not a volume")
    os.utime(root / "sett/broken.h5", (NOW - 300, NOW - 300))
    assert draw_frames(root, folder, HOME, Batch(), NOW + 60) == (1, 1)
    assert [(ts, names) for ts, names, _ in frames(folder)] == [(NOW, ["bric", "sett"])]

    draw_frames(root, folder, HOME, Batch(), NOW + 25 * 3600)
    assert frames(folder) == []


def test_radar_api(config, db):
    now = int(time.time()) // 300 * 300
    volume(config.radar_dir / "bric/a.h5", "bric", [], now)
    draw_frames(config.radar_dir, config.frames_dir, HOME, Batch())

    async def scenario():
        app = build_app(config, db, [ArpaRadar(config, db, None)])
        async with TestClient(TestServer(app)) as client:
            doc = await (await client.get("/api/radar")).json()
            [frame] = doc["frames"]
            assert frame["ts"] == now and frame["radars"] == ["bric"] and len(doc["corners"]) == 4
            picture = await client.get(frame["url"])
            assert picture.content_type == "image/png" and "immutable" in (
                picture.headers["Cache-Control"])
            for bad in ("/api/radar/x.png", "/api/radar/..%2fchainhome.db"):
                assert (await client.get(bad)).status == 404
        async with TestClient(TestServer(build_app(config, db, []))) as client:
            doc = await (await client.get("/api/radar")).json()
            assert doc["active"] is False and doc["frames"] == []

    asyncio.run(scenario())

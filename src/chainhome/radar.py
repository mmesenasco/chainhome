"""From raw radar volumes to a picture: one composite of all radars, in Web Mercator.

Each pixel holds the highest reflectivity found above it at any elevation (the "column maximum").
It shows storms well, but it can show rain that evaporates before it reaches the ground.

Two filters remove what is not weather. Rain looks the same in the horizontal and vertical
polarisation (RHOHV close to 1), while hills, insects, sea and interference do not. What remains
as a tiny isolated echo is dropped as well.
"""

from __future__ import annotations

import math
import struct
import zlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import h5py
import numpy as np

from .geo import distance_km

EARTH = 6371.0  # km
BEND = EARTH * 4 / 3  # the usual allowance for the bending of the beam in the atmosphere
MERCATOR = 6378.137  # km
PIXEL = 0.75  # km on the projection, about 0.53 km on the ground at 45 degrees north
GROUND_PIXEL = (PIXEL * 0.707) ** 2  # km2 at 45 degrees north
MIN_DBZ = 10.0
MIN_RHOHV = 0.85
TOO_LOW = 0.0  # degrees: sweeps at or below look into the hills

# Lower limit in dBZ and colour. Rain rates are only indicative.
SCALE: list[tuple[int, tuple[int, int, int]]] = [
    (10, (58, 84, 112)), (15, (54, 110, 160)), (20, (52, 142, 207)), (25, (62, 184, 200)),
    (30, (72, 178, 96)), (35, (178, 208, 66)), (40, (245, 213, 71)), (45, (242, 134, 58)),
    (50, (229, 72, 77)), (55, (196, 58, 150)), (60, (226, 190, 255)),
]


@dataclass(frozen=True)
class Grid:
    """A rectangle of square pixels in Web Mercator."""

    west: float  # projected km
    north: float
    width: int
    height: int

    @classmethod
    def around(cls, sites: list[tuple[float, float, float]]) -> Grid:
        """The smallest grid that holds circles given as latitude, longitude, radius in km."""
        xs, ys = [], []
        for lat, lon, km in sites:
            dlat = math.degrees(km / EARTH)
            dlon = dlat / math.cos(math.radians(abs(lat) + dlat))
            xs += [mercator_x(lon - dlon), mercator_x(lon + dlon)]
            ys += [mercator_y(lat - dlat), mercator_y(lat + dlat)]
        west, north = min(xs), max(ys)
        return cls(west, north, math.ceil((max(xs) - west) / PIXEL),
                   math.ceil((north - min(ys)) / PIXEL))

    def corners(self) -> list[list[float]]:
        """Longitude and latitude, clockwise from the top left, as MapLibre wants them."""
        x = [self.west, self.west + self.width * PIXEL]
        y = [self.north, self.north - self.height * PIXEL]
        return [[round(math.degrees(a / MERCATOR), 6), round(inverse_y(b), 6)]
                for a, b in ((x[0], y[0]), (x[1], y[0]), (x[1], y[1]), (x[0], y[1]))]

    def coordinates(self) -> tuple[np.ndarray, np.ndarray]:
        """Latitude per row and longitude per column of the pixel centres, in radians."""
        lon = (self.west + (np.arange(self.width) + 0.5) * PIXEL) / MERCATOR
        y = (self.north - (np.arange(self.height) + 0.5) * PIXEL) / MERCATOR
        return np.arctan(np.sinh(y)), lon


def mercator_x(lon: float) -> float:
    return MERCATOR * math.radians(lon)


def mercator_y(lat: float) -> float:
    return MERCATOR * math.asinh(math.tan(math.radians(lat)))


def inverse_y(y: float) -> float:
    return math.degrees(math.atan(math.sinh(y / MERCATOR)))


def ground_distance(grid: Grid, lat: float, lon: float) -> np.ndarray:
    """Kilometres from a point to every pixel."""
    return _polar(grid, lat, lon)[0]


def covers(site: tuple[str, float, float, float], point: tuple[float, float], km: float) -> bool:
    """Does this radar see the whole circle around a point?"""
    return distance_km(site[1], site[2], *point) + km <= site[3]


def merge(layers: list[np.ndarray]) -> np.ndarray:
    """The strongest echo of any radar."""
    out = layers[0]
    for layer in layers[1:]:
        out = np.fmax(out, layer)
    return out


@lru_cache(maxsize=6)
def _polar(grid: Grid, lat: float, lon: float) -> tuple[np.ndarray, np.ndarray]:
    """Distance in km and direction in degrees from a point to every pixel."""
    rows, cols = grid.coordinates()
    p1, dl = math.radians(lat), cols - math.radians(lon)
    p2 = rows[:, None]
    a = np.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    distance = 2 * EARTH * np.arcsin(np.sqrt(a))
    azimuth = np.degrees(np.arctan2(
        np.sin(dl) * np.cos(p2),
        math.cos(p1) * np.sin(p2) - math.sin(p1) * np.cos(p2) * np.cos(dl),
    )) % 360
    return distance.astype(np.float32), azimuth.astype(np.float32)


def slant_range(ground: np.ndarray, elevation: float) -> np.ndarray:
    """Length of the beam that passes over a point at this distance on the ground."""
    angle, tilt = ground / BEND, math.radians(elevation)
    return BEND * np.sin(angle) / np.cos(np.minimum(angle + tilt, 1.5))


def despeckle(dbz: np.ndarray, reach: int = 2, keep: int = 9) -> np.ndarray:
    """Drop echoes too small to be weather: fewer than 9 pixels in the 25 around them."""
    echo = np.isfinite(dbz)
    # Counting inside a moving square, through cumulative sums.
    size = 2 * reach + 1
    total = np.pad(echo.astype(np.int32), ((reach + 1, reach), (reach + 1, reach)))
    total = total.cumsum(0).cumsum(1)
    near = total[size:, size:] - total[:-size, size:] - total[size:, :-size] + total[:-size, :-size]
    return np.where(echo & (near >= keep), dbz, np.nan)


def peak(dbz: np.ndarray, area_km2: float = 4.0) -> float:
    """The reflectivity reached over at least this area; 0 if nothing is that large.

    A single pixel can be a plane or a wind turbine. A shower is never smaller than this.
    """
    values = np.sort(dbz[np.isfinite(dbz)])
    needed = math.ceil(area_km2 / GROUND_PIXEL)
    return round(float(values[-needed]), 1) if values.size >= needed else 0.0


def _moment(sweep: h5py.Group, *names: str) -> np.ndarray | None:
    """A quantity in physical units, NaN where there is no echo or no measure."""
    for key in sweep:
        if not key.startswith("data"):
            continue
        what = sweep[key]["what"].attrs
        if what["quantity"].decode() in names:
            raw = sweep[key]["data"][()]
            values = raw * np.float32(what["gain"]) + np.float32(what["offset"])
            values[(raw == what["nodata"]) | (raw == what["undetect"])] = np.nan
            return values
    return None


def column_maximum(path: Path, grid: Grid) -> np.ndarray:
    """Highest reflectivity above each pixel, in dBZ; NaN where nothing is seen."""
    out = np.full((grid.height, grid.width), np.nan, np.float32)
    with h5py.File(path, "r") as f:
        site = f["where"].attrs
        distance, azimuth = _polar(grid, float(site["lat"]), float(site["lon"]))
        for key in f:
            if not key.startswith("dataset"):
                continue
            where = f[key]["where"].attrs
            elevation = float(where["elangle"])
            dbz = _moment(f[key], "DBZH")
            if dbz is None or elevation <= TOO_LOW:
                continue
            rhohv = _moment(f[key], "RHOHV", "URHOHV")
            if rhohv is not None:
                dbz[~(rhohv >= MIN_RHOHV)] = np.nan
            dbz[dbz < MIN_DBZ] = np.nan
            rays, bins = dbz.shape
            gate = (slant_range(distance, elevation) - float(where["rstart"])) * 1000
            gate = (gate / float(where["rscale"])).astype(np.int32)
            ray = (azimuth * rays / 360).astype(np.int32) % rays
            seen = (gate >= 0) & (gate < bins)
            out[seen] = np.fmax(out[seen], dbz[ray[seen], gate[seen]])
    return out


def png(dbz: np.ndarray, scale: list | None = None) -> bytes:
    """An indexed PNG: colour 0 is transparent, the others follow the scale."""
    scale = scale or SCALE
    limits = np.array([limit for limit, _ in scale], np.float32)
    index = np.where(np.isfinite(dbz), np.searchsorted(limits, dbz, side="right"), 0)
    rows = np.zeros((dbz.shape[0], dbz.shape[1] + 1), np.uint8)  # first byte: no PNG filter
    rows[:, 1:] = index
    palette = bytes(3) + b"".join(bytes(c) for _, c in scale)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(
            ">I", zlib.crc32(kind + data))

    size = struct.pack(">IIBBBBB", dbz.shape[1], dbz.shape[0], 8, 3, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", size) + chunk(b"PLTE", palette)
        + chunk(b"tRNS", b"\x00") + chunk(b"IDAT", zlib.compress(rows.tobytes(), 6))
        + chunk(b"IEND", b"")
    )

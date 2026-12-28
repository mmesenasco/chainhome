"""Small geographic helpers."""

from __future__ import annotations

import math

BBox = tuple[float, float, float, float]  # south, west, north, east


def inside(bbox: BBox, lat: float, lon: float) -> bool:
    south, west, north, east = bbox
    return south <= lat <= north and west <= lon <= east


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6371.0 * math.asin(math.sqrt(a))


def cell(lat: float, lon: float, size: float = 0.5) -> str:
    """South-west corner of the grid cell holding a point, as 'lat,lon'."""
    return f"{math.floor(lat / size) * size:g},{math.floor(lon / size) * size:g}"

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


# A readable place for a country-wide label, latitude and longitude. Not a centroid: it stays
# inside the country and, for Russia, on the European side.
COUNTRY_POINTS = {
    "AD": (42.55, 1.57), "AL": (41.1, 20.1), "AT": (47.6, 14.1), "BA": (44.2, 17.8),
    "BE": (50.6, 4.7), "BG": (42.7, 25.2), "BY": (53.5, 28.0), "CH": (46.8, 8.2),
    "CY": (35.0, 33.2), "CZ": (49.8, 15.3), "DE": (51.1, 10.3), "DK": (56.0, 9.3),
    "EE": (58.7, 25.5), "ES": (40.2, -3.6), "FI": (63.0, 26.5), "FR": (46.7, 2.5),
    "GB": (53.0, -1.6), "GE": (42.1, 43.5), "GR": (39.3, 22.3), "HR": (45.4, 16.2),
    "HU": (47.1, 19.4), "IE": (53.2, -8.0), "IS": (64.9, -18.6), "IT": (42.8, 12.6),
    "LI": (47.15, 9.55), "LT": (55.3, 23.9), "LU": (49.75, 6.1), "LV": (56.9, 24.9),
    "MC": (43.74, 7.42), "MD": (47.2, 28.5), "ME": (42.8, 19.2), "MK": (41.6, 21.7),
    "MT": (35.9, 14.4), "NL": (52.2, 5.5), "NO": (61.2, 9.0), "PL": (52.1, 19.4),
    "PT": (39.6, -8.0), "RO": (45.9, 24.9), "RS": (44.0, 20.8), "RU": (56.0, 40.0),
    "SE": (61.0, 15.0), "SI": (46.1, 14.8), "SK": (48.7, 19.5), "SM": (43.94, 12.46),
    "TR": (39.0, 35.0), "UA": (49.0, 31.4), "VA": (41.9, 12.45), "XK": (42.6, 20.9),
}

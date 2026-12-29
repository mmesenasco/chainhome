"""Which places water can reach, and where the ground can slide: two national maps, once a month.

The square asked for is rounded, so the service never learns where home is; whether home is
inside a zone is read here, from the picture.
"""

from __future__ import annotations

import io
import json
import math
import time

import numpy as np
from PIL import Image

from .. import radar
from ..collector import Collector
from ..db import Batch

URL = "https://idrogeo.isprambiente.it/geoserver/wms"
SIDE, HALF = 2048, 0.45  # pixels, degrees of latitude: about 50 km each way
# Rare (more than 200 years), possible (100 to 200) and frequent (20 to 50) floods, in the colours
# of the service and in ours.
THEIRS = np.array([(190, 232, 255), (0, 112, 255), (0, 38, 115)])
OURS = [(1, (127, 196, 255)), (2, (56, 130, 246)), (3, (120, 80, 255))]
# Landslides, from the plans of the river basins: areas to watch and moderate count as one.
SLIDES = np.array([(255, 255, 0), (245, 202, 64), (229, 104, 0), (229, 0, 0), (115, 0, 0)])
SLIDE_LEVELS = np.array([1, 1, 2, 3, 4])
SLIDE_COLOURS = [(1, (250, 214, 110)), (2, (240, 150, 60)), (3, (226, 85, 60)),
                 (4, (160, 45, 70))]
RADIUS = 6378137.0


def mercator(lat: float, lon: float) -> tuple[float, float]:
    return (math.radians(lon) * RADIUS,
            math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * RADIUS)


def levels(blob: bytes, theirs: np.ndarray = THEIRS) -> np.ndarray:
    """For each pixel the place of its colour in the list, from 1; 0 where there is none."""
    rgba = np.asarray(Image.open(io.BytesIO(blob)).convert("RGBA")).astype(int)
    far = ((rgba[..., None, :3] - theirs) ** 2).sum(-1)
    return np.where(rgba[..., 3] > 100, far.argmin(-1) + 1, 0)


class _Zones(Collector):
    layer: str
    key: str  # of the state, and name of the picture
    interval = 30 * 86400
    max_data_age = 90 * 86400
    local = True

    def read(self, body: bytes) -> tuple[np.ndarray, list[tuple[int, tuple[int, int, int]]]]:
        raise NotImplementedError

    def said(self, grid: np.ndarray, home: int) -> str:
        raise NotImplementedError

    async def collect(self) -> Batch:
        lat, lon = round(self.config.lat, 1), round(self.config.lon, 1)
        wide = HALF / math.cos(math.radians(lat))
        south, west, north, east = lat - HALF, lon - wide, lat + HALF, lon + wide
        (x0, y0), (x1, y1) = mercator(south, west), mercator(north, east)
        _, body, headers = await self.get(URL, params={
            "service": "WMS", "version": "1.1.1", "request": "GetMap", "styles": "",
            "layers": self.layer, "srs": "EPSG:3857",
            "bbox": f"{x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f}", "width": str(SIDE),
            "height": str(SIDE), "format": "image/png", "transparent": "true"})
        if "image/png" not in headers.get("Content-Type", ""):
            raise ValueError("the map did not answer with a picture")
        grid, colours = self.read(body)
        x, y = mercator(self.config.lat, self.config.lon)
        home = int(grid[int((y1 - y) / (y1 - y0) * SIDE), int((x - x0) / (x1 - x0) * SIDE)])
        path = self.config.data_dir / f"{self.key}.png"
        part = path.with_suffix(".part")
        part.write_bytes(radar.png(np.where(grid > 0, grid, np.nan), colours))
        part.replace(path)
        now = int(time.time())
        self.db.set_state(self.key, json.dumps({
            "ts": now, "home": home,
            "corners": [[west, north], [east, north], [east, south], [west, south]]}))
        return Batch(data_ts=now, note=self.said(grid, home))


def share(grid: np.ndarray, least: int) -> float:
    return round(float((grid >= least).mean()) * 100, 1)


class FloodZones(_Zones):
    name = "flood_zones"
    layer, key = "idrogeo:pericolosita_alluvioni", "flood"
    attribution = "ISPRA, IdroGEO, flood hazard mosaic, CC BY 4.0"

    def read(self, body: bytes) -> tuple[np.ndarray, list[tuple[int, tuple[int, int, int]]]]:
        return levels(body), OURS

    def said(self, grid: np.ndarray, home: int) -> str:
        return (f"{share(grid, 1)}% of the area can be flooded, {share(grid, 2)}% in 200 years, "
                f"{share(grid, 3)}% often; home level {home} of 3")


class SlideZones(_Zones):
    name = "slide_zones"
    layer, key = "idrogeo:pericolosita_frane", "slides"
    attribution = "ISPRA, IdroGEO, landslide hazard mosaic, CC BY 4.0"

    def read(self, body: bytes) -> tuple[np.ndarray, list[tuple[int, tuple[int, int, int]]]]:
        found = levels(body, SLIDES)
        return np.where(found > 0, SLIDE_LEVELS[found - 1], 0), SLIDE_COLOURS

    def said(self, grid: np.ndarray, home: int) -> str:
        return (f"{share(grid, 1)}% of the area can slide, {share(grid, 3)}% with high hazard; "
                f"home level {home} of 4")

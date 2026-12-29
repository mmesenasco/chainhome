"""Which places water can reach: the national map of flood hazard, asked once a month.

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
RADIUS = 6378137.0


def mercator(lat: float, lon: float) -> tuple[float, float]:
    return (math.radians(lon) * RADIUS,
            math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * RADIUS)


def levels(blob: bytes) -> np.ndarray:
    """0 to 3 for each pixel of the picture."""
    rgba = np.asarray(Image.open(io.BytesIO(blob)).convert("RGBA")).astype(int)
    far = ((rgba[..., None, :3] - THEIRS) ** 2).sum(-1)
    return np.where(rgba[..., 3] > 100, far.argmin(-1) + 1, 0)


class FloodZones(Collector):
    name = "flood_zones"
    interval = 30 * 86400
    max_data_age = 90 * 86400
    local = True
    attribution = "ISPRA, IdroGEO, flood hazard mosaic, CC BY 4.0"

    async def collect(self) -> Batch:
        lat, lon = round(self.config.lat, 1), round(self.config.lon, 1)
        wide = HALF / math.cos(math.radians(lat))
        south, west, north, east = lat - HALF, lon - wide, lat + HALF, lon + wide
        (x0, y0), (x1, y1) = mercator(south, west), mercator(north, east)
        _, body, headers = await self.get(URL, params={
            "service": "WMS", "version": "1.1.1", "request": "GetMap", "styles": "",
            "layers": "idrogeo:pericolosita_alluvioni", "srs": "EPSG:3857",
            "bbox": f"{x0:.0f},{y0:.0f},{x1:.0f},{y1:.0f}", "width": str(SIDE),
            "height": str(SIDE), "format": "image/png", "transparent": "true"})
        if "image/png" not in headers.get("Content-Type", ""):
            raise ValueError("the flood map did not answer with a picture")
        grid = levels(body)
        x, y = mercator(self.config.lat, self.config.lon)
        home = int(grid[int((y1 - y) / (y1 - y0) * SIDE), int((x - x0) / (x1 - x0) * SIDE)])
        path = self.config.data_dir / "flood.png"
        part = path.with_suffix(".part")
        part.write_bytes(radar.png(np.where(grid > 0, grid, np.nan), OURS))
        part.replace(path)
        now = int(time.time())
        self.db.set_state("flood", json.dumps({
            "ts": now, "home": home,
            "corners": [[west, north], [east, north], [east, south], [west, south]]}))
        share = [round(float((grid >= k).mean()) * 100, 1) for k in (1, 2, 3)]
        return Batch(data_ts=now, note=f"{share[0]}% of the area can be flooded, {share[1]}% in "
                     f"200 years, {share[2]}% often; home level {home} of 3")

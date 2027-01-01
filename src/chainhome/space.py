"""Pictures of the ground from space, as tiles for the map.

Four services draw them: EUMETView every ten minutes, NASA GIBS once a day, the Planetary Computer
for the sharp satellites that pass every few days, and the Region for its own map on paper. The
page asks this program, never the services: a tile is fetched once and then kept in memory for a
while, never on disk. What exists and when it was taken comes from the collector `scenes`.
"""

from __future__ import annotations

import asyncio
import base64
import json
import math
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlencode

import aiohttp

METEOSAT = "https://view.eumetsat.int/geoserver/wms"
NASA = "https://gibs.earthdata.nasa.gov/wms/epsg3857/best/wms.cgi"
REGION = "https://geomap.reteunitaria.piemonte.it/mapproxy/service"
PLANETARY = "https://planetarycomputer.microsoft.com/api"
SIDE = 512  # of the tiles that are cut here; the sharp ones are of 256, and start at zoom 9
EDGE = 20037508.342789244
EDITION = 2026  # of the map of the Region: a new one comes out each year
KEPT = 96 << 20  # bytes of tiles in memory
EMPTY = base64.b64decode(  # one transparent pixel: nothing was seen there
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNgYGBgAAAABQABeqhXUAAAAABJRU5ErkJggg==")
NO_LIGHT = "1000,4500"  # the numbers of Sentinel-2 start at 1000


@dataclass(frozen=True)
class Kind:
    """One way to look at the ground."""

    id: str
    group: str  # paper, now, daily, sharp
    source: str  # which list of passes it takes its dates from
    layer: str = ""
    draw: tuple[tuple[str, str], ...] = ()
    metres: int = 0
    zooms: tuple[int, int] = (5, 9)


def _bands(*names: str) -> tuple[tuple[str, str], ...]:
    return (*(("assets", n) for n in names), *(("rescale", NO_LIGHT) for _ in names))


KINDS = {k.id: k for k in (
    Kind("region", "paper", "region", metres=0, zooms=(7, 16)),
    Kind("now", "now", "mtg_fd:rgb_geocolour", "mtg_fd:rgb_geocolour", metres=1000, zooms=(5, 8)),
    Kind("now_heat", "now", "mtg_fd:ir105_hrfi", "mtg_fd:ir105_hrfi", metres=1000, zooms=(5, 8)),
    Kind("now_fog", "now", "mtg_fd:rgb_fog", "mtg_fd:rgb_fog", metres=2000, zooms=(5, 8)),
    Kind("day", "daily", "day", "VIIRS_NOAA20_CorrectedReflectance_TrueColor", metres=250,
         zooms=(5, 9)),
    Kind("snow", "daily", "day", "VIIRS_NOAA20_CorrectedReflectance_BandsM11-I2-I1", metres=250,
         zooms=(5, 9)),
    Kind("night_heat", "daily", "night_heat", "VIIRS_NOAA20_Brightness_Temp_BandI5_Night",
         metres=375, zooms=(5, 9)),
    Kind("lights", "daily", "lights", "VIIRS_NOAA20_DayNightBand", metres=750, zooms=(5, 8)),
    Kind("colour", "sharp", "sentinel-2-l2a", metres=10, zooms=(9, 15), draw=(
        ("assets", "visual"), ("asset_bidx", "visual|1,2,3"),
        ("color_formula", "gamma RGB 1.5"))),
    Kind("infrared", "sharp", "sentinel-2-l2a", metres=10, zooms=(9, 15),
         draw=_bands("B08", "B04", "B03")),
    Kind("green", "sharp", "sentinel-2-l2a", metres=10, zooms=(9, 15), draw=(
        ("expression", "(B08-B04)/(B08+B04-2000)"), ("asset_as_band", "true"),
        ("rescale", "-0.1,0.8"), ("colormap_name", "rdylgn"))),
    Kind("water", "sharp", "sentinel-2-l2a", metres=20, zooms=(9, 14),
         draw=_bands("B12", "B8A", "B04")),
    Kind("heat", "sharp", "landsat-c2-l2", metres=100, zooms=(9, 13), draw=(
        ("expression", "lwir11*0.00341802+149-273.15"), ("asset_as_band", "true"),
        ("rescale", "{lo},{hi}"), ("colormap_name", "inferno"))),
    Kind("radar", "sharp", "sentinel-1-rtc", metres=10, zooms=(9, 15), draw=(
        ("expression", "10*log10(vv)"), ("asset_as_band", "true"), ("rescale", "-18,-1"),
        ("colormap_name", "gray"))),
    Kind("radar_colour", "sharp", "sentinel-1-rtc", metres=10, zooms=(9, 15), draw=(
        ("expression", "vv;vh;vv/vh"), ("asset_as_band", "true"), ("rescale", "0,0.4"),
        ("rescale", "0,0.1"), ("rescale", "1,15"))),
)}
REGION_BOX = (44.05, 6.6, 46.5, 9.25)
CREDIT = {
    "paper": "Regione Piemonte, BDTRE, CC BY",
    "now": "Contains modified EUMETSAT Meteosat imagery {year}, CC BY 4.0",
    "daily": "NASA Global Imagery Browse Services (GIBS), ESDIS",
    "sharp": "Contains modified Copernicus Sentinel data {year}; via Microsoft Planetary Computer",
    "heat": "Landsat, courtesy of the U.S. Geological Survey; via Microsoft Planetary Computer",
}


def credit(kind: Kind) -> str:
    """Whom to thank; {year} stands for the year of the picture."""
    return CREDIT.get(kind.id, CREDIT[kind.group])


def square(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """West, south, east, north of a tile in projected metres."""
    size = 2 * EDGE / 2 ** z
    return -EDGE + x * size, EDGE - (y + 1) * size, -EDGE + (x + 1) * size, EDGE - y * size


def degrees(z: int, x: int, y: int) -> tuple[float, float, float, float]:
    """South, west, north, east of a tile."""
    def lat(row: int) -> float:
        return math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * row / 2 ** z))))
    return lat(y + 1), x / 2 ** z * 360 - 180, lat(y), (x + 1) / 2 ** z * 360 - 180


def around(lat: float, lon: float) -> tuple[float, float, float, float]:
    """The part of the world for which tiles are asked: about 200 km each way."""
    lat, lon = round(lat), round(lon)
    return lat - 2.5, lon - 3.5, lat + 2.5, lon + 3.5


def meets(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def drawn(kind: Kind, one: dict[str, Any]) -> list[tuple[str, str]]:
    return [(k, v.format(lo=one.get("lo", -5), hi=one.get("hi", 25)) if "{lo}" in v else v)
            for k, v in kind.draw]


def _wms(root: str, layer: str, box: tuple[float, ...], **more: str) -> str:
    return root + "?" + urlencode({
        "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1", "LAYERS": layer, "STYLES": "",
        "SRS": "EPSG:3857", "BBOX": ",".join(f"{v:.2f}" for v in box), "WIDTH": str(SIDE),
        "HEIGHT": str(SIDE), "FORMAT": "image/png", **more})


class Missing(Exception):
    """The service has no such picture, or does not answer."""


@dataclass
class Tiles:
    """Fetches the tiles; a few at a time, so as not to weigh on services that are free."""

    session: Any = None
    kept: OrderedDict[tuple[Any, ...], bytes] = field(default_factory=OrderedDict)
    weight: int = 0
    mosaics: dict[str, tuple[float, str]] = field(default_factory=dict)
    turn: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(6))
    one: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def close(self) -> None:
        if self.session is not None:
            await self.session.close()

    async def ask(self, url: str, body: dict[str, Any] | None = None) -> tuple[int, bytes]:
        try:
            async with (self.session.post(url, json=body) if body else
                        self.session.get(url)) as response:
                return response.status, await response.read()
        except (TimeoutError, aiohttp.ClientError) as exc:
            raise Missing(type(exc).__name__) from exc

    async def mosaic(self, collection: str, one: dict[str, Any]) -> str:
        """The scenes of a pass joined together: the service gives the set a name for a day."""
        async with self.one:
            until, name = self.mosaics.get(one["id"], (0.0, ""))
            if until > time.monotonic():
                return name
            status, body = await self.ask(f"{PLANETARY}/data/v1/mosaic/register", {
                "collections": [collection], "filter-lang": "cql2-json",
                "filter": {"op": "in", "args": [{"property": "id"}, one["items"]]}})
            if status >= 400:
                raise Missing(f"answer {status}")
            name = json.loads(body)["searchid"]
            self.mosaics[one["id"]] = (time.monotonic() + 12 * 3600, name)
            return name

    async def address(self, kind: Kind, one: dict[str, Any], z: int, x: int, y: int) -> str:
        box = square(z, x, y)
        if kind.group == "paper":
            year = one["year"]
            layer = f"regp_basecarto{'250' if z < 11 else '50'}col_{year}"
            return _wms(REGION, layer, box, TRANSPARENT="true")
        if kind.group == "now":
            return _wms(METEOSAT, kind.layer, box, TRANSPARENT="true",
                        TIME=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(one["ts"])))
        if kind.group == "daily":
            return _wms(NASA, kind.layer, box, TRANSPARENT="true", TIME=one["day"])
        name = await self.mosaic(kind.source, one)
        return (f"{PLANETARY}/data/v1/mosaic/{name}/tiles/WebMercatorQuad/{z}/{x}/{y}.png?"
                + urlencode([("collection", kind.source), *drawn(kind, one)]))

    async def get(self, kind: Kind, one: dict[str, Any], z: int, x: int, y: int) -> bytes:
        key = (kind.id, one["id"], z, x, y)
        if key in self.kept:
            self.kept.move_to_end(key)
            return self.kept[key]
        async with self.turn:
            status, body = await self.ask(await self.address(kind, one, z, x, y))
            if status >= 500:  # a service under load: once more, then the map asks again later
                await asyncio.sleep(1)
                status, body = await self.ask(await self.address(kind, one, z, x, y))
        if status in (204, 404) and kind.group == "sharp" and b"search ID" not in body:
            body = EMPTY  # outside the strip that the satellite saw
        elif status != 200 or not body.startswith((b"\x89PNG", b"\xff\xd8")):
            self.mosaics.pop(one["id"], None)
            raise Missing(f"answer {status}")
        self.kept[key] = body
        self.weight += len(body)
        while self.weight > KEPT:
            self.weight -= len(self.kept.popitem(last=False)[1])
        return body

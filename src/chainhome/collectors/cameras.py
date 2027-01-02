"""Public road cameras: where they are and where their pictures can be opened.

Only cameras that their operator publishes on purpose. Nothing is recorded: the page opens a clip
or a picture from the operator when somebody asks, and this program never downloads one.
"""

from __future__ import annotations

import asyncio
import json
import math
import re
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from typing import Any
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import aiohttp

from ..collector import Collector, parse_utc
from ..config import Webcam
from ..db import Batch, Track
from ..geo import distance_km

ITALY = "https://viabilita.autostrade.it/json/webcams.json"
CLIPS = "https://video.autostrade.it/video-mp4_hq/"
ROME = ZoneInfo("Europe/Rome")
CLIP = re.compile(r"[\w-]+(?:/[\w-]+)*\.mp4")
FEW = 0.05
STILL = 2 * 3600  # a camera without a new clip for this long is out of order


def italian(doc: dict[str, Any], now: int) -> list[Track]:
    out = []
    for w in doc["webcams"]:
        clip = ((w.get("frames") or {}).get("V") or {}).get("t_url") or ""
        if not CLIP.fullmatch(clip) or not w.get("n_crd_lat") or not w.get("n_crd_lon"):
            continue
        ts = int(datetime.strptime(f"{w['t_day']} {w['t_time']}", "%d-%m-%Y %H:%M")
                 .replace(tzinfo=ROME).timestamp())
        if now - ts > STILL:
            continue
        out.append(Track(f"it-{w['c_uuid']}", ts, w["n_crd_lat"], w["n_crd_lon"], {
            "name": " ".join((w.get("t_des_pub") or "Camera").split()), "video": CLIPS + clip,
            "operator": "Autostrade per l'Italia",
            "page": "https://www.autostrade.it/it/webcam"}))
    return out


# The other motorways of the north-west, run by companies that share one kind of site: a short clip
# for each camera, made again every few minutes. Their pages give a name and often a kilometre, no
# position: these come from the junctions of the national table, good to a couple of kilometres.
SITES = {
    "a4": ("https://www.satapweb.it", "SATAP"), "a5": ("https://www.sav-a5.it", "SAV"),
    "a6": ("https://www.autostradadeifiori.it", "Autostrada dei Fiori"),
    "a32": ("https://www.sitaf.it", "SITAF"), "a21": ("https://www.autoviapadana.it",
                                                     "Autovia Padana"),
    "a33": ("https://www.asticuneo.it", "Asti-Cuneo"),
    "a10": ("https://www.concessionideltirreno.it", "Concessioni del Tirreno"),
}
SITES["a12"] = SITES["a15"] = SITES["a10"]
FLAT = ("a32", "a10", "a12", "a15")  # their clips are not in a folder for each motorway
PAGES = {"a10": "webcam-a10", "a12": "webcam-a12", "a15": "webcam-a12"}
OTHERS = [line.split("|") for line in """
a4/1147|A4 Torino|45.132|7.730
a4/1109|A4 Volpiano, km 8|45.171|7.808
a4/1130|A4 Chivasso est, km 18|45.222|7.920
a4/1102|A4 Rondissone, km 24|45.239|7.962
a4/1121|A4 Borgo d'Ale, km 36|45.325|8.076
a4/1124|A4 Carisio, km 56|45.438|8.230
a4/1126|A4 Villarboit, km 63|45.452|8.345
a4/1113|A4 Biandrate, km 72|45.467|8.476
a4/1117|A4 Novara ovest, km 82|45.468|8.587
a4/1119|A4 Novara est, km 90|45.468|8.680
a4/1107|A4 Marcallo, km 104|45.489|8.864
a4/1148|A4 Milano, km 121|45.513|9.071
a5/896|A5 Pont-Saint-Martin|45.595|7.786
a5/878|A5 Verrès|45.669|7.684
a5/832|A5 Châtillon|45.748|7.622
a5/879|A5 Nus|45.742|7.481
a5/884|A5 Aosta, funivia di Pila|45.733|7.320
a5/885|A5 Aosta sud|45.730|7.317
a6/443|A6 Torino, km 13|44.853|7.748
a6/476|A6 Marene, km 42|44.588|7.783
a6/477|A6 Fossano, km 49|44.531|7.792
a6/806|A6 Carrù, km 57|44.463|7.834
a6/397|A6 Niella Tanaro, km 71|44.405|7.936
a6/411|A6 Ceva, km 85|44.372|8.065
a6/399|A6 Montezemolo, km 94|44.380|8.140
a6/820|A6 Roccavignale, km 95|44.375|8.155
a6/479|A6 Millesimo, km 97|44.364|8.200
a6/419|A6 Altare, km 112|44.336|8.350
a6/403|A6 Quiliano, km 115|44.325|8.385
a6/433|A6 Savona Zinola, km 123|44.290|8.441
a32/1006|A32 Rosta, galleria La Perosa|45.085|7.460
a32/1009|A32 Avigliana centro|45.092|7.418
a32/1001|A32 Avigliana, verso Torino|45.095|7.392
a32/1002|A32 Avigliana, verso Bardonecchia|45.095|7.391
a32/1008|A32 Susa, galleria Prapontin|45.137|7.095
a32/1003|A32 Salbertrand, verso Torino|45.059|6.867
a32/1004|A32 Salbertrand, verso Bardonecchia|45.058|6.866
a32/1007|A32 Oulx|45.040|6.821
a32/1010|A32 Bardonecchia, svincolo|45.079|6.713
a32/1000|A32 Bardonecchia|45.078|6.712
a32/1005|A32 Traforo del Frejus|45.083|6.711
a21/1264|A21 Caorso|45.057|9.891
a21/1266|A21 bivio per Fiorenzuola|45.063|9.947
a33/511|A33 Sant'Albano Stura|44.476|7.695
a33/569|A33 Cherasco|44.664|7.873
a10/1308|A10 Savona, raccordo per la A6|44.293|8.446
a10/1311|A10 Savona|44.289|8.443
a10/1309|A10 Finale Ligure|44.186|8.304
a10/1312|A10 Finale Ligure, galleria Montegrosso|44.172|8.287
a10/1305|A10 Pietra Ligure|44.154|8.265
a10/1306|A10 Ceriale, area di servizio|44.088|8.206
a10/1301|A10 Albenga|44.066|8.175
a10/1307|A10 Imperia|43.890|8.020
a10/1302|A10 Castellaro, area di servizio|43.860|7.877
a10/1303|A10 Sanremo|43.818|7.732
a10/1304|A10 Bordighera|43.800|7.668
a10/1300|A10 Ventimiglia|43.801|7.600
a10/1310|A10 Ventimiglia, barriera per la Francia|43.800|7.595
a12/TC222|A12 Deiva Marina, km 58|44.262|9.475
a12/TC093|A12 Brugnato, km 72|44.233|9.700
a12/2623|A12 Sarzana, km 106|44.065|10.010
a12/2625|A12 Massa, km 114|44.023|10.099
a15/2654|A15 La Spezia, km 107|44.153|9.903
""".strip().split("\n")]


# Milano Serravalle shows its cameras live, one stream for each name of its four pages. It encodes
# only while somebody looks: here only the pages are read, never a stream. Kilometres are written on
# the pictures; the other positions are those of the junctions.
LIVE = "https://www.serravalle.it"
STREAMS = [line.split("|") for line in """
4/tortona|A7 Tortona, casello|44.909|8.844
4/serravalle|A7 Serravalle Scrivia|44.727|8.857
4/piazza-maggi|A7 Milano, piazza Maggi|45.437|9.169
1/milano|A7 Milano ovest, barriera|45.389|9.139
1/rozzano|A50 Rozzano|45.391|9.153
1/valtidone|A50 Opera, Val Tidone|45.390|9.212
1/sangiuliano|A50 San Giuliano|45.383|9.251
1/nuova-vigevanese|A50 Nuova Vigevanese|45.428|9.077
1/muggiano|A50 Muggiano|45.446|9.074
1/molinodorino|A50 Molino Dorino|45.498|9.067
1/ghisolfa|A50 Cascina Ghisolfa|45.512|9.062
1/terrazzano|A50 Terrazzano|45.541|9.059
2/mecenate|A51 via Mecenate|45.446|9.259
2/forlanini-sud|A51 Forlanini sud|45.460|9.252
2/forlanini-nord|A51 Forlanini nord|45.463|9.251
2/cologno|A51 Cologno Monzese|45.530|9.268
2/brugherio|A51 Brugherio|45.547|9.323
2/agrate|A51 Agrate Brianza|45.575|9.341
3/paderno|A52 Paderno Dugnano|45.558|9.165
3/san-alessandro-monza|A52 Monza, Sant'Alessandro|45.560|9.255
3/sesto-san-giovanni|A52 Sesto San Giovanni|45.547|9.260
""".strip().split("\n")]


class Cameras(Collector):
    name = "cameras"
    interval = 1800
    max_data_age = 2 * 3600
    attribution = ("Autostrade per l'Italia, SATAP, SAV, Autostrada dei Fiori, SITAF, "
                   "Autovia Padana, Asti-Cuneo, Concessioni del Tirreno, Milano Serravalle")

    async def others(self, now: int) -> tuple[list[Track], int]:
        """Only the age of each clip is asked, never the clip."""
        found, silent = [], 0
        for key, name, lat, lon in OTHERS:
            road, number = key.split("/")
            site, operator = SITES[road]
            folder = "" if road in FLAT else f"{road}/"
            clip = f"{site}/wp-content/uploads/webcam/{folder}{number}.mp4"
            try:
                async with self.session.head(
                        clip, timeout=aiohttp.ClientTimeout(total=15)) as response:
                    made = response.headers.get("Last-Modified")
                    ok = response.status == 200 and made
            except (aiohttp.ClientError, TimeoutError):
                ok = None
            if not ok:
                silent += 1
                continue
            ts = int(parsedate_to_datetime(made).timestamp())
            if now - ts <= STILL:
                found.append(Track(f"{road}-{number}", ts, float(lat), float(lon), {
                    "name": name, "video": clip, "operator": operator, "rough": True,
                    "page": f"{site}/{PAGES.get(road, 'webcam')}/"}))
            await asyncio.sleep(0.1)
        return found, silent

    async def live(self, now: int) -> tuple[list[Track], int]:
        """Those that the pages of the operator still offer."""
        found, silent = [], 0
        pages: dict[str, str] = {}
        for key, name, lat, lon in STREAMS:
            page, point = key.split("/")
            address = f"{LIVE}/index.php/pagine/videowall/{page}"
            if page not in pages:
                try:
                    _, body, _ = await self.get(address, timeout=aiohttp.ClientTimeout(total=20))
                    pages[page] = body.decode("utf-8", "replace")
                except (aiohttp.ClientError, TimeoutError):
                    pages[page] = ""
            if not re.search(rf"videowall/{page}/{re.escape(point)}[\"']", pages[page]):
                silent += 1
                continue
            found.append(Track(f"ms-{point}", now, float(lat), float(lon), {
                "name": name, "live": f"{LIVE}/admin/HlsController/get_stream/{point}",
                "operator": "Milano Serravalle - Milano Tangenziali", "rough": True,
                "page": f"{address}/{point}"}))
        return found, silent

    async def collect(self) -> Batch:
        now = int(time.time())
        _, body, _ = await self.get(ITALY)
        doc = json.loads(body)
        found = italian(doc, now)
        if not found:
            raise ValueError(f"no working camera of {len(doc['webcams'])} listed")
        more, silent = await self.others(now)
        live, gone = await self.live(now)
        note = (f"{len(found)} working of {len(doc['webcams'])} listed, {len(more)} of the others, "
                f"{len(live)} live")
        if silent + gone:  # one or two out of order is every day's business, not a fault
            many = silent + gone > FEW * (len(OTHERS) + len(STREAMS))
            note += f"; {'PARTIAL, ' if many else ''}{silent + gone} do not answer"
        return Batch(snapshot=found + more + live, data_ts=now, note=note)


WINDY = "https://api.windy.com/webcams/api/v3/webcams"
SOURCE = "https://www.windy.com/"


class Webcams(Collector):
    """Webcams of weather, rivers, ports, mountains and towns, from Windy. It needs a free key.

    The list is read once a day. The picture is asked for when a card opens, because its address
    is valid for ten minutes only.
    """

    name = "webcams"
    interval = 86400
    max_data_age = 3 * 86400
    attribution = "Webcams provided by windy.com"
    # Windy refuses a circle wider than about 250 km. So, in km: all those close to home, the most
    # popular within 250, and farther away those of six circles around, which together reach 500.
    CIRCLES, AROUND, REACH = (60, 250), 400, 500
    PAGE, MOST, FAR = 50, 1000, 150  # the first two are limits of the free key

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.windy_key)

    async def collect(self) -> Batch:
        c, found, missing = self.config, {}, 0
        for radius in self.CIRCLES:
            found |= await self.circle(c.lat, c.lon, radius, self.MOST)
        for turn in range(0, 360, 60):
            north = self.AROUND * math.cos(math.radians(turn)) / 111.2
            east = self.AROUND * math.sin(math.radians(turn)) / (
                111.2 * math.cos(math.radians(c.lat)))
            try:
                found |= await self.circle(c.lat + north, c.lon + east, 250, self.FAR)
            except (aiohttp.ClientError, TimeoutError):
                missing += 1  # those close to home are worth keeping anyway
        batch = self.build(list(found.values()), int(time.time()))
        if missing:
            batch.note += f"; PARTIAL, {missing} of 6 areas far away do not answer"
        return batch

    async def circle(self, lat: float, lon: float, radius: int, most: int) -> dict[Any, Any]:
        found: dict[Any, Any] = {}
        offset = total = 0
        while offset <= min(total, most):
            params = {
                "nearby": f"{lat:.2f},{lon:.2f},{radius}", "limit": str(self.PAGE),
                "offset": str(offset), "include": "location,categories",
                "sortKey": "popularity", "sortDirection": "desc"}
            _, body, _ = await self.get(
                WINDY, headers={"x-windy-api-key": self.config.windy_key}, params=params)
            doc = json.loads(body)
            total = doc["total"]
            page = doc.get("webcams") or []
            found |= {w["webcamId"]: w for w in page}
            offset += self.PAGE
            await asyncio.sleep(0.5)
            if not page or offset >= total:
                break
        return found

    def build(self, webcams: list[dict[str, Any]], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        for w in webcams:
            place = w.get("location") or {}
            if w.get("status") != "active" or not w.get("lastUpdatedOn") \
                    or place.get("latitude") is None or place.get("longitude") is None:
                continue
            if distance_km(self.config.lat, self.config.lon, place["latitude"],
                           place["longitude"]) > self.REACH:
                continue
            ts = parse_utc(w["lastUpdatedOn"])
            if now - ts > 2 * 86400:
                continue
            batch.snapshot.append(Track(str(int(w["webcamId"])), ts, place["latitude"],
                                        place["longitude"], {
                "name": w["title"], "town": place.get("city"),
                "about": [k["id"] for k in w.get("categories") or []]}))
        if not batch.snapshot:
            raise ValueError("no working webcam")
        batch.note = f"{len(batch.snapshot)} working of {len(webcams)} listed"
        return batch


def windy_view(doc: dict[str, Any], number: str) -> dict[str, Any]:
    """The addresses that the page may open, if they really belong to Windy."""
    def safe(url: Any) -> str | None:
        host = urlsplit(url).hostname if isinstance(url, str) else None
        good = host and url.startswith("https://") and f".{host}".endswith(".windy.com")
        return url if good else None

    images = (doc.get("images") or {}).get("current") or {}
    return {"picture": safe(images.get("preview") or images.get("thumbnail")),
            "day": safe((doc.get("player") or {}).get("day")),
            "page": safe((doc.get("urls") or {}).get("detail")) or f"{SOURCE}webcams/{number}",
            "ts": parse_utc(doc["lastUpdatedOn"]) if doc.get("lastUpdatedOn") else None}


class MyWebcams(Collector):
    """Webcams written by hand in the settings: small weather sites, shelters, towns.

    No picture passes through here. Every hour each owner's server is only asked how old its
    picture is, because a webcam that stopped years ago still answers with its last one.
    """

    name = "my_webcams"
    interval = 3600
    max_data_age = 3 * 3600
    attribution = "The owner written under each picture"

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.my_webcams)

    async def age(self, webcam: Webcam) -> tuple[bool, int | None]:
        """Whether it answers with a picture, and when that was taken, if the server says so."""
        try:
            async with self.session.head(webcam.picture, allow_redirects=True) as answer:
                kind = answer.headers.get("Content-Type", "")
                # Some servers refuse the question but do give the picture.
                works = answer.status in (403, 405, 501) or (
                    answer.status == 200 and kind.startswith("image/"))
                changed = answer.headers.get("Last-Modified") if answer.status == 200 else None
                return works, int(parsedate_to_datetime(changed).timestamp()) if changed else None
        except (aiohttp.ClientError, TimeoutError, ValueError, TypeError):
            return False, None

    async def collect(self) -> Batch:
        now, batch, silent = int(time.time()), Batch(snapshot=[]), []
        answers = await asyncio.gather(*(self.age(w) for w in self.config.my_webcams))
        for i, (w, (works, taken)) in enumerate(zip(self.config.my_webcams, answers, strict=True)):
            if not works:
                silent.append(w.name)
                continue
            batch.snapshot.append(Track(f"mine-{i}", now, w.lat, w.lon, {
                "name": w.name, "operator": w.owner, "pictures": [w.picture], "page": w.page,
                "taken": taken, "mine": True}))
        if not batch.snapshot:
            raise RuntimeError("no webcam answers: " + ", ".join(silent))
        batch.data_ts = now
        batch.note = f"{len(batch.snapshot)} webcams" + (
            f"; PARTIAL, no picture from {', '.join(silent)}" if silent else "")
        return batch

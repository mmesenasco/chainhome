"""Public road cameras: where they are and where their pictures can be opened.

Only cameras that their operator publishes on purpose. Nothing is recorded: the page opens a clip
or a picture from the operator when somebody asks, and this program never downloads one.
"""

from __future__ import annotations

import asyncio
import json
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

ITALY = "https://viabilita.autostrade.it/json/webcams.json"
CLIPS = "https://video.autostrade.it/video-mp4_hq/"
FINLAND = "https://tie.digitraffic.fi/api/weathercam/v1/stations"
PICTURES = "https://weathercam.digitraffic.fi/"
ROME = ZoneInfo("Europe/Rome")
CLIP = re.compile(r"[\w-]+(?:/[\w-]+)*\.mp4")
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


def finnish(doc: dict[str, Any], now: int) -> list[Track]:
    out = []
    for f in doc["features"]:
        p = f["properties"]
        views = [x["id"] for x in p["presets"] if x["inCollection"]
                 and re.fullmatch(r"C\d+", x["id"])]
        if p["collectionStatus"] != "GATHERING" or not views or not p.get("dataUpdatedTime"):
            continue
        ts = parse_utc(p["dataUpdatedTime"])
        if now - ts > STILL:
            continue
        lon, lat = f["geometry"]["coordinates"][:2]
        out.append(Track(f"fi-{p['id']}", ts, lat, lon, {
            "name": p["name"].replace("_", " "), "operator": "Fintraffic, CC BY 4.0",
            "pictures": [f"{PICTURES}{v}.jpg" for v in views[:4]],
            "page": "https://liikennetilanne.fintraffic.fi/"}))
    return out


class Cameras(Collector):
    name = "cameras"
    interval = 1800
    max_data_age = 2 * 3600
    attribution = "Autostrade per l'Italia; Fintraffic / digitraffic.fi, CC BY 4.0"

    async def collect(self) -> Batch:
        now = int(time.time())
        batch = Batch(snapshot=[], data_ts=now)
        notes, missing = [], []
        for country, url, read, headers in (
            ("Italy", ITALY, italian, {}),
            ("Finland", FINLAND, finnish, {"Digitraffic-User": "chainhome"}),
        ):
            try:
                _, body, _ = await self.get(url, headers=headers)
                found = read(json.loads(body), now)
                if not found:
                    raise ValueError("no camera")
                batch.snapshot += found
                notes.append(f"{len(found)} in {country}")
            except Exception as exc:
                missing.append(f"{country} {type(exc).__name__}")
        if not batch.snapshot:
            raise RuntimeError("; ".join(missing))
        batch.note = ", ".join(notes) + (
            f"; PARTIAL, missing {', '.join(missing)}" if missing else "")
        return batch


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
    CIRCLES = (60, 250)  # km: everything close to home, then the most popular farther away
    PAGE, MOST = 50, 1000  # limits of the free key

    def enabled(self) -> bool:
        return super().enabled() and bool(self.config.windy_key)

    async def collect(self) -> Batch:
        c, found = self.config, {}
        for radius in self.CIRCLES:
            offset = total = 0
            while offset <= min(total, self.MOST):
                params = {
                    "nearby": f"{c.lat:.2f},{c.lon:.2f},{radius}", "limit": str(self.PAGE),
                    "offset": str(offset), "include": "location,categories",
                    "sortKey": "popularity", "sortDirection": "desc"}
                _, body, _ = await self.get(
                    WINDY, headers={"x-windy-api-key": c.windy_key}, params=params)
                doc = json.loads(body)
                total = doc["total"]
                page = doc.get("webcams") or []
                found |= {w["webcamId"]: w for w in page}
                offset += self.PAGE
                if not page or offset >= total:
                    break
                await asyncio.sleep(0.5)
        return self.build(list(found.values()), int(time.time()))

    def build(self, webcams: list[dict[str, Any]], now: int) -> Batch:
        batch = Batch(snapshot=[], data_ts=now)
        for w in webcams:
            place = w.get("location") or {}
            if w.get("status") != "active" or not w.get("lastUpdatedOn") \
                    or place.get("latitude") is None or place.get("longitude") is None:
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

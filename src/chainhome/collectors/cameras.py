"""Public road cameras: where they are and where their pictures can be opened.

Only cameras that their operator publishes on purpose. Nothing is recorded: the page opens a clip
or a picture from the operator when somebody asks, and this program never downloads one.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..collector import Collector, parse_utc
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

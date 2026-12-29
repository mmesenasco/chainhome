"""Where the network physically is: data centres, masts and telephone exchanges.

From OpenStreetMap, through a public Overpass server, once a week. It is what volunteers have
drawn: many masts are missing, and few say whose they are.
"""

from __future__ import annotations

import json
import time
from typing import Any

from ..collector import Collector
from ..db import Batch, Track
from ..geo import distance_km

SERVERS = ("https://overpass.private.coffee/api/interpreter",
           "https://overpass-api.de/api/interpreter")
CARRIES = {"mobile_phone": "mobile phone", "television": "television", "radio": "radio",
           "microwave": "radio links", "internet": "internet", "amateur_radio": "amateur radio"}
CENTRES_KM, MASTS_KM = 250, 40


def kind(tags: dict[str, str]) -> str:
    what = tags.get("telecom")
    return what if what in ("data_center", "exchange") else "mast"


class Telecom(Collector):
    name = "telecom"
    interval = 7 * 86400
    max_data_age = 30 * 86400
    attribution = "OpenStreetMap contributors, ODbL, through Overpass"

    def query(self) -> str:
        at = f"{self.config.lat:.2f},{self.config.lon:.2f}"  # about a kilometre: no need for more
        near, far = f"(around:{MASTS_KM * 1000},{at})", f"(around:{CENTRES_KM * 1000},{at})"
        return ("[out:json][timeout:60];("
                f"nwr{far}[telecom=data_center];nwr{near}[telecom=exchange];"
                f'nwr{near}[man_made~"^(mast|tower)$"]["tower:type"=communication];'
                f"nwr{near}[man_made=communications_tower];);out center tags;")

    async def collect(self) -> Batch:
        problems = []
        for server in SERVERS:
            try:
                async with self.session.post(server, data={"data": self.query()}) as response:
                    response.raise_for_status()
                    doc = json.loads(await response.read())
                if doc.get("remark"):  # out of time or memory: answers 200 with a part
                    raise RuntimeError(doc["remark"][:120])
                return self.build(doc["elements"], int(time.time()))
            except Exception as exc:
                problems.append(f"{server.split('/')[2]} {type(exc).__name__} {exc}"[:120])
        raise RuntimeError("no Overpass server answered: " + "; ".join(problems))

    def build(self, elements: list[dict[str, Any]], now: int) -> Batch:
        if not elements:
            raise RuntimeError("OpenStreetMap has nothing here")
        kept: list[Track] = []
        # Buildings first: the same data centre is often drawn as a building and as a point.
        for e in sorted(elements, key=lambda e: e["type"] == "node"):
            place, tags = e.get("center", e), e["tags"]
            what, lat, lon = kind(tags), place["lat"], place["lon"]
            name = tags.get("name") or tags.get("ref") or ""
            if what == "data_center" and any(
                    t.data["what"] == what and distance_km(lat, lon, t.lat, t.lon) < 0.15
                    and (not name or not t.data["name"] or name == t.data["name"]) for t in kept):
                continue
            kept.append(Track(
                f"{e['type'][0]}{e['id']}", now, lat, lon,
                data={"layer": "telecom", "what": what, "name": name[:80],
                      "operator": (tags.get("operator") or "")[:80],
                      "height": (tags.get("height") or "")[:12],
                      "carries": [v for k, v in CARRIES.items()
                                  if tags.get(f"communication:{k}", "no") != "no"],
                      "url": f"https://www.openstreetmap.org/{e['type']}/{e['id']}"}))
        many = [sum(t.data["what"] == w for t in kept)
                for w in ("data_center", "mast", "exchange")]
        return Batch(snapshot=kept, data_ts=now, note=f"{many[0]} data centres within "
                     f"{CENTRES_KM} km, {many[1]} masts and {many[2]} exchanges "
                     f"within {MASTS_KM} km")

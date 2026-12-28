"""Mesh nodes from a local MeshMonitor (4.13 or later), read-only.

Node positions give away where people live, so this source is private: it is stored, but the API
leaves it out unless CHAINHOME_EXPOSE_PRIVATE is true.
"""

from __future__ import annotations

import json
import time

from ..collector import Collector
from ..db import Batch, Sample, Track

ACTIVE = 2 * 3600


class MeshMonitor(Collector):
    name = "meshmonitor"
    interval = 300
    max_data_age = 6 * 3600
    private = True
    attribution = "Local MeshMonitor"

    def enabled(self) -> bool:
        c = self.config
        return super().enabled() and bool(c.meshmonitor_url and c.meshmonitor_token)

    async def collect(self) -> Batch:
        c = self.config
        _, body, _ = await self.get(
            f"{c.meshmonitor_url}/api/v1/sources/{c.meshmonitor_source}/nodes",
            headers={"Authorization": f"Bearer {c.meshmonitor_token}"},
        )
        return self.build(body, int(time.time()))

    def build(self, body: bytes, now: int) -> Batch:
        doc = json.loads(body)
        if not doc.get("success"):
            raise ValueError(f"MeshMonitor: {doc.get('error', 'unexpected reply')}")
        batch = Batch()
        active = 0
        for node in doc["data"]:
            heard = node.get("lastHeard") or 0
            heard = int(heard / 1000 if heard > 1e11 else heard)
            if not heard or heard > now + 3600:  # nodes with a wrong clock
                continue
            batch.data_ts = max(batch.data_ts or 0, heard)
            active += now - heard <= ACTIVE
            lat, lon = node.get("latitude"), node.get("longitude")
            if lat is None or lon is None or (lat == 0 and lon == 0):
                continue
            batch.tracks.append(Track(
                entity=str(node["nodeId"]), ts=heard, lat=lat, lon=lon,
                data={"name": node.get("longName") or node.get("name"), "snr": node.get("snr"),
                      "battery": node.get("batteryLevel"), "hops": node.get("hopsAway")},
            ))
        batch.samples = [
            Sample("nodes/active", now, active), Sample("nodes/known", now, len(doc["data"])),
        ]
        batch.note = f"{active} of {len(doc['data'])} nodes active"
        return batch

"""Where the electricity is missing, from the map that e-distribuzione publishes for its customers.

It is the service behind their public map, read without a key; it is not documented and may
change. It is refreshed every half hour, so it is read no more often. Some points stand for one
customer: they are added up by place, and the position is rounded, before anything is stored.
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from ..collector import Collector
from ..db import Batch, Event, Sample, Track
from ..geo import distance_km

URL = ("https://dpa-portalgis.enel.com/server/rest/services/Hosted/"
       "ITA_power_cut_map_layer_View/FeatureServer/0/query")
FIELDS = ("objectid1,causa_disalimentazione,num_cli_disalim,descrizione_territoriale,comune,"
          "provincia,data_interruzione,data_prev_ripristino,dataultimoaggiornamento,"
          "latitudine,longitudine")
ROME = ZoneInfo("Europe/Rome")
PAGE, PAGES = 1000, 20
NEAR = 60  # km
HOME = 25  # km: the cuts that make one situation
TREND = 24  # readings of each cut that are kept, half a day
LEAST = 50  # customers: a fault that leaves out fewer is not told as an event


def clock(text: str | None) -> int | None:
    """'29/12/2026 08:00' in Italian time; None for 'Intervento in corso' and the like."""
    try:
        return int(datetime.strptime(text or "", "%d/%m/%Y %H:%M").replace(tzinfo=ROME).timestamp())
    except ValueError:
        return None


def severity(customers: int) -> int:
    return 3 if customers >= 10_000 else 2 if customers >= 1000 else 1


class PowerCuts(Collector):
    name = "power_cuts"
    interval = 1800
    max_data_age = 2 * 3600
    sample_days = 365
    local = True
    attribution = "e-distribuzione, public map of the interruptions"

    async def collect(self) -> Batch:
        rows: list[dict[str, Any]] = []
        for page in range(PAGES):
            _, body, _ = await self.get(URL, params={
                "where": "1=1", "outFields": FIELDS, "returnGeometry": "false", "f": "json",
                "orderByFields": "objectid1", "resultOffset": str(page * PAGE),
                "resultRecordCount": str(PAGE)})
            doc = json.loads(body)
            if "features" not in doc:  # errors come with a status of 200
                raise RuntimeError(str(doc.get("error") or doc)[:200])
            rows += [f["attributes"] for f in doc["features"]]
            if not doc.get("exceededTransferLimit"):
                break
        return self.build(rows, int(time.time()))

    def build(self, rows: list[dict[str, Any]], now: int) -> Batch:
        groups: dict[tuple, list[dict[str, Any]]] = {}
        for r in rows:
            if r["latitudine"] and r["longitudine"] and (r["num_cli_disalim"] or 0) > 0:
                fault = r["causa_disalimentazione"] != "Lavoro Programmato"
                groups.setdefault((r["comune"], fault), []).append(r)
        # Nothing at all in the whole of Italy is a fault of the map, not a quiet day.
        if not groups:
            raise ValueError("the map of the interruptions is empty")
        before = {r["entity"]: json.loads(r["data"]).get("trend") or [] for r in self.db.rows(
            "SELECT entity, data FROM snapshot WHERE source=?", (self.name,))}
        batch = Batch(snapshot=[], data_ts=max(
            clock(r["dataultimoaggiornamento"]) or 0 for r in rows) or None)
        total = {True: 0, False: 0}
        close = {True: 0, False: 0}
        home = 0
        for (town, fault), found in groups.items():
            customers = sum(r["num_cli_disalim"] for r in found)
            lat = round(sum(r["latitudine"] for r in found) / len(found), 2)
            lon = round(sum(r["longitudine"] for r in found) / len(found), 2)
            began = min((t for r in found if (t := clock(r["data_interruzione"]))), default=now)
            ends = [clock(r["data_prev_ripristino"]) for r in found]
            name = str(found[0]["descrizione_territoriale"] or "").title()
            km = distance_km(self.config.lat, self.config.lon, lat, lon)
            data = {"layer": "power_cut", "name": name, "province": found[0]["provincia"],
                    "fault": fault, "customers": customers, "since": began,
                    # One place may have several repairs: the last one counts, if all are known.
                    "until": max(ends) if all(ends) else None}
            entity, ts = f"{town}-{'fault' if fault else 'works'}", batch.data_ts or now
            if km <= NEAR and fault:  # how many were without power at each reading
                data["trend"] = [x for x in before.get(entity, []) if began - 1800 <= x[0] < ts
                                 ][1 - TREND:] + [[ts, customers]]
            batch.snapshot.append(Track(entity,
                                        batch.data_ts or now, lat, lon, data))
            total[fault] += customers
            if km > NEAR:
                continue
            close[fault] += customers
            home += customers if fault and km <= HOME else 0
            if fault and customers >= LEAST:
                batch.events.append(Event(
                    uid=f"{town}-{began}", kind="power_cut", ts=began, lat=lat, lon=lon,
                    severity=severity(customers),
                    title=f"Power cut at {name}: {customers} customers",
                    data={k: data[k] for k in ("name", "customers", "until")}))
        ts = batch.data_ts or now
        for fault, word in ((True, "fault"), (False, "works")):
            batch.samples += [Sample(f"{word}/italy", ts, total[fault]),
                              Sample(f"{word}/near", ts, close[fault])]
        batch.samples.append(Sample("fault/home", ts, home))
        batch.note = (f"{total[True]} customers without power for faults and {total[False]} for "
                      f"works in Italy, {close[True]} and {close[False]} within {NEAR} km")
        return batch

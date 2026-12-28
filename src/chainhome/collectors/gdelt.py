"""GDELT 2.0 event files, one every 15 minutes. It measures media attention, not facts.

The classifier is automatic and often wrong about a single article (a piece on a drowned medieval
town is filed as armed conflict), so single events have severity 0. Only volumes are meaningful.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import UTC, datetime, timedelta

from ..collector import Collector
from ..db import Batch, Event, Sample

BASE = "https://data.gdeltproject.org/gdeltv2"
STEP = timedelta(minutes=15)
MAX_CATCH_UP = 12  # files fetched per run after a gap
VIOLENT = {"18": "assault", "19": "armed conflict", "20": "mass violence"}  # CAMEO root codes
MIN_MENTIONS = 5

# GDELT uses FIPS 10-4 country codes, not ISO.
COUNTRIES = dict(
    AL="Albania", AU="Austria", BO="Belarus", BE="Belgium", BK="Bosnia", BU="Bulgaria",
    HR="Croatia", CY="Cyprus", EZ="Czechia", DA="Denmark", EN="Estonia", FI="Finland",
    FR="France", GG="Georgia", GM="Germany", GR="Greece", HU="Hungary", IC="Iceland",
    EI="Ireland", IT="Italy", KV="Kosovo", LG="Latvia", LH="Lithuania", LU="Luxembourg",
    MK="North Macedonia", MT="Malta", MD="Moldova", MJ="Montenegro", NL="Netherlands",
    NO="Norway", PL="Poland", PO="Portugal", RO="Romania", RS="Russia", RI="Serbia",
    LO="Slovakia", SI="Slovenia", SP="Spain", SW="Sweden", SZ="Switzerland", TU="Turkey",
    UP="Ukraine", UK="United Kingdom",
)


def latest_stamp(lastupdate: str) -> datetime:
    name = lastupdate.split()[2].rsplit("/", 1)[1]
    return datetime.strptime(name[:14], "%Y%m%d%H%M%S").replace(tzinfo=UTC)


def pending(latest: datetime, last_done: str | None) -> list[datetime]:
    """Files still to read, oldest first. After a long gap only the newest are caught up."""
    if not last_done:
        return [latest]
    done = datetime.fromisoformat(last_done)
    out = []
    while latest > done and len(out) < MAX_CATCH_UP:
        out.append(latest)
        latest -= STEP
    return out[::-1]


def parse_export(blob: bytes, stamp: datetime) -> Batch:
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        text = zf.read(zf.namelist()[0]).decode("utf-8", "replace")
    ts = int(stamp.timestamp())
    batch = Batch(data_ts=ts)
    totals = {c: [0, 0, 0] for c in COUNTRIES}
    # GDELT also files events under old dates found in the text; those are not news.
    oldest = (stamp - timedelta(days=2)).strftime("%Y%m%d")
    for r in csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
        if len(r) != 61:
            raise ValueError(f"unexpected GDELT row with {len(r)} columns")
        country = r[53]
        if country not in totals or r[1] < oldest:
            continue
        articles = int(r[33] or 0)
        totals[country][0] += 1
        if r[29] == "4":  # material conflict
            totals[country][1] += 1
            totals[country][2] += articles
        if r[28] in VIOLENT and int(r[31] or 0) >= MIN_MENTIONS and r[56] and r[57]:
            batch.events.append(Event(
                uid=r[0], kind="news_violence", ts=ts, severity=0,
                lat=float(r[56]), lon=float(r[57]),
                title=f"Reported {VIOLENT[r[28]]}: {r[52]}",
                data={"country": COUNTRIES[country], "code": r[26], "mentions": int(r[31] or 0),
                      "articles": articles, "tone": round(float(r[34] or 0), 1), "url": r[60]},
            ))
    for country, values in totals.items():
        for series, value in zip(("events", "conflict", "conflict_articles"), values, strict=True):
            batch.samples.append(Sample(f"{series}/{country}", ts, value))
    return batch


class Gdelt(Collector):
    name = "gdelt"
    interval = 900
    max_data_age = 3600
    attribution = "The GDELT Project"

    async def collect(self) -> Batch:
        _, body, _ = await self.get(f"{BASE}/lastupdate.txt")
        latest = latest_stamp(body.decode())
        files = pending(latest, self.db.get_state("gdelt.last"))
        merged = Batch(data_ts=int(latest.timestamp()))
        missing = 0
        for stamp in files:
            async with self.session.get(f"{BASE}/{stamp:%Y%m%d%H%M%S}.export.CSV.zip") as resp:
                if resp.status == 404 and stamp != latest:  # GDELT skips a file now and then
                    missing += 1
                    continue
                resp.raise_for_status()
                part = parse_export(await resp.read(), stamp)
            merged.events += part.events
            merged.samples += part.samples
        if files:
            # Stored before the marker moves: a crash in between only repeats work.
            self.db.store(self.name, merged, private=self.private)
            self.db.set_state("gdelt.last", latest.isoformat())
        merged.note = f"{len(files) - missing} files, {len(merged.events)} violent events reported"
        return merged

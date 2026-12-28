"""Archive of the raw volumes of the two Arpa Piemonte weather radars.

Arpa keeps only the last hour online, so whatever is not saved is lost. Files are ODIM HDF5 2.4,
one per scan every 5 minutes, holding every variable. They are stored untouched, and the newest are
also turned into the pictures shown on the map.
"""

from __future__ import annotations

import asyncio
import os
import re
import shutil
import struct
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

from .. import radar
from ..collector import Collector
from ..db import Batch, Sample

BASE = "https://www.arpa.piemonte.it/rischi_naturali/radar"
RADARS = {"sett": "PAGZ42", "bric": "PAGZ41"}  # Monte Settepani, Bric della Croce
SITES = {  # name, latitude, longitude, range in km
    "sett": ("Monte Settepani", 44.245, 8.197777, 172.5),
    "bric": ("Bric della Croce", 45.034173, 7.732724, 170.0),
}
GRID = radar.Grid.around([site[1:] for site in SITES.values()])
FRAME_HOURS = 24
FRAMES_PER_RUN = 36  # after a restart the missing pictures are made a few at a time
FRAME = re.compile(r"(\d{10})_([a-z-]+)\.png")
SIGNATURE = b"\x89HDF\r\n\x1a\n"


def list_scans(html: str, station: str) -> list[tuple[str, datetime]]:
    """All-variable files only; names with a variable suffix are the older format."""
    names = sorted(set(re.findall(rf"\b{station}_C_PIEM_\d{{14}}\.h5\b", html)))
    return [
        (n, datetime.strptime(n[-17:-3], "%Y%m%d%H%M%S").replace(tzinfo=UTC)) for n in names
    ]


def hdf5_complete(path: Path) -> bool:
    """Compare the end-of-file address in the HDF5 superblock with the real size.

    A scan can be listed while Arpa is still writing it. A truncated file has a valid start, so
    checking the signature alone is not enough.
    """
    size = path.stat().st_size
    with path.open("rb") as fh:
        head = fh.read(64)
    if len(head) < 64 or not head.startswith(SIGNATURE):
        return False
    version = head[8]
    if version in (0, 1):
        if head[13] != 8:
            return False
        offset = 40 if version == 0 else 44
    elif version in (2, 3):
        if head[9] != 8:
            return False
        offset = 28
    else:
        return False
    (end,) = struct.unpack_from("<Q", head, offset)
    return size >= end > 0


def prune(root: Path, keep_days: int, max_bytes: float, now: float | None = None) -> int:
    """Delete the oldest scans past the age or size limit. Returns the bytes kept."""
    now = now or time.time()
    files = sorted(
        ((p.stat().st_mtime, p.stat().st_size, p) for p in root.rglob("*.h5")), reverse=True
    )
    kept = 0
    for mtime, size, path in files:
        if now - mtime > keep_days * 86400 or kept + size > max_bytes:
            path.unlink()
        else:
            kept += size
    for part in root.rglob("*.part"):
        if now - part.stat().st_mtime > 3600:
            part.unlink()
    return kept


def frames(folder: Path) -> list[tuple[int, list[str], Path]]:
    """Pictures on disk, oldest first: time, radars that took part, file."""
    found = [(m, p) for p in folder.glob("*.png") if (m := FRAME.fullmatch(p.name))]
    return sorted((int(m[1]), m[2].split("-"), p) for m, p in found)


def draw_frames(
    root: Path, folder: Path, home: tuple[float, float], batch: Batch, now: int | None = None
) -> tuple[int, int]:
    """Draw what is missing for the last day, newest first, and drop older pictures."""
    now = now or int(time.time())
    folder.mkdir(parents=True, exist_ok=True)
    oldest = now - FRAME_HOURS * 3600
    scans: dict[int, dict[str, Path]] = {}
    for name in RADARS:
        for path in (root / name).rglob("*.h5"):
            ts = int(path.stat().st_mtime)
            if ts >= oldest:  # both radars start together, a few seconds apart at most
                scans.setdefault(round(ts / 300) * 300, {})[name] = path
    done = {}
    for ts, names, path in frames(folder):
        if ts < oldest:
            path.unlink()
        else:
            done[ts] = (names, path)
    made = broken = 0
    for ts in sorted(scans, reverse=True):
        before, old = done.get(ts, ([], None))
        if set(scans[ts]) <= set(before):
            continue
        if made >= FRAMES_PER_RUN:
            break
        layers = {}
        for name, path in sorted(scans[ts].items()):
            try:
                layers[name] = radar.column_maximum(path, GRID)
            except Exception:  # an odd file must not stop the archive
                broken += 1
        if not set(layers) - set(before):
            continue
        picture = radar.despeckle(radar.merge(list(layers.values())))
        target = folder / f"{ts}_{'-'.join(layers)}.png"
        part = target.with_suffix(".part")
        part.write_bytes(radar.png(picture))
        part.replace(target)
        if old and old != target:
            old.unlink(missing_ok=True)
        made += 1
        distance = radar.ground_distance(GRID, *home)
        for km in (10, 50):
            # Zero means "nothing seen". A home outside the radars' reach has no series at all.
            if any(radar.covers(site, home, km) for site in SITES.values()):
                value = radar.peak(np.where(distance <= km, picture, np.nan))
                batch.samples.append(Sample(f"max_dbz/{km}km", ts, value))
    return made, broken


class ArpaRadar(Collector):
    name = "arpa_radar"
    interval = 600  # two scans per run; they stay online for an hour
    max_data_age = 1800
    attribution = "Arpa Piemonte (radars in acceptance testing, data provided as is)"
    local = True

    async def collect(self) -> Batch:
        root = self.config.radar_dir
        root.mkdir(parents=True, exist_ok=True)
        batch = Batch()
        saved, incomplete, errors = 0, 0, []
        for site, station in RADARS.items():
            try:
                _, body, _ = await self.get(f"{BASE}/{site}/")
                scans = list_scans(body.decode("utf-8", "replace"), station)
                if not scans:
                    raise ValueError("no scans listed")
                for name, when in scans:
                    target = root / site / f"{when:%Y/%m/%d}" / name
                    if target.exists():
                        ok = True
                    else:
                        self._check_space()
                        ok = await self._download(f"{BASE}/{site}/{name}", target, when)
                        saved += ok
                        incomplete += not ok
                    if ok:
                        batch.data_ts = max(batch.data_ts or 0, int(when.timestamp()))
            except Exception as exc:  # one radar down must not cost us the other
                errors.append(f"{site}: {type(exc).__name__}: {exc}")
        if len(errors) == len(RADARS):
            raise RuntimeError("; ".join(errors))
        kept = await asyncio.to_thread(
            prune, root, self.config.radar_retention_days, self.config.radar_max_gb * 1e9
        )
        batch.samples.append(Sample("archive_bytes", int(time.time()), kept))
        made, broken = await asyncio.to_thread(
            draw_frames, root, self.config.frames_dir, (self.config.lat, self.config.lon), batch
        )
        batch.note = f"{saved} new scans, archive {kept / 1e9:.2f} GB"
        if made:
            batch.note += f", {made} pictures"
        if broken:
            batch.note += f", {broken} unreadable"
        if incomplete:
            batch.note += f", {incomplete} still being written"
        if errors:
            batch.note += "; PARTIAL " + "; ".join(errors)
        return batch

    def _check_space(self) -> None:
        free = shutil.disk_usage(self.config.data_dir).free / 1e9
        if free < self.config.min_free_gb:
            raise OSError(f"only {free:.1f} GB free, archive paused")

    async def _download(self, url: str, target: Path, when: datetime) -> bool:
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_suffix(".part")
        try:
            async with self.session.get(url) as resp:
                if resp.status == 404:  # rotated out since we read the list
                    return False
                resp.raise_for_status()
                with part.open("wb") as fh:  # noqa: ASYNC230 - short local writes
                    async for chunk in resp.content.iter_chunked(1 << 18):
                        fh.write(chunk)
            if not hdf5_complete(part):
                return False
            # The scan time as mtime keeps retention independent of download time.
            stamp = when.timestamp()
            part.replace(target)
            os.utime(target, (stamp, stamp))
            return True
        finally:
            part.unlink(missing_ok=True)

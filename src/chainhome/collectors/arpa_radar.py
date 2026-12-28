"""Archive of the raw volumes of the two Arpa Piemonte weather radars.

Arpa keeps only the last hour online, so whatever is not saved is lost. Files are ODIM HDF5 2.4,
one per scan every 5 minutes, holding every variable. They are stored untouched: reading them is
a job for later analysis.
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

from ..collector import Collector
from ..db import Batch, Sample

BASE = "https://www.arpa.piemonte.it/rischi_naturali/radar"
RADARS = {"sett": "PAGZ42", "bric": "PAGZ41"}  # Monte Settepani, Bric della Croce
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
        for radar, station in RADARS.items():
            try:
                _, body, _ = await self.get(f"{BASE}/{radar}/")
                scans = list_scans(body.decode("utf-8", "replace"), station)
                if not scans:
                    raise ValueError("no scans listed")
                for name, when in scans:
                    target = root / radar / f"{when:%Y/%m/%d}" / name
                    if target.exists():
                        ok = True
                    else:
                        self._check_space()
                        ok = await self._download(f"{BASE}/{radar}/{name}", target, when)
                        saved += ok
                        incomplete += not ok
                    if ok:
                        batch.data_ts = max(batch.data_ts or 0, int(when.timestamp()))
            except Exception as exc:  # one radar down must not cost us the other
                errors.append(f"{radar}: {type(exc).__name__}: {exc}")
        if len(errors) == len(RADARS):
            raise RuntimeError("; ".join(errors))
        kept = await asyncio.to_thread(
            prune, root, self.config.radar_retention_days, self.config.radar_max_gb * 1e9
        )
        batch.samples.append(Sample("archive_bytes", int(time.time()), kept))
        batch.note = f"{saved} new scans, archive {kept / 1e9:.2f} GB"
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

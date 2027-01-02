import asyncio
import os
import time
from dataclasses import replace
from datetime import UTC, datetime

import h5py
import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer
from conftest import FIXTURES

from chainhome.collectors import arpa_radar
from chainhome.collectors.arpa_radar import ArpaRadar, hdf5_complete, list_scans, prune

NAME = "PAGZ42_C_PIEM_20261228105502.h5"


@pytest.fixture(params=["earliest", "latest"])  # both superblock layouts
def volume(request, tmp_path):
    path = tmp_path / "volume.h5"
    with h5py.File(path, "w", libver=request.param) as f:
        f["x"] = list(range(5000))
    return path


def test_lists_only_complete_format_files():
    html = (FIXTURES / "radar_index.html").read_text()
    assert list_scans(html, "PAGZ42") == [(NAME, datetime(2026, 12, 28, 10, 55, 2, tzinfo=UTC))]
    assert list_scans(html, "PAGZ41") == []


def test_detects_truncated_files(volume):
    assert hdf5_complete(volume)
    data = volume.read_bytes()
    volume.write_bytes(data[:-100])
    assert not hdf5_complete(volume)
    volume.write_bytes(b"<html>error</html>")
    assert not hdf5_complete(volume)


def test_prune_by_age_and_size(tmp_path):
    now = time.time()
    for age_days in (0, 1, 2, 30):
        path = tmp_path / f"{age_days}.h5"
        path.write_bytes(b"x" * 100)
        os.utime(path, (now - age_days * 86400 - 1,) * 2)
    assert prune(tmp_path, keep_days=14, max_bytes=250) == 200
    assert sorted(p.name for p in tmp_path.glob("*.h5")) == ["0.h5", "1.h5"]


def test_download_retries_a_file_still_being_written(config, db, volume, monkeypatch):
    config = replace(config, radar_retention_days=36_500)  # the scan is of December 2026
    whole = volume.read_bytes()
    body = {"data": whole[:-50]}

    async def index(request):
        name = NAME if request.match_info["radar"] == "sett" else NAME.replace("42", "41", 1)
        return web.Response(text=f'<a href="{name}">')

    async def download(request):
        return web.Response(body=body["data"])

    async def scenario():
        app = web.Application()
        app.add_routes([web.get("/{radar}/", index), web.get("/{radar}/{name}", download)])
        async with TestServer(app) as server, ClientSession() as session:
            monkeypatch.setattr(arpa_radar, "BASE", str(server.make_url("")).rstrip("/"))
            collector = ArpaRadar(config, db, session)
            first = await collector.collect()
            assert "2 still being written" in first.note and first.data_ts is None
            assert not list(config.radar_dir.rglob("*.*"))
            body["data"] = whole
            assert "2 new scans" in (await collector.collect()).note
            assert "0 new scans" in (await collector.collect()).note

    asyncio.run(scenario())
    saved = config.radar_dir / "sett/2026/12/28" / NAME
    assert saved.read_bytes() == whole

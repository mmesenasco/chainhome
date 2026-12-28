"""Lightning and clouds, read from pictures."""

import asyncio
import io
import time

import numpy as np
import pytest
from PIL import Image
from test_map import ask

from chainhome import radar
from chainhome.collectors.satellite import (
    FLASHES,
    Clouds,
    Lightning,
    NotReady,
    draw_clouds,
    read_flashes,
)
from chainhome.db import Batch, Cell
from chainhome.here import look

BOX = (radar.mercator_x(8), radar.mercator_y(44), radar.mercator_x(10), radar.mercator_y(46))


def png(array, mode="RGBA"):
    out = io.BytesIO()
    Image.fromarray(array.astype(np.uint8), mode).save(out, "PNG")
    return out.getvalue()


def test_flashes_are_read_from_the_colour():
    picture = np.zeros((200, 200, 4))
    picture[100, 100] = [*FLASHES[6], 255]
    picture[100, 101] = [*FLASHES[2], 255]  # the same tenth of a degree: the strongest counts
    picture[0, 0] = [*FLASHES[19], 255]
    picture[50, 50] = [*FLASHES[5], 90]  # a soft edge, not a flash
    found = read_flashes(png(picture), BOX)
    assert found == {"45.0,9.0": 7, "46.0,8.0": 20}
    assert read_flashes(png(np.zeros((20, 20, 4))), BOX) == {}


def test_clouds_are_clear_where_warm():
    picture = Image.open(io.BytesIO(draw_clouds(png(np.array([[40, 250]]), "L")))).convert("RGBA")
    assert [picture.getpixel((x, 0))[3] for x in (0, 1)] == [0, 215]


def test_one_storm_is_one_event(config, db):
    source, t = Lightning(config, db, None), 1_800_000_000
    batch, storm = source.build([(t, {"45.2,8.9": 2, "50.0,20.0": 9}), (t + 300, {})], None)
    [event] = batch.events
    assert (event.severity, event.ts, event.data["peak"]) == (1, t, 2)
    batch, storm = source.build([(t + 1500, {"44.9,8.9": 6})], storm)
    [again] = batch.events
    assert again.uid == event.uid and again.severity == 2 and again.data["peak"] == 6
    batch, _ = source.build([(t + 9000, {"45.2,8.9": 1})], storm)
    assert batch.events[0].uid != event.uid
    near = [s.value for s in batch.samples if s.series == "places/near"]
    assert near == [1]


def test_missing_times_are_skipped(config, db, monkeypatch):
    monkeypatch.setattr("chainhome.collectors.satellite.asyncio.sleep", lambda s: _nothing())
    source = Lightning(config, db, None)
    now = int(time.time()) // 300 * 300
    last = now - 600

    async def newest():
        return last

    async def picture(ts):
        if ts == now - 1800:
            raise NotReady("a hole")
        # The service repeats the picture before for a time it does not have.
        return str(ts - 300 if ts == now - 900 else ts).encode()

    monkeypatch.setattr(source, "newest", newest)
    monkeypatch.setattr(source, "picture", picture)
    times = [now - ts for ts, _ in asyncio.run(source.news(now, 2400, 20))]
    assert times == [2400, 2100, 1500, 1200, 600]
    db.set_state("lightning.last", source.pending)
    assert asyncio.run(source.news(now, 2400, 20)) == []
    last = now
    assert [ts for ts, _ in asyncio.run(source.news(now, 2400, 20))] == [now - 300, now]


async def _nothing():
    return None


def test_lightning_reaches_the_page_and_leaves_gnss_alone(config, db):
    now = int(time.time())
    db.store("lightning", Batch(cells=[Cell("45.0,9.0", now - 600, 7, 0, 0),
                                       Cell("45.0,-9.0", now - 60, 3, 0, 0)]), private=False)
    clouds = Clouds(config, db, None)
    folder = config.data_dir / "clouds"
    folder.mkdir()
    (folder / "1800000000.png").write_bytes(b"x")
    (_, flashes), (_, cells), (_, past), (_, sky) = ask(
        config, db, "/api/lightning", "/api/cells", "/api/replay?hours=6", "/api/clouds",
        collectors=[clouds])
    assert flashes["flashes"] == [[now - 600, 45, 9, 7], [now - 60, 45, -9, 3]]
    assert cells["features"] == [] and past["gnss"] == []
    assert len(past["lightning"]["flashes"]) == 2
    assert sky["frames"] == [{"ts": 1800000000, "url": "/api/clouds/1800000000.png"}]
    assert sky["corners"][0] == pytest.approx([-25, 72], abs=0.01)
    [item] = look(db, 45.1, 9.0, 50, now - 3600, now, set())["items"]
    assert (item["kind"], item["km"]) == ("lightning", 11.1)


def test_cells_of_one_source_can_be_kept_for_less(db):
    now = 1_800_000_000
    for source in ("lightning", "adsb_area"):
        db.store(source, Batch(cells=[Cell("45,9", now - 20 * 86400, 1, 0, 1)]), private=False)
    db.prune(730, 180, now=now, cell_days={"lightning": 14})
    assert [r["source"] for r in db.rows("SELECT source FROM cells")] == ["adsb_area"]

"""Who flies, and where the labels of the aircraft go."""

import asyncio
import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import operators
from chainhome.db import Batch, Track
from chainhome.web import build_app

STATIC = Path(operators.__file__).parent / "static"


@pytest.mark.parametrize(("address", "land"), [
    ("33ffe1", "IT"), ("300000", "IT"), ("33ffff", "IT"), ("340000", "ES"), ("ae014e", "US"),
    ("4d0285", "LU"), ("000001", None), ("ffffff", None), ("~29abc", None), ("4d0400", None)])
def test_the_country_of_an_address(address, land):
    assert operators.country(address) == land


def test_blocks_do_not_overlap():
    assert all(a[1] < b[0] for a, b in zip(operators.BLOCKS, operators.BLOCKS[1:], strict=False))


def test_the_operator_comes_with_the_track_and_owners_do_not(config, db):
    now = int(time.time())
    db.store("aircraft_list", Batch(reference={"3b7ba8": {"operator": "Securite Civile"},
                                               "3b0001": {"operator": "Private"}}),
             private=False, now=now)
    db.store("adsb_military", Batch(tracks=[Track(e, now, 45, 9, d) for e, d in (
        ("3b7ba8", {}), ("3b0001", {"flight": "ABC1"}), ("33ffe1", {"flight": "IAM1497"}),
        ("33ffe2", {"flight": "IAMXY"}))]), private=False, now=now)

    async def scenario():
        async with TestClient(TestServer(build_app(config, db, []))) as client:
            return await (await client.get("/api/tracks")).json()
    seen = {f["properties"]["entity"]: f["properties"]
            for f in asyncio.run(scenario())["features"]}
    assert seen["3b7ba8"]["operator"] == "Securite Civile"
    assert "operator" not in seen["3b0001"] and seen["3b0001"]["country"] == "FR"
    assert seen["33ffe1"]["operator"] == "Italian Air Force"
    assert "operator" not in seen["33ffe2"]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_labels_keep_apart(tmp_path):
    for name in ("signs.js", "glyphs.js"):
        (tmp_path / name).write_text((STATIC / name).read_text("utf-8"))
    (tmp_path / "package.json").write_text('{"type": "module"}')
    (tmp_path / "tags.mjs").write_text((STATIC / "tags.js").read_text("utf-8"))
    (tmp_path / "check.mjs").write_text("""
      const { arrange } = await import("./tags.mjs");
      const sizes = [[130, 60], [70, 21]], walls = [[0, 0, 300, 600]];
      const items = Array.from({ length: 40 }, (_, i) => (
        { id: `a${i}`, x: 250 + (i * 137) % 740, y: 30 + (i * 89) % 540, sizes }));
      const first = arrange(items, walls, [1000, 600]);
      const again = arrange(items.map((i) => ({ ...i, x: i.x + 1 })), walls, [1000, 600], first);
      const crowd = Array.from({ length: 30 }, (_, i) => ({ id: `c${i}`, x: 600 + i % 6,
        y: 300 + i % 5, sizes }));
      const lost = crowd.find((c) => !arrange(crowd, [], [1000, 600]).has(c.id)).id;
      const chosen = arrange(crowd, [], [1000, 600], new Map(), lost).get(lost);
      const rest = arrange([{ id: "s", x: 500, y: 300, sizes, small: true },
        { id: "m", x: 700, y: 300, sizes: [], mute: true }], [], [1000, 600]);
      console.log(JSON.stringify({ small: rest.get("s").size, mute: rest.has("m"),
        boxes: [...first.values()].map((s) => s.at),
        hidden: items.filter((i) => i.x < 300).map((i) => first.has(i.id)),
        kept: [...first].filter(([id, s]) => again.get(id)?.place === s.place).length,
        count: first.size, chosen }));
    """)
    done = subprocess.run([shutil.which("node"), tmp_path / "check.mjs"],  # noqa: S603
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    boxes = out["boxes"]
    for i, a in enumerate(boxes):
        assert a[0] >= 300 and a[1] >= 0 and a[2] <= 1000 and a[3] <= 600
        for b in boxes[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]
    assert len(boxes) > 15 and not any(out["hidden"])
    assert out["kept"] > 0.8 * out["count"]  # they do not dance when the map moves
    assert out["chosen"]["size"] == 0
    assert out["small"] == 1 and not out["mute"]

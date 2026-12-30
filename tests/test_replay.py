"""Playing back the recent past, and the shape of the panel."""

import re
import time
from pathlib import Path

from test_map import ask

from chainhome.collectors.meshmonitor import MeshMonitor
from chainhome.collectors.sirens import Sirens, regions
from chainhome.db import Batch, Cell, Sample, Track

STATIC = Path(__file__).parent.parent / "src/chainhome/static"
APP = (STATIC / "app.js").read_text("utf-8")


def test_replay_joins_sources_and_keeps_privacy(config, db):
    now = int(time.time())
    db.store("adsb_military", Batch(tracks=[
        Track("a", now - 3000, 45, 9, {"track": 90, "role": "tanker"}),
        Track("a", now - 100000, 45, 9, {})]), private=False)
    db.store("adsb_area", Batch(tracks=[Track("a", now - 2000, 45, 9.5, {"role": "tanker"})],
                                cells=[Cell("45,9", now - 60, 9, 9, 3),
                                       Cell("46,9", now - 60, 9, 9, 1)]), private=False)
    db.store("openwaters_ais", Batch(tracks=[
        Track("b", now - 1000, 44, 9, {"cog": 10, "why": "listed"})]), private=False)
    db.store("meshmonitor", Batch(tracks=[Track("node", now, 44.9, 8.9, {})]), private=True)
    db.store("arpa_rivers", Batch(samples=[Sample("level_m/1", now - 60, 1.5),
                                           Sample("other/1", now - 60, 1.5)]), private=False)
    db.store("sirens", Batch(samples=[
        Sample("alert/UA-46", now - 200000, 1), Sample("alert/UA-46", now - 100000, 2),
        Sample("alert/UA-46", now - 60, 0)]), private=False)
    [(_, doc)] = ask(config, db, "/api/replay?hours=24",
                     collectors=[MeshMonitor(config, db, None)])
    plane, boat = doc["movers"]
    assert plane["points"] == [[now - 3000, 9, 45, 90], [now - 2000, 9.5, 45, None]]
    assert (boat["entity"], boat["points"][0][3], boat["data"]["why"]) == ("b", 10, "listed")
    assert [g[1] for g in doc["gnss"]] == ["45,9"]
    assert doc["levels"] == {"arpa_rivers level_m/1": [[now - 60, 1.5]]}
    assert doc["alerts"] == {"UA-46": [[now - 100000, 2], [now - 60, 0]]}


def test_a_week_is_thinned_out(config, db):
    now = int(time.time()) // 1800 * 1800
    db.store("adsb_military", Batch(tracks=[
        Track("a", now - 300 * i, 45, 9, {}) for i in range(60)]), private=False)
    [(_, day), (_, week)] = ask(config, db, "/api/replay?hours=24", "/api/replay?hours=168")
    assert len(day["movers"][0]["points"]) == 60
    assert 10 <= len(week["movers"][0]["points"]) <= 11


def test_alert_history_is_written_only_when_it_changes(config, db):
    quiet = {r["code"]: {"whole": False, "districts": 0, "since": None, "level": None}
             for r in regions()}
    source = Sirens(config, db, None)

    def changes(state, opened):
        batch, opened = source.build(state, opened, 1_800_000_000)
        return {s.series: s.value for s in batch.samples if s.series != "count/regions"}, opened

    first, opened = changes(quiet, {})
    assert len(first) == 27
    lviv = quiet | {"UA-46": {"whole": True, "districts": 0, "since": 1_799_999_000,
                              "level": "red"}}
    assert changes(lviv, opened)[0] == {"alert/UA-46": 2}
    assert changes(quiet, opened)[0] == {}


def test_every_layer_is_in_one_group_and_views_name_real_layers():
    layers = re.findall(r'^  \{ id: "(\w+)", label', APP.split("const GROUPS")[0], re.M)
    groups = APP.split("const GROUPS = [")[1].split("];\n")[0]
    listed = [x for part in re.findall(r"layers: \[(.*?)\]", groups)
              for x in re.findall(r'"(\w+)"', part)]
    assert sorted(listed) == sorted(layers)
    views = APP.split("const VIEWS = {")[1].split("\n};")[0]
    named = {x for part in re.findall(r"on: \[(.*?)\]", views)
             for x in re.findall(r'"(\w+)"', part)}
    assert named <= set(layers)
    short = APP.split("const SHORT = {")[1].split("};")[0]
    assert sorted(re.findall(r'(\w+): "', short)) == sorted(layers)


def test_every_line_of_a_legend_can_filter():
    block = APP.split("const LAYERS = [")[1].split("// How the panel lists")[0]
    entry = r'\["[^"]+", (?:"#\w+"|[A-Z][\w.]*(?:\[\d\])?)'
    assert len(re.findall(entry + ", ", block)) > 25
    assert not re.findall(entry + r"\]", block)  # a colour without its test


def test_the_radar_is_a_page_of_its_own_made_of_real_steps():
    """Only the distance chooses: from Europe to the house, each scale names steps that exist."""
    themes = (STATIC / "themes.js").read_text("utf-8")
    radar = (STATIC / "radar.js").read_text("utf-8")
    steps = {name: re.search(rf"^const {name} = (?:(?:\w+\()+|{{\n  id: )\"([\w-]+)\"",
                             themes, re.M)[1]
             for group in re.findall(r"stages: \[([^]]*)\]", themes) for name in group.split(", ")}
    known = {f"{theme}/{steps[name]}" for theme, group in re.findall(
        r'\{ id: "(\w+)", short: .*?stages: \[([^]]*)\]', themes) for name in group.split(", ")}
    scales = re.findall(r"^  (\w+): \[(\[.*)\],$", radar, re.M)
    assert [name for name, _ in scales] == ["europe", "north", "zone", "around", "home"]
    for _, parts in scales:
        assert set(re.findall(r'"(\w+/[\w-]+)"', parts)) <= known
    assert '  radar: { label' not in APP

"""What the page of the settings can change, and what it cannot."""

import asyncio
import json
from dataclasses import replace

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import settings
from chainhome.__main__ import load
from chainhome.collectors import ALL
from chainhome.config import Config
from chainhome.names import GROUPS, KEYS, NAMES
from chainhome.web import RESTART, build_app


def test_every_source_has_a_name():
    assert set(NAMES) == {c.name for c in ALL}
    assert {g for g, *_ in NAMES.values()} == set(GROUPS)
    assert {s for *_, sources in KEYS for s in sources} <= set(NAMES)


def ask(config, db, body=None, **kwargs):
    async def scenario():
        app = build_app(config, db, [c for cls in ALL if (c := cls(config, db, None)).enabled()])
        async with TestClient(TestServer(app)) as client:
            if body is None:
                return 200, await (await client.get("/api/settings")).json(), False
            response = await client.put("/api/settings", json=body, **kwargs)
            text = await response.text()
            await asyncio.sleep(0.5)
            return response.status, text, app[RESTART].is_set()
    return asyncio.run(scenario())


def test_home_moves_and_comes_back(config, db):
    db.set_state("fuel.day", "x")
    db.set_state("tomtom.used", "{}")
    status, _, again = ask(config, db, {"LAT": "45.10", "LON": "9.20"})
    assert status == 200 and again
    moved = load()
    assert (moved.lat, moved.lon) == (45.1, 9.2)
    assert db.get_state("version") == "" and db.get_state("fuel.day") is None
    assert db.get_state("tomtom.used") == "{}"  # the free readings already used stay used
    assert ask(moved, db, {"LAT": None, "LON": None})[0] == 200
    assert load().lat == config.lat


def test_nothing_is_a_choice_too(config, db):
    assert ask(config, db, {"TRIPS": "", "DISABLED": "gdelt,ioda"})[0] == 200
    assert load().trips == () and load().disabled == {"gdelt", "ioda"}
    _, doc, _ = ask(load(), db)
    assert doc["saved"] == ["DISABLED", "TRIPS"]
    shown = {s["id"]: s["on"] for g in doc["groups"] for s in g["sources"]}
    assert not shown["gdelt"] and shown["ingv"] and "situations" not in shown


@pytest.mark.parametrize("body", [
    {"LAT": "95", "LON": "9"}, {"LAT": "", "LON": "9"}, {"LAT": "nan", "LON": "9"},
    {"TRIPS": "Milano|x|9"}, {"DISABLED": "nonsense"}, {"WINDY_KEY": "stolen"}, {},
    {"HOST": "0.0.0.0"}, {"STATIONS": 3}, {"STATIONS": "x" * 5000}, ["LAT"]])
def test_wrong_values_change_nothing(config, db, body):
    status, _, again = ask(config, db, body)
    assert status == 400 and not again and not settings.path().exists()


def test_only_from_the_page_and_only_if_open(config, db):
    away = {"headers": {"Origin": "https://elsewhere.example"}}
    assert ask(config, db, {"TRIPS": ""}, **away)[0] == 403
    assert ask(replace(config, settings=False), db, {"TRIPS": ""})[0] == 403
    assert not settings.path().exists()


def test_the_keys_are_never_told(config, db):
    _, doc, _ = ask(replace(config, tomtom_key="secret-one", windy_key="secret-two"), db)
    assert "secret" not in json.dumps(doc)
    assert [k["present"] for k in doc["keys"]][:3] == [True, True, False]


def test_a_broken_file_never_stops_the_program(config):
    for text in ("not json", '["LAT"]', '{"LAT": "abc", "LON": "9"}', '{"DISABLED": "gone,ingv"}'):
        settings.path().write_text(text)
        assert load().lat == config.lat
    assert load().disabled == {"ingv"}


def test_the_environment_is_read_when_nothing_is_saved(config, monkeypatch):
    monkeypatch.setenv("CHAINHOME_SETTINGS", "false")
    monkeypatch.setenv("CHAINHOME_LAT", "44.5")
    assert Config.from_env().lat == 44.5 and not Config.from_env().settings

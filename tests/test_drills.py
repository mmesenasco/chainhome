"""The drills: what the rules and the alerts do in emergencies that never happened."""

import pytest
from test_map import ask

from chainhome.drills import DRILLS, catalogue, play


def told(run, what=None):
    return [(s["minute"], m) for s in run["steps"] for m in s["messages"]
            if what in (None, m["what"])]


@pytest.mark.parametrize("name", DRILLS)
@pytest.mark.parametrize("italian", [True, False])
def test_every_drill_plays_and_ends(config, name, italian):
    run = play(name, config, "more", False, italian)
    assert run["steps"][0]["minute"] == 0
    starts, ends = told(run, "start"), told(run, "over")
    assert {m["id"] for _, m in ends} <= {m["id"] for _, m in starts}
    assert all(m["title"] and m["message"] for _, m in starts + ends)


@pytest.mark.parametrize(("name", "kind", "within", "house"), [
    ("blackout", "power", 15, 2), ("quake", "quake", 5, 2), ("flood", "flood", 300, 1),
    ("storm", "storm", 60, 2), ("fire", "fire", 75, 1)])
def test_the_first_alert_comes_in_time(config, name, kind, within, house):
    run = play(name, config, "more", True, True)
    minute, first = next((t, m) for t, m in told(run, "start") if m["kind"] == kind)
    assert minute <= within
    assert max(s["house"] for s in run["steps"]) >= house and first["kind"] == kind


def test_a_false_alarm_rings_nobody(config):
    run = play("truck", config, "more", False, True)
    assert told(run) == []


def test_a_shake_understood_later_is_the_same_earthquake(config):
    run = play("quake", config, "few", True, True)
    assert len({m["id"] for _, m in told(run)}) == 1
    assert [m["what"] for _, m in told(run)][:2] == ["start", "worse"]


def test_a_flood_zone_makes_it_worse_for_the_house(config):
    worst = [max(s["house"] for s in play("flood", config, "few", True, True, zone=z)["steps"])
             for z in (0, 2)]
    assert worst[0] < worst[1]


def test_at_night_only_what_is_serious_rings(config):
    assert not told(play("storm", config, "few", True, True, hour=2), "start")
    assert told(play("quake", config, "few", True, True, hour=2), "start")


def test_the_page_asks_for_them(config, db):
    [(_, names)] = ask(config, db, "/api/drills?lang=it")
    assert names == catalogue(True)
    [(_, run)] = ask(config, db, "/api/drills/blackout?lang=it&rule=few&night=true")
    assert run["id"] == "blackout" and run["steps"]
    assert db.rows("SELECT * FROM situations") == []  # the real data are not touched

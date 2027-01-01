"""What has changed in the last hours, from what was recorded."""

from __future__ import annotations

import json

from test_map import ask

from chainhome.changes import changes
from chainhome.db import Batch, Event, Place, Sample

NOW = 1_798_818_000
HOUR = 3600


def notice(uid, road, text, km=10, what="hazard", severity=1, **more):
    return Event(uid=uid, kind="road", ts=NOW - 5 * HOUR, severity=severity, lat=44.9 + km / 111.2,
                 lon=8.86, title=f"{road}: {text}", data={"road": road, "text": text, "what": what,
                                                          "closed": False} | more)


def run(db, source, at, *events, samples=(), places=()):
    db.store(source, Batch(events=list(events), samples=list(samples), places=list(places)),
             private=False, now=at)


def told(db, config, hours=3):
    return changes(db, config, NOW, hours)["list"]


def test_a_notice_that_is_rewritten_is_still_the_same(db, config):
    queue = {"what": "queue", "severity": 0}
    run(db, "roads", NOW - 4 * HOUR, notice("a", "A7 Milano-Genova", "code per 1 km", **queue),
        notice("old", "A21 Torino-Brescia", "incidente", what="accident"))
    run(db, "roads", NOW, notice("b", "A7 Milano-Genova", "code per 3 km", **queue),
        notice("new", "A26 Genova-Gravellona", "incidente", 20, what="accident",
               start=NOW - 600),
        notice("late", "A4 Torino-Trieste", "incidente", 40, what="accident",
               start=NOW - 6 * HOUR))
    # The A21 was last heard four hours ago, before the time that is compared.
    assert [(o["way"], o["title"][:3]) for o in told(db, config)] == [("new", "A26")]
    assert {(o["way"], o["title"][:3]) for o in told(db, config, 12)} == {
        ("new", "A26"), ("new", "A7 "), ("new", "A4 ")}


def test_over_when_it_is_no_longer_heard(db, config):
    gone = notice("x", "A7 Milano-Genova", "incidente", what="accident")
    run(db, "roads", NOW - 4 * HOUR, gone)
    run(db, "roads", NOW - 2 * HOUR, gone)
    run(db, "roads", NOW, notice("y", "A21 Torino-Brescia", "incidente", 5, what="accident"))
    assert [(o["way"], o["title"][:3]) for o in told(db, config)] == [("over", "A7 ")]
    # When the source itself has been silent for hours nothing is said to be over.
    assert changes(db, config, NOW + 5 * HOUR, 3)["list"] == []


def test_the_same_wind_on_many_roads_is_one_thing(db, config):
    run(db, "roads", NOW, *(notice(f"w{i}", road, "vento forte tra X e Y", 30 + i, start=NOW - 900)
                            for i, road in enumerate(("A7 Milano-Genova", "A12 Genova-Rosignano",
                                                      "A10 Genova-Ventimiglia"))),
        notice("street", "Genova Via Sparta", "incidente a Via Sparta", 55, what="accident",
               start=NOW - 900))
    [one] = told(db, config)
    assert (one["what"], one["sky"], one["roads"]) == ("sky", "wind", ["A7", "A12", "A10"])


def test_rivers_trains_and_warnings(db, config):
    river = Place("level_m/1", "Serravalle Scrivia", 44.7, 8.9, {
        "river": "Scrivia", "thresholds": [1.0, 2.0, 3.0]})
    run(db, "arpa_rivers", NOW, places=[river], samples=[
        Sample("level_m/1", NOW - 4 * HOUR, 0.8), Sample("level_m/1", NOW - 600, 1.2)])
    run(db, "trains", NOW, samples=[Sample("late", NOW - 3 * HOUR - 60, 9),
                                    Sample("late", NOW - 60, 2)])
    warning = Event(uid="w", kind="weather_alert", ts=NOW - 600, severity=2, lat=44.9, lon=8.8,
                    title="x", data={"valid": "2027-01-02"})
    run(db, "dpc_bulletin", NOW - 600, warning)
    found = {o["what"]: o for o in told(db, config)}
    assert (found["river"]["way"], found["river"]["was"], found["river"]["level"]) == (
        "worse", 0, 1)
    assert (found["trains"]["way"], found["trains"]["old"], found["trains"]["new"]) == (
        "better", 9, 2)
    assert (found["alert"]["old"], found["alert"]["new"], found["alert"]["day"]) == (
        0, 2, "2027-01-02")


def test_the_answer_of_the_server(db, config):
    [(_, doc)] = ask(config, db, "/api/changes?hours=12")
    assert doc["hours"] == 12 and doc["list"] == [] and json.dumps(doc)

"""What is measured now against the same hour of the days before."""

import re
import time
from pathlib import Path

from test_map import ask

from chainhome import normal
from chainhome.collectors import ALL
from chainhome.db import Batch, Sample

DAY = 86400
WEDNESDAY = 1798023600  # 2026-12-23 11:00 UTC
SIRENS = next(m for m in normal.MEASURES if m.key == "sirens")
MILITARY = next(m for m in normal.MEASURES if m.key == "military")


def test_the_day_of_the_constant():
    assert time.gmtime(WEDNESDAY).tm_wday == 2


def past(days, value, now=WEDNESDAY):
    return [(now - k * DAY - 600, value + k % 3) for k in days]


def test_nothing_is_judged_before_enough_days():
    found = normal.judge(SIRENS, [(WEDNESDAY, 20), *past(range(1, 10), 5)], WEDNESDAY)
    assert (found["level"], found["days"], found["needed"]) == (None, 9, 10)
    assert "usual" not in found


def test_more_less_and_as_usual():
    before = past(range(1, 20), 9)
    for value, level in ((30, 1), (10, 0), (1, -1), (14, 0)):
        found = normal.judge(SIRENS, [(WEDNESDAY, value), *before], WEDNESDAY)
        assert (found["level"], found["usual"]) == (level, 10), value


def test_a_single_wild_day_does_not_move_the_usual():
    rows = [(WEDNESDAY, 30), *past(range(1, 15), 9), (WEDNESDAY - 15 * DAY - 60, 900)]
    assert normal.judge(SIRENS, rows, WEDNESDAY)["level"] == 1


def test_working_days_are_compared_with_working_days():
    rows = [(WEDNESDAY, 50)]
    for k in range(1, 29):
        weekend = time.gmtime(WEDNESDAY - k * DAY).tm_wday >= 5
        rows.append((WEDNESDAY - k * DAY, 10 if weekend else 50))
    found = normal.judge(MILITARY, rows, WEDNESDAY)
    assert (found["level"], found["usual"], found["days"]) == (0, 50, 19)  # a holiday among them
    saturday = WEDNESDAY + 3 * DAY
    found = normal.judge(MILITARY, [(t + 3 * DAY, v) for t, v in rows], saturday)
    assert found["usual"] == 50  # moved by three days: its weekends are now the old working days


def test_a_quiet_source_is_left_out():
    assert normal.judge(SIRENS, past(range(1, 20), 9), WEDNESDAY) is None


def test_only_the_same_hours_are_read(config, db):
    now = int(time.time())
    db.store("sirens", Batch(samples=[
        Sample("count/regions", now - 60, 9), Sample("count/regions", now - 5 * 3600, 99),
        *(Sample("count/regions", now - k * DAY - 3600, 8) for k in range(1, 12)),
        *(Sample("count/regions", now - k * DAY - 12 * 3600, 99) for k in range(1, 12))]),
        private=False)
    [(answer, doc)] = ask(config, db, "/api/normal")
    assert answer.status == 200
    [found] = doc["measures"]
    assert (found["key"], found["value"], found["usual"], found["level"]) == ("sirens", 9, 8, 0)


def test_every_measure_has_a_source_and_words():
    names = {c.name for c in ALL}
    folder = Path(normal.__file__).parent
    words = (folder / "static" / "themes.js").read_text("utf-8")
    words = words[words.index("const MEASURED = {"):words.index("const against")]
    for m in normal.MEASURES:
        assert m.source in names
        assert re.search(rf"\b{m.key}: \[", words), m.key
    used = re.findall(r'usual: "(\w+)"', (folder / "static" / "themes.js").read_text("utf-8"))
    assert used
    assert set(used) <= {m.key for m in normal.MEASURES}

"""The desk: which facts are listed, in which order, and the page that shows them."""

import json
import re
import shutil
import subprocess

import pytest
from test_map import ask

from chainhome.web import STATIC

NODE = shutil.which("node")
SETUP = """
Object.defineProperty(globalThis, "navigator",
  { value: { language: "it-IT" }, configurable: true });
const made = () => ({ style: {}, dataset: {}, setAttribute() {}, append() {}, replaceChildren() {},
  addEventListener() {}, classList: { add() {}, toggle() {} } });
globalThis.document = { createElement: made, createElementNS: made };
const { facts, hours, inOrder, situationsAt, why, NEEDS } = await import("./facts.js");
const now = Math.floor(Date.now() / 1000), home = [8.86, 44.9];
const at = (km) => ({ type: "Point", coordinates: [8.86, 44.9 + km / 111.2] });
const notice = (uid, km, what, road, more = {}) => ({
  type: "Feature", geometry: at(km), properties: { uid, kind: "road", what, road,
  text: `${what} su ${road}`, ts: now - 600, ...more } });
const sit = (id, kind, km, more = {}) => ({ id, kind, lat: 44.9 + km / 111.2, lon: 8.86, level: 2,
  house: 1, sure: 1, top: 2, start: now - 3000, seen: now - 300, closed: null,
  proofs: [], story: [],
  facts: { what: "accident", road: "A7", km, customers: 90, name: "Novi" }, ...more });
const fc = (...features) => ({ type: "FeatureCollection", features });
"""


def run(tmp_path, code):
    for path in STATIC.glob("*.js"):
        shutil.copy(path, tmp_path)
    (tmp_path / "package.json").write_text('{"type": "module"}')
    (tmp_path / "check.js").write_text(SETUP + code)
    done = subprocess.run([NODE, tmp_path / "check.js"],  # noqa: S603
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_page_loads_only_its_own_files(config, db):
    [(response, page)] = ask(config, db, "/desk")
    policy = response.headers["Content-Security-Policy"]
    assert "script-src 'self';" in policy
    for link in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert (STATIC / link.removeprefix("/static/")).is_file(), link
    script = (STATIC / "desk.js").read_text("utf-8")
    for name in re.findall(r'from "\./([^"]+)"', script):
        assert (STATIC / name).is_file(), name
    assert set(re.findall(r'href: "(/[^"]*)"', script)) == {"/", "/expert", "/status"}


@pytest.mark.skipif(not NODE, reason="needs node")
def test_grave_first_then_near(tmp_path):
    out = run(tmp_path, """
      const events = fc(notice("far", 50, "accident", "A7"), notice("near", 9, "queue", "A21"),
        notice("mid", 30, "queue", "A26"), notice("gone", 5, "cleared", "A7"),
        notice("away", 90, "accident", "A4"));
      const list = facts({ events }, home);
      const ids = (l) => l.map((f) => f.id);
      const near = list.find((f) => f.id === "road-near");
      const same = { [near.id]: { ts: now, tone: near.tone } },
        milder = { [near.id]: { ts: now, tone: "quiet" } };
      console.log(JSON.stringify({ ids: ids(list), seen: ids(inOrder(list, same)),
        worse: ids(inOrder(list, milder)), why: why(list[0]), needs: NEEDS }));
    """)
    assert out["ids"] == ["road-far", "road-near", "road-mid"]
    assert out["seen"] == ["road-far", "road-mid", "road-near"]
    assert out["worse"] == out["ids"]  # it has become worse since it was seen
    assert out["why"] == "In lista perché grave, a 50 km da casa."
    assert not {"jams", "trips"} & set(out["needs"])  # TomTom counts its free readings


@pytest.mark.skipif(not NODE, reason="needs node")
def test_a_situation_takes_in_its_own_signals(tmp_path):
    out = run(tmp_path, """
      const events = fc(notice("a", 31, "accident", "A7"), notice("b", 15, "queue", "A26"));
      const situations = { open: [sit(1, "road", 30)], closed: [], blind: [] };
      console.log(JSON.stringify(facts({ events, situations }, home).map((f) => [f.id, f.kind])));
    """)
    assert sorted(out) == [["road-b", "road"], ["sit-1", "road"]]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_an_earlier_hour(tmp_path):
    out = run(tmp_path, """
      const then = now - 7200, doc = { open: [sit(1, "road", 5, { start: now - 60 })], blind: [],
        closed: [sit(2, "power", 5, { start: now - 9000, closed: now - 3600 }),
                 sit(3, "power", 5, { start: now - 20000, closed: now - 9000 })] };
      const bars = hours({ events: fc(notice("a", 5, "queue", "A7", { ts: then }),
        notice("b", 200, "queue", "A7", { ts: then })), situations: null }, home, now);
      const was = situationsAt(doc, then);
      console.log(JSON.stringify({ then: was.open.map((s) => s.id), bars: bars.length,
        sum: bars.reduce((n, h) => n + h.n, 0),
        listed: facts({ situations: was }, home, true).map((f) => f.id) }));
    """)
    assert out == {"then": [2], "bars": 24, "sum": 1, "listed": ["sit-2"]}


@pytest.mark.skipif(not NODE, reason="needs node")
def test_trains_a_few_minutes_late_are_no_facts(tmp_path):
    out = run(tmp_path, """
      const train = (n, late) => ({ n, kind: "REG", from: "Tortona", to: "Novi", origin: true, late,
        stops: [["Tortona", now - 600], ["Novi", now + 600]], hops: [[0, now - 600, now + 600]] });
      const running = { trains: [train("1", 6), train("2", 25)],
        ways: [[[8.86, 44.9], [8.8, 44.8], [8.79, 44.76]]] };
      console.log(JSON.stringify(facts({ running }, home).map((f) => f.id)));
    """)
    assert out == ["train-2"]

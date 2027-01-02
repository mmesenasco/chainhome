"""The desk: which facts are listed, in which order, and the page that shows them."""

import json
import re
import shutil
import subprocess
import time

import pytest
from test_map import ask

from chainhome.db import Batch, Event
from chainhome.web import STATIC

NODE = shutil.which("node")
SETUP = """
Object.defineProperty(globalThis, "navigator",
  { value: { language: "it-IT" }, configurable: true });
const made = () => ({ style: {}, dataset: {}, firstChild: { style: {} }, setAttribute() {},
  append() {},
  replaceChildren() {},
  addEventListener() {}, classList: { add() {}, toggle() {} } });
globalThis.document = { createElement: made, createElementNS: made };
const { NEEDS, counts, facts, find, rough, situationsAt, step, understand, why } =
  await import("./facts.js");
const { cameras, past, weather } = await import("./around.js");
const { PANELS, glide, stream, tell, watched } = await import("./panels.js");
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
    places = re.findall(r'\["(/[a-z]*)", (?:L\(|ROOM)', (STATIC / "nav.js").read_text("utf-8"))
    assert places == ["/desk", "/", "/expert", "/status", "/settings"]
    for place in places:  # the bar is the same on every page, and each of its addresses answers
        [(_, body)] = ask(config, db, place)
        assert "Chainhome" in body


@pytest.mark.skipif(not NODE, reason="needs node")
def test_how_serious_and_how_near_count_together(tmp_path):
    out = run(tmp_path, """
      const events = fc(notice("far", 50, "accident", "A7"), notice("near", 9, "queue", "A21"),
        notice("mid", 30, "queue", "A26"), notice("gone", 5, "cleared", "A7"),
        notice("away", 90, "accident", "A4"),
        notice("light", 20, "other", "A26"), notice("street", 20, "other", "SP10"));
      const list = facts({ events }, home);
      const ids = (l) => l.map((f) => f.id);
      console.log(JSON.stringify({ ids: ids(list), parts: list[2].parts.map((f) => f.id),
        title: list[2].title, why: why(list[1]), needs: NEEDS }));
    """)
    assert out["ids"] == ["road-near", "road-far", "way-A26"]
    assert out["parts"] == ["road-mid", "road-light"]  # one line for each motorway
    assert out["title"] == "Coda, avviso, A26"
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
      const data = { events: fc(notice("b", 200, "queue", "A7")), situations: doc };
      const bars = counts(data, home, now, (at) => rough(data, at), 7);
      const was = situationsAt(doc, then);
      console.log(JSON.stringify({ then: was.open.map((s) => s.id), bars: bars.length,
        now: bars.at(-1).n,
        most: Math.max(...bars.slice(0, -1).map((h) => h.n)),
        listed: facts({ situations: was }, home, true).map((f) => f.id) }));
    """)
    assert out == {"then": [2], "bars": 24, "now": 7, "most": 1, "listed": ["sit-2"]}


@pytest.mark.skipif(not NODE, reason="needs node")
def test_one_late_train_is_no_fact_but_a_line_is(tmp_path):
    out = run(tmp_path, """
      const stops = ["Milano Centrale", "Pavia", "Voghera", "Tortona", "Genova"];
      const train = (n, late) => ({ n, kind: "REG", from: stops[0], to: stops[4], origin: true,
        late, stops: stops.map((s, i) => [s, now - 600 + i * 1200]),
        hops: [[0, now - 600, now + 600]] });
      const ways = [[[8.86, 44.9], [8.8, 44.8], [8.79, 44.76]]];
      const list = (...late) => facts({ running: { ways,
        trains: late.map((m, i) => train(String(i), m)) } }, home);
      const [line] = list(25, 12, 0, 40, 2);
      console.log(JSON.stringify({ one: list(6, 45), few: list(15, 15, 15, 0, 0, 0, 0, 0),
        id: line.id, title: line.title, line: line.line, told: line.mark.stories.length }));
    """)
    assert out["one"] == [] and out["few"] == []
    assert out["id"] == "line-Milano-Genova" and out["title"] == "Ritardi sulla Milano-Genova"
    assert out["line"] == "3 treni su 5 con almeno 10 minuti, il peggiore 40" and out["told"] == 3


@pytest.mark.skipif(not NODE, reason="needs node")
def test_a_dozen_houses_far_away_are_no_fact(tmp_path):
    out = run(tmp_path, """
      const { weigh } = await import("./facts.js");
      const cut = (name, km, customers) => ({ type: "Feature", geometry: at(km), properties: {
        entity: name, name, customers, province: "AL", fault: true, since: now - 900 } });
      const cuts = fc(cut("small", 50, 13), cut("door", 5, 13), cut("large", 50, 400));
      const w = (tone, km, mark = {}) => weigh({ tone, km, mark });
      console.log(JSON.stringify({ ids: facts({ cuts }, home).map((f) => f.id),
        snow: w("bad", 164) < w("mid", 17), quake: w("bad", 164, { level: 4 }) > w("mid", 17) }));
    """)
    assert out["ids"] == ["cut-door", "cut-large"]
    assert out["snow"] and out["quake"]  # what is serious for a whole region counts from afar


@pytest.mark.skipif(not NODE, reason="needs node")
def test_questions_in_plain_words(tmp_path):
    out = run(tmp_path, """
      const list = facts({ events: fc(notice("a", 9, "accident", "A7"),
        notice("b", 12, "queue", "A21")) }, home);
      const cam = (id, title, km) => ({ id, title, at: [8.86, 44.9 + km / 111.2], media: {} });
      const layers = { cameras: [cam("c1", "A7, km 68,9", 5), cam("c2", "A26, Ovada", 20)] };
      const ask = (text) => { const q = understand(text), r = find(q, list, layers, home);
        return { facts: r.facts.map((f) => f.id), things: r.things.map((x) => x.mark.id),
          rest: q.rest, late: q.late }; };
      console.log(JSON.stringify([ask("telecamere A 7"), ask("A21"), ask("treni in ritardo"),
        ask("Genova")]));
    """)
    assert out[0] == {"facts": [], "things": ["c1"], "rest": ["a7"], "late": False}
    assert out[1]["facts"] == ["road-b"]
    assert out[2]["late"] and out[2]["rest"] == []
    assert out[3] == {"facts": [], "things": [], "rest": ["genova"], "late": False}


@pytest.mark.skipif(not NODE, reason="needs node")
def test_what_is_around_a_fact(tmp_path):
    out = run(tmp_path, """
      const cam = (id, title, km) => ({ id, title, at: [8.86, 44.9 + km / 111.2], media: {} });
      const all = [cam("near", "Piazza", 2), cam("road", "A7, km 70", 9), cam("far", "A7", 40)];
      const temp = (name, km, ago) => ({ type: "Feature", geometry: at(km),
        properties: { name, temp: -1.5, ts: now - ago } });
      const day = 86400, doc = { since: now - 4 * day, km: 4, found: [
        { ts: now - 1800, what: "accident" },  // the fact itself
        { ts: now - day, what: "queue" }, { ts: now - day - 3600, what: "accident" },
        { ts: now - 2 * day, what: "works" }] };
      console.log(JSON.stringify({ eyes: cameras(all, home, "Coda, A7").map((x) => x.m.id),
        air: weather({ thermometers: fc(temp("Vecchia", 1, 5 * 3600), temp("Novi", 9, 600)) },
          home, now).map((r) => r[1].slice(0, 12)),
        past: past(doc, "road", now, null), none: past({ ...doc, found: [] }, "road", now, null),
      }));
    """)
    assert out["eyes"] == ["road", "near"]  # the camera on the same road comes first
    assert out["air"] == ["−1,5° (Novi,"]  # and never an old measure
    assert out["past"].startswith("Altri 2 casi registrati entro 4 km da qui negli ultimi")
    assert out["none"].startswith("Nessun altro caso registrato")


@pytest.mark.skipif(not NODE, reason="needs node")
def test_every_panel_opens_a_step(tmp_path):
    out = run(tmp_path, """
      const paths = PANELS;
      console.log(JSON.stringify(paths.map((p) => [p, step(p).name, step(p).needs.length])));
    """)
    assert len({p for p, _, _ in out}) == len(out) > 15
    assert all(name and needs for _, name, needs in out)


@pytest.mark.skipif(not NODE, reason="needs node")
def test_panels_say_what_the_north_west_is_doing(tmp_path):
    out = run(tmp_path, """
      const cut = (name, lon, lat, customers, ago = 600) => ({ type: "Feature",
        geometry: { type: "Point", coordinates: [lon, lat] },
        properties: { entity: name, name, fault: true, customers, since: now - ago } });
      const cuts = fc(cut("Novi", 8.79, 44.76, 620), cut("Bari", 16.9, 41.1, 9000),
        cut("Asti", 8.2, 44.9, 40, 300), cut("Vecchio", 8.8, 44.8, 90, 90000));
      const got = { doc: { items: [] }, brief: "", tone: "" };
      const roads = [
        { id: "a", at: [8.9, 44.6], since: now - 60, tone: "mid",
          title: "Nebbia, A7 Milano-Genova" },
        { id: "b", at: [7.4, 45.7], since: now - 50, title: "Veicolo fermo, A5" },
        { id: "c", at: [10.4, 43.8], since: now - 40, title: "Coda, A11 Pisa", tone: "bad" }];
      const north = glide([8, 45], { ts: 0, gs: 360, track: 0 }, 60);
      const old = glide([8, 45], { ts: 0, gs: 360, track: 0 }, 9000);
      const eye = (id, lon, lat) => ({ id, at: [lon, lat] });
      const wall = watched([eye("t", 8.83, 44.84), eye("g", 8.9, 44.42), eye("x", 8.95, 45.2)],
        [{ kind: "road", tone: "bad", at: [8.95, 45.2], title: "Incidente, A7" }]);
      console.log(JSON.stringify({ cuts: tell("energy/cuts", { cuts }, home, got),
        fog: tell("travel/fog", { roads }, home, got).value, none: tell("sea/watch", {}, home,
          { doc: null, brief: "nessun dato" }).mute,
        stream: stream({ roads, cuts }, home).map((x) => x.title),
        km: [(north[1] - 45) * 111.2, (old[1] - 45) * 111.2],
        wall: wall.map((w) => [w.m.id, w.name]) }));
    """)
    assert out["cuts"]["value"] == "750" and out["cuts"]["tone"] == ""  # a common day
    assert out["fog"] == "1" and out["none"]
    assert out["stream"] == ["Nebbia, A7 Milano-Genova", "Guasto elettrico a Asti",
                             "Guasto elettrico a Novi"]
    near, far = out["km"]
    assert 11 < near < 11.3 and 22 < far < 22.5  # never more than two minutes ahead
    assert out["wall"] == [["x", "Incidente, A7"], ["t", "Tortona"], ["g", "Genova"]]


def test_what_was_recorded_around_a_point(config, db):
    now = int(time.time())
    for uid, lat, what, ago in (("a", 44.9, "accident", 86400), ("b", 44.91, "cleared", 7200),
                                ("c", 45.4, "queue", 7200), ("d", 44.9, "queue", 40 * 86400)):
        db.store("roads", Batch(events=[Event(uid, "road", now - ago, "x", 1, lat, 8.86,
                                              {"what": what})]), private=False)
    [(_, body)] = ask(config, db, "/api/past?lat=44.9&lon=8.86&kind=road")
    assert [x["what"] for x in body["found"]] == ["accident"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_a_station_with_wind_alone_does_not_hide_the_thermometers(tmp_path):
    out = run(tmp_path, """
      const { things, SHOWN } = await import("./facts.js");
      const seen = (entity, km, more) => ({ type: "Feature", geometry: at(km),
        properties: { entity, name: entity, ts: now - 600, ...more } });
      const piedmont = fc(seen("warm", 10, { temp: 4 }), seen("windy", 20, { kmh: 30 }),
        seen("far", 130, { temp: -2 }));
      const layer = SHOWN.find((l) => l.id === "stations");
      const ids = (wide) => things(layer, { piedmont, wide }, home).map((m) => m.id);
      console.log(JSON.stringify([ids(undefined), ids(170)]));
    """)
    assert out == [["temp-warm"], ["temp-warm", "temp-far"]]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_which_picture_comes_first_and_which_beside_it(tmp_path):
    out = run(tmp_path, """
      const { best, earlier } = await import("./ground.js");
      const look = (id, days, cover, cloud) => ({ id, ts: now - days * 86400, cover, cloud });
      const kind = { group: "sharp", looks: [look("cloudy", 1, 1, 0.98), look("half", 2, 0.3, 0),
        look("good", 4, 1, 0.3), look("old", 14, 1, 0.1), look("older", 25, 1, 0.9)] };
      const live = { group: "now", looks: [0, 600, 1200, 3600, 7200].map((s) => (
        { id: String(s), ts: now - s })) };
      const first = best(kind);
      const beside = [first, kind.looks[4]].map((o) => earlier(kind, o).id);
      console.log(JSON.stringify([first.id, ...beside,
        best(live).id, earlier(live, live.looks[0]).id]));
    """)
    assert out == ["good", "old", "good", "0", "3600"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_cameras_by_place(tmp_path):
    out = run(tmp_path, """
      const { pick, roadOf, roads, usable } = await import("./eyes.js");
      const media = { video: "v" };
      const cam = (title, lon, lat) => ({ id: title, title, at: [lon, lat], media });
      const all = [cam("A7, Serravalle, km 86, verso sud", 8.86, 44.72),
        cam("A7, Tortona, km 68", 8.83, 44.85), cam("A7, Genova, km 132", 8.9, 44.42),
        cam("Diramazione A26, Novi, km 8", 8.73, 44.79),
        cam("A15, Berceto", 9.95, 44.5), cam("A15 La Spezia, km 107", 9.9, 44.15),
        cam("Antola", 9.15, 44.57), cam("A14, Bologna, km 10", 11.3, 44.5)];
      const near = usable(all), name = (x) => x.m.title.split(",")[1] || x.m.title;
      const ids = (c, more) => pick(near, c, { home, ...more }).map(name);
      console.log(JSON.stringify([near.length, roads(near), roadOf(all[3]), ids({ road: "A7" }),
        ids({ id: "home" })[0], ids({ name: "x", at: [9.1, 44.5] })[0],
        ids({ road: "A15" }), ids({ id: "map" }, { bounds: [[8.7, 44.6], [8.9, 44.8]] })]));
    """)
    count, roads, branch, along, home, place, mixed, seen = out
    assert mixed == [" Berceto", " km 107"]  # one has no kilometre: from north to south
    assert (count, roads, branch) == (7, ["A7"], "A26")  # Bologna is not in the north-west
    assert along == [" Tortona", " Serravalle", " Genova"]  # as one meets them, by kilometre
    assert (home, place) == (" Tortona", "Antola")
    assert sorted(seen) == [" Novi", " Serravalle"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_the_words_of_the_changes(tmp_path):
    out = run(tmp_path, """
      const { words } = await import("./changes.js");
      const say = (o) => { const w = words(o); return [w.title, w.line, w.tone, w.way]; };
      console.log(JSON.stringify([
        say({ what: "road", way: "new", grave: 2, data: { road: "A10 Genova-Ventimiglia",
          closed: true, text: "tratto chiuso dalle 16:46 del 1 gennaio tra X e Y" } }),
        say({ what: "sky", way: "new", sky: "snow", grave: 1, roads: ["A5", "A32"] }),
        say({ what: "trains", way: "better", old: 9, new: 2 }),
        say({ what: "river", way: "worse", old: 0.8, new: 1.2, was: 0, level: 1, grave: 1,
          river: "Scrivia", name: "Serravalle" })]));
    """)
    assert out[0] == ["Strada chiusa, A10", "Tratto chiuso tra X e Y", "bad", "nuovo"]
    assert out[1][:3] == ["Neve o ghiaccio: A5, A32", "2 strade", "mid"]
    assert out[2] == ["Meno treni in ritardo", "da 9 a 2", "ok", "migliora"]
    assert out[3][0] == "Scrivia in salita a Serravalle"
    assert out[3][1] == "da 0,8 a 1,2 m, sopra la soglia di attenzione"


@pytest.mark.skipif(not NODE, reason="needs node")
def test_from_afar_some_stations_are_enough(tmp_path):
    out = run(tmp_path, """
      const { sparse } = await import("./facts.js");
      const one = (id, lat) => ({ id, at: [home[0], home[1] + lat] });
      console.log(JSON.stringify([...sparse([one("temp-mnw-a", 0.5), one("temp-x-b", 0.52),
        one("temp-x-c", 0.55), one("temp-mnw-d", 0.1), one("temp-x-e", 0.11), one("temp-x-f", 1)],
        home)].sort()));
    """)
    # Near home all of them; further away the official one wins over the amateur next to it.
    assert out == ["temp-mnw-d", "temp-x-b", "temp-x-e", "temp-x-f"]


@pytest.mark.skipif(not NODE, reason="needs node")
@pytest.mark.parametrize("script", sorted(p.name for p in STATIC.glob("*.js")))
def test_every_script_can_be_read(script, tmp_path):
    """A name declared twice stops the whole page, and no other test opens it."""
    copy = tmp_path / f"{script}.mjs"
    copy.write_text((STATIC / script).read_text("utf-8"), "utf-8")
    done = subprocess.run([NODE, "--check", str(copy)], capture_output=True, text=True)  # noqa: S603
    assert done.returncode == 0, done.stderr


@pytest.mark.skipif(not NODE, reason="needs node")
def test_a_level_without_thresholds_is_set_against_the_months_before(tmp_path):
    out = run(tmp_path, """
      const { usualLevel } = await import("./themes.js");
      const usual = { since: "2026-06-02", low: 0.5, mean: 1, high: 3 };
      console.log(JSON.stringify([2.9, 2, 1.1, 0.52].map((value) => usualLevel({ value, usual }))
        .concat(usualLevel({ value: 1 }))));
    """)
    assert [x and (x["high"], x["text"]) for x in out] == [
        (True, "vicino al massimo degli ultimi mesi"), (False, "più alto del solito"),
        (False, "nella norma"), (False, "fra i più bassi degli ultimi mesi"), None]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_what_can_be_shown_on_the_map(tmp_path):
    out = run(tmp_path, """
      const c = await import("./choice.js"), { SHOWN } = await import("./facts.js");
      const known = SHOWN.map((l) => l.id), ids = c.ROWS.map((r) => r.id);
      console.log(JSON.stringify({ twice: ids.length - new Set(ids).size,
        unknown: c.ROWS.filter((r) =>
          !known.includes(r.of) && !["rain", "temps", "wind"].includes(r.id)),
        left: known.filter((k) => !c.ROWS.some((r) => r.of === k)),
        start: [...c.clean(null)], kept: [...c.clean(["trains", "gone"])], none: [...c.clean([])],
        layers: [...c.layersOf(new Set(["works", "halts"]))],
        rows: [["cuts", { tone: "quiet" }], ["cuts", { tone: "bad" }], ["trains", {}],
          ["trains", { run: {} }], ["fires", { tone: "quiet" }], ["wind", {}],
          ["probes", { id: "probe-1", tone: "ok" }], ["probes", { id: "probe-2", tone: "quiet" }],
          ["probes", { id: "net-AL", tone: "ok" }]]
          .map((x) => c.rowOf(...x)) }));
    """)
    assert (out["twice"], out["unknown"], out["left"]) == (0, [], [])
    assert not {"trains", "planes", "ships"} & set(out["start"])  # only for who asks for them
    assert (out["kept"], out["none"]) == (["trains"], [])
    assert sorted(out["layers"]) == ["cuts", "trains"]
    assert out["rows"] == ["works", "cuts", "halts", "trains", "", "gusts",
                           "probes", "", ""]


def test_what_is_listed_is_called_an_event():
    for name in ("desk.js", "choice.js"):
        script = (STATIC / name).read_text("utf-8")
        assert not re.findall(r'L\([`"][^`"]*\bfatt[oi]\b', script), name


@pytest.mark.skipif(not NODE, reason="needs node")
def test_the_box_of_a_power_cut(tmp_path):
    out = run(tmp_path, """
      const { speak } = await import("./situations.js"), say = speak(true);
      const proof = (code, weight, facts, source = "power_cuts") =>
        ({ code, weight, facts, source, ts: now - 300 });
      const cut = sit("p", "power", 2, { level: 1, house: 2, sure: 2, start: now - 8160,
        facts: { customers: 596, towns: 2, name: "Tortona", km: 2, until: null },
        proofs: [proof("cut", 3, { name: "Tortona", customers: 496 }),
          proof("cut", 3, { name: "Carbonara", customers: 100 }),
          proof("weather", 0, { what: "strong_wind", title: "Strong wind at Novi: 70 km/h",
            km: 9 }, "wind_measured")] });
      const back = { ...cut, facts: { ...cut.facts, until: now + 3600 } };
      console.log(JSON.stringify({ box: Object.fromEntries(say.digest(cut, now)),
        back: Object.fromEntries(say.digest(back, now)),
        road: say.digest(sit("r", "road", 5), now).map((r) => r[0]),
        why: why({ tone: "bad", km: 2, mark: { house: 2, level: 1 } }) }));
    """)
    box = out["box"]
    assert box["Senza corrente"] == "596 utenze" and box["Dove"] == "Tortona, a 2 km da casa"
    assert box["Anche a"] == "Carbonara (100)"
    assert box["Iniziato"].endswith("da 2\u00a0h 16\u00a0min")
    assert box["Ritorno"] == "non ancora indicato"
    assert out["back"]["Ritorno"].startswith("previsto alle")
    assert box["Possibile causa"] == "Vento forte a Novi: 70 km/h, a 9 km dal guasto"
    assert box["Gravità"] == "Lieve, ma vicino a casa"
    assert box["Confermato da"].startswith("e-distribuzione, alle")
    assert out["road"][0] == "Primo segnale" and "grave" not in out["why"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_how_a_power_cut_is_going(tmp_path):
    out = run(tmp_path, """
      const { course, speak } = await import("./situations.js"), say = speak(true);
      const t = (...v) => v.map((n, i) => [now - (v.length - i) * 1800, n]);
      console.log(JSON.stringify({ one: course(t(5)), none: say.going(undefined),
        down: say.going(t(596, 596, 45)), up: say.going(t(100, 300)),
        flat: say.going(t(200, 596, 596, 590)) }));
    """)
    assert out["one"] is None and out["none"] == ""
    assert out["down"].startswith("in calo: 45 alle") and ", erano 596 alle" in out["down"]
    assert out["up"].startswith("in aumento: 300 alle") and out["up"].endswith("prima 100")
    assert out["flat"].startswith("stabile dalle")


@pytest.mark.skipif(not NODE, reason="needs node")
def test_tiles_say_how_much_and_where(tmp_path):
    out = run(tmp_path, """
      const { gathered } = await import("./panels.js");
      const { lineOf, worstLine } = await import("./lines.js");
      const cut = (name, lat, customers, province) => ({ type: "Feature",
        geometry: { type: "Point", coordinates: [8.8, lat] },
        properties: { name, customers, province, fault: true } });
      const train = (late, ...stops) => ({ late, from: stops[0], to: stops.at(-1),
        stops: stops.map((s, i) => [s, now + (i - 0.5) * 1800]) });
      const genoa = (late) => train(late, "Milano Centrale", "Pavia", "Voghera", "Tortona",
        "Genova Piazza Principe");
      const turin = (late) => train(late, "Torino Porta Nuova", "Asti", "Alessandria",
        "Genova Brignole");
      const cuts = fc(cut("Novi", 44.76, 300, "Alessandria"));
      const usual = (level) => tell("energy/cuts", { cuts, normal: { measures: [
        { key: "no_power", level, usual: 100, value: 300 }] } }, home, { doc: null, brief: "" });
      console.log(JSON.stringify({
        near: gathered([cut("Novi", 44.76, 300, "AL"), cut("Gavi", 44.69, 200, "AL"),
          cut("Asti", 45.9, 100, "AT")]),
        wide: gathered([cut("A", 44, 100, "Cuneo"), cut("B", 44.3, 90, "Cuneo"),
          cut("C", 45, 80, "Torino"), cut("D", 45.5, 80, "Novara")]),
        lines: [lineOf(genoa(0), now), lineOf(turin(0), now),
          lineOf(train(0, "Lecce", "Bari"), now)],
        worst: worstLine([genoa(6), genoa(0), turin(7), turin(40), turin(0)], now),
        more: usual(1).line, same: usual(0).line }));
    """)
    assert out["near"]["place"] == "entro 10 km da Novi" and round(out["near"]["share"]) == 83
    assert out["wide"]["place"] == "in provincia di Cuneo"
    assert out["lines"] == ["Milano-Genova", "Torino-Genova", None]
    assert (out["worst"]["name"], out["worst"]["late"], out["worst"]["all"]) == (
        "Torino-Genova", 2, 3)
    assert out["more"].endswith("3 volte il solito") and out["same"].endswith("come al solito")


@pytest.mark.skipif(not NODE, reason="needs node")
def test_warnings_tell_first_what_is_feared(tmp_path):
    out = run(tmp_path, """
      const day = (n) => new Date(Date.now() + n * 864e5).toLocaleDateString("sv-SE");
      const warning = (zone, km, severity, n, risks) => ({ type: "Feature", geometry: at(km),
        properties: { uid: zone + n, kind: "weather_alert", ts: now - 3600, zone, severity,
          valid: day(n), risks } });
      const both = { hydraulic: 2, hydrogeological: 1, thunderstorm: 0 };
      const many = Array.from({ length: 9 }, (_, i) => warning(`Z${i}`, 60 + i, 1, 0,
        { hydraulic: 1 }));
      const events = fc(...many, warning("Scrivia", 20, 2, 0, both),
        warning("Scrivia", 20, 2, 1, both));
      const doc = step("water/alerts").build({ events }, home);
      console.log(JSON.stringify({ n: doc.items.length, first: doc.items[0], brief: doc.brief }));
    """)
    first = out["first"]
    assert out["n"] == 10 and out["brief"] == "10 zone"
    assert first["title"] == "Fiumi" and first["end"] == "oggi e domani"
    assert first["detail"].startswith("Scrivia, a 20 km") and "frane" in first["detail"]
    assert first["group"] == "Allerta arancione, 1 zona" and first["flag"] == "#ff9a3d"


@pytest.mark.skipif(not NODE, reason="needs node")
def test_the_weather_of_home_has_hours_and_days(tmp_path):
    out = run(tmp_path, """
      const { choose, sky } = await import("./homeweather.js");
      const hours = Array.from({ length: 49 }, (_, i) => ({ ts: now - 7200 + i * 3600, temp: i }));
      const days = Array.from({ length: 7 }, (_, i) => ({ ts: now - 90000 + i * 86400, min: 0,
        max: 5 }));
      const week = fc({ type: "Feature", geometry: at(0), properties: { ts: now, hours, days } });
      const station = (ago) => fc({ type: "Feature", geometry: at(0),
        properties: { ts: now - ago, temp: 4.2 } });
      const w = choose({ week, station: station(300) });
      const old = choose({ week, station: station(9000) });
      console.log(JSON.stringify({ first: w.hours[0].temp, n: w.hours.length, days: w.days.length,
        own: w.own?.temp, old: old.own, none: choose({}), sky: [0, 3, 45, 61, 75, 95].map((c) =>
          sky(c)[0]) }));
    """)
    assert (out["first"], out["n"], out["days"]) == (2, 47, 6)  # what is over is not shown
    assert (out["own"], out["old"], out["none"]) == (4.2, None, None)
    assert out["sky"] == ["sun", "cloud", "fog", "rain", "snow", "storm"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_a_card_tells_what_its_tile_tells(tmp_path):
    out = run(tmp_path, """
      const gauge = (series, name, km, value, over, river) => ({ type: "Feature", geometry: at(km),
        properties: { kind: "level_m", series, name, river, value, over, ts: now - 600,
        change_1h: 0, thresholds: [1, 2, 3] } });
      const cut = (name, km, customers) => ({ type: "Feature", geometry: at(km), properties: {
        entity: name, name, customers, province: "AL", fault: true, since: now - 900 } });
      const gust = (name, km, kmh, g) => ({ type: "Feature", geometry: at(km), properties: {
        entity: name, name, kmh, gust: g, from: 90, ts: now - 600 } });
      const d = { stations: fc(gauge("a", "Guazzora Scrivia", 12, 0.8, 0, "Scrivia"),
          gauge("b", "Pradella", -90, 1.5, 1), gauge("c", "Vetto", 150, 2.5, 2)),
        cuts: fc(cut("Novi", 10, 30), cut("Ivrea", 80, 500), cut("Roma", -400, 9000)),
        windStations: fc(gust("Novi", 10, 20, 25), gust("Giovi", -40, 15, 80)) };
      const card = (id) => step(id).build({ ...d, wide: 170 }, home);
      const tile = (id) => tell(id, d, home, { doc: null, brief: "" });
      const r = card("water/rivers"), c = card("energy/cuts"), w = card("water/wind");
      console.log(JSON.stringify({
        rivers: [tile("water/rivers").value, r.brief, r.items.map((m) => [m.title, m.group || ""])],
        named: r.marks.map((m) => m.tag?.code || null),
        cuts: [tile("energy/cuts").value, c.brief, c.items.map((m) => m.title)],
        wind: [tile("water/wind").value, w.brief] }));
    """)
    tile, brief, items = out["rivers"]
    assert tile == "1" and brief == "1 sopra soglia"
    assert [t for t, g in items[:2]] == ["Fiume a Pradella", "Scrivia, Guazzora"]
    assert items[2][0] == "Fiume a Vetto" and "Oltre 110 km" in items[2][1]
    assert set(out["named"]) == {"Scrivia", "Pradella", "Vetto"}
    assert out["cuts"][0] == "530" and out["cuts"][1].startswith("530 utenze")
    assert out["cuts"][2][:2] == ["Guasto a Novi", "Guasto a Ivrea"]
    assert out["wind"] == ["80 km/h", "raffiche fino a 80 km/h"]


@pytest.mark.skipif(not NODE, reason="needs node")
def test_roads_are_told_by_their_sign(tmp_path):
    out = run(tmp_path, """
      const { apart, ground, iconOf, plated } = await import("./signs.js");
      const events = { type: "FeatureCollection", features: [
        notice("1", 20, "accident", "A7"), notice("2", 30, "works", "A7"),
        notice("3", 40, "accident", "A26")] };
      const doc = step("travel/roads").build({ events, wide: 170 }, home);
      const of = (title, id, kind) => iconOf({ title, id, kind });
      console.log(JSON.stringify({ said: apart("Nebbia, A15 Parma-La Spezia"),
        long: [apart("Incidente, A4 Milano-Brescia, verso Milano"), apart("A15 Parma-La Spezia"),
          apart("Coda, A33 Asti - Cuneo, verso Asti")],
        more: [apart("Coda, A26"), apart("Nebbia sulla A15"), apart("SS12 chiusa"),
          apart("Neve: T1, SS42"), apart("Coda, A10 Genova-Ventimiglia, verso Savona")],
        none: apart("FA18 in volo, SAS 12"), river: plated("Rubiera SS 9", "river-1").roads,
        icons: [of("Incidente, A7", "road-1"), of("Coda", "jam-1"), of("Nebbia", "road-2"),
          of("Guasto a Fiumara", "cut-1"), of("Zurigo → La Spezia", "train-1"),
          of("Avviso", "road-3"), iconOf({ id: "road-6", title: "Avviso",
            detail: "Oggetti in carreggiata all’uscita" }), of("Veicolo fermo", "road-4"),
          of("Lavori", "road-5")],
        same: ground("A7") === ground("A26"), other: ground("A7") === ground("SS35"),
        ways: doc.ways.map((w) => [w.name, w.told.length]) }));
    """)
    assert out["said"] == {"text": "Nebbia", "roads": ["A15"]}
    assert [m["text"] for m in out["more"]] == [
        "Coda", "Nebbia", "Chiusa", "Neve", "Coda, verso Savona"]
    assert [m["text"] for m in out["long"]] == [
        "Incidente, verso Milano", "Parma-La Spezia", "Coda, verso Asti"]
    assert out["more"][3]["roads"] == ["T1", "SS42"]
    assert out["none"]["roads"] == [] and out["river"] == []
    assert out["icons"] == ["crash", "queue", "fog", "power", "train", "notice", "hazard",
                            "stopped", "works"]
    assert out["same"] and not out["other"]
    ways = dict(out["ways"])
    assert ways["A7"] == 2 and ways["A26"] == 1 and ways["A21"] == 0


@pytest.mark.skipif(not NODE, reason="needs node")
def test_every_event_has_a_drawing(tmp_path):
    out = run(tmp_path, """
      const { ICONS, iconOf, tile } = await import("./signs.js");
      const names = ["Incidente", "Coda", "Lavori", "Nebbia", "Neve", "Frana", "Strada chiusa",
        "Allagamento", "Vento forte", "Temporale", "Pericolo", "Veicolo fermo"]
        .map((title) => iconOf({ id: "road-1", title }));
      console.log(JSON.stringify({ names, bare: names.filter((n) => !ICONS[n]),
        grounds: new Set(["bad", "mid", "quiet"].map((t) => tile(t)[0])).size }));
    """)
    assert out["bare"] == [] and len(set(out["names"])) == 12 and out["grounds"] == 3

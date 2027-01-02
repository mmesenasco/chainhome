"""The page and the endpoints that feed it."""

import asyncio
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome.collectors import ALL
from chainhome.collectors.meshmonitor import MeshMonitor
from chainhome.db import Batch, Cell, Place, Sample, Track
from chainhome.web import STATIC, build_app


def ask(config, db, *paths, collectors=()):
    async def scenario():
        out = []
        async with TestClient(TestServer(build_app(config, db, list(collectors)))) as client:
            for path in paths:
                response = await client.get(path)
                assert response.status == 200, path
                is_json = response.content_type == "application/json"
                out.append((response, await (response.json() if is_json else response.text())))
        return out

    return asyncio.run(scenario())


def test_page_loads_only_its_own_files(config, db):
    [(response, page), *_] = ask(
        config, db, "/expert", "/status", "/static/app.js", "/static/app.css", "/static/basemap.js",
        "/static/countries.json", "/static/vendor/maplibre-gl.mjs",
        "/static/vendor/maplibre-gl-worker.mjs",
    )
    policy = response.headers["Content-Security-Policy"]
    assert "script-src 'self';" in policy and "unsafe-inline" not in policy
    assert response.headers["Cache-Control"] == "no-cache"
    for link in re.findall(r'(?:src|href)="([^"]+)"', page):
        page_of_its_own = link in ("/status", "/", "/settings", "/desk")
        assert page_of_its_own or (STATIC / link.removeprefix("/static/")).is_file(), link


def test_the_guided_view_loads_only_its_own_files(config, db):
    files = ("explore.js", "explore.css", "themes.js", "relief.js", "symbols.js", "wind.js",
             "chart.js", "radar.js", "tags.js", "card.js", "feed.js", "vendor/archivo.woff2")
    [(response, page), *_] = ask(config, db, "/explore", *(f"/static/{f}" for f in files[:4]))
    policy = response.headers["Content-Security-Policy"]
    assert "font-src 'self';" in policy
    assert "https://s3.amazonaws.com/elevation-tiles-prod/;" in policy  # the relief
    for link in re.findall(r'(?:src|href)="([^"]+)"', page):
        assert (STATIC / link.removeprefix("/static/")).is_file(), link
    assert all((STATIC / f).is_file() for f in files)


def test_every_stage_names_real_sources_and_is_used():
    text = (STATIC / "themes.js").read_text("utf-8")
    script = (STATIC / "feed.js").read_text("utf-8")
    known = {c.name for c in ALL}
    stages = re.findall(r"needs: \[([^]]*)\], sources: \[([^]]*)\]", text)
    assert len(stages) == 51  # one makes the three of the news, one those of "Now"
    urls = script[script.index("URLS = {"):script.index("export const FIXED")]
    for needs, sources in stages:
        assert set(re.findall(r'"(\w+)"', sources)) <= known, sources
        for need in re.findall(r'"(\w+)"', needs):
            assert re.search(rf"\b{need}: \(\) =>", urls), need
    names = re.findall(r"^const (\w+) = \{\n  id:", text, re.M)
    listed = re.findall(r"stages: \[([^]]*)\]", text)
    names += re.findall(r"^const (\w+) = (?:papers|wider\(stageOf|stageOf)\(", text, re.M)
    assert sorted(names) == sorted(n for group in listed for n in group.split(", "))


def test_presets_name_real_layers():
    text = (STATIC / "app.js").read_text("utf-8")
    layers = re.findall(r'^  \{ id: "(\w+)", label: "[^"]+", about:', text, re.M)
    views = text[text.index("const VIEWS = {"):text.index("// What is out of the ordinary")]
    names = re.findall(r"^  (\w+): \{ label:", views, re.M)
    assert names == ["alert", "transport", "weather", "wind", "energy", "networks",
                     "military"]
    for wanted in re.findall(r"on: \[([^]]+)\]", views):
        assert set(re.findall(r'"(\w+)"', wanted)) <= set(layers)
    groups = text[text.index("const GROUPS = ["):text.index("const SHORT = {")]
    listed = [x for g in re.findall(r"layers: \[([^]]+)\]", groups)
              for x in re.findall(r'"(\w+)"', g)]
    assert sorted(listed) == sorted(layers)  # every layer once in the panel


def test_trails_are_cut_at_gaps_and_stay_private(config, db):
    now = int(time.time())
    times = [now - 9000, now - 8700, now - 600, now - 300, now]
    db.store("adsb_military", Batch(
        tracks=[Track("abc", t, 45 + i, 9.0) for i, t in enumerate(times)]
        + [Track("lone", now, 45.0, 9.0)],
    ), private=False)
    db.store("meshmonitor", Batch(
        tracks=[Track("!1", t, 44.9, 8.9) for t in times]), private=True)
    [(_, doc)] = ask(config, db, "/api/trails")
    lines = [f["geometry"]["coordinates"] for f in doc["features"]]
    assert lines == [[[9.0, 45], [9.0, 46]], [[9.0, 47], [9.0, 48], [9.0, 49]]]


def test_cells_add_up_over_the_window(config, db):
    now = int(time.time())
    db.store("adsb_area", Batch(cells=[
        Cell("44.5,-0.5", now, 9, 5, 1), Cell("44.5,-0.5", now - 900, 9, 5, 2),
        Cell("44.5,-0.5", now - 9000, 9, 5, 5), Cell("50,9", now, 3, 0, 0),
    ]), private=False)
    [(_, doc)] = ask(config, db, f"/api/cells?since={now - 3600}")
    [cell] = doc["features"]  # a cell with no judgement is not shown as good
    assert cell["properties"] == {"rated": 10, "degraded": 3, "level": 0}
    assert cell["geometry"]["coordinates"][0][2] == [0.0, 45.0]


def test_stations_show_the_last_value_and_its_change(config, db):
    now = int(time.time())
    db.store("omirl", Batch(
        samples=[Sample("level_m/A", now - 3600, 0.5), Sample("level_m/A", now, 0.8),
                 Sample("level_m/B", now - 5 * 3600, 1.0)],
        places=[Place("level_m/A", "Isola", 44.6, 8.9), Place("level_m/B", "Old", 44.6, 9.0)],
    ), private=False)
    db.store("meshmonitor", Batch(
        samples=[Sample("x", now, 1)], places=[Place("x", "home", 44.9, 8.9)]), private=True)
    [(_, doc)] = ask(
        config, db, "/api/stations", collectors=[MeshMonitor(config, db, None)])
    [station] = doc["features"]  # the silent station and the private one are left out
    assert station["properties"]["value"] == 0.8
    assert station["properties"]["change_1h"] == 0.3
    assert station["geometry"]["coordinates"] == [8.9, 44.6]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_guided_view_in_words(tmp_path):
    for name in ("themes", "situations", "chart", "plain", "past", "symbols", "signs", "lines",
                 "glyphs"):
        text = (STATIC / f"{name}.js").read_text("utf-8")
        (tmp_path / f"{name}.mjs").write_text(re.sub(r'"\./(\w+)\.js"', r'"./\1.mjs"', text))
    (tmp_path / "check.mjs").write_text("""
      Object.defineProperty(globalThis, "navigator",
        { value: { language: "it-IT" } });
      const made = (tag) => ({ tag, inside: [], style: {}, setAttribute() {},
        append(...x) { this.inside.push(...x); },
        get text() {
          return [this.textContent, ...this.inside.map((x) => x.text ?? x)].join(" "); } });
      globalThis.document = { createElement: made, createElementNS: (_, tag) => made(tag) };
      const { THEMES } = await import("./themes.mjs"), { dayAt } = await import("./past.mjs");
      const { plainCamera, plainRoad, strikeDays, strikeHours, strikeWho }
        = await import("./plain.mjs");
      const t = Math.floor(Date.now() / 1000), home = [8.87, 44.9];
      const road = (uid, ts, end) => ({ geometry: { type: "Point", coordinates: home },
        properties: { kind: "road", uid, ts, end, what: "accident", road: "A7", text: "x" } });
      const events = { features: [road("old", t - 4 * 3600), road("new", t - 60),
        road("over", t - 3600, t - 60)] };
      const stage = THEMES[2].stages[0], ids = (d) => stage.build(d, home).marks.map((m) => m.id);
      const replay = { movers: [{ kind: "ship", entity: "1", data: {},
          points: [[t - 7200, 9, 44, 90], [t - 6000, 10, 44, 90]] }],
        gnss: [], levels: {}, alerts: {}, lightning: { every: 1800, flashes: [] } };
      const then = dayAt({ events }, { replay }, t - 6600, home);
      const city = { geometry: { type: "Point", coordinates: [8.87, 44.9] },
        properties: { name: "Tortona", temp: 2.6, code: 45, wind: 7, ts: t } };
      const [sky] = THEMES[3].stages[0].build({ cities: { features: [city] } }, home).items;
      const liner = (entity, more) => ({ geometry: { type: "Point", coordinates: home },
        properties: { entity, ts: t, alt: 15322, ...more } });
      const flights = THEMES[4].stages[0].build({ airliners: { features: [
        liner("a", { flight: "KLM56N", from: "Genoa", to: "Amsterdam" }),
        liner("b", { flight: "VLG8TK" }), liner("c", { flight: "SCR137" })] },
        military: { features: [liner("d", { flight: "CTM2026", role: "transport",
          source: "adsb_military" })] } }, home).items.map((i) => [i.title, i.detail]);
      const jam = (entity, what, km, more) => ({ geometry: { type: "Point",
        coordinates: [8.87 + km / 79, 44.9] }, properties: { entity, what, closest: km, minutes: 0,
          length: 0, from: "", to: "", text: "", roads: [], since: t - 60, ...more } });
      const drive = stage.build({ events: { features: [road("new", t - 60)] }, jams: { features: [
        jam("same", "jam", 1, { roads: ["A7"], minutes: 12 }), jam("lane-far", "closed", 30),
        jam("lane-near", "closed", 5), jam("sp", "closed", 25, { roads: ["SP4"] }),
        jam("old", "closed", 6, { roads: ["SS10"], since: t - 9 * 86400 }),
        jam("a7", "other", 30, { from: "Dorno (Milano-Genova/A7)" }),
        jam("far", "accident", 50, { roads: ["A21"],
          from: "Asti Est (Torino-Brescia/A21)", to: "Felizzano (Torino-Brescia/A21)" }),
        jam("small", "jam", 3, { minutes: 1 }),
      ] } }, home);
      const line = THEMES[2].stages.find((s) => s.id === "trains").build({ events: { features: [{
        geometry: { type: "Point", coordinates: [9.0, 45.0] }, properties: { uid: "l", kind: "rail",
          ts: t - 900, severity: 2, stopped: true, cause: "accident", stations: ["Voghera"],
          title: "Linea Milano - Genova: dalle ore 17:30 circolazione sospesa tra Voghera e Tortona"
            + " in direzione Genova dopo l’investimento di una persona" } }] } }, home);
      const square = (level, degraded, rated, x) => ({ geometry: { type: "Polygon", coordinates:
        [[[x, 55], [x + 1, 55], [x + 1, 56], [x, 56], [x, 55]]] },
        properties: { level, degraded, rated } });
      const gps = THEMES[4].stages[2].build({ cells: { features: [square(2, 30, 90, 18),
        square(1, 6, 90, 19), square(0, 2, 90, 20)] } });
      const box = (code, w, s, e, n) => ({ properties: { code }, geometry: { type: "Polygon",
        coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } });
      const countries = { features: [box("IT", 18.5, 55, 20, 56), box("PL", 17, 54, 18.5, 57)] };
      const satnav = (...squares) => { const doc = THEMES[4].stages[2].build(
        { cells: { features: squares }, countries }); return [doc.brief, doc.news?.text]; };
      const jammed = [satnav(square(2, 30, 90, 17)), satnav(square(2, 30, 90, 17),
        square(2, 9, 60, 18)), satnav(square(1, 6, 90, 19))];
      const strike = (start, end, more) => ({ start: Date.parse(start) / 1000,
        end: Date.parse(end) / 1000, exact: true, how: "", sector: "Air", ...more });
      const strikes = [strike("2027-01-16T13:00+01:00", "2027-01-16T17:00+01:00"),
        strike("2027-01-16T00:00+01:00", "2027-01-17T00:00+01:00"),
        strike("2027-01-16T09:01+01:00", "2027-01-16T16:59+01:00", { sector: "Railways" }),
        strike("2027-01-12T21:00+01:00", "2027-01-13T20:59+01:00", { sector: "Railways" }),
        strike("2027-01-14T00:00+01:00", "2027-01-15T00:00+01:00",
          { exact: undefined, how: "4 ore con modalita' territoriali" })];
      console.log(JSON.stringify({
        strikes: strikeDays(strikes).map((g) => [g.length, g[0].sector, strikeHours(g[0])]),
        who: ["Personale ENAV ACC padova", "Personale AMT di genova"].map(strikeWho),
        sky, flights, now: ids({ events }),
        big: drive.marks.filter((m) => m.tag && !m.tag.small).map((m) => m.id), brief: drive.brief,
        small: drive.marks.filter((m) => m.tone === "quiet").map((m) => m.id),
        way: drive.marks.filter((m) => m.tone === "theme").map((m) => m.id),
        title: drive.items.map((i) => i.title), line: [line.news.text, line.items[0].detail],
        ways: drive.charts[0].text, gps: gps.items.map((i) => [i.title, i.detail]),
        jammed, then: then.events.features.map((f) => f.properties.uid),
        ship: then.ships.features[0].geometry.coordinates,
        road: plainRoad("code causa incidente dalle 18:54 del 28 dicembre 2026 tra Svincolo Busalla"
          + " e Allacciamento A10 in direzione Genova", new Date(2026, 11, 28)),
        kept: plainRoad("lavori dalle 08:00 del 27 dicembre 2026", new Date(2026, 11, 28)),
        cameras: ["A07 Km. 068,900 Sud", "A01 km. 687,0 itinere nord",
          "A04 km. 214,5 Brescia Ovest itinere est", "Porto"].map(plainCamera),
      }));
    """)
    done = subprocess.run([shutil.which("node"), tmp_path / "check.mjs"],  # noqa: S603
                          capture_output=True, text=True, env={"TZ": "Europe/Rome"})
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out["now"] == ["road-new"]  # nobody says when an accident without an end is over
    assert out["title"][1] == "Incidente, A21, verso Felizzano"
    assert out["line"] == ["Linea Milano – Genova: treni fermi", "Tra Voghera e Tortona, "
                           "verso Genova, per un investimento o un incidente"]
    # One accident told twice is one, and what does not matter is only a small dot.
    assert set(out["big"]) == {"road-new", "jam-lane-near", "jam-far"}
    assert set(out["small"]) == {"jam-old", "jam-small"}  # the far ones are not drawn at all
    assert out["way"] == ["jam-a7"]  # whatever happens on a motorway is
    assert out["brief"] == "3 da sapere" and "A 7" in out["ways"] and "+12′" in out["ways"]
    assert out["gps"] == [["Mar Baltico",
                           "Posizione imprecisa per 20 aerei su 100, in 2 zone"]]
    # Abroad it is no news; over Italy, also in part, it is. One slight square is not enough.
    assert out["jammed"] == [["non in Italia", None],
                             ["Italia, Polonia", "GPS disturbato sull’Italia"],
                             ["nessuna zona", None]]
    assert out["sky"]["title"] == "3°, nebbia"
    assert out["sky"]["detail"].startswith("Tortona, vento 7 km/h, valore stimato")
    # who flies comes first, whatever is known of the flight
    high = "a 4.670 m, a meno di 1 km da casa"
    assert out["flights"] == [
        ["Trasporto militare", f"Volo CTM2026, {high}"], ["KLM", f"Genova → Amsterdam, {high}"],
        ["Vueling", f"Volo VLG8TK, {high}"], ["Altra compagnia", f"Volo SCR137, {high}"]]
    assert out["then"] == ["old"]
    assert out["strikes"] == [
        [1, "Railways", "dalle 21 alle 21 del giorno dopo"],
        [1, "Air", "orari diversi, leggi il dettaglio"],
        [1, "Railways", "dalle 9 alle 17"], [2, "Air", "tutto il giorno"]]
    assert out["who"] == ["controllori di volo di Padova", "AMT di Genova"]
    assert out["ship"] == [9.5, 44]
    assert out["road"] == ("code per incidente dalle 18:54 tra l’uscita Busalla e l’incrocio con "
                           "A10 verso Genova")
    assert out["kept"] == "lavori dalle 08:00 del 27 dicembre"
    assert out["cameras"] == ["A7, km 68,9, verso sud", "A1, km 687, verso nord",
                              "A4, Brescia Ovest, km 214,5, verso est", "Porto"]


def test_the_phone_icon_is_all_there(config, db):
    page = (STATIC / "explore.html").read_text("utf-8")
    assert "/static/app.webmanifest" in page
    [(answer, _)] = ask(config, db, "/static/app.webmanifest")
    assert answer.headers["Content-Type"] == "application/manifest+json"
    manifest = json.loads((STATIC / "app.webmanifest").read_text("utf-8"))
    for icon in manifest["icons"]:
        blob = (STATIC / Path(icon["src"]).name).read_bytes()
        side = int.from_bytes(blob[16:20], "big")
        assert icon["sizes"] == f"{side}x{side}"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_train_lies_on_its_rails(tmp_path):
    (tmp_path / "symbols.mjs").write_text((STATIC / "symbols.js").read_text("utf-8"))
    (tmp_path / "check.mjs").write_text("""
      const { SHAPES, trainAt, trainBody, trainFeatures, trainLength } =
        await import("./symbols.mjs");
      const ways = [[[9, 45], [9, 45.1], [9.1, 45.1]], [[9.1, 45.1], [9.1, 45.2]]];
      const train = { kind: "RV", late: 12, hops: [[0, 1000, 2000], [1, 2000, 3000]] };
      const long = (line) => line.slice(1).reduce((sum, [a, b], i) => sum + Math.hypot(
        (a - line[i][0]) * Math.cos(45.1 * Math.PI / 180), b - line[i][1]) * 111.2, 0);
      const body = (at) => trainBody(train, ways, at, 2);
      const bend = body(1620), next = body(2010), start = body(990);
      console.log(JSON.stringify({ shapes: Object.keys(SHAPES), bend, next, start,
        long: [bend, next, start].map(long), head: trainAt(train, ways, 1620),
        gone: [trainBody(train, ways, 600, 2), trainBody(train, ways, 3100, 2)],
        lost: [1500, 2500, 3010].map((at) => trainFeatures(train, [ways[0], []], at, 9).length),
        parts: trainFeatures(train, ways, 1500, 9).map((f) => [f.properties.part,
          f.properties.color]),
        far: trainLength("RV", 9, 45), near: trainLength("RV", 17, 45),
        fast: trainLength("FR", 17, 45) }));
    """)
    done = subprocess.run([shutil.which("node"), tmp_path / "check.mjs"],  # noqa: S603
                          capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert all(1.98 < x < 2.02 for x in out["long"])
    assert out["bend"][0] == out["head"]  # the front first, then back round the bend
    assert [9, 45.1] in out["bend"] and out["bend"][-1][0] == 9
    assert [9.1, 45.1] in out["next"] and out["next"][-1][1] == 45.1  # still on the way before
    assert out["start"][-1] == [9, 45]  # at the platform it stands ahead
    assert out["gone"] == [None, None]
    assert out["lost"] == [2, 0, 0]  # on a way without rails it is not drawn
    assert out["parts"] == [["body", "#FFC55C"], ["nose", "#FFC55C"]]
    assert out["far"] > 3 and (out["near"], out["fast"]) == (0.16, 0.3)
    used = set(re.findall(r'shape: "(\w+)"', (STATIC / "themes.js").read_text("utf-8")))
    assert used - {"clear"} <= set(out["shapes"])


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_expert_view_speaks_italian(tmp_path):
    """Every layer, group, preset and line of a legend; and the titles that the sources write."""
    text = (STATIC / "app.js").read_text("utf-8")
    page = (STATIC / "index.html").read_text("utf-8")
    block = text[text.index("const LAYERS = ["):text.index("// What is out of the ordinary")]
    words = re.findall(r'(?:label|about|title): "([^"]+)"', block)
    words += [w for legend in re.findall(r"legend: \[(\[.*\])\]", block)
              for w in re.findall(r'(?:^|, )\["([^"]+)", (?:"#|[A-Z])', legend)]
    words += re.findall(r'\w+: "([^"]+)"', block[block.index("const SHORT"):block.index(
        "// Presets")])
    words += re.findall(r'(?:aria-label|placeholder)="([^"]+)"', page)
    titles = {"Power cut at Vigevano: 57 customers": "Guasto elettrico a Vigevano: 57 clienti",
              "Germany: drop seen by merit-nt": "Germania: calo visto da merit-nt",
              "1 h ago · 2 times · 45 km from home": "un’ora fa · 2 volte · a 45 km da casa",
              "circling, emergencies · no answer: electricity":
                  "in cerchio, emergenze · non rispondono: elettricità",
              "Tortona, 44 m": "Tortona, 44 m"}
    (tmp_path / "italian.mjs").write_text((STATIC / "italian.js").read_text("utf-8"))
    (tmp_path / "check.mjs").write_text(f"""
      import {{ say, ITALIAN }} from "./italian.mjs";
      const words = {json.dumps(words)}, titles = {json.dumps(list(titles))};
      console.log(JSON.stringify({{ missing: words.filter((w) => !ITALIAN.has(w)),
        said: titles.map(say) }}));""")
    out = json.loads(subprocess.run(  # noqa: S603
        ["node", str(tmp_path / "check.mjs")],  # noqa: S607
        capture_output=True, text=True, check=True).stdout)
    assert len(words) > 200 and out["missing"] == []
    assert out["said"] == list(titles.values())

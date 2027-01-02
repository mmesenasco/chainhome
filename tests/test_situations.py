"""The engine: signals joined into situations, with what speaks for and against."""

import asyncio
import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from chainhome import situations as s
from chainhome import words
from chainhome.collectors import ALL
from chainhome.db import Batch, Cell, Event, Place, Sample, Track
from chainhome.situations import AGAINST, CERTAIN, HINTS, LIKELY, MEASURES, POSSIBLE, STATES, Proof

HOUR = 3600
NOW = int(datetime(2026, 11, 10, 15, 0, tzinfo=s.ROME).timestamp())
LAT, LON = 44.89, 8.86


@pytest.fixture
def world(config, db):
    """Writes what sources would write, and asks the rules what they see."""
    lat, lon = config.lat, config.lon

    def put(source, now=NOW, **parts):
        db.store(source, Batch(**parts), private=False, now=now)

    def look(now=NOW, measures=None):
        found, broken = s.examine(s.View(db, config, now), measures or [])
        assert not broken, broken
        return {c.kind: (c, sure) for c, sure in found}

    def story(title, topic, town="Tortona", at=None, ago=HOUR, paper="Il Piccolo", **more):
        return Track(title[:12], NOW - ago, *(at or (lat, lon)), {
            "title": title, "url": "https://x.it/1", "paper": paper, "topic": topic,
            "town": town, **more})

    return SimpleNamespace(db=db, config=config, put=put, look=look, story=story, lat=lat, lon=lon)


def event(kind, ago=600, lat=LAT, lon=LON, severity=1, title="x", uid=None, **data):
    return Event(uid or f"{kind}-{ago}-{lat}", kind, NOW - ago, title, severity, lat, lon, data)


def test_certainty_counts_witnesses_not_repetitions():
    def p(source, weight, **facts):
        return Proof(source, "x", weight, NOW, facts)
    assert s.certainty([p("ingv", STATES)]) == CERTAIN
    assert s.certainty([p("fires", MEASURES), p("fires", MEASURES)]) == LIKELY
    assert s.certainty([p("fires", MEASURES), p("local_news", HINTS, paper="A")]) == CERTAIN
    assert s.certainty([p("local_news", HINTS, paper="A"), p("local_news", HINTS, paper="B")]
                       ) == LIKELY
    assert s.certainty([p("adsb_area", HINTS), p("adsb_military", HINTS)]) == POSSIBLE
    assert s.certainty([p("fires", MEASURES), p("local_news", AGAINST)]) == POSSIBLE
    assert s.certainty([p("air", HINTS), p("air_measured", AGAINST)]) is None


def test_a_quiet_day_has_no_situation(world):
    world.put("home_line", snapshot=[Track("line", NOW, LAT, LON, {"up": True, "since": None})])
    world.put("lightning", cells=[Cell("60.0,20.0", NOW, 9, 0, 0)])
    assert world.look() == {}


def test_an_earthquake_told_by_two_agencies_and_felt_by_the_instrument_is_one(world):
    world.put("ingv", events=[event("earthquake", 900, 44.85, 8.45, 2, "M 4.8 3 km NW Quattordio",
                                    magnitude=4.8, depth_km=10.0)])
    world.put("emsc", events=[event("earthquake", 905, 44.86, 8.47, 2, "M 4.7 Northern Italy",
                                    magnitude=4.7, depth_km=9.0)])
    world.put("seismograph", events=[event("ground_shake", 890, severity=1)])
    quake, sure = world.look()["quake"]
    assert (quake.level, quake.house, sure) == (2, 2, CERTAIN)
    assert [p.code for p in quake.proofs] == ["quake", "quake", "shake"]
    assert quake.facts["where"] == "3 km NW Quattordio"


def test_small_and_far_earthquakes_are_left_out(world):
    world.put("ingv", events=[event("earthquake", 900, 44.36, 7.45, 0, "M 1.3 x", magnitude=1.3,
                                    depth_km=9.9)])
    world.put("emsc", events=[event("earthquake", 900, 35.4, 25.0, 1, "M 4.5 Crete", magnitude=4.5,
                                    depth_km=6.0)])
    assert world.look() == {}


def test_a_shake_nobody_explains_is_only_possible_and_then_doubted(world):
    world.put("seismograph", events=[event("ground_shake", 300, severity=1)])
    assert world.look()["quake"][1] == LIKELY
    assert world.look(NOW + 1800)["quake"][1] == POSSIBLE


def test_storm(world):
    world.put("lightning", cells=[Cell("44.90,8.95", NOW - 300, 12, 0, 0)])
    world.put("arpa_radar", samples=[Sample("max_dbz/10km", NOW - 60, 57)])
    world.put("local_news", snapshot=[
        world.story("Grandine e vento forte in città", "weather"),
        world.story("Polveri fini sopra i limiti", "weather")])
    storm, sure = world.look()["storm"]
    assert (storm.level, storm.house, sure) == (2, 2, CERTAIN)
    assert [p.code for p in storm.proofs] == ["lightning", "radar", "story"]


def river(world, value, before, limits=(1.0, 2.0, 3.0), zone=0):
    world.put("arpa_rivers", places=[Place("level_m/1", "Serravalle Scrivia", 44.80, 8.86, {
        "thresholds": list(limits), "river": "SCRIVIA"})], samples=[
            Sample("level_m/1", NOW - 600, value), Sample("level_m/1", NOW - 4500, before)])
    world.db.set_state("flood", json.dumps({"home": zone}))


@pytest.mark.parametrize(("zone", "house"), [(0, 1), (1, 2), (2, 2)])
def test_what_a_river_means_for_the_house_depends_on_the_flood_zones(world, zone, house):
    river(world, 2.4, 1.6, zone=zone)
    flood, sure = world.look()["flood"]
    assert (flood.key, flood.level, flood.house, sure) == ("Scrivia", 2, house, CERTAIN)
    assert flood.facts["change"] == 0.8


def test_a_river_that_climbs_after_heavy_rain_is_seen_before_the_threshold(world):
    river(world, 0.7, 0.1)
    assert "flood" not in world.look()
    world.put("arpa_rain", events=[event("heavy_rain", 1800, 44.7, 8.95, 2, name="Busalla", mm=90)])
    flood, sure = world.look()["flood"]
    assert flood.level == 1 and sure == CERTAIN and flood.facts["over"] == 0


def heat(mw, ago=1800, at=(44.80, 8.90)):
    return event("heat", ago, *at, 1, mw=mw, first=NOW - ago, familiar=False)


def test_a_fire_seen_from_space_grows_with_each_witness(world):
    world.put("fires", events=[heat(2)])
    assert "fire" not in world.look()  # a bonfire
    world.put("fires", events=[heat(12)])
    fire, sure = world.look()["fire"]
    assert (fire.level, sure) == (1, LIKELY)
    assert s.certainty(world.look(NOW + 12 * HOUR)["fire"][0].proofs) == POSSIBLE  # nobody tells it
    world.put("local_news", snapshot=[world.story("Capannone in fiamme", "fire", "Villalvernia",
                                                  (44.81, 8.86))])
    world.put("adsb_area", events=[event("aircraft_circling", 900, 44.81, 8.91, title="VF52: x",
                                         role="rescue")])
    fire, sure = world.look()["fire"]
    assert (fire.level, sure, fire.facts["town"]) == (2, CERTAIN, "Villalvernia")


def test_smoke_towards_home_and_a_plant_beside_the_fire(world, monkeypatch):
    monkeypatch.setattr(s, "plants", lambda *a: ["Deposito"])
    world.put("fires", events=[heat(30, at=(world.lat - 0.05, world.lon))])
    world.put("wind", snapshot=[Track("home", NOW, LAT, LON, {
        "hours": [{"ts": NOW, "kmh": 12, "from": 180}]})])
    fire, _ = world.look()["fire"]
    assert fire.level == 3 and fire.house == 2
    assert {"plant", "smoke"} <= {p.code for p in fire.proofs}
    world.put("wind", snapshot=[Track("home", NOW, LAT, LON, {
        "hours": [{"ts": NOW, "kmh": 12, "from": 0}]})])
    assert "smoke" not in {p.code for p in world.look()["fire"][0].proofs}


def cut(customers, at, fault=True):
    return Track(f"t{at}", NOW - 300, *at, {"name": "Tortona", "fault": fault, "until": None,
                                            "customers": customers, "since": NOW - 1200})


def test_power_cut_and_line_down_tell_the_same_story(world):
    world.put("power_cuts", snapshot=[cut(1500, (world.lat, world.lon)), cut(9000, (45.4, 9.2)),
                                      cut(900, (world.lat, world.lon + 0.01), fault=False)])
    world.put("home_line", snapshot=[Track("line", NOW, LAT, LON,
                                           {"up": False, "since": NOW - 900})])
    seen = world.look()
    assert (seen["power"][0].level, seen["power"][0].house) == (2, 2)
    assert seen["power"][0].facts["customers"] == 1500
    assert seen["line"][0].facts["where"] == "power"


def test_weather_is_a_cause_only_close_by_and_before(world):
    world.put("power_cuts", snapshot=[cut(1500, (world.lat, world.lon))])  # since 20 minutes ago

    def causes(ago, km):
        world.put("wind_measured", events=[event(
            "strong_wind", ago, world.lat + km / 111.2, world.lon, kmh=70,
            title="Strong wind at Novi: 70 km/h")])
        return [p for p in world.look()["power"][0].proofs if p.code == "weather"]

    assert not causes(3600, 50)  # too far
    assert not causes(6 * HOUR, 5)  # too long before
    assert not causes(60, 5)  # after
    [cause] = causes(3600, 9)
    assert cause.facts == {"what": "strong_wind", "title": "Strong wind at Novi: 70 km/h", "km": 9}


def test_where_the_line_is_broken(world):
    down = [Track("line", NOW, LAT, LON, {"up": False, "since": NOW - 900})]
    world.put("home_line", snapshot=down)
    assert world.look()["line"][0].facts["where"] == "house"
    world.put("networks", events=[event("network_drop", 600, severity=2, scope="asn35612",
                                        until=NOW - 60, ongoing=True)])
    assert world.look()["line"][0].facts["where"] == "operator"
    world.put("home_line", snapshot=[Track("line", NOW, LAT, LON, {"up": True, "since": None})])
    network, sure = world.look()["network"]
    assert network.house == 0 and sure == POSSIBLE  # here everything works


def test_trains_find_their_cause_far_away(world):
    """29 December 2026: a line stopped near Milan, and the trains of Tortona late."""
    world.put("trains", events=[event("train_delays", HOUR, severity=2, title="10 trains cancelled",
                                      until=NOW - 60, most=16)])
    title = "Linea Milano - Genova circolazione sospesa in prossimità di Locate Triulzi"
    world.put("rail", events=[
        event("rail", 2 * HOUR, 45.35, 9.22, 2, title, uid="a", km=59, over=False,
              cause="accident"),
        event("rail", 2 * HOUR, 45.35, 9.22, 2, "Linea AV Milano - Bologna: Piacenza", uid="b",
              km=68, over=False, cause="technical")])
    world.db.set_state("news.items", json.dumps([
        {"title": "Persona travolta da un treno sulla linea Milano-Genova", "topic": "crash",
         "url": "https://x.it", "paper": "Radio Gold", "ts": NOW - HOUR, "town": None}]))
    trains, sure = world.look()["trains"]
    assert (trains.level, trains.house, sure) == (3, 1, CERTAIN)
    assert trains.facts["cause"] == "accident"
    assert trains.facts["line"] == "Milano - Genova"
    said = {"kind": "trains", "facts": trains.facts}
    assert words.title(said, True) == "Treni fermi, linea Milano - Genova"
    assert [p.code for p in trains.proofs] == ["delays", "notice", "story"]


def test_roads_are_joined_by_place_and_works_left_out(world):
    def road(uid, what, lat, name="A7 Genova-Serravalle", closed=False):
        return event("road", 900, lat, 8.86, 2, f"{name}: x", uid=uid, what=what, road=name,
                     closed=closed)
    world.put("roads", events=[road("a", "accident", 44.85, closed=True),
                               road("b", "hazard", 44.86), road("c", "works", 44.88, closed=True),
                               road("d", "queue", 44.88)])
    found, _ = s.examine(s.View(world.db, world.config, NOW))
    assert len(found) == 1 and len(found[0][0].proofs) == 2 and found[0][0].level == 2


def test_dust_is_believed_when_measured_near_home(world):
    def station(value):
        return [Track("1", NOW - 20 * HOUR, world.lat, world.lon, {
            "name": "Tortona", "values": {"pm10": [NOW - 20 * HOUR, value]}})]
    hours = [Sample("pm10/home", NOW - i * HOUR, 60) for i in range(5)]
    world.put("air", samples=hours)
    world.put("air_piedmont", snapshot=station(30))
    assert "air" not in world.look()  # the model says so, the instrument does not
    world.put("air_piedmont", snapshot=station(70))
    dust, sure = world.look()["air"]
    assert (dust.level, dust.facts["value"], sure) == (1, 70, CERTAIN)


def test_smog_told_by_the_papers_about_another_town_does_not_concern_the_house(world):
    world.put("air_piedmont", snapshot=[Track("1", NOW - 20 * HOUR, world.lat, world.lon, {
        "name": "Tortona", "values": {"pm10": [NOW - 20 * HOUR, 32]}})])
    world.put("local_news", snapshot=[world.story("Smog, diesel fermi", "service", "Alessandria",
                                                  (44.91, 8.61))])
    smog, sure = world.look()["air"]
    assert (smog.house, smog.facts["town"], sure) == (0, "Alessandria", POSSIBLE)


def test_the_warning_is_that_of_today(world):
    at = f"{world.lat:.2f},{world.lon:.2f}"
    world.put("dpc_bulletin", samples=[
        Sample(f"today/Scrivia@{at}", NOW - 25 * HOUR, 0),
        Sample(f"tomorrow/Scrivia@{at}", NOW - 25 * HOUR, 2)],
        events=[event("weather_alert", 25 * HOUR, severity=2, zone="Scrivia", valid="2026-11-10",
                      risks={"hydraulic": 2, "thunderstorm": 1})])
    warning, sure = world.look()["warning"]
    assert (warning.level, warning.house, sure) == (2, 2, CERTAIN)
    assert warning.facts["risks"] == ["hydraulic"]
    world.put("dpc_bulletin", samples=[Sample(f"today/Scrivia@{at}", NOW - HOUR, 0)])
    assert "warning" not in world.look()  # a newer bulletin took it back


def test_a_plant_that_stops_explains_the_grid_but_is_no_situation_alone(world):
    down = event("plant_down", 900, gone=700, unit="X 1", town="Voghera")
    world.put("plants", events=[down, event("plant_down", 9 * HOUR, gone=400, unit="OLD")])
    assert "grid" not in world.look()
    world.put("grid", events=[event("grid_frequency", 600, severity=2, worst=49.8,
                                    until=NOW - 60)])
    proofs = {p.code: p.facts for p in world.look()["grid"][0].proofs}
    assert proofs["stopped"] == {"many": 1, "gone": 700, "name": "Voghera"}


def test_tension_needs_two_different_signs(world):
    def m(key, level):
        return {"key": key, "level": level, "value": 9, "usual": 3}
    assert "tension" not in world.look(measures=[m("military", 1), m("tankers", 1)])
    found = world.look(measures=[m("military", 1), m("sirens", 1)])
    assert found["tension"][1] == LIKELY and found["tension"][0].house == 0
    calm = [m(k, 0) for k in ("tankers", "recon", "baltic")]
    assert world.look(measures=[m("military", 1), m("sirens", 1), *calm])["tension"][1] == POSSIBLE


def test_a_broken_rule_does_not_hide_the_others(world, monkeypatch):
    world.put("lightning", cells=[Cell("44.90,8.95", NOW - 300, 12, 0, 0)])

    def wrong(view):
        raise KeyError("x")
    monkeypatch.setattr(s, "RULES", (wrong, s.storms))
    found, broken = s.examine(s.View(world.db, world.config, NOW))
    assert [c.kind for c, _ in found] == ["storm"] and broken == ["wrong: KeyError: 'x'"]


def case(kind="road", key="a", level=1, seen=NOW, lat=LAT, proofs=None, **kw):
    return s.Case(kind, key, level, 2, seen - 60, seen, lat, LON,
                  proofs or [Proof("roads", "road", STATES, seen)], {}, **kw)


def test_the_life_of_a_situation(db):
    [row] = s.update(db, [(case(quiet=HOUR), POSSIBLE)], set(), NOW)
    assert row["house"] == 1  # a doubt does not alarm the house
    more = [Proof("roads", "road", STATES, NOW), Proof("adsb_area", "circling", MEASURES, NOW)]
    s.update(db, [(case(level=2, seen=NOW + 60, proofs=more), CERTAIN)], set(), NOW + 60)
    seen = s.report(db, [], NOW + 60)
    assert seen["house"] == 2 and seen["open"][0]["id"] == row["id"]
    assert [x["what"] for x in seen["open"][0]["story"]] == ["opened", "level", "sure", "proof"]
    s.update(db, [], set(), NOW + 1800)
    seen = s.report(db, [], NOW + 1800)
    assert seen["open"][0]["fading"] and seen["house"] == 0
    s.update(db, [], set(), NOW + 3 * HOUR)
    seen = s.report(db, [], NOW + 3 * HOUR)
    assert not seen["open"] and seen["closed"][0]["closed"] == NOW + 60
    assert seen["closed"][0]["top"] == 2


def test_a_blind_source_does_not_end_a_situation(db):
    s.update(db, [(case(quiet=HOUR), CERTAIN)], set(), NOW)
    s.update(db, [], {"roads"}, NOW + 3 * HOUR)
    [row] = s.report(db, ["roads", "gdelt"], NOW + 3 * HOUR)["open"]
    assert row["unseen"]
    assert s.report(db, ["roads", "gdelt"], NOW)["blind"] == ["roads"]
    s.update(db, [], {"roads"}, NOW + 8 * HOUR)
    assert not s.report(db, [], NOW + 8 * HOUR)["open"]


def test_a_signal_close_by_joins_and_one_far_away_does_not(db):
    s.update(db, [(case(join_km=4), CERTAIN)], set(), NOW)
    s.update(db, [(case(key="b", lat=LAT + 0.02, join_km=4), CERTAIN),
                  (case(key="c", lat=LAT + 0.2, join_km=4), CERTAIN)], set(), NOW + 60)
    assert len(s.report(db, [], NOW + 60)["open"]) == 2


def test_what_was_over_before_being_seen_is_not_opened(db):
    assert s.update(db, [(case(seen=NOW - 5 * HOUR, quiet=HOUR), CERTAIN)], set(), NOW) == []


def test_every_eye_is_a_source():
    names = {c.name for c in ALL}
    assert {e for eyes in s.EYES.values() for e in eyes} <= names


def test_the_collector_runs_on_an_empty_database(config, db):
    from chainhome.collectors.situations import Situations
    batch = asyncio.run(Situations(config, db, None).collect())
    assert batch.note == "0 open, house 0"


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_page_has_words_for_everything_the_rules_can_say(tmp_path):
    """In both languages, for every kind and every proof."""
    rules = Path(s.__file__).read_text("utf-8")
    codes = set(re.findall(r'Proof\((?:[^(),]|\([^)]*\)|\[[^\]]*\])+?,\s*"(\w+)"', rules))
    codes |= {"over", "climbing", "cut", "drop"}
    assert {"quake", "lightning", "story", "above_usual", "line_works", "no_quake"} <= codes
    words = (Path(s.__file__).parent / "static" / "situations.js").read_text("utf-8")
    (tmp_path / "situations.mjs").write_text(words)
    facts = {"magnitude": 4, "km": 9, "name": "Airspace of X", "title": "x", "mm": 9, "level": 1,
             "over": 1, "metres": 1.2, "change": 0.4, "many": 3, "most": 4, "value": 9, "usual": 4,
             "key": "military", "keys": ["recon"], "scale": "G", "share": 12, "customers": 2000,
             "hz": 49.9, "ring": "10km", "town": "Tortona", "river": "Scrivia", "what": "accident",
             "road": "A7", "zone": "Z", "risks": ["hydraulic"], "where": "area", "towns": 2,
             "signs": 2, "gone": 7, "mw": 9, "minutes": 12, "length": 2, "from": "Tortona",
             "to": "Voghera", "kmh": 40, "km2": 12, "due": 1}
    sources = {x for eyes in s.EYES.values() for x in eyes} | set(re.findall(
        r'Proof\("(\w+)"', rules))
    (tmp_path / "check.mjs").write_text(f"""
      import {{ SHAPE, speak }} from "./situations.mjs";
      const facts = {json.dumps(facts)}, bad = [];
      for (const it of [true, false]) {{
        const say = speak(it);
        for (const code of {json.dumps(sorted(codes))}) {{
          const {{ text }} = say.proof({{ source: "ingv", code, weight: 1, ts: 1, facts }});
          if (text === code || /undefined|NaN|null/.test(text)) bad.push([it, code, text]);
        }}
        for (const kind of {json.dumps(sorted(s.EYES))}) {{
          const one = {{ kind, facts, house: 2, level: 2, sure: 1 }};
          const text = `${{say.title(one)}} ${{say.detail(one)}}`;
          if (say.title(one) === kind || /undefined|NaN|null/.test(text)) 
            bad.push([it, kind, text]);
          if (!SHAPE[kind]) bad.push([kind, "no shape"]);
        }}
        for (const name of {json.dumps(sorted(sources))})
          if (say.source(name) === name) bad.push([it, name, "no name"]);
      }}
      console.log(JSON.stringify(bad));""")
    done = subprocess.run([shutil.which("node"), tmp_path / "check.mjs"],  # noqa: S603
                          capture_output=True, text=True, timeout=30, check=False)
    assert not done.stderr, done.stderr
    assert json.loads(done.stdout) == []

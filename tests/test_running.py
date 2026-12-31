"""Estimated trains: stops, delays and the way along the tracks."""

from datetime import datetime

import pytest

from chainhome.collectors.rail import ROME, station_table
from chainhome.geo import distance_km
from chainhome.running import believable, clock, journeys, merge
from chainhome.tracks import Tracks, length

STATIONS = station_table()
READ = datetime(2026, 12, 28, 18, 50, tzinfo=ROME)
NOW = int(READ.timestamp())


def at(text):
    return int(clock(text, READ).timestamp())


def train(time, *stops, n="3035", late=0, cancelled=None):
    return {"n": n, "kind": "RV", "to": "Genova", "at": time, "late": late, "platform": "2",
            "cancelled": cancelled, "next": [list(s) for s in stops]}


def test_short_names_of_stops():
    tortona = tuple(STATIONS.find("Tortona")[1])
    for short, full in (("MI ROGOREDO", "Milano Rogoredo"),
                        ("GENOVA P.P.", "Genova Piazza Principe"),
                        ("MILANO C.LE", "Milano Centrale"), ("CASTEL S.G.", "Castel San Giovanni"),
                        ("ARQUATA SCR.", "Arquata Scrivia"),
                        ("S.GIULIANO P", "San Giuliano Piemonte"),
                        ("TO.LINGOTTO", "Torino Lingotto"), ("POZZOLO FOR.", "Pozzolo Formigaro")):
        assert STATIONS.near(short, tortona)[0] == full
    assert STATIONS.near("XYZ", tortona) is None


def test_times_around_midnight():
    late = datetime(2026, 12, 28, 23, 50, tzinfo=ROME)
    assert clock("00:10", late).day == 29 and clock("23:40", late).day == 28
    assert clock("--", late) is None


def test_two_boards_are_one_train():
    boards = {"Tortona": (NOW, [train("18:53", ("ARQUATA SCR.", "19:08"), late=5)]),
              "Voghera": (NOW, [train("18:42", ("TORTONA", "18:52"), ("ARQUATA SCR.", "19:08"),
                                      late=10)])}
    [t] = merge({}, boards, STATIONS, ROME, NOW).values()
    assert [s[0] for s in t["stops"]] == ["Voghera", "Tortona", "Arquata Scrivia"]
    assert t["late"] == 10  # the nearest station to the train knows best
    # Ten minutes later it has left Voghera, but not the memory.
    later = merge({"3035/28": t}, {"Tortona": boards["Tortona"]}, STATIONS, ROME, NOW + 600)
    assert [s[0] for s in later["3035/28"]["stops"]][0] == "Voghera"
    assert later["3035/28"]["late"] == 5
    # Off every board it goes on by itself, and is forgotten after the last stop.
    assert merge(later, {}, STATIONS, ROME, NOW + 1200)
    assert not merge(later, {}, STATIONS, ROME, NOW + 6000)


def test_a_way_follows_the_tracks():
    tracks = Tracks.bundled()
    a, b = (tuple(STATIONS.find(n)[1]) for n in ("Tortona", "Genova Piazza Principe"))
    way = tracks.way(a, b)
    straight = distance_km(*a, *b)
    assert len(way) > 30 and straight < length(way) < straight * 1.4
    assert distance_km(*way[0], *a) < 0.4 and distance_km(*way[-1], *b) < 0.4
    assert tracks.way(b, a) == way[::-1]
    rome = tuple(STATIONS.find("Roma Termini")[1])
    assert tracks.way(a, rome) is None and tracks.way(rome, a) is None  # outside the map


@pytest.mark.parametrize("ends", [
    "Novara|Vercelli", "Vercelli|Santhià", "Santhià|Biella S. Paolo", "Novara|Domodossola",
    "Novara|Arona", "Gallarate|Luino", "Gallarate|Varese", "Novara|Milano Centrale",
    "Milano Centrale|Bergamo", "Brescia|Verona Porta Nuova", "Chivasso|Ivrea",
    "Mortara|Novara", "Tortona|Voghera", "Savona|Ventimiglia", "Imperia|Sanremo",
    "Torino Porta Nuova|Bardonecchia"])
def test_the_railways_reach_where_trains_run(ends):
    a, b = (tuple(STATIONS.find(n)[1]) for n in ends.split("|"))
    way = Tracks.bundled().way(a, b)
    assert way and length(way) < distance_km(*a, *b) * 1.5


def test_a_train_without_rails_has_no_way():
    stops = [["Tortona", *STATIONS.find("Tortona")[1], NOW],
             ["Roma Termini", *STATIONS.find("Roma Termini")[1], NOW + 18000]]
    doc = journeys({"1/28": {"n": "1", "kind": "FR", "to": "Roma", "stops": stops, "late": 0,
                             "cancelled": None, "seen": NOW}}, Tracks.bundled(), NOW)
    assert doc["ways"] == [[]] and len(doc["trains"]) == 1


def test_what_the_page_receives():
    trains = merge({}, {"Tortona": (NOW, [
        train("18:53", ("ARQUATA SCR.", "19:08"), late=5),
        train("18:55", ("ARQUATA SCR.", "19:10"), n="1", cancelled=True),
        train("20:53", ("ARQUATA SCR.", "21:08"), n="2")])}, STATIONS, ROME, NOW)
    doc = journeys(trains, Tracks.bundled(), NOW)
    [t] = doc["trains"]  # not the cancelled one, nor the one of two hours later
    assert t["hops"] == [[0, at("18:58"), at("19:13")]]
    assert doc["ways"][0][0] == pytest.approx([8.862, 44.9], abs=0.01)


def test_a_stop_that_cannot_be_reached_is_left_out():
    asti, pavia = STATIONS.find("Asti"), STATIONS.find("Villanova d’Ardenghi")
    pessione, turin = STATIONS.find("Pessione"), STATIONS.find("Torino Lingotto")
    stops = [[name, *place, NOW + minutes * 60] for (name, place), minutes in (
        (asti, 0), (pavia, 20), (pessione, 26), (turin, 48))]
    kept = believable(stops, "FM6")  # Pavia and back at 900 km/h
    assert [s[0] for s in kept] == ["Asti", "Pessione", "Torino Lingotto"]
    old = {"26620/28": {"n": "26620", "kind": "FM6", "to": "Torino", "stops": stops, "late": 0,
                        "cancelled": None, "seen": NOW}}  # remembered by an earlier version
    [t] = journeys(old, Tracks.bundled(), NOW)["trains"]
    assert [s[0] for s in t["stops"]] == ["Asti", "Pessione", "Torino Lingotto"]
    assert STATIONS.near("VILLANOVA", tuple(pessione[1]))[0] == "Villanova d’Asti"


def test_no_train_is_faster_than_trains_are():
    rome, milan = STATIONS.find("Roma Termini"), STATIONS.find("Milano Centrale")
    ride = [[rome[0], *rome[1], NOW], [milan[0], *milan[1], NOW + 10800]]
    assert len(believable(ride, "ALTA VELOCITA'")) == 2
    ride[1][3] = NOW + 3600
    assert len(believable(ride, "ALTA VELOCITA'")) == 1


def test_where_a_train_comes_from(config, db):
    """The arrivals say it; who leaves and is not expected to arrive begins there."""
    import json

    from chainhome.collectors.rail import ROME, Trains
    now = int(datetime(2026, 12, 29, 12, 0, tzinfo=ROME).timestamp())
    collector = Trains(config, db, None)
    db.set_state("trains.origins", json.dumps({"ts": now, "from": {"119": ["Zurich Hb", now]}}))
    collector.arriving = {"Tortona": {"119"}}
    rows = [{"n": n, "at": at} for n, at in (("119", "13:00"), ("77", "13:10"), ("5", "12:02"))]
    collector.starting({"Tortona": (now, rows)}, now)
    known = json.loads(db.get_state("trains.origins"))["from"]
    assert known["119"][0] == "Zurich Hb" and known["77"][0] == "Tortona"
    assert "5" not in known  # it may have just arrived

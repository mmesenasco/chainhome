"""Estimated trains: stops, delays and the way along the tracks."""

from datetime import datetime

import pytest

from chainhome.collectors.rail import ROME, station_table
from chainhome.geo import distance_km
from chainhome.running import clock, journeys, merge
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
    assert tracks.way(a, rome) == [a, rome]  # outside the map of tracks: a straight line


def test_what_the_page_receives():
    trains = merge({}, {"Tortona": (NOW, [
        train("18:53", ("ARQUATA SCR.", "19:08"), late=5),
        train("18:55", ("ARQUATA SCR.", "19:10"), n="1", cancelled=True),
        train("20:53", ("ARQUATA SCR.", "21:08"), n="2")])}, STATIONS, ROME, NOW)
    doc = journeys(trains, Tracks.bundled(), NOW)
    [t] = doc["trains"]  # not the cancelled one, nor the one of two hours later
    assert t["hops"] == [[0, at("18:58"), at("19:13")]]
    assert doc["ways"][0][0] == pytest.approx([8.862, 44.9], abs=0.01)

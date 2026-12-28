"""Road bulletins placed from their words, and measured traffic."""

import io
import zipfile
from datetime import datetime

import pytest

from chainhome.collectors.traffic import ROME, RoadFlow, Roads, classify, period
from chainhome.db import Batch, Sample
from chainhome.roads import Gazetteer, parse_table, plain

NOW = int(datetime(2026, 12, 28, 17, 15, tzinfo=ROME).timestamp())
PLACES = Gazetteer({
    "roads": {"a7": ["1"], "a7 milano genova": ["1"], "ss10 padana inferiore": ["2"]},
    "points": {"1": {"tortona": [44.90, 8.80], "casei gerola": [45.00, 8.93],
                     "genova": [44.41, 8.89], "a12 genova rosignano": [44.44, 8.90]},
               "2": {"bettola di sarmato": [45.05, 9.49], "sarmato": [45.06, 9.49]}},
    "towns": {"genova": [44.41, 8.93], "cavenago": [45.58, 9.41]}})


def test_the_stretch_starts_where_the_words_say():
    a, b = PLACES.find("A7 Milano-Genova", "code tra Svincolo Tortona e Svincolo Casei Gerola")
    assert (a, b) == ([44.90, 8.80], [45.00, 8.93])
    a, b = PLACES.find("A7 Milano-Genova", "lavori tra 7,55 km dopo Svincolo Tortona e "
                                           "Svincolo Casei Gerola in direzione Genova")
    assert a == pytest.approx([44.95, 8.865], abs=0.005) and b == [45.00, 8.93]


def test_the_longest_name_wins_and_the_direction_is_not_a_place():
    assert PLACES.find("SS10 Padana Inferiore", "incidente a Incrocio Bettola Di Sarmato") == [
        [45.05, 9.49]]
    assert PLACES.find("A7 Milano-Genova", "coda a Allacciamento A12 Genova-Rosignano "
                                           "in direzione Tortona") == [[44.44, 8.90]]
    assert PLACES.find("A7 Milano-Genova", "incidente a Svincolo Atlantide") is None


def test_a_street_belongs_to_a_town_with_exactly_that_name():
    assert PLACES.town("Genova Via Donghi") == [44.41, 8.93]
    assert PLACES.town("Cavenago d Adda SP169") is None  # not the other Cavenago
    assert plain("Podestà  D'Ampezzo") == "podesta d ampezzo"


def test_words_and_dates():
    assert classify("ripristino incidente causa veicolo in fiamme") == ("cleared", False)
    assert classify("tratto chiuso causa frana") == ("hazard", True)
    assert classify("code causa incidente") == ("accident", False)
    start, end = period("chiuso dalle 08:00 del 4 alle 17:00 del 5 gennaio 2027", NOW)
    assert [datetime.fromtimestamp(t, ROME).strftime("%d/%m/%y %H") for t in (start, end)] == [
        "04/01/27 08", "05/01/27 17"]
    assert period("code a tratti", NOW) == (None, None)


def feed(*items):
    return ('<?xml version="1.0"?><rss xmlns:dc="http://purl.org/dc/elements/1.1/"><channel>'
            + "".join(f"<item><title>{t}</title><description>{t}\n {d} &lt;br/&gt; (Fonte)"
                      "</description><dc:date>2026-12-28T16:10:00Z</dc:date></item>"
                      for t, d in items) + "</channel></rss>")


def test_bulletins_become_events(config, db):
    batch = Roads(config, db, None).build(feed(
        ("A7 Milano-Genova", "tratto chiuso causa incidente tra Svincolo Tortona e Svincolo "
                             "Casei Gerola in direzione Genova"),
        ("Genova Via Donghi", "incidente a Via Donghi"),
        ("A7 Milano-Genova", "lavori dalle 08:00 del 4 gennaio 2027 a Svincolo Tortona"),
        ("A7 Milano-Genova", "coda a Svincolo Atlantide")), PLACES, NOW)
    closed, street = batch.events
    assert (closed.severity, closed.data["what"], closed.data["closed"]) == (2, "accident", True)
    assert closed.data["path"] == [[8.80, 44.90], [8.93, 45.00]]
    assert closed.data["text"].startswith("tratto chiuso")
    assert street.data["town_only"] is True and street.severity == 1
    assert batch.note == "4 bulletins, 3 placed on the map, 2 within 250 km"


def test_only_plain_feeds_are_read(config, db):
    with pytest.raises(ValueError, match="plain feed"):
        Roads(config, db, None).build('<!DOCTYPE x [<!ENTITY a "b">]><rss/>', PLACES, NOW)


def test_the_table_of_junctions_is_read_through_its_segments():
    files = {
        "NAMES": "NID;NAME\n1;Tortona\n2;Milano-Genova\n3;Milano\n4;Genova",
        "ROADS": "LCD;ROADNUMBER;RNID;N1ID;N2ID\n10;A7;2;3;4",
        "SEGMENTS": "LCD;ROA_LCD\n20;10",
        "POINTS": "LCD;N1ID;ROA_LCD;SEG_LCD;XCOORD;YCOORD\n"
                  + "\n".join(f"{i};1;{'' if i == 1 else 100 + i};20;+00880000;+4490000"
                              for i in range(1, 120))}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(f"DAT/{name}.DAT", "\ufeff" + text)
    table = parse_table(out.getvalue())
    assert Gazetteer(table).find("A7 Milano-Genova", "coda a Svincolo Tortona") == [[44.9, 8.8]]
    assert table["towns"]["milano"] == [45.46, 9.19]


def flow(speed, accuracy=100, count=500):
    return (f'<traffic_data xmlns="https://x/y" end_time="2026-12-28T16:10:00.000Z"><FDT_data '
            f'lcd1="7" Road_name="SS10" offset="5" direction="positive" lat="44.92" lng="8.89" '
            f'accuracy="{accuracy}"><speedflow flow="{count}" speed="{speed}"/></FDT_data>'
            '</traffic_data>').encode()


def test_flow_is_compared_with_the_usual_speed(config, db):
    source = RoadFlow(config, db, None)
    [point] = source.build(flow(60), {}).snapshot
    assert "ratio" not in point.data
    for i in range(200):
        db.store("road_flow", Batch(samples=[Sample("speed/7+5", NOW - 600 * i, 50 + i % 20)]),
                 private=False)
    usual = source.learn(NOW)
    assert usual["speed"]["7+5"] == 67
    batch = source.build(flow(30), usual)
    assert batch.snapshot[0].data["ratio"] == 0.45 and "1 slow" in batch.note
    with pytest.raises(ValueError, match="no working sensor"):
        source.build(flow(0, accuracy=0), usual)

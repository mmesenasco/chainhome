"""Railway notices and strikes. Titles are of the kind that RFI and the ministry publish."""

import json
from datetime import datetime
from pathlib import Path

import pytest

import chainhome
from chainhome.collectors.rail import ROME, Rail, Rows, Stations, Strikes, Trains, board
from chainhome.db import Batch, Event

TABLE = json.loads((Path(chainhome.__file__).parent / "stations.json").read_text("utf-8"))
NOW = int(datetime(2026, 12, 28, 19, 0, tzinfo=ROME).timestamp())


def feed(*titles, day="Mon, 28 Dec 2026 17:37:00 +0100"):
    items = "".join(f"<item><title>{t}</title><link>https://www.rfi.it/{i}</link>"
                    f"<pubDate>{day}</pubDate><guid>{i}</guid></item>"
                    for i, t in enumerate(titles))
    return f"<rss version='2.0'><channel>{items}</channel></rss>"


def build(config, *titles, known=None, **more):
    return Rail(config, None, None).build(feed(*titles, **more), Stations(TABLE), known or {},
                                          NOW).events


def test_a_stopped_line_between_two_stations(config):
    [e] = build(config, "Linea Milano - Genova: dalle ore 17:30 circolazione sospesa tra Voghera "
                        "e Tortona per un inconveniente tecnico alla linea")
    assert e.data["stations"] == ["Voghera", "Tortona"] and e.severity == 2
    assert e.data["km"] < 3 and e.data["cause"] == "technical" and "end" not in e.data
    assert len(e.data["path"]) == 2


def test_one_station_and_only_the_line(config):
    near, line = build(
        config, "Nodo di Milano: circolazione rallentata in prossimità di Milano Lambrate per "
                "l’intervento delle Forze dell’Ordine",
        "Linea Caserta - Foggia: circolazione rallentata per la rimozione di un veicolo")
    assert near.data["stations"] == ["Milano Lambrate"] and near.data["cause"] == "police"
    assert near.severity == 1 and "whole_line" not in near.data
    assert line.data["whole_line"] and line.data["stations"] == ["Caserta", "Foggia"]


def test_names_written_in_another_way():
    stations = Stations(TABLE)
    assert stations.find("Castel S. Pietro")[0] == "Castel San Pietro Terme"
    assert stations.find("Verona")[0] == "Verona Porta Nuova"
    assert stations.find("Atlantide") is None


def test_when_trains_run_again(config):
    said = "Linea Ventimiglia – Genova: {}circolazione tornata regolare tra Loano e Pietra Ligure"
    [e] = build(config, said.format("dalle ore 19:15 "))
    assert e.severity == 0 and datetime.fromtimestamp(e.data["end"], ROME).hour == 19
    [e] = build(config, said.format(""))  # already over at first sight: nobody knows since when
    assert "end" not in e.data
    [e] = build(config, said.format(""), known={e.uid: {"start": NOW - 9000, "over": False}})
    assert e.data["end"] == NOW and e.ts == NOW - 9000
    [e] = build(config, said.format("dalle ore 01:20 "), day="Mon, 28 Dec 2026 23:00:00 +0100")
    assert datetime.fromtimestamp(e.data["end"], ROME).day == 29


def row(**more):
    d = {"inizio": "15/01/2027", "fine": "15/01/2027", "sindacato": "UILT-UIL",
         "settore": "Ferroviario", "categoria": "PERSONALE SOC. RFI", "modalita": "24 ORE",
         "rilevanza": "Nazionale", "stato": "In Programma", "regione": " Italia",
         "provincia": "Tutte", "note": " "} | more
    return "<tr " + " ".join(f'data-{k}="{v}"' for k, v in d.items()) + "><td>x</td></tr>"


def strikes(config, *rows, db=None):
    parser = Rows()
    parser.feed("<table>" + "".join(rows) + "</table>")
    return Strikes(config, db, None).build(parser.found, NOW).events


def test_strikes_national_or_near_home(config):
    found = strikes(config, row(), row(sindacato="FIT-CISL"),
                    row(regione="Liguria", provincia="Genova", rilevanza="Locale"),
                    row(regione="Puglia", rilevanza="Locale"),
                    row(stato="Revocato", fine="1/2/2027"))
    assert len(found) == 2
    assert found[0].data["unions"] == "UILT-UIL, FIT-CISL" and found[0].severity == 1
    assert found[0].title == "Strike, railways: Personale RFI"
    assert found[1].data["where"] == "Genova, Liguria"
    with pytest.raises(ValueError, match="no strike"):
        strikes(config)


def test_hours_of_a_strike(config):
    a, b, c = strikes(
        config, row(modalita="24 ORE: DALLE 21.00 DEL 15/1 ALLE 20.59 DEL 16/1", fine="16/01/2027"),
        row(modalita="24 ORE: DALLE 00.00 ALLE 24.00"),
        row(modalita="FERROVIARIO: DALLE 9.00 ALLE 17.00 - AEREO: DALLE 10.00 ALLE 14.00"))
    when = [datetime.fromtimestamp(t, ROME).strftime("%d %H:%M") for e in (a, b, c)
            for t in (e.data["start"], e.data["end"])]
    assert when == ["15 21:00", "16 20:59", "15 00:00", "16 00:00", "15 00:00", "16 00:00"]
    assert a.data["exact"] and "exact" not in c.data


def test_a_strike_called_off_disappears(config, db):
    old, gone = (Event(uid=u, kind="strike", ts=ts, title=u) for u, ts in
                 (("past", NOW - 9), ("ahead", NOW + 9)))
    db.store("strikes", Batch(events=[old, gone]), private=False)
    Strikes(config, db, None).withdraw(set(), NOW)
    assert [r["uid"] for r in db.rows("SELECT uid FROM events")] == ["past"]


def departure(number, delay, to="GENOVA PIAZZA PRINCIPE"):
    cells = (("RVettore", '<img alt="TRENITALIA" />'), ("RCategoria", '<img alt="Categoria RV" />'),
             ("RTreno", number), ("RStazione", f"<div> {to} </div>"), ("ROrario", "18:53"),
             ("RRitardo", f" {delay} "), ("RBinario", "<div> 2 </div>"))
    return f'<tr id="{number}" name="treno" class="row">' + "".join(
        f'<td id="{k}" headers="H" scope="row">{v}</td>' for k, v in cells) + "</tr>"


def monitor(*rows):
    return ('<b>aggiornato il </b> 28/12/2026 <span class="normal"> alle ore </span> 18:49:20'
            "<tbody>" + "".join(rows) + "</tbody>")


def test_a_board():
    ts, trains = board(monitor(departure(1, ""), departure(2, "25"), departure(3, "RITARDO"),
                               departure(4, "CANCELLATO")))
    assert datetime.fromtimestamp(ts, ROME).strftime("%H:%M:%S") == "18:49:20"
    assert [t["late"] for t in trains] == [0, 25, None, None]
    assert [bool(t["cancelled"]) for t in trains] == [False, False, False, True]
    assert trains[0]["to"] == "Genova Piazza Principe" and trains[0]["kind"] == "RV"
    with pytest.raises(ValueError, match="not a board"):
        board("<html>Error</html>")


def test_many_late_trains_are_one_event(config):
    source, table = Trains(config, None, None), Stations(TABLE)
    late = [departure(n, "35") for n in range(3)]
    boards = {"Tortona": board(monitor(*late)), "Voghera": board(monitor(*late[:2]))}
    batch, episode = source.build(boards, table, None, NOW)
    assert len(batch.events) == 1 and batch.events[0].severity == 1  # each train counts once
    assert [t.data["state"] for t in batch.snapshot] == [2, 2]
    again, episode = source.build(boards, table, episode, NOW + 600)
    assert again.events[0].uid == batch.events[0].uid
    later, _ = source.build(boards, table, episode, NOW + 9000)
    assert later.events[0].uid != batch.events[0].uid
    calm, _ = source.build({"Tortona": board(monitor(departure(1, "5")))}, table, None, NOW)
    assert not calm.events and calm.snapshot[0].data["state"] == 0


def test_no_train_at_night_is_not_an_error(config):
    batch, _ = Trains(config, None, None).build({"Tortona": board(monitor())}, Stations(TABLE),
                                                None, NOW)
    assert batch.snapshot[0].data["trains"] == []

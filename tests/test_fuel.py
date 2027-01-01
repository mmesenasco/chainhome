import asyncio
import io
import json
import tarfile
from datetime import date

import pytest

from chainhome.collectors.entsoe import Entsoe
from chainhome.collectors.fuel import Fuel, best, moment, quarters, table, unpack
from chainhome.db import Batch, Sample

DAY = date(2026, 12, 28)


def prices(rows, day=DAY, split="|"):
    return "\n".join([f"Estrazione del {day}", split.join(
        ("idImpianto", "descCarburante", "prezzo", "isSelf", "dtComu"))] + [
        split.join((str(i), fuel, str(p), str(alone), f"{on:%d/%m/%Y} 19:30:14"))
        for i, fuel, p, alone, on in rows]) + "\n"


def pumps(config, n=6):
    return "\n".join([f"Estrazione del {DAY}", "|".join(
        ("idImpianto", "Gestore", "Bandiera", "Tipo Impianto", "Nome Impianto", "Indirizzo",
         "Comune", "Provincia", "Latitudine", "Longitudine"))] + [
        f"{i}|Someone|Brand|Stradale|Pump {i}|Via Emilia {i}   15057|TORTONA|AL|"
        f"{config.lat + i / 1000}|{config.lon}" for i in range(n)] + [
        "99|Far|Far|Stradale|Far|Via|ROMA|RM|41.9|12.5", "98|Bad|Bad|Stradale|Bad|Via|X|X||"])


def test_self_service_wins_and_silent_pumps_are_left_out():
    old = date(2026, 12, 1)
    _, rows = table(prices([
        (1, "Benzina", 2.2, 0, DAY), (1, "Benzina", 1.8, 1, DAY), (2, "Gasolio", 2.3, 0, DAY),
        (3, "Benzina", 1.7, 1, old), (4, "Benzina", 18.4, 1, DAY), (5, "Hi-Q", 1.9, 1, DAY),
    ]).splitlines())
    found = best(DAY, rows)
    assert {k: {f: p for f, (p, _) in v.items()} for k, v in found.items()} == {
        "1": {"petrol": 1.8}, "2": {"diesel": 2.3}}


def test_the_older_files_with_semicolons_are_read_too():
    day, rows = table(prices([(1, "GPL", 0.8, 0, DAY)], split=";").splitlines())
    assert day == DAY and best(day, rows)["1"]["lpg"][0] == 0.8


def test_pumps_nearby_and_what_is_unusual(config, db):
    fuel = Fuel(config, db, None)
    before = date(2026, 12, 21)
    fuel.build(pumps(config), prices([(i, "Benzina", 1.8, 1, before) for i in range(6)], before))
    db.store("fuel", Batch(samples=[Sample("petrol/home", moment(before), 1.8)]), private=False)
    now = [1.88, 1.88, 1.88, 1.88, 1.88, 2.1]
    batch = fuel.build(pumps(config), prices(
        [(i, "Benzina", p, 1, DAY) for i, p in enumerate(now)] + [(99, "Benzina", 1.6, 1, DAY)]))
    assert [t.entity for t in batch.snapshot] == [*(str(i) for i in range(6)), "p/AL"]
    area = batch.snapshot[-1].data
    assert (area["petrol"], area["name"]) == (1.88, "Alessandria")
    odd = {t.entity: t.data["why"] for t in batch.snapshot if "why" in t.data}
    assert odd == {"5": [{"fuel": "petrol", "was": 1.8}]}
    [jump] = batch.events
    assert jump.kind == "fuel_jump" and "up 4%" in jump.title
    assert {s.series: s.value for s in batch.samples}["petrol/home"] == 1.88


def test_the_whole_province_of_home_is_kept(config, db):
    lines = pumps(config)
    lines += f"\n50|X|Y|Stradale|Same|Via|ACQUI TERME|AL|{config.lat - 0.5}|{config.lon}"
    lines += f"\n51|X|Y|Stradale|Other|Via|PAVIA|PV|{config.lat + 0.5}|{config.lon}"
    lines += f"\n52|X|Y|Stradale|Close|Via|VOGHERA|PV|{config.lat + 0.1}|{config.lon}"
    told = [(i, "Benzina", 1.8, 1, DAY) for i in range(6)]
    told += [(50, "Benzina", 1.5, 1, DAY), (51, "Benzina", 1.5, 1, DAY),
             (52, "Benzina", 1.8, 1, DAY)]
    batch = Fuel(config, db, None).build(lines, prices(told))
    kept = {t.entity: t.data for t in batch.snapshot if "area" not in t.data}
    assert {"50", "52"} < set(kept) and "51" not in kept
    assert kept["50"]["why"] == [{"fuel": "petrol", "usual": 1.8}]
    values = {s.series: s.value for s in batch.samples}
    assert values["pumps/home"] == 7  # the middle price around home is still of 25 km


def test_a_province_that_moves_alone_is_told(config, db):
    before = date(2026, 12, 21)
    db.store("fuel", Batch(samples=[Sample(f"petrol/{w}", moment(before), 1.8)
                                    for w in ("italy", "p/AL", "p/PV")]), private=False)
    rows = Fuel(config, db, None).provinces(
        DAY, {"petrol/italy": 1.9, "petrol/p/AL": 1.9, "petrol/p/PV": 1.8})
    assert {t.entity: "why" in t.data for t in rows} == {"p/AL": False, "p/PV": True}


def test_the_archives_asked_and_read(tmp_path):
    assert quarters(DAY) == [f"2026/2026_{q}_tr.tar.gz" for q in (3, 2, 1)] + [
        "2025/2025_4_tr.tar.gz"]
    path = tmp_path / "q.tar.gz"
    with tarfile.open(path, "w:gz") as out:
        for name, body in (("a.csv", prices([(i, "Benzina", 1.8, 1, DAY) for i in range(5)])),
                           ("broken.csv", "nothing"), ("notes.txt", "x")):
            info = tarfile.TarInfo(name)
            info.size = len(body.encode())
            out.addfile(info, io.BytesIO(body.encode()))
    rows = unpack(path, {"home": [str(i) for i in range(5)], "p/AL": ["0"]})
    assert {(s.series, s.value) for s in rows} == {
        ("petrol/italy", 1.8), ("petrol/home", 1.8), ("pumps/home", 5)}


def test_a_known_file_is_not_downloaded_again(config, db):
    asked = []

    class Fake(Fuel):
        async def get(self, url, **_):
            asked.append(url.rsplit("/", 1)[-1])
            return 206, f"Estrazione del {DAY}\nidImpianto".encode(), {}

    db.set_state("fuel.day", f"{DAY} province")
    db.set_state("fuel.past", json.dumps(quarters(DAY)))
    assert asyncio.run(Fake(config, db, None).collect()).note.startswith("still")
    assert asked == ["prezzo_alle_8.csv"]


@pytest.mark.parametrize(("price", "told"), [(120, 0), (260, 1)])
def test_an_unusual_price_of_electricity_is_told(config, db, price, told):
    now = 1798459200 + 12 * 3600  # a Monday
    db.store("entsoe", Batch(samples=[
        Sample("price/north", now - 86400 * k - 1800, 118 + k % 5) for k in range(1, 57)]
        + [Sample("price/north", now - 1800, price)]), private=False)
    events = Entsoe(config, db, None).unusual(now)
    assert len(events) == told
    assert all("260.0 €/MWh, usually" in e.title for e in events)


def test_energy_for_the_charts(config, db):
    import time

    from test_map import ask
    now = int(time.time())
    db.store("entsoe", Batch(samples=[Sample("load", now, 1), Sample("load", now - 90000, 2),
                                      Sample("load", now - 200000, 3)]), private=False)
    db.store("fuel", Batch(samples=[Sample("petrol/home", now, 1.8), Sample("lpg/home", now, 1)]),
             private=False)
    [(_, doc)] = ask(config, db, "/api/energy",
                     collectors=[Entsoe(config, db, None), Fuel(config, db, None)])
    assert doc == {"entsoe": {"load": [[now - 90000, 2], [now, 1]]},
                   "fuel": {"petrol/home": [[now, 1.8]]}}

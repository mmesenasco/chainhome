"""Is it the house, the area, the operator, the service, or everybody?"""

import asyncio
import time
from datetime import UTC, datetime
from email.utils import format_datetime

import pytest

from chainhome.collectors import internet as net
from chainhome.config import _operators
from chainhome.db import Batch, Sample

NOW = int(time.time())


def iso(ts):
    return datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


def test_the_line_is_down_after_two_minutes(config, db):
    line, state = net.HomeLine(config, db, None), {}
    good = line.build([12.0, None, 9.5], {}, state, NOW)
    assert good.snapshot[0].data["ms"] == 9.5
    assert not good.events
    assert not line.build([None] * 3, {}, state, NOW + 60).events  # one minute can be anything
    [event] = line.build([None] * 3, {}, state, NOW + 120).events
    assert (event.kind, event.ts, event.data["ongoing"]) == ("line_down", NOW + 60, True)
    [ended] = line.build([10.0] * 3, {}, state, NOW + 180).events
    assert ended.uid == event.uid
    assert ended.data == {"until": NOW + 120, "ongoing": False}
    assert not line.build([10.0] * 3, {}, state, NOW + 240).events


def test_minutes_down_are_counted(config, db):
    db.store("home_line", Batch(samples=[Sample("up", NOW - 60 * i, int(i > 3))
                                         for i in range(1, 11)]), private=False)
    data = net.HomeLine(config, db, None).build([5.0], {}, {}, NOW).snapshot[0].data
    assert (data["down_minutes"], data["watched_minutes"]) == (3, 11)


def probe(number, on, ago, asn=35612, lat=44.9, lon=8.9):
    return {"id": number, "asn_v4": asn, "is_anchor": False,
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "status": {"id": 1 if on else 2, "since": iso(NOW - ago)}}


def test_probes_going_off_together(config, db):
    atlas = net.Atlas(config, db, None)
    steady = [probe(i, True, 90000) for i in range(6)]
    quiet = atlas.build([*steady, probe(7, False, 300), probe(8, False, 30 * 86400)], {}, {}, NOW)
    assert len(quiet.snapshot) == 7  # the one that has been off for a month is left out
    assert not quiet.events
    together = atlas.build(steady + [probe(i, False, 300) for i in (7, 8, 9)], {}, {}, NOW)
    assert {e.data["scope"] for e in together.events} == {"area", "as35612"}
    pings = {1001: [{"prb_id": 1, "timestamp": NOW, "avg": 20.0, "rcvd": 3},
                    {"prb_id": 2, "timestamp": NOW, "avg": -1, "rcvd": 0}]}
    marks = {t.entity: t.data for t in atlas.build(steady, pings, {}, NOW).snapshot}
    assert (marks["1"]["rtt"], marks["2"]["lost"], marks["3"]["lost"]) == (20.0, True, False)


def test_an_operator_below_its_usual(config, db):
    networks = net.Networks(config, db, None)

    def data(last):
        return [[{"datasource": "ping-slash24", "from": NOW - 86400, "step": 600,
                  "values": [600] * 140 + last + [None, None]}]]

    assert net.compare([600] * 140 + [100, 590, None], 0, 600)["share"] > 0.9  # one odd reading
    assert net.compare([2] * 140, 0, 600) is None  # too small to judge
    found = [("asn", "35612", "Eolo", None, data([200, 210]))]
    batch = networks.build(found, {}, NOW)
    assert batch.snapshot[0].data["level"] == 2
    assert batch.events[0].title == "Fewer networks answer: Eolo"
    assert not networks.build([("asn", "1", "X", None, data([600, 590]))], {}, NOW).events
    with pytest.raises(ValueError, match="signal"):
        networks.build([], {}, NOW)


def test_traffic_of_an_exchange(config, db):
    def log(last):
        return [[NOW - 86400 + 300 * i, 4e11, 4e11] for i in range(288)] + [[NOW, last, last]]

    exchanges = net.Exchanges(config, db, None)
    fine = exchanges.build({"MINAP": log(3.9e11)}, NOW)
    assert fine.snapshot[0].data["gbps"] == 390
    assert not fine.events
    assert exchanges.build({"MINAP": log(1e11)}, NOW).events[0].severity == 2


def test_status_pages():
    assert net.read_page({"status": {"indicator": "major", "description": "Outage"}}) == (
        2, "Outage")
    assert net.read_page({"status": {"description": "All Systems Operational"}}) == (0, "")
    assert net.read_google([
        {"end": "2026-01-01", "status_impact": "SERVICE_OUTAGE"},
        {"status_impact": "SERVICE_DISRUPTION", "affected_products": [{"title": "Gmail"}]},
    ]) == (2, "Gmail")
    apple = {"services": [{"serviceName": "Mail", "events": [
        {"eventStatus": "ongoing", "statusType": "Outage"}]}, {"serviceName": "Maps", "events": [
            {"eventStatus": "resolved", "statusType": "Outage"}]}]}
    assert net.read_apple(apple) == (2, "Mail")
    assert net.read_slack({"active_incidents": []}) == (0, "")
    event = {"service": "ec2-eu-south-1", "service_name": "EC2", "region_name": "Milan",
             "status": "3"}
    far = event | {"service": "ec2-me-central-1", "region_name": "UAE"}
    assert net.read_aws([far, event]) == (3, "EC2, Milan")
    assert net.read_aws([far, event | {"end_time": "1"}]) == (0, "")
    assert net.read_azure(b"<rss><channel/></rss>") == (0, "")


def test_a_service_with_a_fault(config, db):
    services, state = net.Services(config, db, None), {}
    batch = services.build({"Google": (2, "Gmail"), "Zoom": (1, "Slow")}, state, NOW)
    assert [e.title for e in batch.events] == ["Google reports a fault: Gmail"]
    [ended] = services.build({"Google": (0, ""), "Zoom": (0, "")}, state, NOW + 900).events
    assert ended.data["ongoing"] is False
    assert not services.build({"Google": (0, "")}, state, NOW + 1800).events


def test_applications_blocked_in_a_country(config, db):
    def row(code, bad, total):
        return {"probe_cc": code, "anomaly_count": bad, "confirmed_count": 0,
                "measurement_count": total}

    batch = net.Blocked(config, db, None).build(
        {"whatsapp": [row("RU", 90, 100), row("IT", 2, 100), row("BY", 5, 6), row("CN", 9, 99)],
         "tor": [row("RU", 40, 50)]}, NOW)
    assert [(t.entity, t.data["apps"]) for t in batch.snapshot] == [("RU", ["WhatsApp", "Tor"])]
    assert {s.series for s in batch.samples} == {"blocked/RU", "blocked/IT"}


def test_security_warnings(config, db):
    def item(title, text="", host="www.acn.gov.it"):
        return (f"<item><title>{title}</title><link>https://{host}/w/{len(title)}</link>"
                f"<description>{text}</description><pubDate>"
                f"{format_datetime(datetime.fromtimestamp(NOW - 60, UTC))}</pubDate></item>")

    feed = "<rss><channel>" + item("Aggiornamenti Android", "sfruttamento attivo in rete") \
        + item("Vulnerabilità in PostgreSQL") + item("Altro", host="bad.example") \
        + "</channel></rss>"
    batch = net.Cyber(config, db, None).build(feed.encode(), NOW)
    assert [(e.severity, e.data["house"]) for e in batch.events] == [(1, True), (0, False)]


def test_knocking_on_a_closed_door():
    assert asyncio.run(net.knock("127.0.0.1", 1)) is None


def test_operators_are_checked():
    assert _operators("A|1, B|22") == (("A", 1), ("B", 22))
    with pytest.raises(ValueError, match="OPERATORS"):
        _operators("Eolo")

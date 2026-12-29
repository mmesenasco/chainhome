"""Cloudflare Radar, against the shapes of its public reference."""

import asyncio
import logging
import time
from datetime import UTC, datetime

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from chainhome.collectors import cloudflare
from chainhome.config import Config

NOW = int(time.time())
TOKEN = "secret-token-of-a-test"  # noqa: S105


def iso(ago, zone="Z"):
    return datetime.fromtimestamp(NOW - ago, UTC).strftime("%Y-%m-%dT%H:%M:%S") + zone


OUTAGE = {"id": "550", "asnsDetails": [{"asn": "1", "name": "NET", "location": None}],
          "startDate": iso(9000), "endDate": None, "description": "A cut", "scope": "Lviv",
          "locations": ["UA", "US"], "locationsDetails": [{"code": "UA", "name": "Ukraine"}],
          "linkedUrl": "http://example.com",
          "outage": {"outageCause": "CABLE_CUT", "outageType": "REGIONAL"}}
ANOMALY = {"uuid": "u1", "type": "AS", "status": "UNVERIFIED", "startDate": iso(3600),
           "asnDetails": {"asn": "35612", "name": "NGI", "location": {"code": "IT", "name": "I"}}}
HIJACK = {"id": 7, "hijacker_asn": 666, "victim_asns": [3269], "prefixes": ["192.0.2.0/24"],
          "confidence_score": 9, "min_hijack_ts": iso(600, ""), "max_hijack_ts": iso(300, ""),
          "on_going_count": 1, "is_stale": False}
LEAK = {"id": 8, "leak_asn": 5, "leak_seg": [5, 6], "prefix_count": 3, "finished": True,
        "min_ts": iso(600, ""), "max_ts": iso(300, ""), "detected_ts": iso(300, "")}
ANSWERS = {
    "/annotations/outages": {"annotations": [OUTAGE, {"id": "odd"}]},
    "/traffic_anomalies": {"trafficAnomalies": [
        ANOMALY, ANOMALY | {"uuid": "u2", "outageId": "9"}]},
    "/bgp/hijacks/events": {"events": [HIJACK], "asn_info": [{"asn": 666, "org_name": "Bad"}]},
    "/bgp/leaks/events": {"events": [LEAK, LEAK | {"id": 9, "leak_seg": [5, 12874]}],
                          "asn_info": [{"asn": 5, "org_name": "Five"}]}}


def run(config, db, monkeypatch, status=200):
    asked = []

    async def answer(request):
        asked.append((request.path, request.headers.get("Authorization")))
        if status != 200:
            return web.json_response({"success": False}, status=status)
        return web.json_response({"success": True, "result": ANSWERS[request.path]})

    async def scenario():
        app = web.Application()
        app.router.add_get("/{tail:.*}", answer)
        async with TestServer(app) as fake, aiohttp.ClientSession() as session:
            monkeypatch.setattr(cloudflare, "API", str(fake.make_url("")).rstrip("/"))
            return await cloudflare.CloudflareRadar(config, db, session).collect()

    return asyncio.run(scenario()), asked


@pytest.fixture
def keyed(config, monkeypatch):
    monkeypatch.setenv("CHAINHOME_CLOUDFLARE_TOKEN", TOKEN)
    return Config.from_env()


def test_it_is_off_without_a_token(config, keyed, db):
    assert not cloudflare.CloudflareRadar(config, db, None).enabled()
    assert cloudflare.CloudflareRadar(keyed, db, None).enabled()


def test_the_four_kinds_of_news(keyed, db, monkeypatch):
    batch, asked = run(keyed, db, monkeypatch)
    assert {a for _, a in asked} == {f"Bearer {TOKEN}"}
    assert len(asked) == 4
    events = {e.uid: e for e in batch.events}
    assert set(events) == {"out-550-UA", "drop-u1", "hijack-7", "leak-9"}
    outage = events["out-550-UA"]
    assert (outage.kind, outage.severity, outage.data["ongoing"]) == ("internet_outage", 1, True)
    assert outage.data["url"] is None  # only https links are passed on
    assert events["drop-u1"].title == "Cloudflare sees less traffic: Eolo, not verified"
    assert events["hijack-7"].title == (
        "Possible route hijack: addresses of TIM announced by Bad")
    assert (events["hijack-7"].severity, events["hijack-7"].data["ongoing"]) == (2, True)
    assert events["leak-9"].data["through"] == ["Five", "Fastweb"]
    assert "1 not understood" in batch.note
    assert len(batch.snapshot) == 4
    assert TOKEN not in str(batch)


def test_a_refused_token_is_said_plainly(keyed, db, monkeypatch, caplog):
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError, match="Radar > Read") as error:
        run(keyed, db, monkeypatch, status=403)
    assert TOKEN not in str(error.value) + caplog.text

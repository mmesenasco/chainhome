"""Earthquakes of Europe, SIGMET, warnings to ships and travel advice."""

import asyncio
import json
import time
from datetime import UTC, datetime

import pytest

from chainhome.collectors import europe

NOW = int(time.time())


def iso(ts):
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_an_earthquake_told_twice_is_kept_once(config, db):
    def quake(uid, lat, mag=4.04):
        return {"properties": {"unid": uid, "time": iso(NOW - 600), "lat": lat, "lon": 20.0,
                               "mag": mag, "depth": -8.0, "flynn_region": "CRETE, GREECE"}}

    batch = europe.Emsc(config, db, None).build(
        [quake("a", 35.0), quake("b", 44.0)], [(NOW - 590, 44.2, 20.1)], NOW)
    [event] = batch.events
    assert (event.uid, event.title, event.data["depth_km"]) == ("a", "M 4.0 Crete, Greece", 8.0)
    assert "1 already told" in batch.note


def test_sigmet_over_the_theatre(config, db):
    def row(lat, hazard="VA", until=3600):
        return {"firId": "LIRR", "seriesId": "1", "validTimeFrom": NOW, "hazard": hazard,
                "validTimeTo": NOW + until, "firName": "LIRR ROMA", "base": 0, "top": 20000,
                "coords": [{"lat": lat, "lon": 14}, {"lat": lat + 1, "lon": 14},
                           {"lat": lat, "lon": 15}]}

    batch = europe.Sigmet(config, db, None).build(
        [row(37), row(-10), row(37, until=-1), row(37, "XX"), row(37) | {"coords": None}], NOW)
    [mark] = batch.snapshot
    assert (mark.data["name"], mark.data["region"]) == ("Volcanic ash", "Roma")
    assert mark.data["ring"][0] == mark.data["ring"][-1]


def test_positions_of_a_warning():
    assert europe.positions("43 06.00 N - 031 36.00 E AND 35-30,0S 010-15.0 W") == [
        [31.6, 43.1], [-10.25, -35.5]]
    assert europe.positions("CANCEL THIS MSG 152059 MAR 27") == []


def test_warnings_to_ships(config, db):
    def item(number, subject, text):
        return (f"<navarea id_nav='{number}' fecha_emi='2026-12-24' asunto='{subject}' "
                f"loca='BLACK SEA'><![CDATA[{text}]]></navarea>")

    area = "IN AREA BOUNDED BY:<br />43 00 N - 031 00 E<br />44 00 N - 031 00 E<br />" \
           "44 00 N - 032 00 E"
    body = "<relacion>" + item(1, "GUNNERY EXERCISE", area) + item(2, "NAVAREAS III IN FORCE", "") \
        + item(3, "CABLE", "43 00 N - 005 00 E") + item(4, "NOTE", "nowhere") + "</relacion>"
    batch = europe.Navarea(config, db, None).build(body.encode(), NOW)
    assert [t.data["what"] for t in batch.snapshot] == ["firing", "cable"]
    assert len(batch.snapshot[0].data["ring"]) == 4
    assert "ring" not in batch.snapshot[1].data
    assert "1 without a position" in batch.note
    with pytest.raises(ValueError, match="unexpected"):
        europe.Navarea(config, db, None).build(b"<!DOCTYPE x><a/>", NOW)


def test_only_changed_pages_of_the_advice_are_read(config, db):
    asked = []
    pages = [{"base_path": f"/foreign-travel-advice/{slug}", "public_updated_at": iso(NOW),
              "details": {"change_description": "x"}} for slug in europe.SLUGS.values()]

    async def get(url, **kwargs):
        asked.append(url)
        if url == europe.ADVICE:
            return 200, json.dumps({"links": {"children": pages}}).encode(), {}
        status = ["avoid_all_travel_to_parts"] if url.endswith("/ukraine") else []
        return 200, json.dumps({"details": {"alert_status": status}}).encode(), {}

    source = europe.TravelAdvice(config, db, None)
    source.get = get
    batch = asyncio.run(source.collect())
    assert [(t.entity, t.data["level"]) for t in batch.snapshot] == [("UA", 2)]
    assert len(asked) == len(europe.SLUGS) + 1
    asked.clear()
    asyncio.run(source.collect())
    assert asked == [europe.ADVICE]


def test_every_country_of_the_advice_has_a_place():
    assert set(europe.SLUGS) <= set(europe.COUNTRY_POINTS) | set(europe.FAR)

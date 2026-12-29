"""Outage notices, written after the ENTSO-E schema: a real token is never used in the tests."""

import asyncio
import io
import zipfile
from dataclasses import replace

import pytest

from chainhome.collectors.plants import PAGE, PLACES, Plants, notices, outage, town

NOW = 1798560000  # 2026-12-29 16:00 UTC
NONE = (b"<Acknowledgement_MarketDocument><Reason><code>999</code><text>No matching data found"
        b"</text></Reason></Acknowledgement_MarketDocument>")


def notice(name="VOGHERA_1", nominal="400", rest="0", kind="A54", mrid="a", version=1, status="",
           start="2026-12-29T10:00Z", end="2026-12-31T10:00Z", points=None, step="PT1M"):
    unit = "production_RegisteredResource"
    rows = points or [(1, rest)]
    return (f"<Unavailability_MarketDocument xmlns='urn:x'><mRID>{mrid}</mRID>"
            f"<revisionNumber>{version}</revisionNumber>"
            + (f"<docStatus><value>{status}</value></docStatus>" if status else "")
            + f"<TimeSeries><mRID>1</mRID><businessType>{kind}</businessType>"
            f"<{unit}.name>{name} plant</{unit}.name><{unit}.pSRType.psrType>B04"
            f"</{unit}.pSRType.psrType><{unit}.pSRType.powerSystemResources.name>{name}"
            f"</{unit}.pSRType.powerSystemResources.name>"
            f"<{unit}.pSRType.powerSystemResources.nominalP unit='MAW'>{nominal}"
            f"</{unit}.pSRType.powerSystemResources.nominalP><Available_Period><timeInterval>"
            f"<start>{start}</start><end>{end}</end></timeInterval><resolution>{step}</resolution>"
            + "".join(f"<Point><position>{p}</position><quantity>{q}</quantity></Point>"
                      for p, q in rows)
            + "</Available_Period></TimeSeries></Unavailability_MarketDocument>").encode()


def packed(*documents):
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w") as z:
        for i, d in enumerate(documents):
            z.writestr(f"{i:03}-UNAVAILABILITY.xml", d)
    return box.getvalue()


@pytest.fixture
def plants(config, db):
    return Plants(replace(config, entsoe_token="not-a-real-token"), db, None)  # noqa: S106


def test_off_without_a_token(config, db, plants):
    assert plants.enabled() and not Plants(config, db, None).enabled()


def test_what_stands_still_now(plants):
    batch = plants.stopped([
        notice(nominal="520"), notice("UP_BRNDSSUDCE_2", "660", "330", "A53", "b"),
        notice("OLD", mrid="c", end="2026-12-29T12:00Z"),
        notice("TRIMMED", rest="395", mrid="d"),
        notice("CHIVASSO", mrid="e", kind="A53", start="2026-12-31T10:00Z",
               end="2027-01-02T10:00Z")], NOW)
    seen = {t.entity: t for t in batch.snapshot}
    assert set(seen) == {"now/VOGHERA_1", "now/UP_BRNDSSUDCE_2", "soon/CHIVASSO"}
    first = seen["now/VOGHERA_1"]
    assert first.data["gone"] == 520 and first.data["forced"] and first.data["town"] == "Voghera"
    assert first.data["kind"] == "gas" and (first.lat, first.lon) == (45.03, 8.97)
    assert {s.series: s.value for s in batch.samples} == {"gone/forced": 520, "gone/planned": 330}
    [event] = batch.events
    assert event.title == "Power plant stopped: VOGHERA_1, 520 MW less"


def test_kilowatts_called_megawatts():
    one = outage(notice(nominal="396000", rest="100000"))
    assert one["nominal"] == 396 and one["steps"][0][2] == 100
    mixed = outage(notice(nominal="396000", rest="100"))  # only one of the two is wrong
    assert mixed["nominal"] == 396 and mixed["steps"][0][2] == 100
    assert outage(notice(nominal="885", rest="885"))["steps"][0][2] == 885


def test_the_last_version_counts_and_a_cancelled_one_does_not(plants):
    batch = plants.stopped([notice(version=2, rest="200"), notice(version=1),
                            notice("LEINI", mrid="z", status="A09")], NOW)
    [only] = batch.snapshot
    assert only.data["gone"] == 200
    assert not plants.stopped([], NOW).snapshot


def test_steps_inside_a_notice(plants):
    # Whole until 14:00, then half, then nothing from 18:00.
    batch = plants.stopped([notice(points=[(1, 400), (5, 200), (9, 0)], step="PT60M")], NOW)
    assert batch.snapshot[0].data["gone"] == 200


def test_answers_that_hold_no_notice(plants):
    assert notices(NONE) == []
    with pytest.raises(ValueError, match="not the outages"):
        notices(b"<html>")
    with pytest.raises(ValueError, match="too many"):
        notices(b"<A><Reason><text>too many documents</text></Reason></A>")
    assert outage(b"<!DOCTYPE x><a/>") is None
    with pytest.raises(ValueError, match="none of the notices"):
        plants.stopped([b"<broken"], NOW)


def test_it_asks_for_every_page(plants):
    asked = []

    async def ask(since, until, **what):
        asked.append(what["offset"])
        many = PAGE if len(asked) == 1 else 3
        return packed(*(notice(f"UNIT {len(asked)} {i}", mrid=f"{len(asked)}-{i}")
                        for i in range(many)))
    plants.ask = ask
    asyncio.run(plants.collect())
    assert asked == ["0", "200"]


def test_the_codes_of_real_units():
    """Seen on 29 December 2026, or in the list of Terna."""
    real = {"UP_TAVAZZANO_5": "Tavazzano", "UP_LEVANTE_5": "Marghera Levante",
            "UP_NAPOLIL_4": "Napoli Levante", "UP_TORREVALN_2": "Torrevaldaliga Nord",
            "UP_TRRVLDLIGA_5": "Torrevaldaliga Sud", "UP_BRNDSSUDCE_1": "Brindisi Sud",
            "UP_BRINDISI_3": "Brindisi Nord", "UP_CNTRLDSCND_2": "Scandale",
            "UP_LA_CASELL_3": "La Casella", "UP_NPWRFRRRRB_8": "Ferrera Erbognone",
            "UP_S.F._DEL_1": "San Filippo del Mela", "UP_FIUMESANTO_5": "Fiume Santo"}
    assert {code: town(code)[0] for code in real} == real
    assert town("UP_SOMEWHERE_1") is None and town("UP_ALTOADDA_1") is None


def test_places_are_in_italy():
    assert all(36.6 < lat < 47.1 and 6.6 < lon < 18.6 for _, lat, lon in PLACES.values())

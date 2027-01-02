"""The page of the sources: errors remembered, and a request for help with nothing private in it."""

import asyncio
import time

import aiohttp
import pytest
from aiohttp.test_utils import TestClient, TestServer

from chainhome import health
from chainhome.collector import Collector, run_forever
from chainhome.config import Config
from chainhome.db import Batch
from chainhome.web import build_app


class Broken(Collector):
    """Reads a page that is gone."""

    name = "broken"
    interval = 600
    max_data_age = 3600
    attribution = "Somebody, CC BY 4.0"

    async def collect(self) -> Batch:
        try:
            int("no")
        except ValueError as exc:
            raise RuntimeError("the answer of http://192.168.1.18/x?token=abc123 changed") from exc


@pytest.fixture
def private(monkeypatch, tmp_path):
    for name, value in {"DATA_DIR": str(tmp_path), "LAT": "44.88623", "LON": "8.87735",
                        "ENTSOE_TOKEN": "very-secret-token", "WINDY_KEY": "windy-key-1"}.items():
        monkeypatch.setenv(f"CHAINHOME_{name}", value)
    return Config.from_env()


def fail(db, source, exc, now=None):
    try:
        raise exc
    except Exception as caught:
        health.failed(db, source, caught, now)


def ask(config, db, *paths, lang="it-IT,it;q=0.9"):
    async def scenario():
        app = build_app(config, db, [Broken(config, db, None)])
        async with TestClient(TestServer(app)) as client:
            out = []
            for path in paths:
                response = await client.get(path, headers={"Accept-Language": lang})
                out.append((response, await response.text()))
            return out
    return asyncio.run(scenario())


def test_an_error_is_remembered_with_its_course_and_its_end(db):
    fail(db, "x", ValueError("one"), 100)
    fail(db, "x", ValueError("one"), 200)
    fail(db, "x", TimeoutError(), 300)
    fault = health.trouble(db, "x")
    assert (fault["since"], fault["last"], fault["times"]) == (100, 300, 3)
    assert fault["kinds"] == {"ValueError: one": 2, "TimeoutError: ": 1}
    health.worked(db, "x", 400)
    health.worked(db, "x", 500)
    assert health.trouble(db, "x")["ended"] == 400
    assert health.recent(health.trouble(db, "x"), 500) and not health.recent(
        health.trouble(db, "x"), 400 + 8 * 86400)
    fail(db, "x", ValueError("two"), 600)
    assert health.trouble(db, "x")["since"] == 600 and "ended" not in health.trouble(db, "x")


def test_the_loop_writes_where_it_failed(config, db, monkeypatch):
    async def once():
        task = asyncio.create_task(run_forever(Broken(config, db, None)))
        while not health.trouble(db, "broken"):  # noqa: ASYNC110
            await asyncio.sleep(0.01)
        task.cancel()
    monkeypatch.setattr("random.uniform", lambda a, b: a)
    asyncio.run(once())
    course = health.trouble(db, "broken")["course"]
    assert course.startswith("RuntimeError: the answer of")
    assert "in collect" in course and "caused by" in course and "ValueError" in course
    assert "/home/" not in course


def test_nothing_private_is_left(private):
    said = health.redact(
        "GET https://web-api.tp.entsoe.eu/api?securityToken=very-secret-token&x=1 "
        "radius=44.89,8.88:300 Bearer abcdefgh1234 windy-key-1 at 192.168.1.18, 100.101.5.6, "
        "https://me:pw@host/ level 45.12345 and 12.50 on 8.8.8.8, version 3.13.1", private)
    for word in ("very-secret", "44.89", "8.88:", "abcdefgh1234", "windy-key", "192.168", "100.101",
                 "me:pw", "45.12345"):
        assert word not in said, word
    assert "12.50" in said and "8.8.8.8" in said and "3.13.1" in said and "tp.entsoe.eu" in said


def test_page_and_request_in_both_languages(private, db):
    now = int(time.time())
    db.store("broken", Batch(note="7 things", data_ts=now - 900), private=False, now=now - 900)
    error = RuntimeError("no <answer> from https://a.it/?lat=44.88623&key=abc "
                         "with very-secret-token")
    db.fail("broken", str(error))
    fail(db, "broken", error)
    (page, text), (_, prompt), (_, coded), (missing, _) = ask(
        private, db, "/status", "/api/status/broken/help", "/api/status/broken/help?code=1",
        "/api/status/nobody/help")
    assert missing.status == 404
    assert "script-src 'self'" in page.headers["Content-Security-Policy"]
    assert "Copia la richiesta" in text and "&lt;answer&gt;" in text and "In errore da" in text
    assert prompt.startswith("Aiutami a risolvere") and "Dove si è fermata" in prompt
    for word in ("Reads a page that is gone", "last good run: 20",
                 "note of the last good run: 7 things",
                 "read every: 600 s", "failures in a row: 1", "CHAINHOME_ENTSOE_TOKEN",
                 "RuntimeError: no <answer>", "aiohttp " + aiohttp.__version__):
        assert word in prompt, word
    assert "class Broken" in coded and "class Broken" not in prompt
    for out in (text, prompt, coded.split("```python")[0]):
        assert "very-secret-token" not in out and "44.88623" not in out and "key=abc" not in out
    [(_, english)] = ask(private, db, "/api/status/broken/help", lang="de")
    assert english.startswith("Help me solve")


def test_whose_mistake_it_is():
    def said(error):
        return health.plainly({"error": error, "note": "", "state": "blind"}, "it")
    address = "url='https://a.it/list?nearby=[lat],[lon],500&limit=50'"
    assert "di Chainhome" in said(f"ClientResponseError: 400, message='Bad Request', {address}")
    assert "guasto" in said(f"ClientResponseError: 502, message='Bad Gateway', {address}")
    assert "ENTSO" not in said("RuntimeError: ENTSO-E answers 599") and "guasto" in said(
        "RuntimeError: ENTSO-E answers 599")


def test_a_healthy_source_has_details_and_no_request(config, db):
    db.store("broken", Batch(note="fine"), private=False)
    [(_, text)] = ask(config, db, "/status", lang="en")
    assert "Details" in text and "All the sources answer." in text and "<button" not in text
    db.store("broken", Batch(note="7 things; PARTIAL a.it TimeoutError"), private=False)
    [(_, text)] = ask(config, db, "/status", lang="en")
    assert "a part is missing" in text and "<button" in text


def test_every_source_can_be_described(config, db):
    from chainhome.collectors import ALL
    for cls in ALL:
        c = cls(config, db, None)
        state = {"source": c.name, "state": "blind", "interval": c.interval, "last_ok": None,
                 "data_ts": None, "failures": 3, "error": "x", "note": None,
                 "attribution": c.attribution}
        text = health.request(c, state, None, [state], config, "en", code=True)
        assert f"class {cls.__name__}" in text and len(text) < 40_000, c.name


def test_the_last_reading_is_told_in_plain_words():
    def told(error="", note="", state="blind", lang="it"):
        return health.plainly({"error": error, "note": note, "state": state}, lang)

    assert told("rate limited, waiting 43105 s") == "Troppe richieste: riprova tra 12 ore."
    assert told("RuntimeError: ENTSO-E refuses the token: check X").startswith("La chiave")
    assert told("ClientResponseError 504, message='Gateway Timeout'", state="ok") == (
        "Ci mette troppo a rispondere. I dati di prima valgono ancora.")
    assert told("ValueError: no rows", lang="en") == "The answer is not the expected one."
    assert told(note="3 of 4, PARTIAL: x", state="ok") == "Risponde solo in parte."
    assert told(note="32 thermometers", state="ok") == "Nessun problema."

"""Data centres and masts of OpenStreetMap."""

import asyncio
import json
import time

import pytest

from chainhome.collectors.telecom import SERVERS, Telecom

NOW = int(time.time())


def test_a_centre_drawn_twice_is_one(config, db):
    batch = Telecom(config, db, None).build([
        {"type": "node", "id": 1, "lat": 44.9, "lon": 8.9, "tags": {"telecom": "data_center"}},
        {"type": "way", "id": 2, "center": {"lat": 44.9005, "lon": 8.9},
         "tags": {"telecom": "data_center", "name": "Uno", "building": "yes"}},
        {"type": "node", "id": 3, "lat": 44.9, "lon": 8.9,
         "tags": {"telecom": "data_center", "name": "Due"}},
        {"type": "node", "id": 4, "lat": 44.8, "lon": 8.9, "tags": {
            "man_made": "mast", "tower:type": "communication", "height": "30 m",
            "communication:mobile_phone": "yes", "communication:radio": "no"}}], NOW)
    assert [(t.entity, t.data["what"]) for t in batch.snapshot] == [
        ("w2", "data_center"), ("n3", "data_center"), ("n4", "mast")]
    assert batch.snapshot[2].data["carries"] == ["mobile phone"]
    assert batch.note.startswith("2 data centres within 250 km, 1 masts")


def test_the_place_asked_is_rounded(config, db):
    source = Telecom(config, db, None)
    assert f"{config.lat:.2f},{config.lon:.2f})" in source.query()


class Answer:
    def __init__(self, doc):
        self.doc = doc

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return None

    def raise_for_status(self):
        if self.doc is None:
            raise OSError("busy")

    async def read(self):
        return json.dumps(self.doc).encode()


def test_the_second_server_is_asked_when_the_first_fails(config, db):
    class Session:
        def __init__(self, *docs):
            self.docs, self.asked = list(docs), []

        def post(self, url, data):
            self.asked.append(url)
            return Answer(self.docs.pop(0))

    mast = {"type": "node", "id": 4, "lat": 44.8, "lon": 8.9, "tags": {"man_made": "mast"}}
    session = Session({"elements": [mast], "remark": "runtime error: timed out"},
                      {"elements": [mast]})
    batch = asyncio.run(Telecom(config, db, session).collect())
    assert len(batch.snapshot) == 1
    assert session.asked == list(SERVERS)
    with pytest.raises(RuntimeError, match="no Overpass server"):
        asyncio.run(Telecom(config, db, Session(None, None)).collect())

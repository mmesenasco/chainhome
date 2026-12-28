from pathlib import Path

import pytest

from chainhome.config import Config
from chainhome.db import Database

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def config(tmp_path, monkeypatch):
    for name in list(__import__("os").environ):
        if name.startswith("CHAINHOME_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("CHAINHOME_DATA_DIR", str(tmp_path))
    return Config.from_env()


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    yield database
    database.close()

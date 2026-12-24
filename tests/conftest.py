import json
from pathlib import Path

import pytest
import respx

from jobpilot import db
from jobpilot.fetch import Fetcher


def load(name):
    """A recorded, trimmed API reply."""
    return json.loads((Path(__file__).parent / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))


@pytest.fixture(autouse=True)
def api():
    """Stands in for the internet: a request that no test mocked raises instead of going out."""
    with respx.mock(assert_all_called=False) as router:
        router.get(path="/robots.txt", name="robots").respond(404)
        yield router


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Makes waiting instant, and records how long the code asked to wait."""
    waits = []
    monkeypatch.setattr("jobpilot.fetch.time.sleep", waits.append)
    return waits


@pytest.fixture
def fetcher():
    with Fetcher() as f:
        yield f


@pytest.fixture
def conn(tmp_path):
    connection = db.connect(tmp_path / "jobpilot.db")
    yield connection
    connection.close()

"""Shared test setup (pytest loads this file automatically).

Tests use their own throwaway SQLite file, never your real database.
"""
import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp.as_posix()}"
os.environ["ENFORCE_OPEN_HOURS"] = "false"  # so API tests don't depend on the time of day

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402  (imported after env vars are set)


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:  # "with" runs startup, which seeds the dataset
        yield c


@pytest.fixture
def make_user(client):
    """Create a fresh eval user and return auth headers for it."""
    def _make(diet="veg", allergens=(), city="Bengaluru", budget=500):
        r = client.post("/api/eval/token",
                        json={"diet": diet, "allergens": list(allergens), "city": city, "budget": budget})
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['token']}"}
    return _make

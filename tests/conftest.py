import secrets

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import audit
from scripts.seed_demo import seed


@pytest.fixture
def setup_demo(tmp_path, monkeypatch):
    monkeypatch.setenv("SENTINEL_DB", str(tmp_path / "protected.db"))
    monkeypatch.setenv("SENTINEL_FIXTURE_DB", str(tmp_path / "fixtures.db"))
    monkeypatch.setenv("SENTINEL_SIGNING_KEY", secrets.token_hex(32))
    for role in ("operator", "supervisor", "admin"):
        monkeypatch.setenv("SENTINEL_" + role.upper() + "_PASSWORD", secrets.token_hex(16))
    seed()
    with audit.transaction() as db:
        return [audit.principal(db, "demo-" + r) for r in ("operator", "supervisor", "admin")]


@pytest.fixture
def client(setup_demo):
    with TestClient(app) as session:
        yield session

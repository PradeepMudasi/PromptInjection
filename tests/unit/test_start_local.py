"""Unit tests for scripts.start_local readiness and configuration helpers."""
from __future__ import annotations

from scripts import start_local


def test_configure_environment_sets_defaults(tmp_path, monkeypatch):
    monkeypatch.delenv("SENTINEL_DB", raising=False)
    monkeypatch.delenv("SENTINEL_FIXTURE_DB", raising=False)
    monkeypatch.delenv("SENTINEL_PROVIDER_FACTORY", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("SENTINEL_SIGNING_KEY", raising=False)

    cfg = start_local.configure_environment(env_path=tmp_path / "missing.env")
    assert cfg["provider_factory"] == "backend.app.services.providers:build_providers"
    assert cfg["ollama_model"] == "qwen3:4b"


def test_ensure_seeded_creates_and_reuses_db(tmp_path, monkeypatch):
    db_path = tmp_path / "local.db"
    fix_path = tmp_path / "fixtures.db"
    monkeypatch.setenv("SENTINEL_DB", str(db_path))
    monkeypatch.setenv("SENTINEL_FIXTURE_DB", str(fix_path))
    for role in ("OPERATOR", "SUPERVISOR", "ADMIN"):
        monkeypatch.setenv(f"SENTINEL_{role}_PASSWORD", "demo-pass-123456")

    ok1, msg1 = start_local.ensure_seeded()
    assert ok1 and "Seeded" in msg1
    ok2, msg2 = start_local.ensure_seeded()
    assert ok2 and "ready" in msg2


def test_check_ollama_handles_ready_missing_and_unreachable():
    ok, msg = start_local.check_ollama(
        "http://127.0.0.1:11434",
        "qwen3:4b",
        fetch_fn=lambda url, t: {"models": [{"name": "qwen3:4b"}]},
    )
    assert ok and "qwen3:4b" in msg

    ok_missing, msg_missing = start_local.check_ollama(
        "http://127.0.0.1:11434",
        "qwen3:4b",
        fetch_fn=lambda url, t: {"models": [{"name": "other:latest"}]},
    )
    assert not ok_missing and "ollama pull qwen3:4b" in msg_missing

    def fail_fetch(url, t):
        raise OSError("connection refused")

    ok_down, msg_down = start_local.check_ollama(
        "http://127.0.0.1:11434", "qwen3:4b", fetch_fn=fail_fetch
    )
    assert not ok_down and "unreachable" in msg_down


def test_first_seed_requires_recoverable_password(tmp_path, monkeypatch):
    db = tmp_path / "local.db"
    monkeypatch.setenv("SENTINEL_DB", str(db))
    monkeypatch.delenv("SENTINEL_OPERATOR_PASSWORD", raising=False)
    start_local.configure_environment(tmp_path / ".env")
    ok, message = start_local.ensure_seeded()
    assert not ok and "SENTINEL_OPERATOR_PASSWORD" in message
    assert not db.exists()


def test_missing_registry_fails_existing_db_check(setup_demo, monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_FIXTURE_DB", str(tmp_path / "absent.db"))
    ok, message = start_local.ensure_seeded()
    assert not ok and "SENTINEL_FIXTURE_DB" in message


def test_ollama_listing_requires_valid_shape_and_matching_tag():
    def ready(payload):
        return start_local.check_ollama("http://localhost", "qwen3", fetch_fn=lambda *_: payload)[0]

    assert ready({"models": [{"name": "qwen3:latest"}]})
    for payload in ([], {"models": None}, {"models": [{"name": None}, {"name": "qwen3:4b"}]}):
        assert not ready(payload)

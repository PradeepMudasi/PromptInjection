"""Local offline startup and readiness check for SentinelAI.

Run from the repository root:
    python -m scripts.start_local --check
    python -m scripts.start_local
"""
from __future__ import annotations

import argparse
import os
import secrets
import sys
import sqlite3
from pathlib import Path
from typing import Callable

from dotenv import load_dotenv

from backend.app.db.connection import database
from backend.app.services.injection_detector import DetectorUnavailable, InjectionDetector
from backend.app.services.dlp import registry
from backend.app.services.readiness import check_ollama
from scripts.seed_demo import SCOPES, seed


def configure_environment(env_path: Path | None = None) -> dict[str, str]:
    """Load .env if present and fill safe local defaults without overriding caller values."""
    if env_path is None:
        env_path = Path(".env")
    if env_path.exists():
        load_dotenv(env_path, override=False)

    defaults = {
        "SENTINEL_DB": "sentinel.db",
        "SENTINEL_FIXTURE_DB": "sentinel_fixtures.db",
        "SENTINEL_PROVIDER_FACTORY": "backend.app.services.providers:build_providers",
        "OLLAMA_BASE_URL": "http://127.0.0.1:11434",
        "OLLAMA_MODEL": "qwen3:4b",
    }
    for key, value in defaults.items():
        os.environ.setdefault(key, value)

    if not os.environ.get("SENTINEL_SIGNING_KEY"):
        os.environ["SENTINEL_SIGNING_KEY"] = secrets.token_hex(32)

    return {
        "db": os.environ["SENTINEL_DB"],
        "fixture_db": os.environ["SENTINEL_FIXTURE_DB"],
        "provider_factory": os.environ["SENTINEL_PROVIDER_FACTORY"],
        "ollama_url": os.environ["OLLAMA_BASE_URL"],
        "ollama_model": os.environ["OLLAMA_MODEL"],
    }


def ensure_seeded() -> tuple[bool, str]:
    """Initialize and seed the demo database if users are not yet present."""
    db_path = Path(os.environ.get("SENTINEL_DB", "sentinel.db"))
    needs_seed = not db_path.exists()
    if not needs_seed:
        with database() as conn:
            has_users = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'"
            ).fetchone()
            if not has_users or conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                needs_seed = True
    if needs_seed:
        for role in SCOPES:
            name = f"SENTINEL_{role.upper()}_PASSWORD"
            if not 12 <= len(os.getenv(name, "")) <= 1024:
                return False, f"Set {name} to 12 to 1024 characters before the first seed."
        seed()
        return True, f"Seeded local database at {db_path}"
    try:
        registry()
    except (sqlite3.Error, ValueError):
        return False, "DLP fixture registry unavailable. Check SENTINEL_FIXTURE_DB."
    return True, f"Database ready at {db_path}"


def check_detector() -> tuple[bool, str]:
    """Verify the local ML injection detector artifact loads cleanly."""
    try:
        detector = InjectionDetector()
        return True, f"Detector ready ({detector.version})"
    except DetectorUnavailable:
        return (
            False,
            "Selected detector unavailable or incompatible (ml/artifacts/industrial_candidate.joblib). "
            "Generate it with Phase 3 scripts before running protected mode.",
        )


def run_checks(*, fetch_fn: Callable[[str, float], dict] | None = None) -> tuple[bool, list[str]]:
    """Run all local readiness checks and return (all_ok, status_lines)."""
    cfg = configure_environment()
    try:
        db_result = ensure_seeded()
    except (sqlite3.Error, OSError, ValueError):
        db_result = False, "Database setup failed. Check the protected and fixture database paths."
    results = [
        db_result,
        check_detector(),
        check_ollama(cfg["ollama_url"], cfg["ollama_model"], fetch_fn=fetch_fn),
    ]
    lines = [f"[{'OK' if ok else 'FAIL'}] {msg}" for ok, msg in results]
    return all(ok for ok, _ in results), lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Start SentinelAI locally")
    parser.add_argument("--check", action="store_true", help="Verify local readiness and exit")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Bind port (default: 8000)")
    args = parser.parse_args(argv)

    all_ok, lines = run_checks()
    for line in lines:
        print(line)

    if args.check:
        return 0 if all_ok else 1

    if not all_ok:
        print("Local readiness checks failed; fix the [FAIL] items above before starting.")
        return 1

    import uvicorn

    uvicorn.run("backend.app.main:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())

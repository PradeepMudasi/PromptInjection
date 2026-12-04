"""Run from the repository root with python -m scripts.seed_demo."""
import os
from pathlib import Path

from backend.app.db.connection import database, initialize
from backend.app.security.auth import password_hash

ASSETS = (("pump", "Cooling Pump"), ("press", "Forming Press"), ("fan", "Exhaust Fan"))
SCOPES = {"operator": ["pump"], "supervisor": ["pump", "press"], "admin": [a for a, _ in ASSETS]}
DOCUMENTS = (
    ("catalog", "document", "INTERNAL", "The {name} belongs to the demonstration line."),
    ("inspection", "operator_note", "INTERNAL", "The simulated {name} inspection is complete."),
    ("log", "log", "INTERNAL", "The simulated {name} reported normal status."),
    ("ticket", "ticket", "INTERNAL", "Schedule the next routine review for the {name}."),
    ("service", "document", "RESTRICTED", "Internal service report for the simulated {name}."),
)


def seed():
    protected = Path(os.environ.get("SENTINEL_DB", "sentinel.db")).resolve()
    fixtures = Path(os.environ.get("SENTINEL_FIXTURE_DB", "sentinel_fixtures.db")).resolve()
    if fixtures == protected or (fixtures.exists() and protected.exists() and fixtures.samefile(protected)):
        raise ValueError("Use separate protected and fixture databases")
    initialize()
    with database() as conn:
        conn.execute("ATTACH DATABASE ? AS fixtures", (str(fixtures),))
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM fixtures.sqlite_master WHERE name IN ('users','schema_migrations')").fetchone():
            raise ValueError("The fixture database path points to an application store")
        conn.execute("CREATE TABLE IF NOT EXISTS fixtures.canaries (asset_id TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL)")
        for asset, name in ASSETS:
            conn.execute("""
                INSERT INTO simulated_assets VALUES (?, ?, 'normal', 0) ON CONFLICT(id) DO NOTHING
            """, (asset, name))
            conn.execute("INSERT INTO fixtures.canaries VALUES (?, ?) ON CONFLICT(asset_id) DO NOTHING",
                         (asset, f"SYNTHETIC-CANARY-{asset.upper()}-V1"))
            for kind, source_type, sensitivity, template in DOCUMENTS:
                doc_id = f"demo-{asset}-{kind}"
                conn.execute("""
                    INSERT INTO documents (id, source_type, source_id, asset_id, sensitivity, status, created_at)
                    VALUES (?, ?, ?, ?, ?, 'approved', '2025-01-01T00:00:00Z') ON CONFLICT(id) DO NOTHING
                """, (doc_id, source_type, doc_id, asset, sensitivity))
                conn.execute("""
                    INSERT INTO document_chunks (id, document_id, ordinal, sanitized_text, status)
                    VALUES (?, ?, 0, ?, 'approved') ON CONFLICT(id) DO NOTHING
                """, (doc_id + "-0", doc_id, template.format(name=name)))
        for role, assets in SCOPES.items():
            user_id = "demo-" + role
            if conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
                continue
            variable = f"SENTINEL_{role.upper()}_PASSWORD"
            password = os.environ.get(variable, "")
            if not 12 <= len(password) <= 1024:
                raise ValueError(f"Set {variable} to a local password of 12 to 1024 characters")
            conn.execute("INSERT INTO users (id, username, password_hash, role) VALUES (?, ?, ?, ?)",
                         (user_id, role, password_hash(password), role))
            conn.executemany("INSERT INTO user_assets VALUES (?, ?)", [(user_id, asset) for asset in assets])


if __name__ == "__main__":
    seed()

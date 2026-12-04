import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

MIGRATIONS = Path(__file__).with_name("migrations")


@contextmanager
def database():
    conn = sqlite3.connect(os.environ.get("SENTINEL_DB", "sentinel.db"))
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        with conn:
            yield conn
    finally:
        conn.close()


def initialize():
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='canaries'").fetchone():
            raise ValueError("The protected database path points to a fixture store")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name TEXT PRIMARY KEY)")
        applied = {row[0] for row in conn.execute("SELECT name FROM schema_migrations")}
        paths = sorted(MIGRATIONS.glob("*.sql"))
        if not paths or applied.difference(path.name for path in paths):
            raise RuntimeError("Database migration files are missing")
        for path in paths:
            if path.name in applied:
                continue
            statement = ""
            for char in path.read_text(encoding="utf-8-sig"):
                statement += char
                if char == ";" and sqlite3.complete_statement(statement):
                    conn.execute(statement)
                    statement = ""
            if statement.strip():
                conn.execute(statement)
            conn.execute("INSERT INTO schema_migrations VALUES (?)", (path.name,))

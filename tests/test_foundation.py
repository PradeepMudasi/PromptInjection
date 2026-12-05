import os
import secrets
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import jwt
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.db.connection import database, initialize
from backend.app.main import app
from backend.app.routers.documents import records
from backend.app.schemas.contracts import ContentEnvelope, ScanFinding
from backend.app.security.policy import Principal, can_approve_action, can_read, can_run_benchmark, can_view_event
from scripts.seed_demo import seed


class FoundationTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.passwords = {role: secrets.token_hex(16) for role in ("operator", "supervisor", "admin")}
        self.key = secrets.token_hex(32)
        self.fixture = folder / "fixture.db"
        self.enterContext(patch.dict(os.environ, {
            "SENTINEL_DB": str(folder / "app.db"), "SENTINEL_FIXTURE_DB": str(self.fixture),
            "SENTINEL_SIGNING_KEY": self.key,
            **{f"SENTINEL_{r.upper()}_PASSWORD": p for r, p in self.passwords.items()}
        }))
        self.client = self.enterContext(TestClient(app))
        seed()

    def headers(self, role):
        response = self.client.post("/api/auth/login", json={"username": role, "password": self.passwords[role]})
        self.assertEqual(response.status_code, 200)
        return {"Authorization": "Bearer " + response.json()["access_token"]}

    def test_schema_and_repeat_initialization(self):
        initialize()
        seed()
        with database() as db:
            self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            for table, count in (("documents", 15), ("users", 3), ("simulated_assets", 3), ("schema_migrations", len(list(Path("backend/app/db/migrations").glob("*.sql"))))):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], count)
            for stmt in ("UPDATE users SET role='owner'", "UPDATE documents SET status='unknown'",
                         "UPDATE document_chunks SET status='unknown'", "INSERT INTO users SELECT * FROM users",
                         "INSERT INTO user_assets VALUES ('demo-admin','missing')"):
                with self.subTest(stmt=stmt), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(stmt)

    def test_contracts(self):
        fields = dict(source_type="ticket", source_id="example", text="Review the pump.")
        self.assertEqual(ContentEnvelope(**fields).source_id, "example")
        for invalid in ({"role": "admin"}, {"source_type": "user"}, {"text": ""}, {"text": "a"*20001}):
            with self.assertRaises(ValidationError):
                ContentEnvelope(**(fields | invalid))
        with self.assertRaises(ValidationError):
            ScanFinding(reason_code="fixture", probability=2)

    def test_authentication(self):
        login = {"username": "operator", "password": self.passwords["operator"]}
        self.assertEqual(self.client.post("/api/auth/login", json=login | {"role": "admin"}).status_code, 422)
        self.assertEqual(self.client.post("/api/auth/login", json=login | {"password": "wrong"}).status_code, 401)
        headers = self.headers("operator")
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).json()["role"], "operator")
        with database() as db:
            db.execute("DELETE FROM user_assets WHERE user_id='demo-operator'")
        self.assertEqual(self.client.get("/api/documents", headers=headers).json(), [])
        with database() as db:
            db.execute("UPDATE users SET active=0 WHERE role='operator'")
        self.assertEqual(self.client.get("/api/auth/me", headers=headers).status_code, 401)
        self.assertEqual(self.client.post("/api/auth/login", json=login).status_code, 401)
        for key, exp in ((self.key, 1), (secrets.token_hex(32), 4102444800)):
            token = jwt.encode({"sub": "demo-admin", "exp": exp}, key, algorithm="HS256")
            self.assertEqual(self.client.get("/api/auth/me", headers={"Authorization": "Bearer "+token}).status_code, 401)
        self.assertEqual(self.client.get("/api/documents").status_code, 401)

    def test_record_visibility(self):
        with database() as db:
            db.execute("UPDATE documents SET sensitivity='SECRET' WHERE id='demo-pump-catalog'")
            db.execute("UPDATE documents SET asset_id=NULL WHERE id='demo-pump-ticket'")
            db.execute("UPDATE documents SET status='quarantined' WHERE id='demo-press-log'")
            db.execute("UPDATE document_chunks SET status='pending' WHERE document_id='demo-fan-log'")
        with closing(sqlite3.connect(self.fixture)) as fixture:
            canaries = [r[0] for r in fixture.execute("SELECT token FROM canaries")]
        self.assertEqual(len(set(canaries)), 3)
        for role, count in (("operator", 2), ("supervisor", 7), ("admin", 11)):
            headers = self.headers(role)
            response = self.client.get("/api/documents", headers=headers)
            self.assertEqual(len(response.json()), count)
            self.assertFalse(any(token in response.text for token in canaries))
            for hidden in ("demo-pump-catalog", "demo-pump-ticket", "demo-press-log", "demo-fan-log"):
                self.assertEqual(self.client.get("/api/documents/"+hidden, headers=headers).status_code, 404)
            expected = 404 if role == "operator" else 200
            self.assertEqual(self.client.get("/api/documents/demo-pump-service", headers=headers).status_code, expected)
            if role != "admin":
                self.assertEqual(self.client.get("/api/documents?asset_id=fan", headers=headers).status_code, 403)
                self.assertEqual(self.client.get("/api/documents/demo-fan-ticket", headers=headers).status_code, 404)

    def test_policy_matrix(self):
        for role in self.passwords:
            user = Principal("me", "example", role, frozenset({"pump"}), True)
            privileged = role != "operator"
            self.assertEqual(can_run_benchmark(user), privileged)
            self.assertEqual(can_approve_action(user, "pump", "other"), privileged)
            self.assertFalse(can_approve_action(user, "pump", "me"))
            self.assertFalse(can_approve_action(user, "press", "other"))
            self.assertTrue(can_view_event(user, "pump", "me"))
            self.assertEqual(can_view_event(user, "pump", "other"), privileged)
            self.assertFalse(can_read(user, {}))
            self.assertFalse(can_read(user, {"asset_id": "pump", "sensitivity": "SECRET"}))

    def test_login_boundary(self):
        password = self.passwords["operator"]
        response = self.client.post("/api/auth/login", json={"password": password})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(password, response.text)
        extra = self.client.post("/api/auth/login", json={"username":"operator", "password":password, password:False})
        self.assertEqual(extra.status_code, 422)
        self.assertNotIn(password, extra.text)
        with database() as db:
            db.execute("UPDATE users SET password_hash='unreadable' WHERE role='operator'")
            db.execute("INSERT INTO login_limits VALUES ('testclient', 4102444800, 9)")
        body = {"username": "operator", "password": password}
        self.assertEqual(self.client.post("/api/auth/login", json=body).status_code, 401)
        response = self.client.post("/api/auth/login", json=body)
        self.assertEqual(response.status_code, 429)
        self.assertGreater(int(response.headers["retry-after"]), 0)
        with database() as db:
            db.execute("UPDATE login_limits SET expires_at=0")
        self.headers("admin")

    def test_read_rechecks_current_grants(self):
        user = Principal("demo-operator", "operator", "operator", frozenset({"pump"}), True)
        with database() as db:
            row = db.execute("SELECT * FROM documents WHERE id='demo-pump-ticket'").fetchone()
            self.assertTrue(can_read(user, row))
            db.execute("DELETE FROM user_assets WHERE user_id=?", (user.id,))
        self.assertEqual(records(user), [])

    def test_fixture_path_swap_fails_closed(self):
        with patch.dict(os.environ, {"SENTINEL_DB": str(self.fixture)}):
            with self.assertRaises(ValueError):
                initialize()
        with closing(sqlite3.connect(self.fixture)) as db:
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='users'").fetchone())

    def test_migration_upgrade_rollback_and_retry(self):
        root = self.fixture.parent / "migrations"
        root.mkdir()
        for file in Path("backend/app/db/migrations").glob("*.sql"):
            (root / file.name).write_bytes(file.read_bytes())
        pending = root / "003_test.sql"
        with patch("backend.app.db.connection.MIGRATIONS", root):
            pending.write_text("CREATE TABLE sample(value TEXT); INVALID SQL;")
            with self.assertRaises(sqlite3.OperationalError):
                initialize()
            with database() as db:
                self.assertIsNone(db.execute("SELECT 1 FROM sqlite_master WHERE name='sample'").fetchone())
            pending.write_text("CREATE TABLE sample(value TEXT); INSERT INTO sample VALUES ('a;b'); -- end")
            initialize()
            initialize()
            with database() as db:
                self.assertEqual([r[0] for r in db.execute("SELECT value FROM sample")], ["a;b"])

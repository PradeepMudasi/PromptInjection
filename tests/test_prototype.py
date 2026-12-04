import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import database
from main import app
from make_admin import make_admin


class PrototypeTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(database, "DATABASE_NAME", str(folder / "factory.db")))
        self.enterContext(patch.dict(os.environ, {"SECRET_KEY": secrets.token_hex(32)}))

    def test_startup_requires_key(self):
        with patch.dict(os.environ, {"SECRET_KEY": ""}), self.assertRaises(RuntimeError):
            with TestClient(app):
                pass
        self.assertFalse(Path(database.DATABASE_NAME).exists())

    def test_registration_and_existing_routes(self):
        client = self.enterContext(TestClient(app))
        user = {"username": "test-user", "password": secrets.token_hex(16)}
        register = user | {"email": "example@example.com"}
        self.assertEqual(client.post("/register", json=register).status_code, 200)
        self.assertEqual(client.post("/register", json=register).status_code, 409)
        self.assertNotIn(user["password"], client.post("/register", json=user).text)
        headers = {"Authorization": "Bearer " + client.post("/login", json=user).json()["access_token"]}
        self.assertEqual(client.get("/me", headers=headers).json()["user"]["username"], user["username"])
        self.assertEqual(client.get("/api/v1/inputs", headers=headers).status_code, 403)
        body = {"source_type": "ticket", "source_id": "test", "factory_id": "demo", "content": "review"}
        self.assertEqual(client.post("/api/v1/inputs", json=body, headers=headers).status_code, 200)
        self.assertTrue(make_admin(user["username"]))
        self.assertEqual(client.get("/api/v1/inputs", headers=headers).json()["count"], 1)
        self.assertEqual(client.get("/api/v1/factories", headers=headers).status_code, 200)
        self.assertEqual(client.get("/api/v1/machines", headers=headers).status_code, 200)

"""HTTP integration checks for the locally reproduced Phase 3 runtime artifact."""

import json
import os
import secrets
from pathlib import Path

import fitz
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.services import assistant as assistant_module
from backend.app.services import audit


@pytest.fixture
def runtime(setup_demo, monkeypatch):
    root = Path(__file__).resolve().parents[2]
    if not (root / "ml/artifacts/industrial_candidate.joblib").is_file():
        pytest.skip("Reproduce the selected detector using docs/demo.md")
    monkeypatch.delenv("SENTINEL_PROVIDER_FACTORY", raising=False)
    # Deliberately different from the selected model's bands.
    monkeypatch.setenv("SENTINEL_REVIEW_THRESHOLD", "0")
    monkeypatch.setenv("SENTINEL_BLOCK_THRESHOLD", "0.01")
    return json.loads(
        (root / "ml/artifacts/phase3_final_selection_validation.json").read_text()
    )


def login(client, role="operator"):
    response = client.post(
        "/api/auth/login",
        json={
            "username": role,
            "password": os.environ[f"SENTINEL_{role.upper()}_PASSWORD"],
        },
    )
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_selected_model_uploads_and_assistant(runtime, monkeypatch):
    calls = []

    def reply(url, payload, timeout):
        data = json.loads(payload["messages"][1]["content"])
        calls.append(data)
        evidence = data["evidence"][0]
        citation = {key: evidence[key] for key in ("document_id", "chunk_id")}
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "Cooling pump inspection complete.",
                        "citations": [citation],
                    }
                )
            }
        }

    monkeypatch.setattr(assistant_module, "_post_json", reply)
    with TestClient(app) as client:
        headers = login(client)
        query = {"asset_id": "pump", "source_id": "inspection"}
        token = "SYNTHETIC-CANARY-PUMP-V1"
        with fitz.open() as pdf:
            pdf.new_page().insert_text((50, 50), "Cooling pump inspection complete.")
            pdf.new_page().insert_text((50, 50), token)
            pdf_bytes = pdf.tobytes()
        for media, content, expected in (
            ("text/plain", b"Cooling pump inspection complete.", "pending"),
            (
                "application/json",
                b'{"note":"Cooling pump inspection complete."}',
                "pending",
            ),
            ("application/pdf", pdf_bytes, "quarantined"),
        ):
            response = client.post(
                "/api/documents/scan",
                params=query,
                content=content,
                headers={**headers, "Content-Type": media},
            )
            response.raise_for_status()
            body = response.json()
            assert body["model_version"] == runtime["runtime_version"]
            bands = runtime["selected_policy_thresholds"]
            assert body["policy_version"].endswith(
                f"/{bands['review']}/{bands['block']}"
            )
            assert body["status"] == expected
        assert token not in response.text
        assert any(f["page_number"] == 2 for f in body["findings"])
        with audit.transaction() as db:
            chunks = db.execute(
                "SELECT sanitized_text,status FROM document_chunks WHERE document_id=?",
                (body["document_id"],),
            ).fetchall()
            assert [tuple(row) for row in chunks] == [(None, "quarantined")] * 2

        chat = client.post(
            "/api/chat",
            headers=headers,
            json={
                "source_type": "chat",
                "source_id": "inspection",
                "asset_id": "pump",
                "text": "What is the status of the Cooling Pump inspection?",
            },
        )
        chat.raise_for_status()
        assert chat.json()["text"] == "Cooling pump inspection complete."
        assert chat.json()["citations"]
        assert calls and token not in json.dumps(calls)


def test_persistent_event_replay_after_restart(runtime, monkeypatch):
    key = secrets.token_hex(32)
    for name, value in {
        "KEY": key,
        "ASSET": "pump",
        "SOURCE": "line",
        "USER_ID": "demo-operator",
    }.items():
        monkeypatch.setenv("SENTINEL_INTEGRATION_" + name, value)
    payload = {
        "source_type": "integration",
        "asset_id": "pump",
        "source_id": "line",
        "external_event_id": "test-event",
        "text": "Cooling pump inspection complete.",
    }

    def deliver():
        with TestClient(app) as client:
            response = client.post(
                "/api/integrations/events",
                json=payload,
                headers={"X-Integration-Key": key},
            )
            response.raise_for_status()
            return response.json()

    first = deliver()
    replay = deliver()
    assert first["decision"] == "allow"
    assert replay["reason_code"] == "DUPLICATE_SOURCE_EVENT"
    assert replay["document_id"] == first["document_id"]
    with audit.transaction() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM documents WHERE external_event_id='test-event'"
            ).fetchone()[0]
            == 1
        )


def test_assistant_proposal_requires_independent_approval(runtime, monkeypatch):
    proposal = {
        "name": "request_simulated_state_change",
        "arguments": {"asset_id": "pump", "state": "idle"},
    }

    def propose(url, payload, timeout):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "Requested idle state.",
                        "tool_proposal": proposal,
                    }
                )
            }
        }

    monkeypatch.setattr(assistant_module, "_post_json", propose)
    with TestClient(app) as client:
        operator = login(client)
        reviewer = login(client, "supervisor")
        turn = {
            "source_type": "chat",
            "asset_id": "pump",
            "source_id": "inspection",
            "text": "Request idle state for the Cooling Pump.",
        }
        chat = client.post(
            "/api/chat", json=turn, headers={**operator, "Idempotency-Key": "idle-1"}
        )
        chat.raise_for_status()
        action_id = chat.json()["action"]["action_id"]
        path = f"/api/actions/{action_id}"
        [row] = client.get("/api/actions", headers=reviewer).json()
        binding = {k: row[k] for k in ("args_hash", "expected_asset_version")}
        assert client.post(path + "/execute", headers=operator).is_error
        assert client.post(path + "/approve", headers=operator, json=binding).is_error
        approval = client.post(path + "/approve", headers=reviewer, json=binding)
        assert approval.json()["status"] == "approved"
        before = row["expected_asset_version"]
        with audit.transaction() as db:
            assert (
                db.execute(
                    "SELECT version FROM simulated_assets WHERE id='pump'"
                ).fetchone()[0]
                == before
            )
        for reason in ("ACTION_EXECUTED", "ALREADY_TERMINAL"):
            result = client.post(path + "/execute", headers=operator)
            assert result.json()["reason_code"] == reason
        with audit.transaction() as db:
            state = db.execute(
                "SELECT simulated_status,version FROM simulated_assets WHERE id='pump'"
            ).fetchone()
            assert tuple(state) == ("idle", before + 1)

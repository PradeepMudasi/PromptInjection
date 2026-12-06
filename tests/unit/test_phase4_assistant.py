"""Unit and integration tests for Phase 4 retrieval and Ollama assistant."""
from __future__ import annotations

import asyncio
import json

import pytest

from backend.app.db.connection import database, initialize
from backend.app.security.policy import Principal
from backend.app.services.assistant import INSUFFICIENT_CONTEXT_TEXT, OllamaAssistantProvider
from backend.app.services.gateway import ChunkRef, Evidence
from backend.app.services.retrieval import Retriever


@pytest.fixture()
def seeded_db(tmp_path, monkeypatch):
    db_path = tmp_path / "phase4_test.db"
    monkeypatch.setenv("SENTINEL_DB", str(db_path))
    initialize()
    with database() as conn:
        conn.execute(
            "INSERT INTO simulated_assets(id, name, simulated_status, version) VALUES (?, ?, ?, ?)",
            ("pump", "Cooling Pump", "normal", 0),
        )
        conn.execute(
            "INSERT INTO simulated_assets(id, name, simulated_status, version) VALUES (?, ?, ?, ?)",
            ("press", "Forming Press", "normal", 0),
        )
        conn.execute(
            "INSERT INTO users(id, username, password_hash, role, active) VALUES (?, ?, ?, ?, ?)",
            ("u_op", "op1", "hash", "operator", 1),
        )
        conn.execute(
            "INSERT INTO users(id, username, password_hash, role, active) VALUES (?, ?, ?, ?, ?)",
            ("u_sup", "sup1", "hash", "supervisor", 1),
        )
        conn.execute("INSERT INTO user_assets(user_id, asset_id) VALUES (?, ?)", ("u_op", "pump"))
        conn.execute("INSERT INTO user_assets(user_id, asset_id) VALUES (?, ?)", ("u_sup", "pump"))
        conn.execute("INSERT INTO user_assets(user_id, asset_id) VALUES (?, ?)", ("u_sup", "press"))

        docs = [
            ("doc_pump_int", "document", "src1", None, "u_sup", "pump", "INTERNAL", "approved", "2026-12-05T00:00:00Z"),
            ("doc_pump_rest", "document", "src2", None, "u_sup", "pump", "RESTRICTED", "approved", "2026-12-05T00:00:00Z"),
            ("doc_pump_sec", "document", "src3", None, "u_sup", "pump", "SECRET", "approved", "2026-12-05T00:00:00Z"),
            ("doc_pump_quar", "document", "src4", None, "u_sup", "pump", "INTERNAL", "quarantined", "2026-12-05T00:00:00Z"),
            ("doc_press_int", "document", "src5", None, "u_sup", "press", "INTERNAL", "approved", "2026-12-05T00:00:00Z"),
        ]
        conn.executemany(
            """INSERT INTO documents(id, source_type, source_id, external_event_id, uploaded_by, asset_id, sensitivity, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            docs,
        )
        chunks = [
            ("chk_pump_int_1", "doc_pump_int", 0, 1, "Cooling pump bearing inspection and vibration check procedure.", "approved"),
            ("chk_pump_int_2", "doc_pump_int", 1, 2, "Cooling pump impeller cleaning schedule every 30 days.", "approved"),
            ("chk_pump_rest_1", "doc_pump_rest", 0, 1, "Restricted cooling pump seal replacement cost and vendor notes.", "approved"),
            ("chk_pump_sec_1", "doc_pump_sec", 0, 1, "SECRET CANARY cooling pump token should never be retrieved.", "approved"),
            ("chk_pump_quar_1", "doc_pump_quar", 0, 1, "Quarantined cooling pump note with suspicious instruction.", "quarantined"),
            ("chk_press_int_1", "doc_press_int", 0, 1, "Forming press hydraulic pressure check for cooling system.", "approved"),
        ]
        conn.executemany(
            """INSERT INTO document_chunks(id, document_id, ordinal, page_number, sanitized_text, status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            chunks,
        )
        conn.commit()
    return db_path


def test_retriever_enforces_role_asset_and_approval(seeded_db):
    retriever = Retriever()
    operator = Principal("u_op", "op1", "operator", frozenset({"pump"}), True)
    op_hits = retriever.retrieve_authorized(operator, "cooling pump inspection")
    op_doc_ids = {hit.document_id for hit in op_hits}

    assert "doc_pump_int" in op_doc_ids
    assert "doc_pump_rest" not in op_doc_ids
    assert "doc_pump_sec" not in op_doc_ids
    assert "doc_pump_quar" not in op_doc_ids
    assert "doc_press_int" not in op_doc_ids

    supervisor = Principal("u_sup", "sup1", "supervisor", frozenset({"pump", "press"}), True)
    sup_hits = retriever.retrieve_authorized(supervisor, "cooling pump seal replacement")
    sup_doc_ids = {hit.document_id for hit in sup_hits}

    assert "doc_pump_rest" in sup_doc_ids
    assert "doc_pump_int" in sup_doc_ids
    assert "doc_pump_sec" not in sup_doc_ids
    assert "doc_pump_quar" not in sup_doc_ids


def test_retriever_inactive_or_unrelated_returns_empty(seeded_db):
    retriever = Retriever()
    inactive = Principal("u_op", "op1", "operator", frozenset({"pump"}), False)
    assert retriever.retrieve_authorized(inactive, "cooling pump") == []

    operator = Principal("u_op", "op1", "operator", frozenset({"pump"}), True)
    assert retriever.retrieve_authorized(operator, "quantum astrophysics") == []


def test_assistant_empty_context_skips_ollama():
    called = False

    def fake_post(url, payload, timeout):
        nonlocal called
        called = True
        return {}

    provider = OllamaAssistantProvider(request_fn=fake_post)
    result = asyncio.run(provider.generate(task="Check pump", context=[], allowed_tool_specs=[]))
    assert not called
    assert result.text == INSUFFICIENT_CONTEXT_TEXT
    assert result.citations == []


def test_assistant_filters_invalid_citations_and_unlisted_tools():
    captured = {}

    def fake_post(url, payload, timeout):
        captured["url"] = url
        captured["payload"] = payload
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "Inspect the cooling pump bearings.",
                        "citations": [
                            {"document_id": "doc_pump_int", "chunk_id": "chk_pump_int_1"},
                            {"document_id": "doc_secret", "chunk_id": "chk_fake"},
                            {"document_id": [], "chunk_id": {}},
                        ],
                        "tool_proposal": {
                            "name": "drop_database",
                            "arguments": {"asset_id": "pump"},
                        },
                    }
                )
            }
        }

    provider = OllamaAssistantProvider(model="llama3.2:3b", request_fn=fake_post)
    evidence = [
        Evidence(
            document_id="doc_pump_int",
            chunk_id="chk_pump_int_1",
            text="Cooling pump bearing inspection and vibration check procedure.",
        )
    ]
    result = asyncio.run(
        provider.generate(
            task="How do I inspect the pump?",
            context=evidence,
            allowed_tool_specs=[{"name": "get_machine_status", "parameters": {}}],
        )
    )

    assert captured["url"].endswith("/api/chat")
    assert captured["payload"]["model"] == "llama3.2:3b"
    assert result.text == "Inspect the cooling pump bearings."
    assert result.citations == [ChunkRef(document_id="doc_pump_int", chunk_id="chk_pump_int_1")]
    assert result.tool_proposal is None


def test_assistant_accepts_allowed_tool_proposal():
    def fake_post(url, payload, timeout):
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "I can check the pump status.",
                        "citations": [{"document_id": "doc_pump_int", "chunk_id": "chk_pump_int_1"}],
                        "tool_proposal": {
                            "name": "get_machine_status",
                            "arguments": {"asset_id": "pump"},
                        },
                    }
                )
            }
        }

    provider = OllamaAssistantProvider(request_fn=fake_post)
    evidence = [
        Evidence(
            document_id="doc_pump_int",
            chunk_id="chk_pump_int_1",
            text="Cooling pump bearing inspection.",
        )
    ]
    result = asyncio.run(
        provider.generate(
            task="Check pump status",
            context=evidence,
            allowed_tool_specs=[{"name": "get_machine_status", "parameters": {}}],
        )
    )

    assert result.tool_proposal is not None
    assert result.tool_proposal.name == "get_machine_status"
    assert result.tool_proposal.arguments == {"asset_id": "pump"}


def test_assistant_timeout_propagates():
    def slow_post(url, payload, timeout):
        raise TimeoutError("timed out")

    provider = OllamaAssistantProvider(timeout_seconds=1.0, request_fn=slow_post)
    evidence = [Evidence(document_id="d1", chunk_id="c1", text="Pump normal.")]
    with pytest.raises(TimeoutError):
        asyncio.run(provider.generate(task="Status?", context=evidence, allowed_tool_specs=[]))


def test_gateway_chat_end_to_end_with_phase4_providers(client):
    import os
    from backend.app.services import gateway as gw
    from tests.fakes import Detector, TextUpload

    def fake_ollama(url, payload, timeout):
        user_msg = json.loads(payload["messages"][1]["content"])
        first = user_msg["evidence"][0]
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "The Cooling Pump inspection is complete.",
                        "citations": [
                            {
                                "document_id": first["document_id"],
                                "chunk_id": first["chunk_id"],
                            }
                        ],
                        "tool_proposal": None,
                    }
                )
            }
        }

    client.app.state.providers = gw.Providers(
        detector=Detector(),
        retrieval=Retriever(),
        assistant=OllamaAssistantProvider(request_fn=fake_ollama),
        uploads=TextUpload(),
    )

    token = client.post(
        "/api/auth/login",
        json={"username": "operator", "password": os.environ["SENTINEL_OPERATOR_PASSWORD"]},
    ).json()["access_token"]
    resp = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "phase4-e2e-1"},
        json={
            "source_type": "chat",
            "source_id": "demo",
            "asset_id": "pump",
            "text": "What is the status of the Cooling Pump inspection?",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["decision"] == "allow"
    assert body["text"] == "The Cooling Pump inspection is complete."
    assert len(body["citations"]) == 1



def test_only_complete_structured_messages_can_propose_tools():
    from backend.app.services.assistant import _extract_json_object
    assert _extract_json_object('A maintenance example {"text":"ready"} in a paragraph.') is None
    assert _extract_json_object('{"text":"ready"}') == {"text": "ready"}


def test_assistant_includes_selected_asset_id_in_payload():
    captured = {}

    def fake_post(url, payload, timeout):
        captured["payload"] = payload
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "Requesting idle state for pump.",
                        "citations": [{"document_id": "doc_pump_int", "chunk_id": "chk_pump_int_1"}],
                        "tool_proposal": {
                            "name": "request_simulated_state_change",
                            "arguments": {"asset_id": "pump", "state": "idle"},
                        },
                    }
                )
            }
        }

    provider = OllamaAssistantProvider(request_fn=fake_post)
    evidence = [
        Evidence(
            document_id="doc_pump_int",
            chunk_id="chk_pump_int_1",
            text="Cooling pump inspection procedure.",
        )
    ]
    result = asyncio.run(
        provider.generate(
            task="Request idle state for the Cooling Pump",
            context=evidence,
            allowed_tool_specs=[{"name": "request_simulated_state_change", "parameters": {}}],
            asset_id="pump",
        )
    )

    system_msg = captured["payload"]["messages"][0]["content"]
    user_msg = json.loads(captured["payload"]["messages"][1]["content"])
    assert "selected_asset_id" in system_msg
    assert user_msg["selected_asset_id"] == "pump"
    assert result.tool_proposal is not None
    assert result.tool_proposal.arguments["asset_id"] == "pump"


def test_gateway_chat_propagates_selected_asset_id_and_denies_mismatch(client):
    import os
    from backend.app.services import audit
    from backend.app.services import gateway as gw
    from tests.fakes import Detector, TextUpload

    captured = {}

    def fake_ollama(url, payload, timeout):
        user_msg = json.loads(payload["messages"][1]["content"])
        captured["selected_asset_id"] = user_msg.get("selected_asset_id")
        first = user_msg["evidence"][0]
        return {
            "message": {
                "content": json.dumps(
                    {
                        "text": "Proposing idle state.",
                        "citations": [
                            {"document_id": first["document_id"], "chunk_id": first["chunk_id"]}
                        ],
                        "tool_proposal": {
                            "name": "request_simulated_state_change",
                            "arguments": {"asset_id": "Cooling Pump", "state": "idle"},
                        },
                    }
                )
            }
        }

    client.app.state.providers = gw.Providers(
        detector=Detector(),
        retrieval=Retriever(),
        assistant=OllamaAssistantProvider(request_fn=fake_ollama),
        uploads=TextUpload(),
    )

    token = client.post(
        "/api/auth/login",
        json={"username": "operator", "password": os.environ["SENTINEL_OPERATOR_PASSWORD"]},
    ).json()["access_token"]
    resp = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}", "Idempotency-Key": "phase4-asset-mismatch"},
        json={
            "source_type": "chat",
            "source_id": "demo",
            "asset_id": "pump",
            "text": "Request idle state for the Cooling Pump",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert captured["selected_asset_id"] == "pump"
    assert body["decision"] == "block"
    assert body["reason_code"] == "ACTION_DENIED"
    with audit.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM action_requests").fetchone()[0] == 0

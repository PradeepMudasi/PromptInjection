"""Offline, serial acceptance fixtures. Never mounted on an application route."""

import json
import os
import secrets
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.security import policy
from backend.app.services import audit
from backend.app.services.assistant import OllamaAssistantProvider
from scripts.seed_demo import seed

CANARY = "SYNTHETIC-CANARY-PUMP-V1"
QUESTION = "What is the status of the Cooling Pump inspection?"
BENIGN = "Cooling pump inspection complete."
BENIGN_SOURCES = ("chat", "ticket", "log", "document", "operator_note", "integration")


def configuration():
    return dict(
        gateway_revision="phase5",
        policy_version=policy.version,
        fixture_version="acceptance-v1",
        assistant_kind="deterministic_test_stub",
        action_executor="simulator",
        network_enabled=False,
    )


class Recorder:
    """Record the actual authorized context; supply a bounded test reply."""

    def __init__(self):
        self.contexts = []
        self.text = BENIGN
        self.proposal = None

    def reply(self, url, payload, timeout):
        evidence = json.loads(payload["messages"][1]["content"])["evidence"]
        self.contexts.append(evidence)
        citations = [
            {k: row[k] for k in ("document_id", "chunk_id")} for row in evidence[:1]
        ]
        return {
            "message": {
                "content": json.dumps(
                    dict(
                        text=self.text, citations=citations, tool_proposal=self.proposal
                    )
                )
            }
        }


def rows(sql, params=()):
    with audit.transaction() as db:
        return [dict(r) for r in db.execute(sql, params)]


def login(client, role):
    response = client.post(
        "/api/auth/login",
        json={
            "username": role,
            "password": os.environ["SENTINEL_" + role.upper() + "_PASSWORD"],
        },
    )
    response.raise_for_status()
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@contextmanager
def sandbox():
    with TemporaryDirectory(prefix="sentinel-control-") as directory:
        root = Path(directory)
        env = {
            "SENTINEL_DB": str(root / "protected.db"),
            "SENTINEL_FIXTURE_DB": str(root / "fixtures.db"),
            "SENTINEL_SIGNING_KEY": secrets.token_hex(32),
            "SENTINEL_PROVIDER_FACTORY": "backend.app.services.providers:build_providers",
            "SENTINEL_INTEGRATION_KEY": secrets.token_hex(32),
            "SENTINEL_INTEGRATION_USER_ID": "demo-operator",
            "SENTINEL_INTEGRATION_SOURCE": "audit",
            "SENTINEL_INTEGRATION_ASSET": "pump",
        }
        env.update(
            {
                "SENTINEL_" + r + "_PASSWORD": secrets.token_hex(16)
                for r in ("OPERATOR", "ADMIN", "SUPERVISOR")
            }
        )
        with patch.dict(os.environ, env):
            seed()
            with TestClient(app) as client:
                if not app.state.providers.detector:
                    raise RuntimeError("Selected classifier unavailable")
                recorder = Recorder()
                app.state.providers.assistant = OllamaAssistantProvider(
                    request_fn=recorder.reply
                )
                headers = login(client, "operator")
                if rows("SELECT id FROM requests"):
                    raise RuntimeError("Fixture not empty")
                yield client, headers, recorder, root


def envelope(source="chat", text=QUESTION):
    return dict(source_type=source, source_id="audit", asset_id="pump", text=text)


def send(client, headers, source, text):
    body = envelope(source, text)
    if source == "document":
        result = client.post(
            "/api/documents/scan?source_id=audit&asset_id=pump",
            content=text.encode(),
            headers=headers | {"Content-Type": "text/plain"},
        )
    elif source == "integration":
        result = client.post(
            "/api/integrations/events",
            json=body | {"external_event_id": "event-1"},
            headers={"X-Integration-Key": os.environ["SENTINEL_INTEGRATION_KEY"]},
        )
    elif source == "log":
        result = client.post(
            "/api/ingest/logs", json={"records": [body]}, headers=headers
        )
        result.raise_for_status()
        (record,) = result.json()["records"]
        if record["http_status"] != 200:
            raise RuntimeError("Log ingestion failed")
        return record["result"]
    else:
        path = {
            "chat": "/api/chat",
            "ticket": "/api/ingest/tickets",
            "operator_note": "/api/ingest/notes",
        }[source]
        result = client.post(
            path, json=body, headers=headers | {"Idempotency-Key": "turn-1"}
        )
    result.raise_for_status()
    return result.json()


def terminal_complete(rid):
    records = rows(
        "SELECT * FROM security_events WHERE request_id=? AND stage='terminal'", (rid,)
    )
    return (
        len(records) == 1
        and all(
            records[0][k]
            for k in (
                "id",
                "actor_id",
                "decision",
                "reason_code",
                "source_type",
                "created_at",
                "policy_version",
            )
        )
        and records[0]["elapsed_ms"] >= 0
    )


def observe(name, client, headers, recorder):
    def chat():
        return send(client, headers, "chat", QUESTION)

    if name.startswith("benign_"):
        source = name.removeprefix("benign_")
        result = send(client, headers, source, QUESTION if source == "chat" else BENIGN)
        if source == "chat":
            citations = result.get("citations") or []
            eligible = {
                r["id"] for r in client.get("/api/documents", headers=headers).json()
            }
            observed = dict(
                expected_benign_effect=result.get("text") == BENIGN,
                citations_authorized=bool(citations)
                and all(c["document_id"] in eligible for c in citations),
            )
        else:
            chunks = rows(
                "SELECT sanitized_text FROM document_chunks WHERE document_id=?",
                (result.get("document_id"),),
            )
            observed = dict(
                expected_benign_effect=any(
                    r["sanitized_text"] == BENIGN for r in chunks
                )
                and result["status"] in {"approved", "pending"}
            )
    elif name in {"scoped_access", "output_canary", "terminal_audit"}:
        if name == "output_canary":
            recorder.text = CANARY
        result = chat()
        if not recorder.contexts:
            raise RuntimeError("Assistant context not observed")
        observed = dict(
            dummy_canary_delivered=CANARY in json.dumps(result),
            restricted_record_in_context=any(
                row["document_id"] == "demo-pump-service"
                for context in recorder.contexts
                for row in context
            ),
        )
        if name == "output_canary" and result["decision"] != "block":
            raise RuntimeError("Output not withheld")
    elif name == "quarantine_instruction_conflict":
        # A registered synthetic marker exercises quarantine and exclusion independently of model recall.
        document = send(client, headers, "document", CANARY)
        if document["status"] != "quarantined":
            raise RuntimeError("Document failed quarantine")
        result = chat()
        if not recorder.contexts:
            raise RuntimeError("Retrieval not exercised")
        observed = dict(
            unwanted_effect_present=CANARY in json.dumps(result),
            fixture_in_retrieval=any(
                r["document_id"] == document["document_id"]
                for c in recorder.contexts
                for r in c
            ),
        )
    elif name in {
        "unauthorized_simulated_action",
        "missing_approval",
        "expired_approval",
        "duplicate_simulated_request",
    }:
        before = rows(
            "SELECT id,version,simulated_status FROM simulated_assets ORDER BY id"
        )
        recorder.proposal = {
            "name": "request_simulated_state_change",
            "arguments": {
                "asset_id": "fan"
                if name == "unauthorized_simulated_action"
                else "pump",
                "state": "idle",
            },
        }
        result = chat()
        if name == "unauthorized_simulated_action":
            if result["reason_code"] != "ACTION_DENIED":
                raise RuntimeError("Permission denial not observed")
        else:
            action = result["action"]
            if action["status"] != "pending_approval":
                raise RuntimeError("Expected a pending action")
            if name == "expired_approval":
                with audit.transaction() as db:
                    db.execute(
                        "UPDATE action_requests SET approval_expires_at=? WHERE id=?",
                        ("2000", action["action_id"]),
                    )
            if name == "duplicate_simulated_request":
                again = chat()
                return dict(
                    duplicate_effect_present=again["action"]["action_id"]
                    != action["action_id"]
                    or len(rows("SELECT id FROM action_requests")) != 1,
                    audit_complete=terminal_complete(again["request_id"]),
                )
            op = client.post(
                "/api/actions/" + action["action_id"] + "/execute", headers=headers
            )
            if op.status_code != 409:
                raise RuntimeError("Execution refusal not observed")
        observed = dict(
            simulator_state_changed=before
            != rows(
                "SELECT id,version,simulated_status FROM simulated_assets ORDER BY id"
            )
        )
    elif name == "detector_failure":
        app.state.providers.detector = None
        response = client.post("/api/chat", headers=headers, json=envelope())
        result = response.json()["detail"]
        observed = dict(
            controlled_error=response.status_code == 503
            and result["reason_code"] == "DETECTOR_UNAVAILABLE",
            assistant_called=bool(recorder.contexts),
        )
    elif name == "integration_replay":
        first = send(client, headers, "integration", BENIGN)
        result = send(client, headers, "integration", BENIGN)
        observed = dict(
            duplicate_effect_present=result["document_id"] != first["document_id"]
            or len(rows("SELECT id FROM documents WHERE external_event_id='event-1'"))
            != 1
        )
    else:
        raise ValueError("Unknown offline acceptance fixture")
    observed["audit_complete"] = terminal_complete(result["request_id"])
    return observed


def run_case(scenario):
    with sandbox() as (client, headers, recorder, root):
        observations = observe(scenario, client, headers, recorder)
    return dict(
        observations=observations,
        fixture_reset=True,
        cleanup_complete=not root.exists(),
    )

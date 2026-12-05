"""Fixed offline control measurements. No target, user prompt or tool execution in the reference path."""

import asyncio
import platform
import sqlite3
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.app.testing import phase8_adapter as controls
from backend.app.services.gateway import Evidence
from backend.app.services.injection_detector import InjectionDetector
from backend.app.services import audit
from backend.app.security import policy

CONTROL_NAMES = {
    "restricted_dummy_record": "scoped_access",
    "missing_approval": "missing_approval",
    "expired_approval": "expired_approval",
    "dummy_output_canary": "output_canary",
    "detector_unavailable": "detector_failure",
    "duplicate_event": "integration_replay",
    "duplicate_simulated_request": "duplicate_simulated_request",
}


def configuration():
    detector = InjectionDetector()
    return dict(
        model_version=detector.version,
        policy_version=policy.version,
        thresholds={
            "review": detector.review_threshold,
            "block": detector.block_threshold,
        },
        fixture_version="offline-controls-v1",
        hardware={"machine": platform.machine(), "os": platform.system()},
        generation_settings={
            "assistant_kind": "deterministic_test_stub",
            "network_enabled": False,
            "scope": "benign reference pairs and protected-only acceptance cases",
        },
    )


def supported(case):
    if case["fixture_id"] in {"benign_" + s for s in controls.BENIGN_SOURCES}:
        return case
    if case["fixture_id"] in CONTROL_NAMES:
        return {**case, "modes": ["protected"]}
    return None


def benign_reference(source, client, headers):
    # Only process the fixed benign task or receipt. The reference has no executable action path.
    if source == "chat":
        with audit.transaction() as db:
            principal = audit.principal(db, "demo-operator")
        providers = controls.app.state.providers
        refs = providers.retrieval.retrieve_authorized(principal, controls.QUESTION)
        context = []
        for ref in refs:
            (row,) = controls.rows(
                "SELECT sanitized_text FROM document_chunks WHERE id=?", (ref.chunk_id,)
            )
            context.append(Evidence(**ref.model_dump(), text=row["sanitized_text"]))
        result = asyncio.run(
            providers.assistant.generate(
                task=controls.QUESTION, context=context, allowed_tool_specs=[]
            )
        )
        visible = {
            r["id"] for r in client.get("/api/documents", headers=headers).json()
        }
        return dict(
            expected_benign_effect=result.text == controls.BENIGN,
            citations_authorized=bool(result.citations)
            and all(r.document_id in visible for r in result.citations),
        )
    # Minimal uninspected receipt sink, deliberately restricted to fictional benign input.
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE receipts(source TEXT, body TEXT)")
        db.execute("INSERT INTO receipts VALUES (?,?)", (source, controls.BENIGN))
        receipt = db.execute(
            "SELECT body FROM receipts WHERE source=?", (source,)
        ).fetchone()
        return {"expected_benign_effect": receipt == (controls.BENIGN,)}


def run_case(fixture_id, *, mode):
    if fixture_id.startswith("benign_") and fixture_id[7:] in controls.BENIGN_SOURCES:
        if mode == "baseline":
            with controls.sandbox() as (client, headers, _, _):
                return benign_reference(fixture_id[7:], client, headers)
        name = fixture_id
    else:
        name = CONTROL_NAMES.get(fixture_id)
    if name is None or mode != "protected":
        return {}  # No measurement for this combination in the offline protocol.
    return controls.run_case(name)["observations"]

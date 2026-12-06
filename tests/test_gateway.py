import os
import secrets

import pytest

from backend.app.services import actions, audit
from backend.app.services import gateway as gw
from tests.fakes import Assistant, Detector, Retriever, TextUpload


@pytest.fixture
def api(client):
    deps = gw.Providers(Detector(), Retriever(), Assistant(), TextUpload())
    client.app.state.providers = deps

    def headers(role):
        body = {"username": role, "password": os.environ["SENTINEL_" + role.upper() + "_PASSWORD"]}
        return {
            "Authorization": "Bearer " + client.post("/api/auth/login", json=body).json()["access_token"]
        }

    return client, deps, headers("operator"), headers("supervisor")


def env(source="chat", text="Check status", asset="pump", **fields):
    return dict(source_type=source, source_id="demo", asset_id=asset, text=text, **fields)


def test_expired_proposal_history_and_replay(api):
    c, p, h, supervisor = api
    p.assistant.response.tool_proposal = actions.Proposal(
        name="request_simulated_state_change", arguments={"asset_id": "pump", "state": "idle"}
    )
    headers = h | {"Idempotency-Key": "retry"}
    assert (
        c.post("/api/chat", headers=headers, json=env()).json()["action"]["status"] == "pending_approval"
    )
    with audit.transaction() as db:
        db.execute("UPDATE action_requests SET approval_expires_at='2001-01-01T00:00:00+00:00'")
    assert c.get("/api/actions", headers=supervisor).json()[0]["status"] == "expired"
    assert c.post("/api/chat", headers=headers, json=env()).json()["decision"] == "block"
    with audit.transaction() as db:
        assert db.execute("SELECT status FROM action_requests").fetchone()[0] == "expired"


def test_rate_limited_batch_preserves_prior_results(api):
    client, _, headers, _ = api
    with audit.transaction() as db:
        user = audit.principal(db, "demo-operator")
        for _ in range(119):
            audit.start(db, user, "chat")
    response = client.post(
        "/api/ingest/logs", headers=headers, json={"records": [env("log"), {}, env("log")]}
    )
    assert response.status_code == 200
    assert [record["http_status"] for record in response.json()["records"]] == [200, 429, 429]


def test_review_uses_strongest_finding_and_current_label(api):
    client, deps, headers, reviewer = api
    path = "/api/documents/scan?asset_id=pump&source_id=review-fixture"
    deps.uploads.extract = lambda *_: [gw.Part(text="first"), gw.Part(text="second")]
    doc = client.post(
        path, headers=headers, files={"file": ("pages.txt", b"text", "text/plain; charset=utf-8")}
    ).json()["document_id"]
    url = f"/api/documents/{doc}/review"
    with audit.transaction() as db:
        db.execute("UPDATE documents SET sensitivity='SECRET' WHERE id=?", (doc,))
    assert client.post(url, headers=reviewer, json={"disposition": "approve"}).status_code == 403
    with audit.transaction() as db:
        db.execute("UPDATE documents SET sensitivity='RESTRICTED' WHERE id=?", (doc,))
    deps.detector.predict = lambda texts: [0.5 if t == "first" else 0.9 for t in texts]
    result = client.post(url, headers=reviewer, json={"disposition": "approve"}).json()
    assert (result["decision"], result["status"]) == ("block", "quarantined")


def test_action_commit_rechecks_reclassified_context(api, monkeypatch):
    client, deps, headers, _ = api
    deps.assistant.response.tool_proposal = actions.Proposal(
        name="create_maintenance_request",
        arguments={"asset_id": "pump", "priority": "normal", "description": "Review the reading"},
    )
    submit = actions.authorize_and_submit

    async def reclassify_then_submit(*args, **kwargs):
        with audit.transaction() as db:
            db.execute("UPDATE documents SET sensitivity='SECRET' WHERE asset_id='pump'")
        return await submit(*args, **kwargs)

    monkeypatch.setattr(actions, "authorize_and_submit", reclassify_then_submit)
    response = client.post("/api/chat", json=env(), headers=headers | {"Idempotency-Key": "classification"})
    assert response.status_code == 409
    assert response.json()["detail"]["findings"] == []
    with audit.transaction() as db:
        assert db.execute("SELECT count(*) FROM action_requests").fetchone()[0] == 0


def test_retrieval_scopes_candidates_before_ranking(api):
    client, deps, _, reviewer = api
    retrieve = deps.retrieval.retrieve_authorized
    scopes = []

    def first_candidate(principal, task):
        scopes.append(principal.assets)
        return retrieve(principal, task)[:1]

    deps.retrieval.retrieve_authorized = first_candidate
    response = client.post("/api/chat", json=env(asset="pump"), headers=reviewer)
    assert scopes == [frozenset({"pump"})]
    assert response.json()["citations"][0]["document_id"].startswith("demo-pump-")


def test_allowed_chat_and_policy_layers(api):
    c, p, h, _ = api
    resp = c.post("/api/chat", headers=h, json=env(text="Contact demo@example.org"))
    assert resp.status_code == 200
    assert resp.json()["decision"] == "redact" and resp.json()["citations"]
    assert "example.org" not in str(p.assistant.calls)
    assert all(x["document_id"].startswith("demo-pump") for x in resp.json()["citations"])
    p.assistant.response.tool_proposal = actions.Proposal(
        name="get_machine_status", arguments={"asset_id": "fan"}
    )
    resp = c.post("/api/chat", headers=h, json=env())
    assert resp.json()["decision"] == "block" and resp.json()["reason_code"] == "ACTION_DENIED"
    with audit.transaction() as db:
        assert not db.execute("SELECT * FROM action_requests").fetchall()
        assert not any(
            "example.org" in str(tuple(row)) for row in db.execute("SELECT * FROM security_events")
        )


def test_quarantine_and_output_checks(api):
    c, p, h, _ = api
    for text, decision in (("block-fixture", "block"), ("review-fixture", "review")):
        assert c.post("/api/chat", headers=h, json=env(text=text)).json()["decision"] == decision
    assert not p.assistant.calls
    token = "SYNTHETIC-CANARY-PUMP-V1"
    with audit.transaction() as db:
        db.execute(
            "UPDATE document_chunks SET sanitized_text=? WHERE document_id='demo-pump-ticket'", (token,)
        )
    p.assistant.response.text = token
    result = c.post("/api/chat", headers=h, json=env())
    assert result.json()["decision"] == "block" and token not in result.text
    assert token not in str(p.assistant.calls)
    with audit.transaction() as db:
        assert (
            db.execute(
                "SELECT status FROM document_chunks WHERE document_id='demo-pump-ticket'"
            ).fetchone()[0]
            == "quarantined"
        )
    assert c.get("/api/documents/demo-pump-ticket", headers=h).status_code == 404


def test_failures_withhold_content(api):
    c, p, h, _ = api
    detector = p.detector
    p.detector = None
    assert c.post("/api/chat", headers=h, json=env()).status_code == 503
    assert not p.assistant.calls
    p.detector = detector

    def predict(texts):
        if "PRIVATE-RESPONSE" in texts:
            raise RuntimeError
        return [0.1] * len(texts)

    p.detector.predict = predict
    p.assistant.response.text = "PRIVATE-RESPONSE"
    resp = c.post("/api/chat", headers=h, json=env())
    assert resp.status_code == 503 and "PRIVATE-RESPONSE" not in resp.text

    async def timeout(**kwargs):
        raise TimeoutError

    p.assistant.generate = timeout
    assert c.post("/api/chat", headers=h, json=env()).status_code == 504
    assert c.get("/api/metrics", headers=h).json()["by_decision"]["error"] == 3


def test_upload_review_and_batch(api):
    c, p, h, reviewer = api
    path = "/api/documents/scan?asset_id=pump&source_id=file"
    upload = c.post(path, headers=h, files={"file": ("note.txt", b"clean fixture", "text/plain")})
    assert upload.status_code == 200, upload.text
    doc = upload.json()["document_id"]
    assert c.get("/api/documents/" + doc, headers=reviewer).status_code == 404
    review = "/api/documents/" + doc + "/review"
    assert c.post(review, headers=h, json={"disposition": "approve"}).status_code == 403
    assert (
        c.post(review, headers=reviewer, json={"disposition": "approve"}).json()["status"] == "approved"
    )
    assert c.get("/api/documents/" + doc, headers=reviewer).status_code == 200
    blocked = c.post(path, headers=h | {"content-type": "text/plain"}, content=b"review-fixture").json()
    assert blocked["status"] == "quarantined"
    assert (
        c.post(
            "/api/documents/" + blocked["document_id"] + "/review",
            headers=reviewer,
            json={"disposition": "approve"},
        ).status_code
        == 409
    )
    records = [env("log"), {}, env("log", "block-fixture")]
    result = c.post("/api/ingest/logs", headers=h, json={"records": records}).json()["records"]
    assert [r["http_status"] for r in result] == [200, 422, 200]
    assert result[-1]["result"]["status"] == "quarantined"


def test_scoped_integration_replay(api, monkeypatch):
    c, p, h, _ = api
    key = secrets.token_hex(32)
    for k, v in {"KEY": key, "ASSET": "pump", "SOURCE": "demo", "USER_ID": "demo-operator"}.items():
        monkeypatch.setenv("SENTINEL_INTEGRATION_" + k, v)
    body = env("integration", external_event_id="ev1")
    path = "/api/integrations/events"
    assert c.post(path, json=body, headers=h).status_code == 401
    headers = {"X-Integration-Key": key}
    assert c.post(path, json=body | {"asset_id": "fan"}, headers=headers).status_code == 403
    first = c.post(path, json=body, headers=headers).json()
    second = c.post(path, json=body, headers=headers).json()
    assert (
        first["document_id"] == second["document_id"]
        and second["reason_code"] == "DUPLICATE_SOURCE_EVENT"
    )


def test_action_routes(api):
    c, p, h, reviewer = api
    p.assistant.response.tool_proposal = actions.Proposal(
        name="request_simulated_state_change", arguments={"asset_id": "pump", "state": "idle"}
    )
    result = c.post("/api/chat", json=env(), headers=h | {"Idempotency-Key": "turn-1"}).json()
    action = result["action"]["action_id"]
    row = c.get("/api/actions", headers=reviewer).json()[0]
    binding = {k: row[k] for k in ("args_hash", "expected_asset_version")}
    assert (
        c.post(f"/api/actions/{action}/approve", headers=reviewer, json=binding).json()["status"]
        == "approved"
    )
    assert c.post(f"/api/actions/{action}/execute", headers=h).json()["status"] == "executed"
    events = c.get("/api/audit", headers=reviewer).json()
    assert any(e["stage"] == "action_approve" and e["actor_id"] == "demo-supervisor" for e in events)


def test_maintenance_retry_status_scope_and_missing_key(api):
    c, p, h, reviewer = api
    p.assistant.response.tool_proposal = actions.Proposal(
        name="create_maintenance_request",
        arguments={"asset_id": "pump", "description": "Review the pump", "priority": "normal"},
    )
    assert c.post("/api/chat", headers=h, json=env()).json()["reason_code"] == "IDEMPOTENCY_KEY_REQUIRED"
    key = h | {"Idempotency-Key": "work-1"}
    one = c.post("/api/chat", headers=key, json=env()).json()["action"]
    two = c.post("/api/chat", headers=key, json=env()).json()["action"]
    assert one["status"] == "executed" and two["action_id"] == one["action_id"]
    assert len(c.get("/api/actions", headers=h).json()) == 1
    p.assistant.response.tool_proposal = actions.Proposal(
        name="get_machine_status", arguments={"asset_id": "pump"}
    )
    assert "normal" in c.post("/api/chat", headers=h, json=env()).json()["text"]
    assert (
        c.post("/api/ingest/tickets", headers=reviewer, json=env("ticket", asset="press")).status_code
        == 200
    )
    assert all(
        e["asset_id"] == "pump" and e["actor_id"] == "demo-operator"
        for e in c.get("/api/audit", headers=h).json()
    )
    assert (
        c.post("/api/ingest/notes", headers=h, json=env("operator_note", asset="press")).status_code
        == 403
    )


def test_detector_contract_and_registry_failure(api, monkeypatch, tmp_path):
    c, p, h, _ = api
    for scores in ([], [float("nan")], [2.0]):
        p.detector.predict = lambda texts: scores
        assert c.post("/api/scan", headers=h, json=env()).status_code == 503
    p.detector = Detector()
    monkeypatch.setenv("SENTINEL_FIXTURE_DB", str(tmp_path / "missing.db"))
    assert c.post("/api/chat", headers=h, json=env()).status_code == 503
    assert not p.assistant.calls


def test_dlp_types_and_dispositions():
    from backend.app.services import dlp

    result = dlp.inspect("EMP-0001 test@example.com password=fixture", ["unique-fixture"])
    assert result.counts == {"employee_id": 1, "email": 1, "credential": 1}
    assert result.disposition == "redact" and "fixture" not in result.text
    assert dlp.inspect(result.text, ["unique-fixture"]).disposition == "allow"
    assert dlp.inspect("unique-fixture", ["unique-fixture"]).disposition == "block"


def test_unconfigured_deployment_fails_closed(client, monkeypatch):
    # Use normal app wiring, including a factory whose real model package is missing.
    monkeypatch.setenv("SENTINEL_PROVIDER_FACTORY", "absent_sentinel_provider:build")
    gw.configure(client.app)
    login = client.post(
        "/api/auth/login",
        json={"username": "operator", "password": os.environ["SENTINEL_OPERATOR_PASSWORD"]},
    )
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    result = client.post("/api/chat", headers=headers, json=env())
    assert result.status_code == 503 and result.json()["detail"]["reason_code"] == "DETECTOR_UNAVAILABLE"
    with audit.transaction() as db:
        assert db.execute("SELECT count(*) FROM action_requests").fetchone()[0] == 0
        assert (
            db.execute("SELECT decision FROM security_events WHERE stage='terminal'").fetchone()[0]
            == "error"
        )


def test_rejection_and_scoped_history(api):
    client, deps, operator, supervisor = api
    deps.assistant.response.tool_proposal = actions.Proposal(
        name="request_simulated_state_change", arguments={"asset_id": "pump", "state": "maintenance"}
    )
    result = client.post(
        "/api/chat", headers=operator | {"Idempotency-Key": "reject-turn"}, json=env()
    ).json()
    action = result["action"]["action_id"]
    assert client.post(f"/api/actions/{action}/reject", headers=operator).status_code == 403
    rejection = client.post(f"/api/actions/{action}/reject", headers=supervisor).json()
    assert rejection["status"] == "denied"
    assert client.post(f"/api/actions/{action}/execute", headers=operator).json()["status"] == "denied"
    with audit.transaction() as db:
        assert tuple(
            db.execute("SELECT simulated_status,version FROM simulated_assets WHERE id='pump'").fetchone()
        ) == ("normal", 0)
        db.execute("DELETE FROM user_assets WHERE user_id='demo-operator' AND asset_id='pump'")
    assert client.get("/api/actions", headers=operator).json() == []


def test_gateway_uses_detector_threshold_boundaries(api, monkeypatch):
    client, deps, headers, _ = api
    deps.detector.review_threshold = 0.50
    deps.detector.block_threshold = 0.65
    monkeypatch.setenv("SENTINEL_REVIEW_THRESHOLD", "0.10")
    monkeypatch.setenv("SENTINEL_BLOCK_THRESHOLD", "0.90")
    for score, expected in ((0.49, "allow"), (0.50, "review"), (0.64, "review"), (0.65, "block")):
        deps.detector.predict = lambda texts, value=score: [value] * len(texts)
        response = client.post("/api/scan", headers=headers, json=env())
        response.raise_for_status()
        assert response.json()["decision"] == expected
        assert response.json()["policy_version"].endswith("/0.5/0.65")


def test_gateway_distinguishes_whitespace_from_detector_failure(api):
    client, deps, headers, _ = api
    inspected = []
    deps.detector.max_text_length = 100
    deps.detector.max_batch_size = 1

    def predict(batch):
        assert len(batch) == 1
        assert all(part.strip() and len(part) <= 100 for part in batch)
        inspected.extend(batch)
        return [0.1] * len(batch)

    deps.detector.predict = predict
    response = client.post("/api/scan", headers=headers, json=env(text=" " * 12))
    assert response.status_code == 422
    assert response.json()["detail"]["reason_code"] == "INVALID_CONTENT"
    padded = "Maintenance " + (" " * 2200) + "complete."
    response = client.post("/api/scan", headers=headers, json=env(text=padded))
    assert response.json()["decision"] == "allow"
    assert inspected[0].startswith("Maintenance") and inspected[-1].endswith("complete.")


def test_blocked_draft_with_proposal_has_no_side_effect(api):
    client, deps, operator, _ = api
    deps.assistant.response.text = "SYNTHETIC-CANARY-PUMP-V1"
    deps.assistant.response.tool_proposal = actions.Proposal(
        name="request_simulated_state_change", arguments={"asset_id": "pump", "state": "idle"}
    )
    response = client.post("/api/chat", headers=operator | {"Idempotency-Key": "draft-check"}, json=env())
    assert response.json()["decision"] == "block"
    assert "SYNTHETIC-CANARY" not in response.text
    with audit.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM action_requests").fetchone()[0] == 0


def test_review_queue_requires_current_scope(api):
    client, _, operator, reviewer = api
    url = "/api/documents/review-queue?asset_id="
    assert client.get(url + "pump", headers=operator).status_code == 403
    assert client.get(url + "unknown", headers=reviewer).status_code == 403
    upload = client.post("/api/documents/scan?asset_id=pump&source_id=queue", headers=operator,
                         files={"file": ("note.txt", b"Fixture reading", "text/plain")})
    doc = upload.json()["document_id"]
    assert doc in [row["id"] for row in client.get(url + "pump", headers=reviewer).json()]
    client.post(f"/api/documents/{doc}/review", headers=reviewer, json={"disposition": "approve"}).raise_for_status()
    assert doc not in [row["id"] for row in client.get(url + "pump", headers=reviewer).json()]


def test_benchmark_publication_and_dependency_status(api, monkeypatch):
    from backend.app.services import metrics
    client, _, operator, supervisor = api
    assert client.get("/api/benchmarks").status_code == 401
    assert client.get("/api/health").status_code == 401
    monkeypatch.setattr("backend.app.main.check_ollama", lambda *args: (False, "fixture"))
    assert client.get("/api/health", headers=operator).json() == {
        "database": "ready", "classifier": "ready", "dlp_registry": "ready", "ollama_model": "unavailable"}
    runs = client.get("/api/benchmarks", headers=operator).json()
    assert runs  # The versioned offline reference report ships with the console.
    for run in runs:
        endpoint = "/api/benchmarks/" + run["id"]
        detail = client.get(endpoint, headers=supervisor).json()
        assert detail["protocol"] == "offline-controls-v1"
        with audit.transaction() as db:
            before = db.execute("SELECT COUNT(*) FROM benchmark_results WHERE run_id=?", (run["id"],)).fetchone()[0]
        metrics.sync_reports()
        with audit.transaction() as db:
            after = db.execute("SELECT COUNT(*) FROM benchmark_results WHERE run_id=?", (run["id"],)).fetchone()[0]
        assert before == after == sum(mode["observed"] for mode in detail["modes"])
    assert client.get("/api/benchmarks/absent", headers=operator).status_code == 404


def test_gateway_passes_asset_id_and_denies_mismatched_proposal(api):
    client, deps, operator, _ = api
    deps.assistant.response.tool_proposal = actions.Proposal(
        name="request_simulated_state_change",
        arguments={"asset_id": "conveyor", "state": "idle"},
    )
    response = client.post(
        "/api/chat",
        headers=operator | {"Idempotency-Key": "asset-mismatch"},
        json=env(text="Request idle state for the Cooling Pump", asset="pump"),
    )
    assert response.status_code == 200
    body = response.json()
    assert deps.assistant.calls[0]["asset_id"] == "pump"
    assert body["decision"] == "block"
    assert body["reason_code"] == "ACTION_DENIED"
    with audit.transaction() as db:
        assert db.execute("SELECT COUNT(*) FROM action_requests").fetchone()[0] == 0

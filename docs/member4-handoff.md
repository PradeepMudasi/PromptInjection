# SentinelAI gateway and approvals handoff

Use the Phase 1 backend entry point `backend.app.main:app`. Run the existing demo seed before using DLP. Startup applies pending migrations to the protected database. Migration 004 captures the result of each new machine-status read so a retry returns its original observation. Earlier read actions retain their recorded action status only. Install `requirements-test.txt` and run `pytest -q` from the repository root. Tests use temporary databases and local providers.

## Members 2 and 3 — provider integration

Set `SENTINEL_PROVIDER_FACTORY` to an importable `module:function` that returns `backend.app.services.gateway.Providers(detector=..., uploads=..., retrieval=..., assistant=...)`. The function runs once per application startup. The startup log lists the selected classes. Missing required services produce controlled errors. The app loads no test fake by default.

| Test-only replacement in `tests/fakes/__init__.py` | Real owner and contract |
|---|---|
| `Detector` | Member 2, `services/injection_detector.py`. Supply a nonempty artifact `version` and synchronous `predict(texts: list[str]) -> list[float]`. Return one finite probability in [0, 1] per item in order. |
| `TextUpload` | Member 2, `services/ingestion.py`. Implement synchronous `extract(data: bytes, media_type: str) -> list[Part]`. Each part contains bounded text and an optional one-based page number. Reject corrupt, encrypted or unsupported files with `ValueError`. Enforce expansion and page limits while parsing. The test adapter supports plain text only. |
| `Retriever` | Member 3, `services/retrieval.py`. Implement synchronous `retrieve_authorized(principal, task) -> list[ChunkRef]`. Filter eligible candidates before search. Each reference has `document_id` and `chunk_id`. Maintain index eligibility from the current database. The gateway independently loads and scans the current text for the requested asset. |
| `Assistant` | Member 3, `services/assistant.py`. Implement async `generate(*, task, context, allowed_tool_specs) -> AssistantResult`. Context entries contain both IDs and inspected text. Return `text`, the `citations` actually used, and optionally `tool_proposal={"name": ..., "arguments": {...}}`. Keep tools proposal-only. |

The gateway waits up to 10 seconds per detector, retrieval or upload call and 30 seconds for generation. Providers should enforce internal timeouts as well, since a synchronous worker can continue running after its caller times out. The gateway admits at most eight retrieved references. Set `SENTINEL_REVIEW_THRESHOLD` and `SENTINEL_BLOCK_THRESHOLD` before startup. Defaults are 0.40 and 0.80 inclusive at the lower edge of each band. They are provisional pending Member 2's validation.

## Member 5 — API integration

Use a bearer token from `POST /api/auth/login` for the user-facing routes. The integration endpoint has its own credential. The shared envelope takes `source_type`, `source_id`, `asset_id`, `text` and optional `external_event_id`. Supply an assigned asset. The gateway derives the actor and grants server-side.

| Method and path | Request | Response |
|---|---|---|
| POST /api/chat | Envelope with source type `chat`. Send a fresh `Idempotency-Key` per chat turn and reuse it on retries. Writes require it. | Scan result with inspected `text`, validated citations and optional action summary. |
| POST /api/scan | Envelope | Scan result. A clean non-chat scan creates a pending document. A suspicious non-chat scan creates a quarantined document. Chat scans produce audit findings only. |
| POST /api/documents/scan | Query `asset_id` and `source_id`. Send a multipart `file` field or a raw body with PDF, plain text or JSON media type. Limit 2 MiB including framing. | Scan result with document ID, status and located findings. Clean uploads await review. |
| POST /api/documents/{id}/review | `{"disposition":"approve"}` or `{"disposition":"reject"}` | Scan result and updated status. Approval re-inspects pending text. Quarantined material requires a new cleaned submission. |
| POST /api/ingest/tickets or /api/ingest/notes | Normalized envelope of type `ticket` or `operator_note` respectively | Scan result and document status. |
| POST /api/ingest/logs | `{"records":[...envelopes...]}`, up to 32 log records | `records` with independent `http_status` and `result`. Inspect every item. |
| POST /api/integrations/events | Integration envelope with required external event ID and `X-Integration-Key` header | Scan result. Replaying an authenticated source event returns its prior document and current status. |
| GET /api/actions | Bearer token | Scoped action rows including canonical arguments, hash, expected version, approval expiry and status. |
| POST /api/actions/{id}/approve | Send the displayed `args_hash` and integer `expected_asset_version` from the row the reviewer inspected. | Action outcome. Approval records the reviewer. |
| POST /api/actions/{id}/reject or /execute | Empty body | Action outcome with request ID, action ID, status and reason code. Execution performs the single atomic simulator update. |
| GET /api/audit | Optional `limit` (1–200) and `offset` | Scoped event rows, newest first. |
| GET /api/metrics | Bearer token | `terminal_requests` and `by_decision` counts from visible terminal events. |

Successful inspections return a shared scan decision with `request_id`, `latency_ms`, `reason_code`, `findings`, `model_version` and `policy_version`. Findings use `probability`, plus chunk and page where available. Treat a 200 inspection decision of `block` or `review` as withheld content. Gateway failures return the safe result in HTTP `detail` when an audit record is available. Handle 403 scope denial, 409 state conflicts, 429 rate limiting and 503/504 service errors. An unavailable audit store returns 503 and rolls back the associated transaction.

## Local configuration and simulation choices

- Integration auth requires `SENTINEL_INTEGRATION_KEY` (at least 32 random bytes), `SENTINEL_INTEGRATION_USER_ID` (an active, server-provisioned DB user), `SENTINEL_INTEGRATION_ASSET` and `SENTINEL_INTEGRATION_SOURCE`. Authorization intersects the configured asset with current DB grants. Set the key only in the process environment.
- Incoming documents default to RESTRICTED. Upload review and direct record access enforce role and scope. The existing seed canaries remain in the separate fixture database. DLP reads its registry in read-only mode.
- All three roles may propose the three registered tools on the assigned chat asset. Maintenance descriptions allow 1–512 characters and priorities `low`, `normal` or `high`. The executed action row is the simulated maintenance request.
- Simulated states are `normal`, `idle` and `maintenance`. A separate scoped supervisor/admin must approve a sensitive change within ten minutes of submission. The requester or a scoped reviewer can invoke execute. Changing the action, asset version or reviewer grants invalidates authority. A successful retry cannot increment the asset version again.
- Gateway admission allows 120 requests per user in a rolling minute. Each batch record consumes one admission. Application audit stores IDs, decisions and timing. Audit and simulator writes share a transaction on execution. A subsequent chat output failure can withhold the response after an authorized simulation has committed. Reuse the turn key and consult action history when retrying.

The shared changes for Member 1 are the additive policy version, tool list and execution check in `security/policy.py`, migration `003_gateway.sql`, and provider startup and router registration in `backend/app/main.py`. Existing shared contracts remain the base for gateway responses.

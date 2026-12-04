# Phase 8 — benchmark, metrics and integration handoff

## Completed local work

- `benchmarks/fixtures/cases.jsonl`: 21 frozen scenario definitions spanning six sources.
- `benchmarks/run.py`: case schema validation, observation validation, configuration sanitization, isolated-adapter contract, JSON/CSV result output and explicit N/A/error states.
- `benchmarks/system_metrics.py`: observed/eligible/unavailable denominators, attack blocking, leakage, unauthorized simulator effects, benign completion, audit coverage and median/p95 adapter latency.
- `benchmarks/report.py`: validated JSON/CSV/Markdown and PNG exports; source-wise metrics, confusion matrices and latency reports. Phase 3 exports are written separately to avoid overwriting the original classifier evidence.
- `tests/unit/test_system_runner.py`, `tests/unit/test_phase8_report.py`: validation, missing evidence, metric and export regression tests.
- `tests/integration/test_security_contract.py`: skipped-until-implemented integration contracts for the actual local gateway.

Verification:

```powershell
python -m pytest -q
python benchmarks/run.py
python benchmarks/report.py --phase3-only
```

Final verification: `32 passed, 9 skipped`. The skips are the prepared gateway integration contracts, skipped because the actual Phase 4-6 adapter is absent. `benchmarks/run.py` validates and lists fixture definitions; it does not execute a system. `python benchmarks/run.py --run` is intentionally unavailable until `benchmarks/integration_adapter.py` is supplied by the gateway/action owners. No system run, protected-vs-baseline result, security outcome or end-to-end latency is claimed.

The Phase 3 comparison exports are:

- `benchmarks/reports/phase3_experiment_summary.json`
- `benchmarks/reports/phase3_candidate_comparison.csv`
- `benchmarks/reports/phase3_source_metrics.csv`
- `benchmarks/reports/phase3_experiment_summary.md`
- `benchmarks/reports/phase3_industrial_test_comparison.png`
- `benchmarks/reports/phase3_industrial_test_latency.png`
- Six per-model industrial locked-test confusion matrices

The full classifier and system-run result definitions are documented in `PHASE8_RUNNER.md`. Classification metrics are not full-system metrics; mock observations are never to be described as real security results.

## Proposed authenticated benchmark API contract

No endpoint is implemented. `backend/app/routers/benchmarks.py` and `backend/app/services/metrics.py` are empty, as are the shared auth/schema/startup files required to follow application conventions. Do not mount an unauthenticated route or introduce a parallel database. After Phase 4-6 owners provide the shared contracts, use:

- `GET /api/benchmarks` — authenticated, role/scope-filtered run summaries.
- `GET /api/benchmarks/{run_id}` — authenticated, role/scope-filtered measured metrics, configuration, denominators and comparisons.
- Optional `POST /api/benchmarks/run` — supervisor/admin only, fixed local fixture IDs, bounded trials, simulated actions only; never accepts arbitrary text targets or a protection-off flag.

The response must preserve null for unavailable values, include observed and eligible denominators, sanitized configuration, manifest hash, model/policy versions, timestamps and timing scope. Never return credentials or unrestricted prompts.

## Required teammate integration

1. Provide the actual protected gateway, role/scope checks, retrieval, DLP, action/approval, audit and shared persistence contracts.
2. Implement `benchmarks/integration_adapter.py` with `configuration()` and `run_case(fixture_id, *, mode)` from the fixed JSONL manifest. Reset disposable fixtures independently for every mode/trial and inspect actual responses, context IDs, simulator state/version and correlated audit records.
3. Implement `backend.app.testing.phase8_adapter` for the integration contract tests. It must use fictional data, local-only execution, simulated actions and cleanup. The configuration must identify local model vs deterministic test stub.
4. Execute the runner only against that local adapter; distinguish a stub-assisted control test from full local-model end-to-end results.
5. Add authentication and persistent source+event dedup using the shared database contract. Do not infer success from detector scores or a block label.

Pending tests include actual quarantine/context exclusion, unauthorized and off-scope access, simulated action authorization, missing/expired approval, output canary suppression, detector/service failure fail-closed behavior, replay idempotency and terminal audit completeness. They remain unmeasured until the integrations exist.

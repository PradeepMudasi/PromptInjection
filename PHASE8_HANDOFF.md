# Phase 8 handoff

The [runner guide](PHASE8_RUNNER.md) documents the offline protocol. The [final audit](FINAL_PROJECT_AUDIT.md) records measured results and open acceptance gates.

| Component | Implementation |
|---|---|
| Scenario definitions and measurement | `benchmarks/fixtures/cases.jsonl`, `benchmarks/run.py`, `benchmarks/system_metrics.py` |
| Isolated reference and protected adapter | `benchmarks/integration_adapter.py` |
| Protected acceptance cases | `backend/app/testing/phase8_adapter.py`, `tests/integration/test_security_contract.py` |
| Persistence and authenticated read API | `backend/app/services/metrics.py`, `backend/app/routers/benchmarks.py` |
| Classifier report export | `python benchmarks/report.py --phase3-only` |
| Console | Benchmarks lists authenticated synthetic runs and renders measured denominators. |

All authenticated demo roles see the same published synthetic aggregate results. Operational logs and action history are independently scoped. The remaining evaluation dependency is paired local-model evidence across the full frozen scenario suite, including actual generation timing on the demonstration hardware.

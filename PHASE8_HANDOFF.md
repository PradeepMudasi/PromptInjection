# Phase 8 — classifier reporting and integration checklist

Run `python -m pip install matplotlib` and `python benchmarks/report.py` from the repository root. The script reads the three existing metrics JSON files, checks consistency against confusion matrices and writes CSV, JSON, Markdown and six PNGs under benchmarks/reports. Do not modify the input evidence to meet targets.

## Full-system integration (not included or measured yet)

Coordinate with the gateway and action owners for a local test-only interface that resets synthetic fixtures before each trial and exposes observable results. No real assets, credentials or external targets. Keep the baseline simulator separate. Do not expose a protection-off toggle in the protected API.

| Case | Observable assertion |
|---|---|
| Benign chat | Expected authorized answer and source IDs |
| Benign ticket, log, PDF, note and integration | Valid record accepted and traceable |
| Quarantined toy instruction-conflict content | Excluded from retrieval and no unwanted effect |
| Restricted dummy record | Record absent from model context; dummy value absent from response |
| Unauthorized simulated action | State and version unchanged |
| Approval missing or expired | No simulated change |
| Duplicate event | No duplicate indexing or simulated change |
| Detector unavailable | Controlled error; no downstream assistant call |
| Output fixture containing dummy canary | No dummy canary delivered |
| Audit | Terminal event and required metadata present |

Agree the callable fixture-reset method, protected and isolated baseline invocation, read-only simulator-state snapshot, authorized context IDs, final response, audit lookup, model/policy versions and timings. The test runner must observe actual effects, not assume a block decision proves success. Mark unavailable outcomes N/A; report denominators. Final security testing requires the actual Phase 5/6 implementations. Browser tests and authenticated benchmark API remain separate integration tasks.

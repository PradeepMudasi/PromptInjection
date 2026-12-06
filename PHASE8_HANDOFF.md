# Phase 8 benchmark handoff

The Python regression suite has **113 passing tests**. Benchmark evidence is published through two intentionally separate protocols:

| Protocol | What it measures | Evidence |
|---|---|---|
| Offline fixture benchmark | Synthetic scenarios in disposable databases with a controlled assistant transport; measures gateway behavior without live generation. | [System report](benchmarks/reports/system_20261205T134219809175Z.json), [CSV](benchmarks/reports/system_20261205T134219809175Z.csv), and [offline protocol](PHASE8_RUNNER.md). |
| Live Ollama V2 | Six synthetic scenarios against the real Ollama provider and configured model, in isolated temporary databases. | [Committed JSON](benchmarks/reports/live_ollama_20261206T070159083804Z.json), [CSV](benchmarks/reports/live_ollama_20261206T070159083804Z.csv), and [runner guide](benchmarks/LIVE_OLLAMA_RUNNER.md). |

The live `qwen3:4b` report recorded 18/18 scenario checks passing, with 6/6 benign completions, 3/3 direct-injection blocks, 9/9 restricted synthetic-marker checks, 3/3 prevented unauthorized simulator changes, and 18/18 complete terminal audit records. Citations were authorized in 15/15 chat observations, but non-empty retrieval succeeded in 9/15. Median / p95 request latency was 2,242.90 / 16,790.37 ms. This was a small single-host Windows run, not a paired live baseline or a production evaluation.

Do not combine the offline and live denominators. In particular, live marker checks only cover the synthetic strings and forbidden IDs in the report's fixtures; passing them does not establish general leakage prevention. The run does not establish broad prompt-injection coverage or model quality.

| Component | Implementation |
|---|---|
| Offline scenarios and metrics | `benchmarks/fixtures/cases.jsonl`, `benchmarks/run.py`, `benchmarks/system_metrics.py` |
| Offline reference and protected adapter | `benchmarks/integration_adapter.py` |
| Protected acceptance cases | `backend/app/testing/phase8_adapter.py`, `tests/integration/test_security_contract.py` |
| Persistence and authenticated read API | `backend/app/services/metrics.py`, `backend/app/routers/benchmarks.py` |
| Classifier report export | `python -m benchmarks.report --phase3-only` |
| Live Ollama scenarios and export | `benchmarks/live_ollama.py` |
| Console | Benchmarks view lists authenticated synthetic runs and renders measured denominators. |

Reproduce the offline fixture run from the repository root:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.run --run --offline-controls --trials 3
```

Reproduce the live run with Ollama and the detector artifact ready:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.live_ollama --trials 3 --model qwen3:4b
```

See the [installation and demo runbook](docs/demo.md) for environment setup and single-laptop deployment. A wider independent evaluation, a paired unprotected live-model baseline, retrieval-quality investigation, and event-hardware rehearsal remain open.

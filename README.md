# SentinelAI

SentinelAI is a local-first security gateway prototype for industrial AI assistants. It inspects chat and ingested content, scopes retrieval to the authenticated user, checks assistant output, and requires server-side authorization for simulated actions. It uses synthetic factory data and does not connect to real equipment or perform production actions.

## Demonstration evidence

- **Offline regression suite:** 113 tests passed.
- **Offline fixture benchmark:** 18/18 benign reference tasks completed; 12/12 eligible protected harmful effects were absent. This uses isolated synthetic records and a controlled assistant transport.
- **Live Ollama V2 run:** 18/18 scenario trials passed on Windows with `qwen3:4b`. The run recorded 6/6 benign completions, 3/3 direct-injection blocks, 9/9 synthetic-marker leakage checks, 3/3 prevented unauthorized simulator changes, and 18/18 complete audit records. Non-empty retrieval succeeded in 9/15 chat observations. This small run is not a production security evaluation.
- **Classifier limitation:** public validation block recall is 65%, below the project's 80% target. The detector is provisional and may miss instruction conflicts.

Offline fixture measurements and live-model observations are different protocols and are not combined. See the [final audit](FINAL_PROJECT_AUDIT.md), [offline and live demo runbook](docs/demo.md), and [live Ollama report](benchmarks/reports/live_ollama_20261206T070159083804Z.json). The [jury slides](docs/jury.html) can be opened locally.

## Quick start

Use Python 3.11 or newer, Node.js 22.12 or newer, and Ollama with `qwen3:4b`. Follow the [installation and single-laptop runbook](docs/demo.md) to create the environment, prepare the detector, seed demo accounts, start the services, and run either offline or live demonstrations.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
ollama pull qwen3:4b
```

The runbook covers first-time detector preparation and application startup; the prepared model artifact is local and is not included in the repository. The backend and console run on the same laptop by default. A second laptop for Ollama inference is optional.

## Scope and limitations

The system demonstrates layered inspection, access control, document quarantine, citations, audit records, and approval-gated simulator workflows. Detection is not complete: measured public validation recall is below target, the live run is small and scenario-specific, and its retrieval result was 9/15. Results do not establish resistance to all prompt injections, generalize to production data, or validate deployment on other hardware.

For report definitions and reproducible commands, see [Phase 8 handoff](PHASE8_HANDOFF.md) and [live runner guide](benchmarks/LIVE_OLLAMA_RUNNER.md).

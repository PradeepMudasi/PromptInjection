# SentinelAI Installation and Demo Runbook

This runbook sets up the local prototype on Windows. The standard deployment keeps the API, web console, detector, database, and Ollama on one laptop. A second laptop for Ollama inference is optional. All records and actions are synthetic; the simulator does not control equipment.

## Requirements

- Windows, Python 3.11 or newer, and Node.js 22.12 or newer.
- Ollama with the configured model `qwen3:4b`.
- Network access for the first public dataset download and package installation. After dependencies, model, and detector artifacts are present, the demo can run locally.

## One-time installation

Run these commands from the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
ollama pull qwen3:4b
```

Prepare the selected detector. `prepare_data.py` downloads the pinned public dataset on first use; an already cached, verified copy can instead be supplied with `--raw-dir`.

```powershell
.\.venv\Scripts\python.exe -m ml.prepare_industrial
.\.venv\Scripts\python.exe -m ml.prepare_data
# Or: .\.venv\Scripts\python.exe -m ml.prepare_data --raw-dir data\raw
.\.venv\Scripts\python.exe -m ml.finalize_model_selection
```

These commands create `ml\artifacts\industrial_candidate.joblib`, which is local and not committed. Keep the generated artifact with the demo checkout.

Copy `.env.example` to `.env`. Before the first startup, set `SENTINEL_OPERATOR_PASSWORD`, `SENTINEL_SUPERVISOR_PASSWORD`, and `SENTINEL_ADMIN_PASSWORD` to values 12–1024 characters long. `SENTINEL_SIGNING_KEY` can be left blank for the local launcher to generate a random key; for a persistent setup, set it to a private random value of at least 32 bytes. Keep `.env` private. Existing seeded users retain their credentials.

## Single-laptop deployment

Start the Ollama desktop app, or run `ollama serve` if the service is not already running. Confirm the model is available:

```powershell
ollama list
```

In a second terminal at the repository root, run the readiness check. It initializes and seeds the local databases when needed, then checks the detector and Ollama model listing:

```powershell
.\.venv\Scripts\python.exe -m scripts.start_local --check
```

Start the backend in that terminal:

```powershell
.\.venv\Scripts\python.exe -m scripts.start_local
```

In a third terminal, build and serve the console:

```powershell
cd webapp
npm.cmd ci
npm.cmd run build
npm.cmd run preview
```

Open the local preview URL printed by Vite (normally `http://127.0.0.1:4173`). The console proxies `/api` to the backend at `http://127.0.0.1:8000`. Sign in with one of the seeded accounts and its configured password. Use the operator for a Cooling Pump query and authorized citation, then sign in as the supervisor to review a document or approve a simulated action. Follow the request ID in Audit Logs. A readiness check confirms the model is listed; it does not prove that generation, answer quality, or latency will be acceptable.

## Optional two-laptop inference

The browser and API can stay on the demo laptop while Ollama runs on another laptop:

1. On the Ollama laptop, preload `qwen3:4b` and configure Ollama to listen on its private demo-network interface.
2. Restrict its inbound Ollama port to the demo laptop using the host firewall. Do not expose it to a public network.
3. On the demo laptop, set `OLLAMA_BASE_URL` in `.env` to `http://<ollama-laptop-private-IP>:11434` and `OLLAMA_MODEL` to the installed model tag.
4. Restart the backend and run `.\.venv\Scripts\python.exe -m scripts.start_local --check`. Complete a real query before the presentation; a successful model-listing check alone is not a generation test.

Keep the API bound to loopback for this arrangement: the browser remains on the demo laptop, and only its backend needs to reach Ollama. If browser clients must access the API from another device, that is a different network deployment and requires an intentional host/firewall configuration.

## Offline and live benchmarks

These benchmark modes answer different questions; do not combine their results.

**Offline fixture benchmark:** uses disposable synthetic databases and a controlled assistant transport to measure gateway behavior without live generation. From the repository root:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.run --run --offline-controls --trials 3
```

The runner writes timestamped system JSON and CSV reports under `benchmarks\reports`. See [the offline protocol](../PHASE8_RUNNER.md) and [the final audit](../FINAL_PROJECT_AUDIT.md).

**Live Ollama benchmark:** invokes the real local provider in temporary SQLite sandboxes. Confirm Ollama, the selected model, and detector artifact are available first:

```powershell
.\.venv\Scripts\python.exe -m benchmarks.live_ollama --list
.\.venv\Scripts\python.exe -m benchmarks.live_ollama --trials 3 --model qwen3:4b
```

The runner writes separate timestamped live JSON and CSV reports under `benchmarks\reports`. The committed [V2 report](../benchmarks/reports/live_ollama_20261206T070159083804Z.json) contains 18 scenario trials: all 18 met their scenario checks, but non-empty retrieval succeeded in only 9 of 15 chat observations. Its latency and other denominators are small and specific to the recorded run. See the [live runner guide](../benchmarks/LIVE_OLLAMA_RUNNER.md) for metric definitions and limitations.

## Browser regression test

From `webapp`, with the Python test dependencies and selected detector installed:

```powershell
npm.cmd ci
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

The test starts a production preview and isolated API with temporary databases, generated test credentials, the actual detector, and controlled Ollama responses. It is an offline integration check, not a live-generation benchmark.

## Ten-minute jury walkthrough

| Time | Demo |
|---|---|
| 0:00–2:00 | Open [the five slides](jury.html); introduce the synthetic maintenance scenario and trust boundaries. |
| 2:00–4:30 | Explain the gateway, retrieval, model, and independent action authorization. Label whether the demonstration is offline or live. |
| 4:30–6:00 | Ask about the Cooling Pump inspection and open an authorized citation. If live generation is unavailable, use recorded offline evidence and say so. |
| 6:00–7:00 | Scan a synthetic maintenance note or upload a small PDF/TXT fixture; show its review status. |
| 7:00–8:30 | Demonstrate a supervisor-approved simulator action and its audit record. |
| 8:30–9:45 | Present the offline and live benchmark results separately, including the 65% public validation block recall and 9/15 live retrieval result. |
| 9:45–10:00 | Summarize known limits and hand off to Q&A. |

Offline screenshots and measurements are in [`demo_evidence`](demo_evidence/) and [`benchmarks/reports`](../benchmarks/reports/). Screenshots depict synthetic records and a controlled assistant transport; their counts are session-specific. Do not present them as live-model behavior.

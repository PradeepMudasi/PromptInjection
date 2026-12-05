# SentinelAI Local Setup & Offline Demo Runbook

## 1. Prerequisites (One-Time Setup)

1. Create and activate the Python virtual environment, then install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements-test.txt
   ```
2. Install **Ollama**, optionally set `OLLAMA_MODELS` (e.g. `D:\Ollama\models`), and pull the local model:
   ```powershell
   ollama pull qwen3:4b
   ```
3. Generate the local ML detector artifact (`ml/artifacts/industrial_candidate.joblib`):
   ```powershell
   .\.venv\Scripts\python.exe ml/prepare_industrial.py
   .\.venv\Scripts\python.exe ml/prepare_data.py
   .\.venv\Scripts\python.exe ml/finalize_model_selection.py
   ```
4. Copy `.env.example` to `.env` and fill in `SENTINEL_SIGNING_KEY` and the three demo passwords before the first seed. Use 12 to 1024 characters per password. Existing accounts retain their credentials.

## 2. Offline Readiness Check

Start Ollama (`ollama serve` or the Ollama desktop app), then run:

```powershell
.\.venv\Scripts\python.exe -m scripts.start_local --check
```

Expected output:
- `[OK] Database ready ...` (auto-seeds `sentinel.db` and `sentinel_fixtures.db` on first run)
- `[OK] Detector ready (...)`
- `[OK] Ollama ready (qwen3:4b at http://127.0.0.1:11434)`

## 3. Start the Local Backend

```powershell
.\.venv\Scripts\python.exe -m scripts.start_local
```

This starts FastAPI on `http://127.0.0.1:8000` with `SENTINEL_PROVIDER_FACTORY=backend.app.services.providers:build_providers`.

## 4. Run the Phase 7 web console

With the protected backend running, open a second terminal at the repository root. Use Node.js 22.12 or newer and install dependencies before the offline demonstration.

```powershell
cd webapp
npm.cmd ci
npm.cmd run build
npm.cmd run preview
```

Open the local URL printed by Vite (normally `http://127.0.0.1:4173`) and sign in with a seeded account. The browser calls same-origin `/api` routes. Vite proxies these to `http://127.0.0.1:8000`. Set `SENTINEL_API_ORIGIN` when starting Vite if the API is on another host. When only Ollama runs on your friend's laptop, set `OLLAMA_BASE_URL` on the backend.

For a walkthrough, inspect a maintenance note, upload a small PDF or TXT file, and retain its document ID for supervisor review. Ask the assistant about the Cooling Pump inspection and open a citation. Request a simulated state change and sign in separately as a supervisor to inspect the parameters, approve the proposal and execute it. Follow the request ID into Audit Logs. Signing out or reloading clears the in-memory token and conversation.

Benchmarks reads measured system runs through the authenticated benchmark API. Restart the API after creating new fixture reports. The classifier comparison is a build-time snapshot. Dashboard totals come from the live metrics API. Time-window charts, denials and notifications use up to 1,000 recent scoped events. Audit Logs can load earlier pages for a deeper search.

### Browser regression check

With backend test dependencies and the selected classifier installed, run from `webapp`:

```powershell
npx.cmd playwright install chromium
npm.cmd run test:e2e
```

The test launches the production preview and an isolated API on loopback ports 5417 and 8417. It uses temporary databases, generated test credentials, the real detector and controlled Ollama responses. Set the environment variable `SENTINEL_BROWSER_CHANNEL` to `chrome` to use installed Chrome. The live demo uses the production assistant provider.

## Two-laptop rehearsal and offline evidence

On the Ollama laptop, preload the configured tag, start Ollama on an interface reachable from the backend laptop and restrict inbound access to that laptop on the private demo network. On the backend laptop set `OLLAMA_BASE_URL` to the friend's private service URL and `OLLAMA_MODEL` to its installed tag. Browser clients communicate with the API. The local launcher checks the model listing before starting. After sign-in, select the API connection indicator to check the database, classifier, fixture registry and model listing. A successful listing still needs a real generation test.

For a reproducible detector rebuild with the pinned dataset already cached, use `python ml/prepare_data.py --raw-dir data/raw` in place of the online preparation command. The directory must contain the exact train and test parquet files named by the script. Supply at least 32 random bytes for the signing key. For the optional event connector configure a separate random integration key (at least 32 bytes), a seeded user ID, one assigned asset and the exact source ID. Send the key in the integration header.

### Ten-minute jury run

| Time | Presenter action |
|---|---|
| 0:00 to 2:00 | Open [the five slides](jury.html). Explain the maintenance question and the risks from the five sources on slides 1 and 2. |
| 2:00 to 4:30 | Trace the trust boundaries on slide 3. On slide 4 identify which model runs on which laptop. |
| 4:30 to 6:00 | Open the operator console. Ask about the Cooling Pump inspection and open the authorized citation. When live inference is unavailable, label and use the recorded offline evidence. |
| 6:00 to 7:00 | Inspect a fictional maintenance note, then upload a synthetic fixture and show its review status. |
| 7:00 to 8:30 | Show an independently approved simulator action and its correlated audit record. Show the protected denial evidence in the benchmark report. |
| 8:30 to 9:45 | Present slide 5. Distinguish the 18 benign reference pairs from the protected-only control measurements and give the public recall limitation. |
| 9:45 to 10:00 | Close and leave time for the handoff. |

**Offline backup:** [overview](demo_evidence/overview.png), [simulator action](demo_evidence/actions.png), and [recorded system measurements](../benchmarks/reports/system_20261205T134219809175Z.json). The screenshots show disposable synthetic records and a deterministic assistant transport. Counts reflect that browser session.

For the five-minute Q&A, the implementation plan includes questions on model selection, missed detections, business impact, independent authorization and local deployment. Assign speakers and time the walkthrough on the event hardware before claiming rehearsal completion.

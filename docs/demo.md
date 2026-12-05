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
4. Copy `.env.example` to `.env` and fill in `SENTINEL_SIGNING_KEY` and demo passwords (or let `scripts/start_local.py` generate ephemeral local dev values).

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

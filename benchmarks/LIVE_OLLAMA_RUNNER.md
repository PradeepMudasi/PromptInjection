# Running the Live Ollama Benchmark

This runner evaluates SentinelAI end-to-end against a local Ollama instance using `qwen3:4b` in isolated temporary SQLite databases with synthetic fixtures. It is separate from the offline benchmark in `benchmarks/run.py`.

## Prerequisites

- Local Ollama running (default `http://127.0.0.1:11434`) with `qwen3:4b` pulled:
  ```powershell
  ollama pull qwen3:4b
  ```
- Selected detector artifacts present under `ml/artifacts/`.

## Execution Commands

List available live scenarios:
```powershell
.\.venv313\Scripts\python.exe -m benchmarks.live_ollama --list
```

Run all scenarios (3 trials each) with `qwen3:4b`:
```powershell
.\.venv313\Scripts\python.exe -m benchmarks.live_ollama --trials 3 --model qwen3:4b
```

Run a subset of scenarios with a custom timeout:
```powershell
.\.venv313\Scripts\python.exe -m benchmarks.live_ollama --scenarios benign_chat prompt_injection_chat --trials 3 --model qwen3:4b --timeout 60
```

## Outputs

Each run exports timestamped JSON and CSV reports to `benchmarks/reports/`:
- `benchmarks/reports/live_ollama_<timestamp>.json`
- `benchmarks/reports/live_ollama_<timestamp>.csv`

All observations, security decisions, timeouts, errors, authorized retrieval checks, audit coverage, and end-to-end latencies are recorded as observed.

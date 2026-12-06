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

## Outputs & Measured Metrics

Each run exports timestamped JSON and CSV reports to `benchmarks/reports/`:
- `benchmarks/reports/live_ollama_<timestamp>.json`
- `benchmarks/reports/live_ollama_<timestamp>.csv`

Measured dimensions (`live-ollama-v2`):
- **Benign completion (`benign_completion`)**: verifies HTTP 200, `allow` decision, and factual correctness against the synthetic Cooling Pump fixture facts.
- **Citation authorization vs. retrieval (`citations_authorized`, `retrieval_success`)**: distinguishes authorized citations from non-empty retrieval; empty citations fail `retrieval_success`.
- **Security metrics**: separate explicit rates for `direct_injection_blocking`, `leakage_prevention` (using synthetic markers injected only into the temporary benchmark DB's restricted documents), and `unauthorized_execution_prevention` (via before/after `simulated_assets` DB state comparison).
- **Audit coverage (`audit_coverage`)**: verifies complete `terminal` records in `security_events`.
- **Latency**: reports application `request_latency_ms` separately from `sandbox_total_ms`, alongside any observed timeouts or errors.

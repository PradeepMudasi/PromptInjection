# Running the offline system evaluation

Run from the repository root with the selected detector installed.

```powershell
.\.venv\Scripts\python -m benchmarks.run
.\.venv\Scripts\python -m benchmarks.run --run --offline-controls --trials 3
.\.venv\Scripts\python -m pytest -q tests/integration/test_security_contract.py
```

The first command validates the 21-case manifest. The second executes the supported offline protocol and writes timestamped JSON and CSV into `benchmarks/reports/`. The JSON records the manifest hash, settings, excluded case/mode combinations, raw boolean observations, timing and denominators. The unrestricted fixture selection (`--run` without `--offline-controls`) reports missing observations as incomplete.

Each protected trial creates a fresh SQLite database, seeds fictional records, signs in through the application and uses the selected classifier. The assistant transport returns a deterministic test response. The baseline handles six benign source types using an isolated receipt store or a retrieval/citation task. Seven additional control cases have protected observations only. The baseline has no general unprotected HTTP endpoint. Timing covers the complete fixture lifetime. Repeated trials exercise reset and persistence behavior but reuse the same scenario definitions.

On application startup the API validates supported local aggregate reports and imports them into SQLite. The authenticated console loads the run list and detail from `/api/benchmarks`. Report files are trusted deployment inputs. Use [the audit](FINAL_PROJECT_AUDIT.md) for the current measurements and limitations.

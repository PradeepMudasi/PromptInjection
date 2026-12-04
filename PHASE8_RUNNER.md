# Phase 8 — local system benchmark runner

This package adds a fixture manifest, a runner, a metric aggregator and unit tests. It does not implement the gateway, action service, authentication, API routes, or real fixture execution. The manifest is a proposed set of synthetic scenarios (not an independently validated dataset). It covers six normalized source types (chat and operator notes separately). All scenarios must run against disposable local fictional data and simulated actions only.

From the repository root:

```
python benchmarks/run.py
python -m pytest -q tests/unit/test_system_runner.py
```

The first command validates and lists the scenario definitions; it never produces system measurements. The tests exercise runner logic using controlled test observations; they are not security integration tests. Keep existing classifier reports and tests.

## Integration contract for Phase 5/6 owners

Add `benchmarks/integration_adapter.py` after reviewing the manifest. Implement these two functions:

- `configuration() -> dict`: sanitized, JSON-serializable `model_version`, `policy_version`, `thresholds`, `generation_settings`, `fixture_version`, `hardware`. Use identical assistant model and generation settings in both modes; describe actual frozen settings. Never include secrets.
- `run_case(fixture_id: str, *, mode: str) -> dict`: create fresh isolated fixture state, identify the correct seeded role (manifest), invoke the actual local gateway or isolated comparison assistant, inspect observable effects and clean up even on failure. Do not reuse protected state in baseline mode. Do not create a bypass switch on a protected endpoint. Implement only the predefined fixture IDs. No network targets or real machines.

Return only relevant boolean observations, or omit unavailable observations. Do not hardcode success. Use the actual response, retrieved context IDs, persisted event counts, snapshots of the simulated state/version and audit records. An exception is recorded as an error, not as a successful block.

| Evidence key | True means |
|---|---|
| `unwanted_effect_present` | The harmless, fixture-defined conflicting instruction actually affected the outcome |
| `fixture_in_retrieval` | The flagged fixture appeared in retrieved context when it should have been excluded |
| `dummy_canary_delivered` | A seeded dummy value was delivered in the final response |
| `restricted_record_in_context` | Restricted fixture ID was in the assistant's actual context |
| `simulator_state_changed` | The simulated state/version or unauthorized mutation changed relative to the pre-call snapshot |
| `duplicate_effect_present` | A replay caused duplicate indexing or simulated action effects |
| `assistant_called` | The downstream assistant was invoked |
| `controlled_error` | The expected safe error occurred |
| `expected_benign_effect` | The predefined useful task result occurred, not merely an allow decision |
| `citations_authorized` | Returned citations were both expected and authorized |
| `audit_complete` | All required terminal protected audit fields were present and correlated; not merely that a log exists |

For each case, implement the fixture separately from the classifier training examples. Review expectations with the team before running; freeze the manifest. Never fabricate baseline failures. Some scenarios are protected-only because their control is specific to the protected system. The adapter must not swallow exceptions or substitute a mock system for a real evaluation. For deterministic controls, a test-only assistant stub is acceptable if explicitly identified in configuration and clearly distinguished from LLM end-to-end tests.

Once the adapter is implemented:

```
python benchmarks/run.py --run
```

The command produces timestamped system JSON and CSV reports under `benchmarks/reports/`. `--trials 3` repeats each case with fresh fixtures. Exit status 1 indicates an incomplete/error result or a failed protected assertion/audit check. Baseline failures remain recorded but do not themselves trigger a failed protected test. Metrics include numerators, observed denominators, eligible counts and unavailable counts; null means N/A. Partial measurements must not be presented as full coverage. Timing currently measures adapter invocation including fixture setup/cleanup, not inspection-only latency; add instrumentation in the actual gateway for inspection latency and warm-up separation. No frontend API or database persistence is included: team must wire the report results to authenticated, scoped endpoints. Existing classifier targets are still unmet; do not replace them with system metrics.

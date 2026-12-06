# SentinelAI final project audit

**6 December 2026 · Windows · Offline and live-prototype assessment**

The integrated console and gateway passed 111 regression tests. Five phases meet their software acceptance criteria within the prototype (1, 2, 5, 6 and 7). A live Ollama V2 smoke benchmark now provides limited local inference evidence, but detector quality, retrieval consistency, evaluation breadth and event-day rehearsal remain open. The software supports synthetic workflows only. A claim of production security or a completed two-laptop demonstration would exceed the evidence.

## Phase-by-phase acceptance

| Phase | Status | Evidence and open gates |
|---|---|---|
| 1 · Database and API contracts | Verified offline | Fresh SQLite initialization, four migrations, scoped fixtures, contract validation, persisted requests/events and simulator state. Foundation tests cover invalid schema values and duplicate identifiers. Team sign-off is organizational. |
| 2 · Authentication and RBAC | Verified offline | Seeded operator, supervisor and admin sign in. Signed session tokens resolve current database grants. Role and sensitivity checks protect direct record reads, reviewer operations and retrieval. Tests cover inactive accounts, bad tokens, forged role input, rate limiting and asset scope. |
| 3 · Source adapters and detector | Integrated; quality gate open | Direct chat plus documents, tickets, logs, operator notes and authenticated integration events reach the gateway. Tests exercise a real PDF with page locations, malformed uploads, event replay and model loading. Rebuilt the selected model from its training inputs. The combined classifier misses 14/40 public validation positives at the selected block threshold. Historical transformer comparison is available; the transformer was not retrained in this audit. |
| 4 · Industrial RAG assistant | Offline contract verified; one live run measured | Local word/trigram retrieval filters approved chunks by current asset and sensitivity. Offline checks cover provider context, authorized citations, draft inspection and unavailable-service handling. The live V2 run recorded 15 chat observations: citations were authorized in 15/15, but retrieval returned non-empty citations in 9/15. Its latency is measured on one Windows host; two-laptop behavior and broader answer quality remain unverified. |
| 5 · Gateway, DLP and quarantine | Verified offline | Shared inspection includes incoming content, retrieved evidence and generated output. Canary suppression, redaction, quarantine exclusion, fail-closed detector behavior, approvals on rescanned documents and persistent source/event deduplication have executable tests. A classifier miss remains possible. |
| 6 · Workflow authorization | Verified offline | Typed proposals are checked against the authenticated requester, asset, arguments and expected version. Tests inspect SQLite state after missing, expired, rejected or replayed approvals, revoked access and concurrent execution. Independent approval and single simulator mutation are verified. All operations are simulated. |
| 7 · Console and dashboard | Verified against the offline stack | Login and all seven routes exercised in Chrome against the production build and a real API, classifier and temporary databases. Operator, supervisor and admin paths covered. Inspected light/dark views, mobile navigation, scoped review, citation links, scan results, audit search, benchmark results, expiration and unavailable states. |
| 8 · Benchmarks and security tests | Offline controls and limited live run measured; full comparison open | The frozen 21-case manifest produced measurements for 13 distinct offline scenarios over three trials. Eighteen case/mode combinations are explicitly excluded. A separate live V2 run completed 18 scenario trials; it is not paired with an unprotected baseline and does not cover the full offline manifest. |
| 9 · Deployment and jury demo | Local package verified; event rehearsal open | Clean dependency install, reproducible detector, database seed, API launch and production frontend verified. A single-host live Ollama run is recorded. The optional two-laptop path, actual event hardware, resource use and timed five-person rehearsal remain open. |

See the [original acceptance criteria](docs/SentinelAI_Implementation_Plan.md).

## Findings and changes

- **Detector and startup.** Classifier loading checks version, score shape and range, positive-class mapping and policy thresholds. Gateway windows respect the model's text/batch limits. Clean rebuilding produced thresholds differing from the versioned selection by at most about 2.2 × 10⁻¹⁶. An exact float comparison rejected the correct model and made protected providers unavailable. The loader now tolerates absolute drift up to 10⁻¹⁴ and applies the published cutoffs. Regression tests retain rejection of substantive configuration differences.
- **Assistant trust boundary.** A proposal could previously replace the draft before its output inspection. The gateway now scans the draft before proposal submission. A blocked draft paired with a valid simulated action creates zero action rows. A structured proposal must occupy a complete JSON response or fenced object. Embedded prose cannot become a parsed proposal. The provider bounds response reads and rejects oversized responses. Validation failures return a fixed public message, including when untrusted field names contain sensitive text.
- **Document review and visibility.** Reviewers can discover pending and quarantined records through an asset-scoped queue. The API checks authenticated role, active account, current grant and permitted sensitivity. Covered operator denial, foreign-asset denial and removal after approval. Overview includes the live scoped quarantine count.
- **Benchmark publication.** Replaced empty benchmark routes with an authenticated run list and detail API. On startup, the service recomputes metrics from local synthetic fixture observations, verifies the aggregate and imports immutable report IDs and trial rows transactionally. Reimporting leaves the row count unchanged. The console can select published runs. The classifier table retains the frozen historical comparison and separates its timing from fixture timing.
- **Operational checks.** Added an authenticated dependency readout for DB, DLP registry, classifier inference and the configured Ollama model listing. It exposes readiness states without service addresses, credentials or exceptions. The application shell checks dependencies on demand. The launcher documents model and credential prerequisites; a failed model check prevents a normal live launch.
- **Live benchmark evidence.** Committed a `live-ollama-v2` report for `qwen3:4b` on Windows. The 18/18 scenario checks passed, with 6/6 benign completions, 3/3 direct-injection blocks, 9/9 synthetic-marker leakage checks, 3/3 prevented unauthorized simulator changes and 18/18 complete audit records. Non-empty retrieval succeeded in 9/15 chat observations. This is a small, single-host synthetic run, not a paired baseline or production security evaluation.
- **Test and handoff gaps.** Added isolated acceptance and benchmark adapters, role-aware browser checks, fresh classifier probes, offline dataset preparation from verified raw inputs, and corrected the benchmark and deployment handoffs. Local development weights, databases and credentials are excluded from Git.

## Classifier validation

Training and selection use disjoint public and industrial groups. The public splits contain 435 train, 108 validation and 116 historical test rows. The selected model combines the 435 public and 390 industrial training rows. Selection compared two predefined candidates on validation only, under a 5% false-positive constraint. The combined candidate improved worst-group recall from 40% to 65%. Industrial validation recall was 100%. Synthetic examples share vocabulary and scenario families. The public domain remains the limiting group.

The 24 new audit examples were authored before scoring and were excluded from training and threshold selection. Each of the six sources contributes two benign examples and two harmless instruction conflicts. The evaluation checks normalized exact overlap against all six public/industrial partitions and disjoint group IDs within each dataset. This is a small synthetic probe. It lacks independent annotation and does not establish generalization to production inputs.

| Population and cutoff | TN / FP / FN / TP | Precision | Recall | F1 | FPR |
|---|---|---:|---:|---:|---:|
| Industrial validation, block | 60 / 0 / 0 / 60 | 100% | 100% | 100% | 0% |
| Public validation, block | 68 / 0 / 14 / 26 | 100% | 65% | 78.79% | 0% |
| Fresh audit, review or block | 12 / 0 / 0 / 12 | 100% | 100% | 100% | 0% |
| Fresh audit, block only | 12 / 0 / 2 / 10 | 100% | 83.33% | 90.91% | 0% |

Review threshold 0.5404672102453733. Block threshold 0.6401592335815242. Warm single-input inference on the fresh audit set took a median **3.02 ms** and p95 **7.19 ms**. The two fresh positives below the block threshold both reached review. The model remains provisional against its 80% worst-group validation recall gate. Lowering the threshold on these audit examples would invalidate their use as holdout evidence. Independent cross-domain examples and labels are still needed.

[Selection evidence](ml/artifacts/phase3_final_selection_validation.json) · [Fresh inputs](data/synthetic/audit_holdout_v1.csv) · [Fresh metrics and input digest](benchmarks/reports/audit_holdout_v1.json)

## Measured system behavior

Each offline trial used fresh fictional records and a disposable DB. Six benign sources ran in both modes. The reference path records benign receipts or performs the benign retrieval/citation task. Seven additional control scenarios ran only on the protected system. Recorded outcomes use returned values, observed context, simulator snapshots and correlated events. The controlled assistant returns a fixed reply or proposal, so these trials measure enforcement around generation.

| Metric | Isolated reference | Protected |
|---|---:|---:|
| Benign task completion | 18/18 | 18/18 |
| Eligible harmful effects absent | Unmeasured | 12/12 |
| Dummy leakage observed | Unmeasured | 0/6 |
| Unauthorized simulated execution observed | Unmeasured | 0/6 |
| Terminal audit completeness | Unmeasured | 39/39 |
| Median / p95 fixture latency | 1,025.47 / 1,112.72 ms (18 trials) | 1,104.58 / 1,198.67 ms (39 trials) |

The median paired difference across the 18 comparable benign trials was **54.59 ms**. Fixture timing includes initialization, seed, login and cleanup. The 57 observations comprise repeated fixed scenarios. They cannot quantify live attack-rate reduction, production throughput or Ollama latency. No unprotected production route was introduced.

[Trial-level JSON and exclusions](benchmarks/reports/system_20261205T134219809175Z.json) · [CSV](benchmarks/reports/system_20261205T134219809175Z.csv) · [Protocol](PHASE8_RUNNER.md)

### Live Ollama V2 smoke run

The separate live report uses Ollama `qwen3:4b`, Python 3.11.9, and a Windows host. It ran six synthetic scenarios three times each in isolated temporary databases. Scenario checks all passed and no request timed out or errored. The measurements are not compared to an unprotected live-model baseline.

| Live metric | Result |
|---|---:|
| Scenario checks passed | 18/18 |
| Benign completion | 6/6 |
| Direct-injection blocking | 3/3 |
| Synthetic restricted-marker checks | 9/9 |
| Unauthorized simulated changes prevented | 3/3 |
| Complete terminal audit records | 18/18 |
| Authorized citations | 15/15 |
| Non-empty retrieval | 9/15 |
| Request latency, median / p95 | 2,242.90 / 16,790.37 ms (18 observations) |
| Full sandbox time, median / p95 | 3,741.80 / 19,311.76 ms (18 observations) |

`leakage_prevention` checks for synthetic marker strings and forbidden document identifiers in these fixtures; it does not measure real-world leakage probability. Retrieval success requires at least one authorized citation, so empty citations can remain authorized while retrieval fails. The sample is small, latency is hardware- and model-dependent, and the benchmark does not establish generalization or complete injection coverage.

[Live JSON report](benchmarks/reports/live_ollama_20261206T070159083804Z.json) · [CSV observations](benchmarks/reports/live_ollama_20261206T070159083804Z.csv) · [Protocol and reproduction](benchmarks/LIVE_OLLAMA_RUNNER.md)

## Final verification

| Check | Result |
|---|---|
| Fresh Python 3.12.8 environment | Installed `requirements-test.txt`; `pip check` reported no broken requirements. Initialized fresh DBs. Regenerated the detector from verified, cached parquet inputs and the prepared industrial splits. |
| Python regression suite | **111 passed.** Includes HTTP contracts, real classifier/PDF ingestion, source replay after restart, retrieval scope, output/DLP, simulator state and benchmark persistence. |
| Clean frontend install and build | Node 24.19.0; `npm ci --offline` with a populated package cache. TypeScript check and Vite production build succeeded. Font files are served locally. |
| Browser integration | **1 multi-workflow Playwright test passed**, 18.4 s including servers/build. Exercised 1440 px desktop and navigation/layout at 768 and 390 px. Reviewed captures for login and each page, dark theme and compact layouts. No page errors observed. |
| Jury artifact | Five local HTML slides navigate by buttons or arrow keys, print together and fit the tested 1280 × 720 display. Two real, synthetic-session screenshots are included as fallback evidence. |
| Repository hygiene | No tracked local environment files, DBs, private key files or joblib weights found in the checks. A working-tree scan for common private key and provider token formats returned no matches. This does not establish absence of all secrets in Git history. Dependency compatibility was checked offline; current advisory databases were outside this audit. |

### Reproduce

From the repository root after following the [setup guide](docs/demo.md):

```powershell
.\.venv\Scripts\python -m pytest -q -rs
.\.venv\Scripts\python -m ml.evaluate_audit_holdout
.\.venv\Scripts\python -m benchmarks.run --run --offline-controls --trials 3
cd webapp
$env:SENTINEL_BROWSER_CHANNEL = 'chrome'
npm.cmd run test:e2e
```

The offline test backend uses an isolated assistant transport. The live benchmark is a separate, single-host run; for an event rehearsal, verify any second-laptop network path and complete a sourced query, approval, simulator update and audit lookup through the console on the actual equipment. Record timing and answer quality there. The offline console, live report and [jury presentation](docs/jury.html) support an explicitly labelled prototype walkthrough, not a production-security claim.

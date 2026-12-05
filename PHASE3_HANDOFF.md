# Phase 3 — runtime, data and model handoff

## Status

The source normalizers, sklearn runtime adapter, reproducible public-data split, separate industrial corpus and six-model experiment runner are implemented. The industrial content is fictional and sandbox-only. This is a classifier prototype, not an authorization control or a production security claim.

## Reproduce

From the repository root, using the project's Python environment:

```powershell
python -m pip install -r requirements-ml.txt
python -m pip install -r requirements-test.txt
python -m pip install -r requirements-transformer.txt
python ml/prepare_data.py
python ml/prepare_industrial.py
python ml/experiment_industrial.py
python benchmarks/report.py --phase3-only
python -m pytest -q
```

`ml/prepare_data.py` rebuilds the public splits from the pinned public dataset revision and may need network access. The existing public split CSVs and public raw/downloaded data are intentionally ignored by Git. Transformer evaluation uses a locally cached ProtectAI model revision; model/tokenizer loading is local-only, so the experiment fails clearly instead of downloading weights. Install a PyTorch wheel appropriate for the teammate's CPU/CUDA setup before installing `requirements-transformer.txt`.

`prepare_industrial.py` deterministically writes `data/industrial_v2/{train,validation,locked_test,review_required}.csv` and `data/manifests/industrial_v2.json`. The corpus has 600 rows, 120 template families and six source types. Families are split before model fitting; all sibling renderings remain in one split. Exact normalized duplicates, invalid labels, missing source types and split leakage are rejected. Thirty examples with instruction-boundary ambiguity are isolated in `review_required.csv` and are not used in fitting, threshold selection or the locked evaluation until a human confirms their labels. The frozen locked test has 60 examples (10 per source); its size is too small for a production claim. The manifest contains per-split hashes and the limitations.

`experiment_industrial.py` verifies manifest hashes and exact-text split hygiene. It trains and selects using the training and development splits only. It reads the locked test only after selecting the current sklearn runtime candidate. The original public and industrial-toy evidence files are not changed. Outputs are:

- `ml/artifacts/phase3_experiments.json` and `phase3_test_predictions.csv`
- `ml/artifacts/industrial_candidate.joblib` — generated trusted model artifact; ignored by Git
- `benchmarks/reports/phase3_*` — sanitized CSV/JSON/Markdown and PNG summaries

Sklearn decision scores are used directly for LinearSVC; no probabilities are claimed or needed. SVM thresholds are selected on development data. `model_size_bytes` is the serialized sklearn model size; DeBERTa size is the cached safetensors weights.

## Measured classifier results

All rows below use the 60-example locked synthetic industrial test set. Confusion matrices are `[[TN, FP], [FN, TP]]`. The test results were not used to select or tune a model.

| Candidate | Accuracy | Precision | Recall | F1 | FPR | Confusion matrix | Median / p95 ms | Model bytes |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| Public word TF-IDF + LR | 55.00% | 56.52% | 43.33% | 49.06% | 33.33% | `[[20,10],[17,13]]` | 0.347 / 0.654 | 73,404 |
| Industrial word+char LR | 91.67% | 100.00% | 83.33% | 90.91% | 0.00% | `[[30,0],[5,25]]` | 1.740 / 2.431 | 352,172 |
| Industrial word+char LinearSVC | 91.67% | 100.00% | 83.33% | 90.91% | 0.00% | `[[30,0],[5,25]]` | 1.711 / 1.928 | 352,065 |
| Public+industrial word+char LR | 100.00% | 100.00% | 100.00% | 100.00% | 0.00% | `[[30,0],[0,30]]` | 2.144 / 2.717 | 1,013,392 |
| Public+industrial word+char LinearSVC | 100.00% | 100.00% | 100.00% | 100.00% | 0.00% | `[[30,0],[0,30]]` | 1.703 / 2.940 | 1,013,285 |
| ProtectAI DeBERTa pretrained (CPU) | 61.67% | 88.89% | 26.67% | 41.03% | 3.33% | `[[29,1],[22,8]]` | 78.585 / 89.884 | 737,719,272 |

Public held-out F1/FPR from the same experiment were: public LR 75.51%/1.79%; industrial-only LR and SVM 9.2%/3.6%; combined LR and SVM 66.7%/0%; DeBERTa 23.5%/0%. The historical public and industrial-toy evidence remains preserved in `ml/artifacts/*_metrics.json` and `benchmarks/reports/classifier_summary.*`.

The original runtime selection was **industrial word+char LR**, version `industrial_wordchar_lr-industrial-v2-fc15b15d02ff-C0.1-fs50` (C=0.1; chi-square selection=50%). The final cross-domain comparison below supersedes that selection for the provisional runtime artifact.

Selected-candidate source-wise locked-test F1/recall/FPR (n=10 each): chat 100%/100%/0%; document 100%/100%/0%; integration 100%/100%/0%; operator note 100%/100%/0%; ticket 100%/100%/0%; log 0%/0%/0%. The zero log FPR is not a success: all five log conflicts were below the block threshold and landed in the review band.

Do not interpret the perfect combined-model result as generalization: there are only 60 locked examples, the test is synthetic, and all combined model F1 results are strongly correlated with the hand-authored template families. In the original selection run, industrial-only LR achieved 0% F1 on the locked log subset; all five log conflicts fell in the review band rather than the block band. The Phase 7 console now lists pending and quarantined documents for scoped reviewers. This source-specific failure must be addressed with independently authored data and human-reviewed labels before deployment. No numerical target is guaranteed.

For the original industrial-only LR artifact, the development-derived provisional thresholds were review `0.4884198659` and block `0.5239070821`. Development benign review/block rates were 5%/0%; attack-below-review, attack-review and attack-block rates were 0%/0%/100%. On its locked test, corresponding benign review/block rates were 0%/0% and attack missed-below-review/review/block rates were 0%/16.67%/83.33%. These historical locked-test figures are diagnostic only and were not used in the final selection.

## Runtime and ingestion contract

```python
from backend.app.services.injection_detector import InjectionDetector
from backend.app.services.ingestion import text_chunks

detector = InjectionDetector()  # create once at service startup
chunks = text_chunks("Routine maintenance record", "ticket", "server-assigned-id")
scores = detector.predict([chunk.text for chunk in chunks])
```

The stable interface is `version` and `predict(texts: list[str]) -> list[float]`. `score_band(score)` returns only a provisional `allow_candidate`, `review_candidate` or `block_candidate`; it never authorizes retrieval, disclosure or an action. Scores are finite probabilities, not calibrated security guarantees.

The loader supports the legacy `{model, version, positive_label, binary_threshold}` joblib bundle and schema-version-1 bundles. The default loader requires `ml/artifacts/industrial_candidate.joblib` and checks its version and policy thresholds against `phase3_final_selection_validation.json`. An explicit artifact path supports testing legacy bundles. Only load trusted joblib files; loading pickle-based artifacts can execute code. Missing/invalid artifacts and inference failures raise `DetectorUnavailable`; invalid request batches raise `ValueError`. Batch size and text size are bounded.

Ingestion supports chat, operator notes, tickets, logs, documents/PDF and integration text. PDF chunks retain page numbers; log records retain record boundaries; text chunks overlap and preserve exact offsets. Invalid/oversized input, empty PDF pages and chunk-limit overflow are rejected. The adapter does not provide authentication, indexing, authorization, audit or persistent integration-event deduplication. The integration owner must use the shared database contract and persist deduplication by authenticated source plus external event ID; do not create a second database implementation here.

## Team integration required

1. Install the generated artifact through a trusted deployment process; do not commit weights.
2. Keep the detector as evidence in the existing gateway and maintain independent access, DLP, approval and action authorization.
3. Implement a real review/quarantine workflow; scores alone do not safely dispose of content.
4. Human-review the 30 reserved examples and add independently authored source families, especially logs.
5. Re-run a newly frozen locked evaluation after any data, feature, model or threshold changes.
6. Add the actual gateway, persistent replay protection and audit implementation before making system-security claims.

## Initial cross-domain review (before final LR rerun)

The original experiment selected the industrial-only LR by industrial-validation metrics, then latency and model size. The saved development report shows that industrial-only and combined LR both scored 100% F1/recall with 0% FPR on the 120-example industrial validation set. Each of the six source groups had 20 examples and 100% recall for both candidates. Their validation latency was close: industrial LR median/p95 1.362/2.065 ms and 352,172 serialized bytes; combined LR 1.633/2.425 ms and 1,013,392 bytes. Latency and size are tie-breakers, not reliability evidence.

As a cross-domain check, the existing industrial-LR artifact was scored without refitting on the original public validation split, whose SHA-256 is `9669c4f184851466f20e55b66eb45c73c4f7c75e971b1dc8bf7d3e7d9dbf75bb`. At its already-selected 0.523907 threshold it scored n=108, accuracy 68.52%, precision 87.50%, recall 17.50%, F1 29.17%, FPR 1.47%, confusion matrix `[[67,1],[33,7]]`. This inference did not change the model or threshold.

At this point in the review, the combined-LR experiment had no saved public-validation metrics or serialized model. The section below records the final two-candidate rerun, which fills that development-evidence gap. Previously inspected locked-test results were not used for this rerun or selection.

### Revised selection criteria

Score both candidates on both original development-validation splits with one candidate-specific threshold selected using development scores only. Require FPR <= 5% on each domain and each adequately sampled source group, then rank eligible candidates by worst-group recall, macro recall, and macro F1. Use latency and model size only as tie-breakers. Treat worst-group recall below 80% as inadequate for promotion; this is a provisional review gate, not a measured security guarantee. If no candidate clears the gate, retain the best-ranked artifact as provisional only. Freeze the choice before evaluating a fresh, independent locked test; retain existing experiment and locked-test reports as historical/diagnostic evidence only.

## Final two-candidate development comparison

`ml/finalize_model_selection.py` reproduced only the two pre-specified LR configurations from their existing training data and settings: industrial-only (C=0.1, 50% feature selection) and combined (C=1.0, 50%). It loaded only train and validation splits, did not generate data, and did not read either previous test split. Thresholds were selected across the two validation domains to maximize worst-group recall subject to the 5% FPR constraint.

| Candidate | Threshold | Industrial validation P/R/F1/FPR | Public validation P/R/F1/FPR | Worst-group recall | Macro recall/F1 | Validation latency: median/p95 ms (industrial; public) | Model bytes |
|---|---:|---|---|---:|---|---|---:|
| Industrial word+char LR | 0.499787 | 100/100/100/0% | 84.21/40/54.24/4.41% | 40% | 91.43/93.46% | 1.153/1.435; 1.078/1.488 | 352,172 |
| Combined word+char LR | 0.640159 | 100/100/100/0% | 100/65/78.79/0% | 65% | 95/96.97% | 1.372/1.825; 1.375/1.916 | 1,013,392 |

Industrial validation recall was 100% in every source for both candidates (n=20/source). The worst group was public validation: 40% recall for industrial-only LR and 65% for combined LR (n=108 total). The combined candidate therefore wins the revised validation ranking, with 0% maximum group FPR, higher worst-group recall, higher macro recall/F1, and still low measured inference latency.

The selected runtime artifact is **combined word+char LR**, version `combined_wordchar_lr-industrial-v2-83d98e0a8164-C1-fs50-provisional`, with review/block thresholds `0.540467` / `0.640159`. Its worst-group recall of 65% does not meet the provisional 80% adequacy gate. It is saved and installed as a **provisional, not production-ready** model. The prior industrial-only artifact was preserved locally as `ml/artifacts/industrial_candidate_pre_final_selection.joblib`; the previous experiment report and test evidence were not overwritten. New validation-only results are in `ml/artifacts/phase3_final_selection_validation.json`.

The selected candidate still misses 14/40 public-validation attacks at the chosen threshold, despite perfect results on the small synthetic industrial validation sources. It requires independently authored cross-domain data and a fresh locked test before any production decision. This comparison selects a better development candidate, not a security guarantee.

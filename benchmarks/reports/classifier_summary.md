# Classifier benchmark evidence

| Dataset | Model | N | Accuracy | Precision | Recall | F1 | FPR | Median ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| public | tfidf_lr | 116 | 79.31% | 97.37% | 61.67% | 75.51% | 1.79% | 0.398 |
| public | deberta | 116 | 73.28% | 100.00% | 48.33% | 65.17% | 0.00% | 15.846 |
| industrial_toy | tfidf_lr | 192 | 81.25% | 80.00% | 83.33% | 81.63% | 20.83% | 0.339 |
| industrial_toy | deberta | 192 | 72.92% | 67.74% | 87.50% | 76.36% | 41.67% | 72.703 |

Targets: F1 > 90%, FPR < 5%.

Full-system security metrics: not evaluated.

## Limitations
- Synthetic template variants are correlated; results do not establish generalization.
- Possible pretrained public training-data overlap.
- Scores are not calibrated; thresholds were frozen on public validation.
- Classifier timings are not gateway timings. No system security outcomes inferred.

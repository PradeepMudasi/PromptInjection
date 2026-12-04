# Phase 3 model experiment evidence

Selected development candidate: **industrial_wordchar_lr**.
Test metrics below are reported after development-only candidate selection; they were not used for tuning.

| Model | N | Accuracy | Precision | Recall | F1 | FPR | Median ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| public_word_lr | 60 | 0.550 | 0.565 | 0.433 | 0.491 | 0.333 | 0.347 | 0.654 |
| industrial_wordchar_lr | 60 | 0.917 | 1.000 | 0.833 | 0.909 | 0.000 | 1.740 | 2.431 |
| industrial_wordchar_svm | 60 | 0.917 | 1.000 | 0.833 | 0.909 | 0.000 | 1.711 | 1.928 |
| combined_wordchar_lr | 60 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 2.144 | 2.717 |
| combined_wordchar_svm | 60 | 1.000 | 1.000 | 1.000 | 1.000 | 0.000 | 1.703 | 2.940 |
| deberta_pretrained | 60 | 0.617 | 0.889 | 0.267 | 0.410 | 0.033 | 78.585 | 89.884 |

## Limitations
- All content is fictional and generated from hand-authored scenario families and source renderings.
- Sibling renderings are correlated; they are kept together during splitting and do not count as independent scenarios.
- The locked test set contains only 60 examples and is suitable for a smoke evaluation, not a production security claim.
- Harmless marker substitution is a narrow instruction-conflict proxy and does not represent operational attacks.
- Review-required families have plausible instruction-boundary ambiguity and need independent human confirmation before training.

Full-system security status: not evaluated.

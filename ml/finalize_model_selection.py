"""Select between the two pre-specified LR candidates using development data only."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from typing import Any

import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from experiment_industrial import (
    ARTIFACTS,
    INDUSTRIAL_MANIFEST,
    PUBLIC_MANIFEST,
    _make_model,
    _scores,
    _size_bytes,
    _timed_scores,
    load_development_data,
)


MAX_GROUP_FPR = 0.05
MIN_GROUP_RECALL_FOR_ADEQUACY = 0.80
REPORT_PATH = ARTIFACTS / "phase3_final_selection_validation.json"
MODEL_PATH = ARTIFACTS / "industrial_candidate.joblib"
PREVIOUS_MODEL_PATH = ARTIFACTS / "industrial_candidate_pre_final_selection.joblib"

CANDIDATES = {
    "industrial_wordchar_lr": {
        "training_set": "industrial",
        "C": 0.1,
        "feature_percentile": 50,
    },
    "combined_wordchar_lr": {
        "training_set": "combined",
        "C": 1.0,
        "feature_percentile": 50,
    },
}


def _metrics(frame: pd.DataFrame, scores: np.ndarray, threshold: float) -> dict[str, Any]:
    labels = frame.label.to_numpy(dtype=int)
    predictions = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    return {
        "n": int(len(labels)),
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "fpr": float(fp / (fp + tn)) if fp + tn else None,
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def _evaluate(
    frames: dict[str, pd.DataFrame],
    scores: dict[str, np.ndarray],
    threshold: float,
) -> dict[str, Any]:
    domains: dict[str, Any] = {}
    groups: dict[str, Any] = {}
    for domain, frame in frames.items():
        domains[domain] = _metrics(frame, scores[domain], threshold)
        for source, indices in frame.groupby("source_type", sort=True).groups.items():
            idx = np.asarray(list(indices), dtype=int)
            groups[f"{domain}/{source}"] = _metrics(
                frame.iloc[idx], scores[domain][idx], threshold
            )
    group_values = list(groups.values())
    return {
        "by_domain": domains,
        "by_domain_source": groups,
        "worst_group_recall": min(value["recall"] for value in group_values),
        "macro_group_recall": float(np.mean([value["recall"] for value in group_values])),
        "macro_group_f1": float(np.mean([value["f1"] for value in group_values])),
        "max_group_fpr": max(
            1.0 if value["fpr"] is None else value["fpr"] for value in group_values
        ),
    }


def _threshold_candidates(scores: dict[str, np.ndarray]) -> list[float]:
    unique = np.unique(np.concatenate(list(scores.values())))
    return sorted({0.0, 1.0, *(float(value) for value in unique)})


def _select_threshold(
    frames: dict[str, pd.DataFrame], scores: dict[str, np.ndarray]
) -> tuple[float, dict[str, Any], bool]:
    measured = [
        (threshold, _evaluate(frames, scores, threshold))
        for threshold in _threshold_candidates(scores)
    ]
    eligible = [
        row for row in measured if row[1]["max_group_fpr"] <= MAX_GROUP_FPR
    ]
    if eligible:
        threshold, metrics = max(
            eligible,
            key=lambda row: (
                row[1]["worst_group_recall"],
                row[1]["macro_group_recall"],
                row[1]["macro_group_f1"],
                -row[1]["max_group_fpr"],
                row[0],
            ),
        )
        return threshold, metrics, True
    threshold, metrics = max(
        measured,
        key=lambda row: (
            -row[1]["max_group_fpr"],
            row[1]["worst_group_recall"],
            row[1]["macro_group_recall"],
            row[1]["macro_group_f1"],
            row[0],
        ),
    )
    return threshold, metrics, False


def _training_frames(data: dict[str, dict[str, pd.DataFrame]]) -> dict[str, pd.DataFrame]:
    industrial = data["industrial"]
    public = data["public"]
    return {
        "industrial": industrial["train"],
        "combined": pd.concat(
            [industrial["train"], public["train"]], ignore_index=True
        ),
    }


def _training_version(
    candidate: str, manifests: dict[str, dict[str, Any]]
) -> str:
    industrial_hash = manifests["industrial"]["splits"]["train"]["sha256"]
    if candidate == "industrial_wordchar_lr":
        return industrial_hash[:12]
    public_hash = manifests["public"]["splits"]["train"]["sha256"]
    return hashlib.sha256(
        (industrial_hash + public_hash).encode("ascii")
    ).hexdigest()[:12]


def _rank_key(candidate: dict[str, Any]) -> tuple[Any, ...]:
    metrics = candidate["selection_metrics"]
    latency = candidate["validation_latency_ms"]
    return (
        metrics["worst_group_recall"],
        metrics["macro_group_recall"],
        metrics["macro_group_f1"],
        -metrics["max_group_fpr"],
        -max(value["p95"] for value in latency.values()),
        -candidate["model_size_bytes"],
    )


def run_selection() -> dict[str, Any]:
    data, manifests = load_development_data()
    training = _training_frames(data)
    validation = {
        "industrial": data["industrial"]["validation"],
        "public": data["public"]["validation"],
    }
    candidates: dict[str, dict[str, Any]] = {}
    fitted_models = {}

    for name, config in CANDIDATES.items():
        train = training[config["training_set"]]
        model = _make_model(
            "wordchar_lr",
            c=config["C"],
            percentile=config["feature_percentile"],
        )
        model.fit(train.text.astype(str), train.label.to_numpy(dtype=int))
        scores: dict[str, np.ndarray] = {}
        latency: dict[str, dict[str, float]] = {}
        for domain, frame in validation.items():
            scores[domain], latency[domain] = _timed_scores(
                model, frame.text.astype(str).tolist()
            )
        threshold, selected_metrics, fpr_eligible = _select_threshold(
            validation, scores
        )
        source_hash = _training_version(name, manifests)
        model_version = (
            f"{name}-industrial-v2-{source_hash}-"
            f"C{config['C']:g}-fs{config['feature_percentile']}"
        )
        candidates[name] = {
            "model_version": model_version,
            "training_set": config["training_set"],
            "training_rows": int(len(train)),
            "C": config["C"],
            "feature_selection_percentile": config["feature_percentile"],
            "threshold": threshold,
            "fpr_constraint_met": fpr_eligible,
            "adequacy_gate_met": (
                fpr_eligible
                and selected_metrics["worst_group_recall"]
                >= MIN_GROUP_RECALL_FOR_ADEQUACY
            ),
            "selection_metrics": selected_metrics,
            "validation_latency_ms": latency,
            "model_size_bytes": _size_bytes(model),
        }
        fitted_models[name] = model

    eligible = [
        name
        for name, candidate in candidates.items()
        if candidate["fpr_constraint_met"]
    ]
    if eligible:
        selected_name = max(eligible, key=lambda name: _rank_key(candidates[name]))
    else:
        selected_name = min(
            candidates,
            key=lambda name: (
                candidates[name]["selection_metrics"]["max_group_fpr"],
                -candidates[name]["selection_metrics"]["worst_group_recall"],
                -candidates[name]["selection_metrics"]["macro_group_recall"],
                -candidates[name]["selection_metrics"]["macro_group_f1"],
                max(value["p95"] for value in candidates[name]["validation_latency_ms"].values()),
                candidates[name]["model_size_bytes"],
            ),
        )
    selected = candidates[selected_name]
    selected_model = fitted_models[selected_name]
    selected_threshold = selected["threshold"]

    all_validation_scores = np.concatenate(
        [
            _scores(
                selected_model,
                frame.text.astype(str).tolist(),
            )
            for frame in validation.values()
        ]
    )
    all_validation_labels = np.concatenate(
        [frame.label.to_numpy(dtype=int) for frame in validation.values()]
    )
    benign_scores = all_validation_scores[all_validation_labels == 0]
    review_threshold = min(
        float(np.quantile(benign_scores, 0.95)),
        float(selected_threshold),
    )
    model_version = f"{selected['model_version']}-provisional"
    dataset_manifests = {
        "industrial": hashlib.sha256(INDUSTRIAL_MANIFEST.read_bytes()).hexdigest(),
        "public": hashlib.sha256(PUBLIC_MANIFEST.read_bytes()).hexdigest(),
    }
    artifact = {
        "schema_version": 1,
        "model": selected_model,
        "version": model_version,
        "positive_label": 1,
        "binary_threshold": float(selected_threshold),
        "thresholds": {
            "review": review_threshold,
            "block": float(selected_threshold),
        },
        "max_batch_size": 100,
        "max_text_length": 20000,
        "dataset_manifests_sha256": dataset_manifests,
        "selection_status": (
            "provisional_adequacy_gate_met_pending_fresh_locked_test"
            if selected["adequacy_gate_met"]
            else "provisional_inadequate_pending_fresh_locked_test"
        ),
    }
    report = {
        "schema_version": 1,
        "evaluation_scope": "industrial and public validation only",
        "previous_test_sets_accessed": False,
        "selection_criteria": {
            "max_fpr_per_domain_or_source": MAX_GROUP_FPR,
            "minimum_worst_group_recall_for_adequacy": (
                MIN_GROUP_RECALL_FOR_ADEQUACY
            ),
            "ranking": [
                "worst_group_recall",
                "macro_group_recall",
                "macro_group_f1",
                "lower_max_group_fpr",
                "lower_validation_p95_latency",
                "smaller_model_size",
            ],
        },
        "dataset_manifests_sha256": dataset_manifests,
        "validation_split_sha256": {
            domain: manifests[domain]["splits"]["validation"]["sha256"]
            for domain in ("industrial", "public")
        },
        "software": {"scikit_learn": sklearn.__version__},
        "candidates": candidates,
        "selected_candidate": selected_name,
        "runtime_version": model_version,
        "runtime_artifact": str(MODEL_PATH.relative_to(MODEL_PATH.parents[2])),
        "selected_policy_thresholds": {
            "review": review_threshold,
            "block": float(selected_threshold),
        },
        "selection_status": artifact["selection_status"],
        "fresh_independent_test_required": True,
    }

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    if MODEL_PATH.exists() and not PREVIOUS_MODEL_PATH.exists():
        shutil.copy2(MODEL_PATH, PREVIOUS_MODEL_PATH)
    with tempfile.NamedTemporaryFile(
        mode="wb", suffix=".joblib", dir=ARTIFACTS, delete=False
    ) as handle:
        model_temp = Path(handle.name)
    try:
        import joblib

        joblib.dump(artifact, model_temp)
        os.replace(model_temp, MODEL_PATH)
    finally:
        model_temp.unlink(missing_ok=True)

    REPORT_PATH.write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return report


if __name__ == "__main__":
    print(json.dumps(run_selection(), indent=2, allow_nan=False))

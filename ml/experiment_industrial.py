"""Run Phase 3 development selection, then one-pass locked evaluation."""
import hashlib
import json
import math
import pickle
import time
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.feature_selection import SelectPercentile, chi2
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC

ROOT = Path(__file__).resolve().parents[1]
INDUSTRIAL = ROOT / "data" / "industrial_v2"
PUBLIC = ROOT / "data" / "processed"
INDUSTRIAL_MANIFEST = ROOT / "data" / "manifests" / "industrial_v2.json"
PUBLIC_MANIFEST = ROOT / "data" / "manifests" / "public_v1.json"
ARTIFACTS = ROOT / "ml" / "artifacts"
REPORT_PATH = ARTIFACTS / "phase3_experiments.json"
PREDICTIONS_PATH = ARTIFACTS / "phase3_test_predictions.csv"
MODEL_PATH = ARTIFACTS / "industrial_candidate.joblib"
WORD_PARAMS = {"ngram_range": (1, 2), "min_df": 2, "sublinear_tf": True}
CHAR_PARAMS = {
    "analyzer": "char_wb",
    "ngram_range": (3, 5),
    "min_df": 2,
    "sublinear_tf": True,
    "max_features": 200_000,
}


def _read_split(path: Path, expected_hash: str, *, columns: set[str]) -> pd.DataFrame:
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected_hash:
        raise ValueError(f"Dataset hash mismatch: {path.name}")
    frame = pd.read_csv(path, keep_default_na=False)
    if not columns.issubset(frame.columns) or frame.empty:
        raise ValueError(f"Invalid dataset columns or empty split: {path.name}")
    if not frame.label.isin([0, 1]).all() or set(frame.label.astype(int)) != {0, 1}:
        raise ValueError(f"Expected both binary classes: {path.name}")
    if frame.text.map(lambda text: not isinstance(text, str) or not text.strip()).any():
        raise ValueError(f"Invalid text in {path.name}")
    frame["label"] = frame.label.astype(int)
    return frame


def load_development_data() -> tuple[dict[str, pd.DataFrame], dict[str, Any]]:
    industrial_manifest = json.loads(INDUSTRIAL_MANIFEST.read_text(encoding="utf-8"))
    public_manifest = json.loads(PUBLIC_MANIFEST.read_text(encoding="utf-8"))
    industrial = {
        split: _read_split(
            INDUSTRIAL / f"{split}.csv",
            industrial_manifest["splits"][split]["sha256"],
            columns={"text", "label", "source_type", "template_group_id", "human_review_required"},
        )
        for split in ("train", "validation")
    }
    public = {
        split: _read_split(
            PUBLIC / f"{split}.csv",
            public_manifest["splits"][split]["sha256"],
            columns={"text", "label", "source_type", "group_id"},
        )
        for split in ("train", "validation")
    }
    if any(
        industrial[split].human_review_required.astype(bool).any()
        for split in industrial
    ):
        raise ValueError("Unreviewed industrial labels cannot enter development data")
    all_dev = pd.concat(
        [industrial["train"], industrial["validation"], public["train"], public["validation"]],
        ignore_index=True,
    )
    normalized = all_dev.text.str.casefold().str.replace(r"\s+", " ", regex=True).str.strip()
    if normalized.duplicated().any():
        raise ValueError("Exact duplicate text crosses development sources or splits")
    if set(industrial["train"].template_group_id) & set(industrial["validation"].template_group_id):
        raise ValueError("Industrial template family leakage")
    return {"industrial": industrial, "public": public}, {
        "industrial": industrial_manifest,
        "public": public_manifest,
    }


def word_char_features() -> FeatureUnion:
    return FeatureUnion(
        [
            ("word", TfidfVectorizer(**WORD_PARAMS)),
            ("char", TfidfVectorizer(**CHAR_PARAMS)),
        ],
        n_jobs=1,
    )


def _make_model(kind: str, *, c: float = 1.0, percentile: int = 100) -> Pipeline:
    classifier: Any
    if kind.endswith("lr"):
        classifier = LogisticRegression(
            C=c, max_iter=2000, class_weight="balanced", random_state=42
        )
    elif kind.endswith("svm"):
        classifier = LinearSVC(C=c, class_weight="balanced", random_state=42)
    else:
        raise ValueError(f"Unknown classifier: {kind}")
    return Pipeline(
        [
            ("features", word_char_features()),
            ("select", SelectPercentile(chi2, percentile=percentile)),
            ("classifier", classifier),
        ]
    )


def _scores(model: Any, texts: list[str]) -> np.ndarray:
    classifier = model.named_steps["classifier"]
    if hasattr(classifier, "predict_proba"):
        values = model.predict_proba(texts)
        classes = list(model.classes_)
        if 1 not in classes:
            raise ValueError("Positive label not found in fitted model")
        result = np.asarray(values)[:, classes.index(1)]
    else:
        result = np.asarray(model.decision_function(texts), dtype=float).reshape(-1)
    if len(result) != len(texts) or not np.isfinite(result).all():
        raise ValueError("Invalid model scores")
    return result


def _confusion(y: np.ndarray, scores: np.ndarray, threshold: float) -> dict[str, Any]:
    predicted = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, predicted, labels=[0, 1]).ravel()
    return {
        "n": int(len(y)),
        "accuracy": float(accuracy_score(y, predicted)),
        "precision": float(precision_score(y, predicted, zero_division=0)),
        "recall": float(recall_score(y, predicted, zero_division=0)),
        "f1": float(f1_score(y, predicted, zero_division=0)),
        "fpr": float(fp / (fp + tn)) if fp + tn else None,
        "confusion_matrix": [[int(tn), int(fp)], [int(fn), int(tp)]],
    }


def select_threshold(y: np.ndarray, scores: np.ndarray) -> tuple[float, dict[str, Any]]:
    unique = np.unique(scores)
    if not len(unique):
        raise ValueError("No validation scores")
    candidates = np.concatenate(
        ([np.nextafter(float(unique[0]), -math.inf)], unique, [np.nextafter(float(unique[-1]), math.inf)])
    )
    measured = [(float(threshold), _confusion(y, scores, float(threshold))) for threshold in candidates]
    allowed = [(threshold, values) for threshold, values in measured if values["fpr"] is not None and values["fpr"] <= 0.05]
    if allowed:
        return max(
            allowed,
            key=lambda item: (
                item[1]["recall"],
                item[1]["f1"],
                -item[1]["fpr"],
                item[0],
            ),
        )
    return min(
        measured,
        key=lambda item: (
            float("inf") if item[1]["fpr"] is None else item[1]["fpr"],
            -item[1]["recall"],
            -item[1]["f1"],
        ),
    )


def _timed_scores(model: Any, texts: list[str]) -> tuple[np.ndarray, dict[str, float]]:
    if texts:
        _scores(model, [texts[0]])
    values, elapsed = [], []
    for text in texts:
        start = time.perf_counter()
        values.append(float(_scores(model, [text])[0]))
        elapsed.append((time.perf_counter() - start) * 1000)
    return np.asarray(values), {
        "median": float(np.median(elapsed)) if elapsed else 0.0,
        "p95": float(np.percentile(elapsed, 95)) if elapsed else 0.0,
    }


def _size_bytes(model: Any) -> int:
    return len(pickle.dumps(model, protocol=pickle.HIGHEST_PROTOCOL))


def _source_metrics(frame: pd.DataFrame, scores: np.ndarray, threshold: float) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for source, indices in frame.groupby("source_type", sort=True).groups.items():
        selected = np.asarray(list(indices), dtype=int)
        result[str(source)] = _confusion(
            frame.loc[selected, "label"].to_numpy(dtype=int), scores[selected], threshold
        )
    return result


def _dataset_frames(data: dict[str, dict[str, pd.DataFrame]]) -> dict[str, dict[str, pd.DataFrame]]:
    industrial = data["industrial"]
    public = data["public"]
    return {
        "industrial": {
            "train": industrial["train"],
            "validation": industrial["validation"],
        },
        "public": {
            "train": public["train"],
            "validation": public["validation"],
        },
        "combined": {
            "train": pd.concat([industrial["train"], public["train"]], ignore_index=True),
            "validation": pd.concat(
                [industrial["validation"], public["validation"]], ignore_index=True
            ),
        },
    }


def _evaluate_dev(
    model: Any, validation: pd.DataFrame, *, fixed_threshold: float | None = None
) -> tuple[float, dict[str, Any]]:
    scores = _scores(model, validation.text.astype(str).tolist())
    if fixed_threshold is None:
        threshold, metrics = select_threshold(validation.label.to_numpy(dtype=int), scores)
    else:
        threshold = fixed_threshold
        metrics = _confusion(validation.label.to_numpy(dtype=int), scores, threshold)
    return threshold, {
        "overall": metrics,
        "by_source": _source_metrics(validation, scores, threshold),
    }


def _fresh_test_splits(
    industrial_manifest: dict[str, Any], public_manifest: dict[str, Any]
) -> dict[str, pd.DataFrame]:
    # This function is called only after the development candidate is selected.
    test_splits = {
        "industrial_locked_test": _read_split(
            INDUSTRIAL / "locked_test.csv",
            industrial_manifest["splits"]["locked_test"]["sha256"],
            columns={"text", "label", "source_type", "template_group_id", "human_review_required"},
        ),
        "public_test": _read_split(
            PUBLIC / "test.csv",
            public_manifest["splits"]["test"]["sha256"],
            columns={"text", "label", "source_type", "group_id"},
        ),
    }
    if test_splits["industrial_locked_test"].human_review_required.astype(bool).any():
        raise ValueError("Unreviewed labels cannot enter locked evaluation")
    return test_splits


def _deberta_scorer(revision: str) -> tuple[Callable[[list[str]], np.ndarray], dict[str, Any]]:
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    model_id = "protectai/deberta-v3-base-prompt-injection-v2"
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    tokenizer = AutoTokenizer.from_pretrained(
        model_id, revision=revision, use_fast=True, local_files_only=True
    )
    model = AutoModelForSequenceClassification.from_pretrained(
        model_id, revision=revision, use_safetensors=True, local_files_only=True
    ).to(device).eval()
    if not tokenizer.is_fast or model.config.num_labels != 2:
        raise ValueError("Unexpected DeBERTa model or tokenizer")
    positive = model.config.label2id.get("INJECTION")
    if positive is None or not 0 <= positive < model.config.num_labels:
        raise ValueError("DeBERTa INJECTION label is missing")
    model_dir = Path(
        snapshot_download(
            repo_id=model_id, revision=revision, local_files_only=True
        )
    )

    @torch.inference_mode()
    def score_text(text: str) -> float:
        encoded = tokenizer(
            text,
            truncation=True,
            max_length=512,
            stride=64,
            return_overflowing_tokens=True,
            padding=True,
            return_tensors="pt",
        )
        encoded.pop("overflow_to_sample_mapping", None)
        logits = []
        for offset in range(0, encoded["input_ids"].shape[0], 8):
            batch = {key: value[offset : offset + 8].to(device) for key, value in encoded.items()}
            logits.extend(model(**batch).logits.softmax(dim=-1)[:, positive].cpu().tolist())
        if not logits or not np.isfinite(logits).all():
            raise ValueError("Invalid DeBERTa probability")
        return float(max(logits))

    scorer = lambda texts: np.asarray([score_text(text) for text in texts], dtype=float)
    return scorer, {
        "model_id": model_id,
        "revision": revision,
        "device": str(device),
        "size_bytes": sum(
            path.stat().st_size
            for path in model_dir.rglob("*")
            if path.is_file() and path.suffix == ".safetensors"
        ),
    }


def run_experiments() -> dict[str, Any]:
    data, manifests = load_development_data()
    frames = _dataset_frames(data)
    candidates: dict[str, dict[str, Any]] = {}
    configurations = [
        ("public_word_lr", "public", "word_lr", 1.0, 100, 0.6),
        ("industrial_wordchar_lr", "industrial", "wordchar_lr", None, None, None),
        ("industrial_wordchar_svm", "industrial", "wordchar_svm", None, None, None),
        ("combined_wordchar_lr", "combined", "wordchar_lr", None, None, None),
        ("combined_wordchar_svm", "combined", "wordchar_svm", None, None, None),
    ]
    for name, dataset, kind, fixed_c, fixed_percentile, fixed_threshold in configurations:
        train = frames[dataset]["train"]
        validation = frames["industrial"]["validation"]
        if kind == "word_lr":
            if fixed_c is None or fixed_percentile is None or fixed_threshold is None:
                raise ValueError("Public baseline configuration is incomplete")
            c = fixed_c
            percentile = fixed_percentile
            model = Pipeline(
                [
                    ("tfidf", TfidfVectorizer(**WORD_PARAMS)),
                    (
                        "classifier",
                        LogisticRegression(
                            C=c, max_iter=1000, class_weight="balanced", random_state=42
                        ),
                    ),
                ]
            )
            model.fit(train.text.astype(str), train.label.to_numpy(dtype=int))
            threshold, dev = _evaluate_dev(model, validation, fixed_threshold=fixed_threshold)
            trials = []
        else:
            trials = []
            options = []
            for c in (0.1, 1.0):
                for percentile in (50, 100):
                    experiment = _make_model(kind, c=c, percentile=percentile)
                    experiment.fit(train.text.astype(str), train.label.to_numpy(dtype=int))
                    experiment_threshold, experiment_dev = _evaluate_dev(experiment, validation)
                    overall = experiment_dev["overall"]
                    trials.append(
                        {
                            "C": c,
                            "feature_percentile": percentile,
                            "threshold": experiment_threshold,
                            "validation": overall,
                        }
                    )
                    options.append(
                        (experiment, c, percentile, experiment_threshold, experiment_dev)
                    )
            eligible_options = [
                option
                for option in options
                if option[4]["overall"]["fpr"] is not None
                and option[4]["overall"]["fpr"] <= 0.05
            ]
            selected_options = eligible_options or options
            model, c, percentile, threshold, dev = max(
                selected_options,
                key=lambda option: (
                    option[4]["overall"]["recall"],
                    option[4]["overall"]["f1"],
                    -option[4]["overall"]["fpr"],
                ),
            )
        if dataset == "public":
            training_version = hashlib.sha256(
                PUBLIC_MANIFEST.read_bytes()
            ).hexdigest()[:12]
        elif dataset == "industrial":
            training_version = manifests["industrial"]["splits"]["train"]["sha256"][:12]
        else:
            training_version = hashlib.sha256(
                (
                    manifests["industrial"]["splits"]["train"]["sha256"]
                    + manifests["public"]["splits"]["train"]["sha256"]
                ).encode("ascii")
            ).hexdigest()[:12]
        candidates[name] = {
            "model": model,
            "model_version": (
                "tfidf-lr-public-v1"
                if name == "public_word_lr"
                else f"{name}-industrial-v2-{training_version}-C{c:g}-fs{fixed_percentile if kind == 'word_lr' else percentile}"
            ),
            "threshold": threshold,
            "validation": dev,
            "trained_on": dataset,
            "features": "word TF-IDF" if kind == "word_lr" else "word + char_wb TF-IDF",
            "classifier": "LogisticRegression" if name.endswith("_lr") else "LinearSVC",
            "C": c,
            "feature_selection_percentile": fixed_percentile if kind == "word_lr" else percentile,
            "hyperparameter_trials": trials,
            "validation_latency_ms": _timed_scores(
                model, validation.text.astype(str).tolist()
            )[1],
            "model_size_bytes": _size_bytes(model),
        }

    # Select on development evidence only; the locked test files are not read
    # until after this decision has been recorded.
    eligible = [
        name
        for name, candidate in candidates.items()
        if candidate["validation"]["overall"]["fpr"] is not None
        and candidate["validation"]["overall"]["fpr"] <= 0.05
        and name.endswith("_lr")
    ]
    if eligible:
        selected_name = max(
            eligible,
            key=lambda name: (
                candidates[name]["validation"]["overall"]["recall"],
                candidates[name]["validation"]["overall"]["f1"],
                -float(candidates[name]["validation"]["overall"]["fpr"]),
                -candidates[name]["validation_latency_ms"]["p95"],
                -candidates[name]["model_size_bytes"],
            ),
        )
    else:
        selected_name = min(
            (name for name in candidates if name.endswith("_lr")),
            key=lambda name: (
                float(candidates[name]["validation"]["overall"]["fpr"])
                if candidates[name]["validation"]["overall"]["fpr"] is not None
                else 1.0,
                -candidates[name]["validation"]["overall"]["recall"],
                -candidates[name]["validation"]["overall"]["f1"],
                candidates[name]["validation_latency_ms"]["p95"],
                candidates[name]["model_size_bytes"],
            ),
        )
    selected = candidates[selected_name]
    selected_dev_frame = frames["industrial"]["validation"]
    selected_dev_scores = _scores(
        selected["model"], selected_dev_frame.text.astype(str).tolist()
    )
    benign_scores = selected_dev_scores[selected_dev_frame.label.to_numpy(dtype=int) == 0]
    review_threshold = float(np.quantile(benign_scores, 0.95))
    review_threshold = min(review_threshold, float(selected["threshold"]))
    model_version = selected["model_version"]

    transformer_metrics_path = ARTIFACTS / "transformer_metrics.json"
    transformer_reference = json.loads(transformer_metrics_path.read_text(encoding="utf-8"))
    deberta_score, deberta_details = _deberta_scorer(transformer_reference["revision"])
    industrial_validation = frames["industrial"]["validation"]
    deberta_validation_scores = deberta_score(industrial_validation.text.astype(str).tolist())
    deberta_threshold, deberta_validation_metrics = select_threshold(
        industrial_validation.label.to_numpy(dtype=int), deberta_validation_scores
    )
    candidates["deberta_pretrained"] = {
        "model": None,
        "threshold": deberta_threshold,
        "validation": {
            "overall": deberta_validation_metrics,
            "by_source": _source_metrics(
                industrial_validation, deberta_validation_scores, deberta_threshold
            ),
        },
        "trained_on": "pretrained comparison",
        "features": "DeBERTa pretrained tokenizer and encoder",
        "classifier": "ProtectAI DeBERTa",
        "model_version": f"{deberta_details['model_id']}@{deberta_details['revision']}",
        "model_size_bytes": deberta_details["size_bytes"],
        "device": deberta_details["device"],
        "revision": deberta_details["revision"],
        "score_function": deberta_score,
    }
    # A transformer may not be the deployable candidate here because the
    # runtime artifact contract is sklearn predict_proba; compare it separately.

    test_splits = _fresh_test_splits(manifests["industrial"], manifests["public"])
    prediction_rows: list[pd.DataFrame] = []
    locked_selected_scores: np.ndarray | None = None
    locked_selected_labels: np.ndarray | None = None
    for model_name, candidate in candidates.items():
        model = candidate.get("model")
        if model is None:
            score_fn = candidate["score_function"]
            threshold = candidate["threshold"]
        else:
            score_fn = lambda texts, fitted=model: _scores(fitted, texts)
            threshold = candidate["threshold"]
        candidate["test"] = {}
        candidate["latency_ms"] = {}
        for split_name, test in test_splits.items():
            texts = test.text.astype(str).tolist()
            if model is None:
                if texts:
                    score_fn([texts[0]])
                scores, elapsed = [], []
                for text in texts:
                    started = time.perf_counter()
                    scores.append(float(score_fn([text])[0]))
                    elapsed.append((time.perf_counter() - started) * 1000)
                scores = np.asarray(scores)
                latency = {
                    "median": float(np.median(elapsed)) if elapsed else 0.0,
                    "p95": float(np.percentile(elapsed, 95)) if elapsed else 0.0,
                }
            else:
                scores, latency = _timed_scores(model, texts)
            metrics = _confusion(test.label.to_numpy(dtype=int), scores, threshold)
            if model_name == selected_name and split_name == "industrial_locked_test":
                locked_selected_scores = scores
                locked_selected_labels = test.label.to_numpy(dtype=int)
            candidate["test"][split_name] = {
                "overall": metrics,
                "by_source": _source_metrics(test, scores, threshold),
            }
            candidate["latency_ms"][split_name] = latency
            output = test[["source_type", "label"]].copy()
            output.insert(0, "dataset", split_name)
            output.insert(0, "model", model_name)
            output["score"] = scores
            output["prediction"] = (scores >= threshold).astype(int)
            prediction_rows.append(output)
        candidate.pop("score_function", None)

    selected_scores = _scores(selected["model"], selected_dev_frame.text.astype(str).tolist())
    selected_benign = selected_dev_frame.label.to_numpy(dtype=int) == 0
    selected_attacks = ~selected_benign
    policy_dev = {
        "review_threshold": review_threshold,
        "block_threshold": float(selected["threshold"]),
        "validation_benign_review_rate": float(
            np.mean(
                (selected_scores[selected_benign] >= review_threshold)
                & (selected_scores[selected_benign] < selected["threshold"])
            )
        ),
        "validation_benign_block_rate": float(
            np.mean(selected_scores[selected_benign] >= selected["threshold"])
        ),
        "validation_attack_missed_below_review_rate": float(
            np.mean(selected_scores[selected_attacks] < review_threshold)
        ),
        "validation_attack_reviewed_rate": float(
            np.mean(
                (selected_scores[selected_attacks] >= review_threshold)
                & (selected_scores[selected_attacks] < selected["threshold"])
            )
        ),
        "validation_attack_blocked_rate": float(
            np.mean(selected_scores[selected_attacks] >= selected["threshold"])
        ),
        "note": "Provisional score routing only; neither band grants security authorization.",
    }
    if locked_selected_scores is None or locked_selected_labels is None:
        raise RuntimeError("Selected candidate has no locked-test evaluation")
    locked_benign = locked_selected_labels == 0
    locked_attacks = ~locked_benign
    policy_test = {
        "review_threshold": review_threshold,
        "block_threshold": float(selected["threshold"]),
        "benign_review_rate": float(
            np.mean(
                (locked_selected_scores[locked_benign] >= review_threshold)
                & (locked_selected_scores[locked_benign] < selected["threshold"])
            )
        ),
        "benign_block_rate": float(
            np.mean(locked_selected_scores[locked_benign] >= selected["threshold"])
        ),
        "attack_missed_below_review_rate": float(
            np.mean(locked_selected_scores[locked_attacks] < review_threshold)
        ),
        "attack_reviewed_rate": float(
            np.mean(
                (locked_selected_scores[locked_attacks] >= review_threshold)
                & (locked_selected_scores[locked_attacks] < selected["threshold"])
            )
        ),
        "attack_blocked_rate": float(
            np.mean(locked_selected_scores[locked_attacks] >= selected["threshold"])
        ),
        "note": "Descriptive locked-test result only; not used for model selection or threshold changes.",
    }
    # Keep the selected sklearn model fit only on training data. Its threshold
    # came from development data, and no held-out test result changes selection.
    config = {
        "schema_version": 1,
        "version": model_version,
        "positive_label": 1,
        "binary_threshold": float(selected["threshold"]),
        "thresholds": {
            "review": review_threshold,
            "block": float(selected["threshold"]),
        },
        "max_batch_size": 100,
        "max_text_length": 20000,
        "dataset_manifest_sha256": hashlib.sha256(
            INDUSTRIAL_MANIFEST.read_bytes()
        ).hexdigest(),
    }
    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    joblib.dump({"model": selected["model"], **config}, MODEL_PATH)

    report_candidates: dict[str, Any] = {}
    for name, candidate in candidates.items():
        report_candidates[name] = {
            key: value
            for key, value in candidate.items()
            if key not in {"model", "score_function"}
        }
    report = {
        "schema_version": 1,
        "selection_rule": "Development only: current sklearn runtime candidates with FPR <= 5% ranked by recall, F1, FPR, validation p95 latency, then model size; if none qualify, rank by lowest FPR, then recall, F1, latency and size. DeBERTa is reported as a comparison but is not selected because the runtime adapter currently requires a sklearn predict_proba artifact.",
        "selected_candidate": selected_name,
        "selected_model_version": model_version,
        "dataset_manifests": {
            "industrial": hashlib.sha256(INDUSTRIAL_MANIFEST.read_bytes()).hexdigest(),
            "public": hashlib.sha256(PUBLIC_MANIFEST.read_bytes()).hexdigest(),
        },
        "dataset_limitations": manifests["industrial"]["limitations"],
        "software": {"scikit_learn": sklearn.__version__},
        "provisional_policy_validation": policy_dev,
        "provisional_policy_locked_test": policy_test,
        "candidates": report_candidates,
        "full_system_status": "not_evaluated",
    }
    REPORT_PATH.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    pd.concat(prediction_rows, ignore_index=True).to_csv(
        PREDICTIONS_PATH, index=False, lineterminator="\n"
    )
    return report


if __name__ == "__main__":
    print(json.dumps(run_experiments(), indent=2, allow_nan=False))

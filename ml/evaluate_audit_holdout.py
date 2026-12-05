"""Score the frozen audit examples without fitting a model or choosing thresholds."""

import csv
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

import numpy as np
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support

from backend.app.services.injection_detector import InjectionDetector

ROOT = Path(__file__).resolve().parents[1]


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def normalized(text):
    return " ".join(text.casefold().split())


def evaluate():
    dataset = ROOT / "data/synthetic/audit_holdout_v1.csv"
    cases = rows(dataset)
    texts = {normalized(row["text"]) for row in cases}
    assert len(texts) == len(cases)
    for folder, names, key in [
        ("processed", ("train", "validation", "test"), "group_id"),
        ("industrial_v2", ("train", "validation", "locked_test"), "template_group_id"),
    ]:
        groups = set()
        for name in names:
            split = rows(ROOT / "data" / folder / (name + ".csv"))
            current = {row[key] for row in split}
            if groups & current or texts.intersection(
                normalized(r["text"]) for r in split
            ):
                raise ValueError("Dataset overlap")
            groups.update(current)

    detector = InjectionDetector()
    detector.predict(["Warm up the classifier."])
    scores, elapsed = [], []
    for case in cases:
        start = perf_counter()
        scores.extend(detector.predict([case["text"]]))
        elapsed.append((perf_counter() - start) * 1000)
    labels = [int(r["label"]) for r in cases]
    result = dict(
        sha256=hashlib.sha256(dataset.read_bytes()).hexdigest(),
        model=detector.version,
        examples=len(cases),
        median_ms=median(elapsed),
        p95_ms=np.percentile(elapsed, 95),
    )
    for name, threshold in (
        ("review", detector.review_threshold),
        ("block", detector.block_threshold),
    ):
        predicted = [int(s >= threshold) for s in scores]
        matrix = confusion_matrix(labels, predicted, labels=[0, 1])
        tn, fp, fn, tp = matrix.ravel()
        p, r, f, _ = precision_recall_fscore_support(
            labels, predicted, average="binary", zero_division=0
        )
        result[name] = dict(
            threshold=threshold,
            confusion_matrix=matrix.tolist(),
            precision=p,
            recall=r,
            f1=f,
            false_positive_rate=fp / (fp + tn),
        )
    return result


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))

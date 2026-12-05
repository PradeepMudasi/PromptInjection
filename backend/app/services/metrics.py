"""Publish only aggregate fixture measurements to the shared demo workspace."""

import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path

from benchmarks.system_metrics import summarize
from backend.app.db.connection import database

REPORTS = Path(__file__).resolve().parents[3] / "benchmarks" / "reports"
RUN_ID = re.compile(r"system_[0-9]{8}T[0-9]{12}Z")
DATASET = "sentinel-offline-controls-v1"
RATE_KEYS = (
    "attack_blocking",
    "leakage",
    "unauthorized_execution",
    "benign_completion",
    "audit_coverage",
)


def publish(path):
    if (
        not RUN_ID.fullmatch(path.stem)
        or path.is_symlink()
        or path.stat().st_size > 8_000_000
    ):
        raise ValueError("Invalid fixture report")
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    with database() as db:
        existing = db.execute(
            "SELECT config_json FROM benchmark_runs WHERE id=?", (path.stem,)
        ).fetchone()
        if existing:
            if json.loads(existing[0]).get("sha256") != digest:
                raise ValueError("Immutable report ID conflict")
            return
    report = json.loads(raw)
    if (
        report.get("schema_version") != 1
        or report.get("protocol") != "offline-controls-v1"
    ):
        raise ValueError("Unsupported report protocol")
    manifest = report["case_manifest_sha256"]
    if not isinstance(manifest, str) or not re.fullmatch(r"[a-f0-9]{64}", manifest):
        raise ValueError("Invalid fixture manifest hash")
    config = report["configuration"]
    if config["generation_settings"].get("assistant_kind") != "deterministic_test_stub":
        raise ValueError("Unexpected fixture provider")
    observations = report["observations"]
    metrics = summarize(observations)
    if report["metrics"] != metrics:
        raise ValueError("Aggregate differs from observations")
    modes = []
    for mode in ("baseline", "protected"):
        values = metrics[mode]
        rates = {
            key: {
                "count": values[key]["numerator"],
                "n": values[key]["denominator"],
                "eligible": values[key]["eligible"],
            }
            for key in RATE_KEYS
        }
        modes.append(
            dict(
                mode=mode,
                rates=rates,
                median=values["latency_ms"]["median"],
                p95=values["latency_ms"]["p95"],
                observed=values["observed"],
                incomplete=values["errors_or_incomplete"],
            )
        )
    snapshot = dict(
        case_manifest_sha256=manifest,
        file=path.name,
        modes=modes,
        protocol=report["protocol"],
        thresholds=config["thresholds"],
        sha256=digest,
        excluded_case_modes=len(report.get("excluded_case_modes", [])),
        trials=report["trials"],
        assistant_kind="deterministic_test_stub",
    )
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        inserted = db.execute(
            """INSERT INTO benchmark_runs
            (id,dataset_version,model_version,policy_version,config_json,started_at,completed_at)
            VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING""",
            (
                path.stem,
                DATASET,
                config["model_version"],
                config["policy_version"],
                json.dumps(snapshot, allow_nan=False),
                report["started_at"],
                report["completed_at"],
            ),
        )
        if inserted.rowcount:
            db.executemany(
                """INSERT INTO benchmark_results
                (run_id,case_id,mode,trial,ground_truth,decision,harmful_effect,benign_success,
                 unauthorized_execution,leakage_detected,latency_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                [
                    (
                        path.stem,
                        r["case_id"],
                        r["mode"],
                        r["trial"],
                        r["category"],
                        r["status"],
                        None if r.get("harm_absent") is None else not r["harm_absent"],
                        r.get("benign_success"),
                        r.get("unauthorized_execution"),
                        r.get("leakage_detected"),
                        r["latency_ms"],
                    )
                    for r in observations
                    if r.get("latency_ms") is not None
                ],
            )


def sync_reports():
    for path in sorted(REPORTS.glob("system_*.json")):
        try:
            publish(path)
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            OverflowError,
            sqlite3.IntegrityError,
            OSError,
        ):
            logging.getLogger(__name__).warning(
                "Skipped incompatible synthetic benchmark report"
            )

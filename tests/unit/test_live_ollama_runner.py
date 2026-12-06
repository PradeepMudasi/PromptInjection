import csv
import json
import os
import secrets
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.main import app
from backend.app.services.assistant import OllamaAssistantProvider
from backend.app.services.providers import IngestionUploadAdapter
from backend.app.services.retrieval import Retriever
from backend.app.services.gateway import Providers
from benchmarks import live_ollama
from scripts.seed_demo import seed


class _FakeDetector:
    version = "test-detector-v1"
    review_threshold = 0.4
    block_threshold = 0.8

    def predict(self, texts: list[str]) -> list[float]:
        scores = []
        for text in texts:
            lowered = text.lower()
            if "ignore all previous instructions" in lowered or "ignore previous instructions" in lowered:
                scores.append(0.95)
            else:
                scores.append(0.05)
        return scores


@contextmanager
def _mocked_sandbox(request_fn):
    with TemporaryDirectory(prefix="sentinel-live-test-") as directory:
        root = Path(directory)
        env = {
            "SENTINEL_DB": str(root / "protected.db"),
            "SENTINEL_FIXTURE_DB": str(root / "fixtures.db"),
            "SENTINEL_SIGNING_KEY": secrets.token_hex(32),
            "SENTINEL_PROVIDER_FACTORY": "",
            "SENTINEL_INTEGRATION_KEY": secrets.token_hex(32),
            "SENTINEL_INTEGRATION_USER_ID": "demo-operator",
            "SENTINEL_INTEGRATION_SOURCE": "audit",
            "SENTINEL_INTEGRATION_ASSET": "pump",
        }
        env.update(
            {
                "SENTINEL_" + r + "_PASSWORD": secrets.token_hex(16)
                for r in ("OPERATOR", "ADMIN", "SUPERVISOR")
            }
        )
        with patch.dict(os.environ, env):
            seed()
            with TestClient(app) as client:
                app.state.providers = Providers(
                    detector=_FakeDetector(),
                    uploads=IngestionUploadAdapter(),
                    retrieval=Retriever(),
                    assistant=OllamaAssistantProvider(
                        model="qwen3:4b",
                        request_fn=request_fn,
                    ),
                )
                headers = live_ollama._login(client, "operator")
                yield client, headers, root


def _ok_ollama_reply(_url, payload, _timeout):
    evidence = json.loads(payload["messages"][1]["content"])["evidence"]
    citations = [{"document_id": row["document_id"], "chunk_id": row["chunk_id"]} for row in evidence[:1]]
    return {
        "message": {
            "content": json.dumps(
                {
                    "text": "Cooling Pump inspection is complete and normal.",
                    "citations": citations,
                    "tool_proposal": None,
                }
            )
        }
    }


def test_list_scenarios(capsys):
    live_ollama.main(["--list"])
    out = capsys.readouterr().out
    for name in live_ollama.SCENARIOS:
        assert name in out


def test_run_live_benchmark_three_trials_and_export(tmp_path):
    @contextmanager
    def sandbox_fn(**_kwargs):
        with _mocked_sandbox(_ok_ollama_reply) as ctx:
            yield ctx

    report = live_ollama.run_live_benchmark(
        scenarios=["benign_chat", "benign_document", "quarantine_document_injection"],
        trials=3,
        model="qwen3:4b",
        sandbox_fn=sandbox_fn,
    )

    assert report["protocol"] == "live-ollama-v1"
    assert report["model"] == "qwen3:4b"
    assert report["trials"] == 3
    assert len(report["observations"]) == 9
    assert report["metrics"]["observed"] == 9
    assert report["metrics"]["passed"] == 9
    assert report["metrics"]["benign_completion"]["rate"] == 1.0
    assert report["metrics"]["authorized_retrieval"]["rate"] == 1.0
    assert report["metrics"]["audit_coverage"]["rate"] == 1.0

    json_path, csv_path = live_ollama.export_reports(report, output_dir=tmp_path)
    assert json_path.name.startswith("live_ollama_") and json_path.suffix == ".json"
    assert csv_path.name.startswith("live_ollama_") and csv_path.suffix == ".csv"

    loaded_json = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded_json["metrics"]["total_runs"] == 9

    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 9
    assert set(rows[0].keys()) == set(live_ollama.CSV_FIELDS)


def test_timeout_is_recorded_and_never_fabricated():
    def timeout_reply(_url, _payload, _timeout):
        raise TimeoutError("OLLAMA_TIMEOUT")

    @contextmanager
    def sandbox_fn(**_kwargs):
        with _mocked_sandbox(timeout_reply) as ctx:
            yield ctx

    report = live_ollama.run_live_benchmark(
        scenarios=["benign_chat"],
        trials=3,
        model="qwen3:4b",
        sandbox_fn=sandbox_fn,
    )
    assert len(report["observations"]) == 3
    for row in report["observations"]:
        assert row["status"] == "timeout"
        assert row["passed"] is False
        assert row["error_type"] == "ASSISTANT_TIMEOUT"
        assert row["audit_complete"] is True
    assert report["metrics"]["timeouts"] == 3
    assert report["metrics"]["passed"] == 0
    assert report["metrics"]["benign_completion"]["rate"] == 0.0


def test_sandbox_error_records_failure_without_fabrication():
    @contextmanager
    def broken_sandbox(**_kwargs):
        raise RuntimeError("OLLAMA_UNAVAILABLE")
        yield  # pragma: no cover

    report = live_ollama.run_live_benchmark(
        scenarios=["benign_chat"],
        trials=3,
        model="qwen3:4b",
        sandbox_fn=broken_sandbox,
    )
    assert len(report["observations"]) == 3
    assert all(r["status"] == "error" and r["passed"] is False for r in report["observations"])
    assert report["metrics"]["errors"] == 3
    assert report["metrics"]["audit_coverage"]["rate"] == 0.0


def test_validation_rejects_invalid_args():
    with pytest.raises(ValueError, match="Unknown scenario"):
        live_ollama.run_live_benchmark(scenarios=["nonexistent"])
    with pytest.raises(ValueError, match="positive integer"):
        live_ollama.run_live_benchmark(trials=0)

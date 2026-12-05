"""Isolated browser-test API with real storage, classifier and controlled Ollama replies."""
import json
import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backend.app.main import app
from backend.app.services import assistant
from scripts.seed_demo import seed


def reply(url, payload, timeout):
    query = json.loads(payload["messages"][1]["content"])
    ref = query["evidence"][0]
    content = {"text": "Cooling pump inspection complete.",
               "citations": [{key: ref[key] for key in ("document_id", "chunk_id")}]}
    if "idle" in query["user_task"]:
        content["tool_proposal"] = {"name": "request_simulated_state_change",
                                    "arguments": {"asset_id": "pump", "state": "idle"}}
    return {"message": {"content": json.dumps(content)}}


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        for role in ("OPERATOR", "SUPERVISOR", "ADMIN"):
            os.environ["SENTINEL_" + role + "_PASSWORD"] = os.environ["SENTINEL_E2E_SECRET"]
        os.environ.update(SENTINEL_DB=str(Path(root)/"protected.db"),
                          SENTINEL_FIXTURE_DB=str(Path(root)/"fixtures.db"),
                          SENTINEL_SIGNING_KEY=secrets.token_hex(32),
                          SENTINEL_PROVIDER_FACTORY="backend.app.services.providers:build_providers")
        import backend.app.main as application
        application.check_ollama = lambda *_: (False, "offline test transport")
        assistant._post_json = reply
        seed()
        uvicorn.run(app, host="127.0.0.1", port=8417, log_level="warning")

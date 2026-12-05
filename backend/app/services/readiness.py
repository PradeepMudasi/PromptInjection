"""Read-only dependency probes for the local launcher and API."""
import json
import urllib.request
from typing import Callable


def check_ollama(
    base_url: str,
    model: str,
    *,
    fetch_fn: Callable[[str, float], dict] | None = None,
) -> tuple[bool, str]:
    """Verify local Ollama is reachable and the configured model is installed."""
    url = f"{base_url.rstrip('/')}/api/tags"

    def _default_fetch(target: str, timeout: float) -> dict:
        with urllib.request.urlopen(target, timeout=timeout) as resp:
            raw = resp.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024:
                raise ValueError("Invalid model listing")
            return json.loads(raw)

    getter = fetch_fn or _default_fetch
    try:
        payload = getter(url, 5.0)
    except (OSError, ValueError):
        return False, f"Ollama unreachable at {base_url} (start with: ollama serve)"

    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        return False, f"Invalid Ollama model listing from {base_url}"
    names = [item.get("name") for item in payload["models"] if isinstance(item, dict)]
    if model in names or f"{model}:latest" in names:
        return True, f"Ollama ready ({model} at {base_url})"
    return False, f"Ollama model '{model}' not found (pull with: ollama pull {model})"

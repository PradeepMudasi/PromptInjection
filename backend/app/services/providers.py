"""Runtime provider factory for SentinelAI gateway."""
from __future__ import annotations

import json

from backend.app.services import ingestion
from backend.app.services.assistant import OllamaAssistantProvider
from backend.app.services.gateway import Part, Providers
from backend.app.services.injection_detector import InjectionDetector
from backend.app.services.retrieval import Retriever


class IngestionUploadAdapter:
    """Adapts Phase 3 ingestion functions to the gateway UploadAdapter protocol."""

    def extract(self, data: bytes, media_type: str) -> list[Part]:
        if media_type == "application/pdf":
            chunks = ingestion.pdf_chunks(data, "upload")
        elif media_type == "text/plain":
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise ValueError("INVALID_UTF8_TEXT") from exc
            chunks = ingestion.text_chunks(text, "document", "upload")
        elif media_type == "application/json":
            try:
                payload = json.loads(data.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError("INVALID_JSON_UPLOAD") from exc
            if isinstance(payload, list):
                chunks = ingestion.log_chunks(payload, "upload")
            elif isinstance(payload, dict):
                chunks = ingestion.log_chunks([payload], "upload")
            else:
                raise ValueError("UNSUPPORTED_JSON_SHAPE")
        else:
            raise ValueError(f"UNSUPPORTED_MEDIA_TYPE: {media_type}")
        return [Part(text=chunk.text, page_number=chunk.page_number) for chunk in chunks]


def build_providers() -> Providers:
    """Create the default local providers for SentinelAI."""
    return Providers(
        detector=InjectionDetector(),
        uploads=IngestionUploadAdapter(),
        retrieval=Retriever(),
        assistant=OllamaAssistantProvider(),
    )

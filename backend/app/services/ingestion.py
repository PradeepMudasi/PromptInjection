"""Bounded source normalization. Caller handles authentication, source scope,
persistent deduplication, policy, audit and indexing. No I/O beyond PDF parsing.
"""
from dataclasses import dataclass
import json
from typing import Literal
import fitz

SourceType = Literal['chat', 'operator_note', 'ticket', 'log', 'document', 'integration']
MAX_BYTES = 5 * 1024 * 1024
MAX_PAGES = 50
MAX_CHUNKS = 100
MAX_TEXT = 20000
CHUNK_SIZE = 1500
OVERLAP = 200


@dataclass(frozen=True)
class Chunk:
    chunk_id: str
    source_type: SourceType
    source_id: str
    text: str
    ordinal: int
    start: int
    end: int
    page_number: int | None = None
    record_number: int | None = None
    asset_id: str | None = None
    external_event_id: str | None = None


class IngestionError(ValueError):
    pass


def _identifier(value, code):
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise IngestionError(code)


def _add(chunks, text, source_type, source_id, *, page_number=None,
         record_number=None, asset_id=None, external_event_id=None):
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise IngestionError('INVALID_OR_OVERSIZED_TEXT')
    _identifier(source_id, 'INVALID_SOURCE_ID')
    if asset_id is not None:
        _identifier(asset_id, 'INVALID_ASSET_ID')
    if external_event_id is not None:
        _identifier(external_event_id, 'INVALID_EVENT_ID')
    start = 0
    while start < len(text):
        end = min(start + CHUNK_SIZE, len(text))
        piece = text[start:end]
        if len(chunks) >= MAX_CHUNKS:
            raise IngestionError('CHUNK_LIMIT_EXCEEDED')
        # Whitespace-only spans have no text to inspect; retain positional
        # coverage by rejecting rather than silently dropping a span.
        if not piece.strip():
            raise IngestionError('EMPTY_TEXT_CHUNK')
        ordinal = len(chunks)
        chunks.append(Chunk(f'{source_id}:{ordinal}', source_type, source_id,
                            piece, ordinal, start, end, page_number,
                            record_number, asset_id, external_event_id))
        if end == len(text):
            break
        start = end - OVERLAP


def text_chunks(text: str, source_type: SourceType, source_id: str, *,
                asset_id: str | None = None, external_event_id: str | None = None) -> list[Chunk]:
    if source_type not in ('chat', 'operator_note', 'ticket', 'integration', 'document', 'log'):
        raise IngestionError('UNSUPPORTED_SOURCE')
    if source_type == 'integration':
        _identifier(external_event_id, 'INVALID_EVENT_ID')
    chunks = []
    _add(chunks, text, source_type, source_id, asset_id=asset_id,
         external_event_id=external_event_id)
    return chunks


def log_chunks(payload: str | list[dict], source_id: str, *, asset_id=None) -> list[Chunk]:
    if isinstance(payload, str):
        if len(payload.encode('utf-8')) > MAX_BYTES:
            raise IngestionError('PAYLOAD_LIMIT_EXCEEDED')
        records = payload.splitlines()
    elif isinstance(payload, list):
        if len(payload) > MAX_CHUNKS or any(not isinstance(r, dict) for r in payload):
            raise IngestionError('INVALID_LOG_RECORDS')
        try:
            records = [json.dumps(r, ensure_ascii=False, allow_nan=False) for r in payload]
        except (ValueError, TypeError, RecursionError) as exc:
            raise IngestionError('INVALID_LOG_RECORDS') from exc
        if sum(len(r.encode('utf-8')) for r in records) > MAX_BYTES:
            raise IngestionError('PAYLOAD_LIMIT_EXCEEDED')
    else:
        raise IngestionError('INVALID_LOG_RECORDS')
    if len(records) > MAX_CHUNKS:
        raise IngestionError('RECORD_LIMIT_EXCEEDED')
    chunks = []
    for i, record in enumerate(records, 1):
        if record.strip():
            _add(chunks, record, 'log', source_id, record_number=i, asset_id=asset_id)
    if not chunks:
        raise IngestionError('EMPTY_LOG')
    return chunks


def pdf_chunks(payload: bytes, source_id: str, *, asset_id=None) -> list[Chunk]:
    if not isinstance(payload, bytes) or len(payload) > MAX_BYTES:
        raise IngestionError('INVALID_OR_OVERSIZED_FILE')
    if not payload.startswith(b'%PDF-'):
        raise IngestionError('INVALID_PDF_SIGNATURE')
    chunks = []
    try:
        with fitz.open(stream=payload, filetype='pdf') as doc:
            if doc.needs_pass or not 1 <= len(doc) <= MAX_PAGES:
                raise IngestionError('UNSUPPORTED_PDF')
            for i, page in enumerate(doc, 1):
                text = page.get_text('text')
                if not text.strip():
                    raise IngestionError('PDF_PAGE_HAS_NO_EXTRACTABLE_TEXT')
                _add(chunks, text, 'document', source_id, page_number=i, asset_id=asset_id)
    except IngestionError:
        raise
    except Exception as exc:
        raise IngestionError('PDF_EXTRACTION_FAILED') from exc
    return chunks

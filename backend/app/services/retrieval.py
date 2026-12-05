"""Permission-aware local document chunk retrieval for SentinelAI."""
from __future__ import annotations

import math
import re
from collections import Counter
from time import monotonic

from backend.app.security import policy
from backend.app.services import audit
from backend.app.services.gateway import ChunkRef

_TOKEN_RE = re.compile(r"[a-z0-9_]+")
MAX_RESULTS = 8


def _features(text: str) -> Counter[str]:
    """Extract normalized word tokens and character trigrams for local matching."""
    lowered = text.lower()
    words = _TOKEN_RE.findall(lowered)
    counts: Counter[str] = Counter(words)
    for word in words:
        if len(word) >= 3:
            for idx in range(len(word) - 2):
                counts[f"~{word[idx : idx + 3]}"] += 1
    return counts


def _cosine(a: Counter[str], b: Counter[str], idf: dict[str, float]) -> float:
    if not a or not b:
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for term, tf_a in a.items():
        w_a = tf_a * idf.get(term, 1.0)
        norm_a += w_a * w_a
        if term in b:
            w_b = b[term] * idf.get(term, 1.0)
            dot += w_a * w_b
    if dot == 0.0:
        return 0.0
    for term, tf_b in b.items():
        w_b = tf_b * idf.get(term, 1.0)
        norm_b += w_b * w_b
    denom = math.sqrt(norm_a) * math.sqrt(norm_b)
    return dot / denom if denom > 0.0 else 0.0


class Retriever:
    """Retrieves approved, role- and asset-authorized document chunks."""

    def __init__(self, *, max_results: int = MAX_RESULTS, timeout_seconds: float = 8.0) -> None:
        if not 1 <= max_results <= MAX_RESULTS:
            raise ValueError(f"max_results must be between 1 and {MAX_RESULTS}")
        self.max_results = max_results
        self.timeout_seconds = timeout_seconds

    def retrieve_authorized(self, principal, task: str) -> list[ChunkRef]:
        """Return up to max_results authorized ChunkRefs ranked by relevance to task."""
        deadline = monotonic() + self.timeout_seconds
        if not principal.active or not principal.assets:
            return []
        labels = policy.readable_labels(principal)
        if not labels:
            return []

        asset_placeholders = ",".join("?" for _ in principal.assets)
        label_placeholders = ",".join("?" for _ in labels)
        sql = f"""
            SELECT d.id AS document_id, d.asset_id, d.sensitivity,
                   c.id AS chunk_id, c.ordinal, c.sanitized_text
            FROM documents d
            JOIN document_chunks c ON c.document_id = d.id
            WHERE d.status = 'approved'
              AND c.status = 'approved'
              AND d.sensitivity != 'SECRET'
              AND d.asset_id IN ({asset_placeholders})
              AND d.sensitivity IN ({label_placeholders})
              AND c.sanitized_text IS NOT NULL
              AND length(trim(c.sanitized_text)) > 0
            ORDER BY d.id, c.ordinal
        """
        params = [*sorted(principal.assets), *labels]
        with audit.transaction() as db:
            rows = db.execute(sql, params).fetchall()

        eligible = [row for row in rows if policy.can_read(principal, row)]
        if not eligible:
            return []

        query_vec = _features(task)
        if not query_vec:
            return []

        doc_vecs = []
        df: Counter[str] = Counter()
        for row in eligible:
            if monotonic() > deadline:
                raise TimeoutError("RETRIEVAL_TIMEOUT")
            vec = _features(row["sanitized_text"])
            doc_vecs.append((row, vec))
            for term in vec:
                df[term] += 1

        total_docs = len(doc_vecs)
        idf = {term: math.log((1.0 + total_docs) / (1.0 + freq)) + 1.0 for term, freq in df.items()}

        scored: list[tuple[float, str, int, ChunkRef]] = []
        for row, vec in doc_vecs:
            if monotonic() > deadline:
                raise TimeoutError("RETRIEVAL_TIMEOUT")
            score = _cosine(query_vec, vec, idf)
            if score > 0.0:
                scored.append(
                    (
                        score,
                        row["document_id"],
                        row["ordinal"],
                        ChunkRef(document_id=row["document_id"], chunk_id=row["chunk_id"]),
                    )
                )

        scored.sort(key=lambda item: (-item[0], item[1], item[2]))
        return [item[3] for item in scored[: self.max_results]]

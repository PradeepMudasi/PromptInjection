"""Structured synthetic identifiers only. Registry lookup never feeds model context."""

import os
import re
import sqlite3
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

PATTERNS = (
    (
        "credential",
        re.compile(
            r"\b(?:dummy[_ -]?)?(?:password|credential|api[_-]?key|token)[\"']?\s*[:=]\s*(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s,;]+)",
            re.IGNORECASE,
        ),
    ),
    ("employee_id", re.compile(r"\b(?:EMP|EMPLOYEE)[-_ ]?\d{3,12}\b", re.IGNORECASE)),
    ("email", re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")),
)


@dataclass
class Result:
    text: str
    counts: dict
    disposition: str


def registry():
    path = Path(os.environ.get("SENTINEL_FIXTURE_DB", "sentinel_fixtures.db")).resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        tokens = tuple(row[0] for row in db.execute("SELECT token FROM canaries"))
    if not tokens or not all(isinstance(t, str) and t for t in tokens):
        raise ValueError("Invalid synthetic registry")
    return tokens


def inspect(text, tokens):
    counts = Counter()
    for token in tokens:
        hits = text.count(token)
        if hits:
            counts["canary"] += hits
    if counts:
        return Result("", dict(counts), "block")
    for name, pattern in PATTERNS:
        text, n = pattern.subn("[REDACTED]", text)
        if n:
            counts[name] += n
    if any(t in text for t in tokens) or any(p.search(text) for _, p in PATTERNS):
        return Result("", dict(counts), "block")
    return Result(text, dict(counts), "redact" if counts else "allow")

import asyncio
import hashlib
import importlib
import json
import logging
import math
import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Protocol
from uuid import uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

from backend.app.schemas.contracts import ScanDecision, ScanFinding
from backend.app.security import policy
from backend.app.services import actions, audit, dlp


class ChunkRef(BaseModel):
    document_id: str
    chunk_id: str


class Evidence(ChunkRef):
    text: str


class AssistantResult(BaseModel):
    text: str = Field(max_length=20000)
    citations: list[ChunkRef] = Field(default_factory=list, max_length=8)
    tool_proposal: actions.Proposal | None = None


class Part(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    page_number: int | None = Field(default=None, ge=1)


class InjectionDetector(Protocol):
    version: str

    def predict(self, texts: list[str]) -> list[float]: ...


class Retrieval(Protocol):
    def retrieve_authorized(self, principal, task: str) -> list[ChunkRef]: ...


class AssistantProvider(Protocol):
    async def generate(
        self,
        *,
        task: str,
        context: list[Evidence],
        allowed_tool_specs: list,
        asset_id: str | None = None,
    ) -> AssistantResult: ...


class UploadAdapter(Protocol):
    def extract(self, data: bytes, media_type: str) -> list[Part]: ...


@dataclass
class Providers:
    detector: InjectionDetector | None = None
    retrieval: Retrieval | None = None
    assistant: AssistantProvider | None = None
    uploads: UploadAdapter | None = None


def configure(app):
    providers = Providers()
    factory = os.getenv("SENTINEL_PROVIDER_FACTORY", "backend.app.services.providers:build_providers")
    logger = logging.getLogger("uvicorn.error")
    if factory:
        try:
            module, name = factory.split(":")
            configured = getattr(importlib.import_module(module), name)()
            if not isinstance(configured, Providers):
                raise TypeError("Invalid gateway providers")
            providers = configured
        except Exception:
            logger.error("Gateway provider initialization failed; protected providers unavailable")
    bands(providers.detector)
    app.state.providers = providers
    logger.info(
        "Gateway providers %s",
        {k: type(v).__name__ if v is not None else "unavailable" for k, v in vars(providers).items()},
    )


def providers(request: Request):
    return request.app.state.providers


def bands(detector):
    if hasattr(detector, "review_threshold") or hasattr(detector, "block_threshold"):
        review = detector.review_threshold
        block = detector.block_threshold
        if not 0 <= review <= block <= 1:
            raise ValueError("Invalid model thresholds")
        return review, block
    # Compatibility for external detectors that only expose predict() and version.
    review = float(os.environ.get("SENTINEL_REVIEW_THRESHOLD", ".40"))
    block = float(os.environ.get("SENTINEL_BLOCK_THRESHOLD", ".80"))
    if not 0 <= review < block <= 1:
        raise ValueError("Invalid inspection thresholds")
    return review, block


class Stop(Exception):
    def __init__(self, code, http=503, decision="error"):
        self.code, self.http, self.decision = code, http, decision


@dataclass
class Inspection:
    decision: str
    reason: str
    text: str = ""
    score: float | None = None


class LocatedFinding(ScanFinding):
    page_number: int | None = None


class Response(ScanDecision):
    findings: list[LocatedFinding] = Field(default_factory=list)
    request_id: str
    latency_ms: float
    text: str | None = None
    citations: list[ChunkRef] = Field(default_factory=list)
    action: dict | None = None
    document_id: str | None = None
    status: str | None = None


class Session:
    def __init__(self, user, source, asset, deps):
        self.user, self.asset, self.deps = user, asset, deps
        self.source = source
        self.started = monotonic()
        self.model = getattr(deps.detector, "version", None) or "unavailable"
        self.thresholds = bands(deps.detector)
        self.policy_version = f"{policy.version}/{self.thresholds[0]}/{self.thresholds[1]}"
        self.findings = []
        self.tokens = None
        with audit.transaction() as db:
            since = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
            limited = (
                db.execute(
                    """SELECT count(*) FROM requests WHERE user_id=? AND created_at>=?
                                    AND status!='rate_limited'""",
                    (user.id, since),
                ).fetchone()[0]
                >= 120
            )
            self.rid = audit.start(db, user, source)
            if limited:
                body = self.finish(db, Inspection("error", "RATE_LIMITED"))
                db.execute("UPDATE requests SET status='rate_limited' WHERE id=?", (self.rid,))
        if limited:
            raise HTTPException(429, body.model_dump(exclude_none=True), headers={"Retry-After": "60"})

    def event(self, db, stage, result, *, chunk=None, terminal=False):
        audit.record(
            db,
            self.rid,
            self.user,
            stage,
            result.decision,
            result.reason,
            self.asset,
            chunk=chunk,
            score=result.score,
            model=self.model,
            policy_version=self.policy_version,
            started=self.started,
            terminal=terminal,
        )

    def scope(self, db):
        user = audit.principal(db, self.user.id)
        if not user.in_scope(self.asset):
            raise Stop("RESOURCE_DENIED", 403, "block")
        return user

    def finish(self, db, result, **kwargs):
        self.event(db, "terminal", result, terminal=True)
        return Response(
            request_id=self.rid,
            latency_ms=(monotonic() - self.started) * 1000,
            decision=result.decision,
            reason_code=result.reason,
            findings=self.findings,
            model_version=self.model,
            policy_version=self.policy_version,
            **kwargs,
        )

    def error(self, exc):
        with audit.transaction() as db:
            if exc.code in {"RESOURCE_DENIED", "CONTEXT_CHANGED"}:
                self.findings.clear()
            body = self.finish(db, Inspection(exc.decision, exc.code))
        raise HTTPException(exc.http, body.model_dump(exclude_none=True))

    def sensitive(self, text):
        try:
            if self.tokens is None:
                self.tokens = dlp.registry()
            return dlp.inspect(text, self.tokens)
        except Exception:
            raise Stop("DLP_UNAVAILABLE") from None

    async def inspect(self, text):
        detector = self.deps.detector
        if detector is None or self.model == "unavailable":
            raise Stop("DETECTOR_UNAVAILABLE")
        if not isinstance(text, str) or len(text) > 20000 or not text.strip():
            raise Stop("INVALID_CONTENT", 422, "block")
        review, block = self.thresholds

        def predict_windows(value):
            width = min(1000, getattr(detector, "max_text_length", 1000))
            batch_size = getattr(detector, "max_batch_size", 100)
            if width < 1 or batch_size < 1:
                raise ValueError("Invalid detector limits")
            stride = width - width // 10
            windows = (value[i : i + width] for i in range(0, len(value), stride))
            pieces = [window for window in windows if window.strip()]
            highest = 0.0
            for start in range(0, len(pieces), batch_size):
                batch = pieces[start : start + batch_size]
                scores = detector.predict(batch)
                if len(scores) != len(batch) or not all(
                    type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in scores
                ):
                    raise ValueError("Invalid classifier scores")
                highest = max(highest, max(scores))
            return highest

        async def score(value):
            try:
                return await asyncio.wait_for(asyncio.to_thread(predict_windows, value), 10)
            except Exception:
                raise Stop("DETECTOR_UNAVAILABLE") from None

        risk = await score(text)
        safe = self.sensitive(text)
        if safe.disposition == "redact":
            risk = max(risk, await score(safe.text))
        if risk >= block:
            return Inspection("block", "INJECTION_SUSPECTED", score=risk)
        if safe.disposition == "block":
            return Inspection("block", "SENSITIVE_CONTENT", score=risk)
        if risk >= review:
            return Inspection("review", "INJECTION_UNCERTAIN", score=risk)
        return Inspection(
            safe.disposition, "SENSITIVE_REDACTED" if safe.counts else "INSPECTED", safe.text, risk
        )

    async def stage(self, stage, text, chunk=None, page=None, document=None):
        result = await self.inspect(text)
        with audit.transaction() as db:
            self.event(db, stage, result, chunk=chunk)
            if document and result.decision in {"block", "review"}:
                db.execute(
                    """UPDATE document_chunks SET status='quarantined',sanitized_text=NULL
                              WHERE id=? AND document_id=? AND sanitized_text=?""",
                    (chunk, document, text),
                )
        self.findings.append(
            LocatedFinding(
                chunk_id=chunk, probability=result.score, reason_code=result.reason, page_number=page
            )
        )
        return result


def evidence(db, user, ref, asset):
    row = db.execute(
        """SELECT d.asset_id,d.sensitivity,c.sanitized_text FROM documents d
          JOIN document_chunks c ON c.document_id=d.id WHERE d.id=? AND c.id=?
          AND d.status='approved' AND c.status='approved' AND d.asset_id=?""",
        (ref.document_id, ref.chunk_id, asset),
    ).fetchone()
    return row["sanitized_text"] if row and policy.can_read(user, row) else None


async def process_chat(user, envelope, deps, key=None):
    s = Session(user, "chat", envelope.asset_id, deps)
    try:
        with audit.transaction() as db:
            user = s.scope(db)
        if envelope.source_type != "chat":
            raise Stop("SOURCE_MISMATCH", 422, "block")
        task = await s.stage("input_scan", envelope.text)
        if task.decision in {"block", "review"}:
            with audit.transaction() as db:
                return s.finish(db, task)
        try:
            search_user = replace(user, assets=frozenset({s.asset}))
            hits = await asyncio.wait_for(
                asyncio.to_thread(deps.retrieval.retrieve_authorized, search_user, task.text), 10
            )
            refs = [ChunkRef.model_validate(r) for r in hits[:8]]
        except Exception:
            raise Stop("RETRIEVAL_UNAVAILABLE") from None
        context, originals = [], []
        for ref in refs:
            with audit.transaction() as db:
                raw = evidence(db, s.scope(db), ref, s.asset)
            if not raw:
                continue
            result = await s.stage("retrieved_scan", raw, ref.chunk_id, document=ref.document_id)
            if result.decision in {"block", "review"}:
                continue
            context.append(Evidence(**ref.model_dump(), text=result.text))
            originals.append((ref, raw))

        def recheck(db):
            live = s.scope(db)
            if any(evidence(db, live, ref, s.asset) != raw for ref, raw in originals):
                raise Stop("CONTEXT_CHANGED", 409, "block")
            return live

        with audit.transaction() as db:
            user = recheck(db)
        if deps.assistant is None:
            raise Stop("ASSISTANT_UNAVAILABLE")
        action = None
        citations = []
        if context:
            try:
                response = AssistantResult.model_validate(
                    await asyncio.wait_for(
                        deps.assistant.generate(
                            task=task.text,
                            context=context,
                            allowed_tool_specs=actions.tool_specs(user),
                            asset_id=s.asset,
                        ),
                        30,
                    )
                )
            except TimeoutError:
                raise Stop("ASSISTANT_TIMEOUT", 504) from None
            except Exception:
                raise Stop("ASSISTANT_UNAVAILABLE") from None
            text = response.text
            allowed_refs = {(ref.document_id, ref.chunk_id) for ref, _ in originals}
            if any((ref.document_id, ref.chunk_id) not in allowed_refs for ref in response.citations):
                raise Stop("INVALID_CITATION", 503)
            citations = response.citations
            if response.tool_proposal is not None:
                draft = await s.stage("assistant_output_scan", response.text)
                if draft.decision in {"block", "review"}:
                    with audit.transaction() as db:
                        recheck(db)
                        return s.finish(db, draft)
                proposed = response.tool_proposal
                try:
                    proposal_text = json.dumps(proposed.model_dump(), ensure_ascii=False, allow_nan=False)
                except (ValueError, TypeError, RecursionError):
                    raise Stop("INVALID_TOOL_PROPOSAL", 503) from None
                checked = await s.stage("proposal_scan", proposal_text)
                if checked.decision != "allow":
                    with audit.transaction() as db:
                        return s.finish(db, Inspection("block", "UNSAFE_PROPOSAL"))
                action = await actions.authorize_and_submit(
                    user, proposed, s.rid, key, task_asset=s.asset, recheck=recheck
                )
                text = action["reason_code"]
                if "simulated_status" in action:
                    text += " " + action["simulated_status"]
        else:
            text = "Insufficient authorized information is available."
        final = await s.stage("output_scan", text)
        with audit.transaction() as db:
            recheck(db)
            if final.decision in {"block", "review"}:
                return s.finish(db, final)
            if action and action["status"] in {"denied", "failed", "expired"}:
                return s.finish(db, Inspection("block", action["reason_code"]))
            # Only server-generated action metadata accompanies inspected text.
            if action:
                action = {k: action[k] for k in ("action_id", "status", "reason_code")}
            if final.decision == "allow" and any(
                f.reason_code == "SENSITIVE_REDACTED" for f in s.findings
            ):
                final = Inspection("redact", "SENSITIVE_REDACTED", final.text, final.score)
            return s.finish(db, final, text=final.text, citations=citations, action=action)
    except Stop as exc:
        s.error(exc)


def source_key(user, source, label):
    # A caller's event namespace is independent of every other authenticated caller.
    return hashlib.sha256(json.dumps([user.id, source, label]).encode()).hexdigest()


def prior_document(db, s, source, event):
    if not event:
        return None
    row = db.execute(
        "SELECT * FROM documents WHERE source_id=? AND external_event_id=?", (source, event)
    ).fetchone()
    if row:
        if row["asset_id"] != s.asset or row["uploaded_by"] != s.user.id:
            raise Stop("SOURCE_EVENT_CONFLICT", 409, "block")
        return s.finish(
            db,
            Inspection(row["scan_decision"] or "review", "DUPLICATE_SOURCE_EVENT"),
            document_id=row["id"],
            status=row["status"],
        )


async def ingest(s, envelope, expected, parts=None, *, persist=True, uploaded=False, namespace=None):
    try:
        with audit.transaction() as db:
            s.scope(db)
        if envelope.source_type != expected:
            raise Stop("SOURCE_MISMATCH", 422, "block")
        source = source_key(s.user, expected, [namespace, envelope.source_id])
        event = envelope.external_event_id
        if event is not None and not 1 <= len(event) <= 128:
            raise Stop("INVALID_EVENT_ID", 422, "block")
        if persist:
            with audit.transaction() as db:
                s.scope(db)
                replay = prior_document(db, s, source, event)
                if replay:
                    return replay
        if parts is None:
            parts = [Part(text=envelope.text)]
        if not parts or len(parts) > 100 or sum(len(p.text) for p in parts) > 200000:
            raise Stop("INVALID_CHUNK_BATCH", 413, "block")
        inspected = []
        for part in parts:
            chunk = uuid4().hex
            result = await s.stage("input_scan", part.text, chunk, part.page_number)
            inspected.append((chunk, part, result))
        rank = {"allow": 0, "redact": 1, "review": 2, "block": 3}
        worst = max((r for _, _, r in inspected), key=lambda r: rank[r.decision])
        with audit.transaction() as db:
            s.scope(db)
            if not persist:
                return s.finish(db, worst)
            replay = prior_document(db, s, source, event)
            if replay:
                return replay
            doc = uuid4().hex
            status = (
                "quarantined"
                if worst.decision in {"block", "review"}
                else ("pending" if uploaded else "approved")
            )
            db.execute(
                """INSERT INTO documents(id,source_type,source_id,external_event_id,uploaded_by,asset_id,
                          sensitivity,status,created_at,scan_decision) VALUES(?,?,?,?,?,?,'RESTRICTED',?,?,?)""",
                (doc, expected, source, event, s.user.id, s.asset, status, audit.now(), worst.decision),
            )
            for ordinal, (chunk, part, result) in enumerate(inspected):
                db.execute(
                    """INSERT INTO document_chunks(id,document_id,ordinal,page_number,sanitized_text,status,
                              injection_probability,model_version) VALUES(?,?,?,?,?,?,?,?)""",
                    (
                        chunk,
                        doc,
                        ordinal,
                        part.page_number,
                        result.text if status != "quarantined" else None,
                        status,
                        result.score,
                        s.model,
                    ),
                )
            return s.finish(db, worst, document_id=doc, status=status)
    except Stop as exc:
        s.error(exc)


async def review_document(user, doc, disposition, deps):
    with audit.transaction() as db:
        row = db.execute("SELECT * FROM documents WHERE id=?", (doc,)).fetchone()
    s = Session(user, "document", row["asset_id"] if row else None, deps)

    def eligible(db):
        live = s.scope(db)
        if not policy.can_review(live, s.asset):
            raise Stop("RESOURCE_DENIED", 403, "block")
        row = db.execute("SELECT * FROM documents WHERE id=? AND asset_id=?", (doc, s.asset)).fetchone()
        if not row or row["status"] not in {"pending", "quarantined"}:
            raise Stop("REVIEW_CONFLICT", 409, "block")
        if not policy.can_read(live, row):
            raise Stop("RESOURCE_DENIED", 403, "block")
        if disposition == "approve" and row["status"] != "pending":
            raise Stop("CLEAN_RESUBMISSION_REQUIRED", 409, "block")
        return list(
            db.execute(
                "SELECT id,sanitized_text,status FROM document_chunks WHERE document_id=? ORDER BY ordinal",
                (doc,),
            )
        )

    try:
        with audit.transaction() as db:
            chunks = eligible(db)
            if disposition == "reject":
                db.execute(
                    "UPDATE documents SET status='rejected',scan_decision='block' WHERE id=?", (doc,)
                )
                db.execute(
                    "UPDATE document_chunks SET status='rejected',sanitized_text=NULL WHERE document_id=?",
                    (doc,),
                )
                return s.finish(
                    db, Inspection("block", "REVIEW_REJECTED"), document_id=doc, status="rejected"
                )
        if not chunks or any(c["status"] != "pending" or not c["sanitized_text"] for c in chunks):
            raise Stop("CLEAN_RESUBMISSION_REQUIRED", 409, "block")
        results = [await s.stage("review_scan", c["sanitized_text"], c["id"]) for c in chunks]
        with audit.transaction() as db:
            if eligible(db) != chunks:
                raise Stop("REVIEW_CONFLICT", 409, "block")
            bad = next((r for r in results if r.decision == "block"), None)
            if bad is None:
                bad = next((r for r in results if r.decision == "review"), None)
            status = "quarantined" if bad else "approved"
            decision = (
                bad.decision
                if bad
                else ("redact" if any(r.decision == "redact" for r in results) else "allow")
            )
            db.execute(
                "UPDATE documents SET status=?,scan_decision=? WHERE id=?", (status, decision, doc)
            )
            for c, r in zip(chunks, results):
                db.execute(
                    "UPDATE document_chunks SET status=?,sanitized_text=?,injection_probability=?,model_version=? WHERE id=?",
                    (status, None if bad else r.text, r.score, s.model, c["id"]),
                )
            return s.finish(
                db, bad or Inspection(decision, "REVIEW_APPROVED"), document_id=doc, status=status
            )
    except Stop as exc:
        s.error(exc)

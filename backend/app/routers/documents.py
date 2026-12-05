import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from backend.app.db.connection import database
from backend.app.schemas.contracts import ContentEnvelope
from backend.app.security.auth import current_user
from backend.app.security.policy import Principal, readable_labels
from backend.app.services import audit
from backend.app.services import gateway as gw

router = APIRouter(prefix="/api/documents")


def records(user, asset_id=None, document_id=None):
    # NULL/global assets have no grant. Filter both parent and chunk before returning text.
    labels = readable_labels(user)
    if not labels or not user.assets:
        return []
    query = f"""
        SELECT d.id, d.asset_id, d.sensitivity, c.ordinal, c.sanitized_text
        FROM documents d JOIN document_chunks c ON c.document_id=d.id
        JOIN user_assets a ON a.asset_id=d.asset_id
        JOIN users u ON u.id=a.user_id
        WHERE d.status='approved' AND c.status='approved'
          AND u.id=? AND u.active=1 AND u.role=?
          AND d.sensitivity IN ({",".join("?" for _ in labels)})
    """
    params = [user.id, user.role, *labels]
    for column, value in (("d.asset_id", asset_id), ("d.id", document_id)):
        if value is not None:
            query += f" AND {column}=?"
            params.append(value)
    with database() as conn:
        return [dict(row) for row in conn.execute(query + " ORDER BY d.id, c.ordinal", params)]


@router.get("")
def list_records(asset_id: str | None = None, user: Principal = Depends(current_user)):
    if asset_id is not None and not user.in_scope(asset_id):
        raise HTTPException(403, "Asset outside assigned scope")
    return records(user, asset_id=asset_id)


@router.get("/review-queue")
def review_queue(asset_id: str, user: Principal = Depends(current_user)):
    if user.role not in {"supervisor", "admin"} or not user.in_scope(asset_id):
        raise HTTPException(403, "Review unavailable")
    with database() as db:
        return [dict(row) for row in db.execute("""
            SELECT d.id,d.status,d.created_at FROM documents d
            JOIN user_assets a ON d.asset_id=a.asset_id JOIN users u ON u.id=a.user_id
            WHERE u.id=? AND u.active=1 AND u.role IN ('supervisor','admin') AND d.asset_id=?
            AND d.sensitivity IN ('INTERNAL','RESTRICTED') AND d.status IN ('pending','quarantined')
            ORDER BY d.created_at DESC,d.id DESC LIMIT 100""",(user.id,asset_id))]


@router.get("/{document_id}")
def read_record(document_id: str, user: Principal = Depends(current_user)):
    chunks = records(user, document_id=document_id)
    if not chunks:
        raise HTTPException(404, "Document unavailable")
    return chunks


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    disposition: Literal["approve", "reject"]


@router.post("/{id}/review", response_model=gw.Response)
async def review(id: str, body: Review, user=Depends(current_user), deps=Depends(gw.providers)):
    return await gw.review_document(user, id, body.disposition, deps)


@router.post("/scan", response_model=gw.Response)
async def scan_upload(
    request: Request,
    asset_id: str,
    source_id: str = Query(min_length=1, max_length=128),
    user=Depends(current_user),
    deps=Depends(gw.providers),
):
    s = gw.Session(user, "document", asset_id, deps)
    try:
        with audit.transaction() as db:
            s.scope(db)
        payload = bytearray()
        async for block in request.stream():
            if len(payload) + len(block) > 2 * 1024 * 1024:
                raise gw.Stop("UPLOAD_TOO_LARGE", 413, "block")
            payload.extend(block)
        media = request.headers.get("content-type", "").split(";")[0].lower()
        if media == "multipart/form-data":

            async def stream():
                yield bytes(payload)

            try:
                form = await MultiPartParser(request.headers, stream(), max_files=1, max_fields=0).parse()
                try:
                    file = form.get("file")
                    if not isinstance(file, UploadFile):
                        raise ValueError
                    media = (file.content_type or "").partition(";")[0].strip().lower()
                    data = await file.read()
                finally:
                    await form.close()
            except Exception:
                raise gw.Stop("INVALID_UPLOAD", 400, "block") from None
        else:
            data = bytes(payload)
        if media not in {"application/pdf", "application/json", "text/plain"}:
            raise gw.Stop("UNSUPPORTED_UPLOAD", 415, "block")
        if not data:
            raise gw.Stop("EMPTY_UPLOAD", 400, "block")
        if deps.uploads is None:
            raise gw.Stop("INGESTION_UNAVAILABLE")
        try:
            parts = [
                gw.Part.model_validate(p)
                for p in await asyncio.wait_for(asyncio.to_thread(deps.uploads.extract, data, media), 10)
            ]
        except (ValueError, UnicodeError):
            raise gw.Stop("INVALID_UPLOAD", 400, "block") from None
        except Exception:
            raise gw.Stop("INGESTION_UNAVAILABLE") from None
        if not parts or any(p.page_number and p.page_number > 100 for p in parts):
            raise gw.Stop("INVALID_UPLOAD", 400, "block")
        envelope = ContentEnvelope(
            source_type="document", source_id=source_id, asset_id=asset_id, text=parts[0].text
        )
        return await gw.ingest(s, envelope, "document", parts, uploaded=True)
    except gw.Stop as exc:
        s.error(exc)

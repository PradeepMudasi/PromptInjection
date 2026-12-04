import hmac
import os

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.app.schemas.contracts import ContentEnvelope
from backend.app.security.auth import current_user
from backend.app.services import audit
from backend.app.services import gateway as gw

router = APIRouter()


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[object] = Field(min_length=1, max_length=32)


async def submit(body, source, user, deps, namespace=None):
    s = gw.Session(user, source, body.asset_id, deps)
    return await gw.ingest(s, body, source, namespace=namespace)


@router.post("/api/ingest/tickets", response_model=gw.Response)
async def ticket(body: ContentEnvelope, user=Depends(current_user), deps=Depends(gw.providers)):
    return await submit(body, "ticket", user, deps)


@router.post("/api/ingest/notes", response_model=gw.Response)
async def note(body: ContentEnvelope, user=Depends(current_user), deps=Depends(gw.providers)):
    return await submit(body, "operator_note", user, deps)


async def log_record(item, user, deps):
    try:
        envelope = ContentEnvelope.model_validate(item)
    except ValidationError:
        s = gw.Session(user, "log", None, deps)
        with audit.transaction() as db:
            result = s.finish(db, gw.Inspection("block", "INVALID_RECORD"))
        return {"http_status": 422, "result": result}
    result = await submit(envelope, "log", user, deps)
    return {"http_status": 200, "result": result}


@router.post("/api/ingest/logs")
async def logs(body: Batch, user=Depends(current_user), deps=Depends(gw.providers)):
    results = []
    for item in body.records:
        try:
            results.append(await log_record(item, user, deps))
        except HTTPException as exc:
            if exc.detail == "PROTECTED_STORE_UNAVAILABLE":
                raise
            results.append({"http_status": exc.status_code, "result": exc.detail})
    return {"records": results}


def integration_identity(token: str = Header(default="", alias="X-Integration-Key")):
    secret = os.environ.get("SENTINEL_INTEGRATION_KEY", "")
    uid = os.environ.get("SENTINEL_INTEGRATION_USER_ID")
    asset = os.environ.get("SENTINEL_INTEGRATION_ASSET")
    source = os.environ.get("SENTINEL_INTEGRATION_SOURCE")
    if len(secret.encode()) < 32 or not all((uid, asset, source)):
        raise HTTPException(503, "INTEGRATION_UNAVAILABLE")
    if not hmac.compare_digest(secret.encode(), token.encode()):
        raise HTTPException(401, "INVALID_SOURCE_CREDENTIAL")
    with audit.transaction() as db:
        user = audit.principal(db, uid)
        if not user.in_scope(asset):
            raise HTTPException(403, "RESOURCE_DENIED")
    return user, asset, source


@router.post("/api/integrations/events", response_model=gw.Response)
async def integration(
    body: ContentEnvelope, identity=Depends(integration_identity), deps=Depends(gw.providers)
):
    user, asset, source = identity
    s = gw.Session(user, "integration", body.asset_id, deps)
    if body.source_id != source or body.asset_id != asset or not body.external_event_id:
        s.error(gw.Stop("SOURCE_MISMATCH", 403, "block"))
    return await gw.ingest(s, body, "integration", namespace="integration:" + source)

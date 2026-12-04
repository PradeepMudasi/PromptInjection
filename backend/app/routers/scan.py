from fastapi import APIRouter, Depends

from backend.app.schemas.contracts import ContentEnvelope
from backend.app.security.auth import current_user
from backend.app.services import gateway as gw

router = APIRouter()


@router.post("/api/scan", response_model=gw.Response)
async def scan(body: ContentEnvelope, user=Depends(current_user), deps=Depends(gw.providers)):
    s = gw.Session(user, body.source_type, body.asset_id, deps)
    # Scanning by itself never admits text to the knowledge base.
    return await gw.ingest(
        s, body, body.source_type, persist=body.source_type != "chat", uploaded=True, namespace="scan"
    )

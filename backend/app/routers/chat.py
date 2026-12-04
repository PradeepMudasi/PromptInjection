from fastapi import APIRouter, Depends, Header

from backend.app.schemas.contracts import ContentEnvelope
from backend.app.security.auth import current_user
from backend.app.services import gateway as gw

router = APIRouter()


@router.post("/api/chat", response_model=gw.Response)
async def chat(
    body: ContentEnvelope,
    user=Depends(current_user),
    deps=Depends(gw.providers),
    idempotency_key: str | None = Header(default=None, min_length=1, max_length=128),
):
    return await gw.process_chat(user, body, deps, idempotency_key)

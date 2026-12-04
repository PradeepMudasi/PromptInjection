from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.app.security.auth import current_user
from backend.app.services import actions, audit

router = APIRouter(prefix="/api/actions")


def respond(result):
    reason = result["reason_code"]
    if reason == "ACTION_UNAVAILABLE":
        raise HTTPException(404, result)
    if reason in {"ACTION_DENIED", "REQUESTER_ACCESS_REVOKED"}:
        raise HTTPException(403, result)
    if result["status"] in {"expired", "failed"} or (
        result["status"] == "denied" and reason not in {"ACTION_REJECTED", "ALREADY_TERMINAL"}
    ):
        raise HTTPException(409, result)
    return result


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    args_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_asset_version: int = Field(ge=0, strict=True)


@router.get("")
def history(user=Depends(current_user)):
    with audit.transaction() as db:
        at = audit.now()
        return [
            dict(row) | {"status": actions.effective_status(row, at)}
            for row in db.execute(
                """
            SELECT a.id,a.request_id,a.requested_by,a.asset_id,a.action_name,a.canonical_args_json,
                   a.args_hash,a.expected_asset_version,a.status,a.approved_by,a.approval_expires_at
            FROM action_requests a JOIN user_assets g ON g.asset_id=a.asset_id
            JOIN users u ON u.id=g.user_id WHERE u.active=1 AND u.id=?
            AND (u.role IN ('supervisor','admin') OR a.requested_by=u.id) ORDER BY a.created_at DESC
        """,
                (user.id,),
            )
        ]


@router.post("/{id}/approve")
def approve(id: str, body: Approval, user=Depends(current_user)):
    return respond(actions.operate(user, id, "approve", (body.args_hash, body.expected_asset_version)))


@router.post("/{id}/reject")
def reject(id: str, user=Depends(current_user)):
    return respond(actions.operate(user, id, "reject"))


@router.post("/{id}/execute")
def execute(id: str, user=Depends(current_user)):
    return respond(actions.operate(user, id, "execute"))

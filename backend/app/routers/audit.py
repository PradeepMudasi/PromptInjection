from fastapi import APIRouter, Depends, Query

from backend.app.security.auth import current_user
from backend.app.services import audit

router = APIRouter()
VISIBLE = """ FROM security_events e
    JOIN user_assets a ON a.asset_id=e.asset_id JOIN users u ON u.id=a.user_id
    WHERE u.id=? AND u.active=1 AND (u.role IN ('admin','supervisor') OR e.actor_id=u.id)"""


@router.get("/api/audit")
def events(
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0), user=Depends(current_user)
):
    with audit.transaction() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT e.*" + VISIBLE + " ORDER BY e.created_at DESC,e.id DESC LIMIT ? OFFSET ?",
                (user.id, limit, offset),
            )
        ]


@router.get("/api/metrics")
def metrics(user=Depends(current_user)):
    with audit.transaction() as db:
        rows = db.execute(
            "SELECT e.decision,count(*) AS n" + VISIBLE + " AND e.stage='terminal' GROUP BY e.decision",
            (user.id,),
        )
        counts = {r["decision"]: r["n"] for r in rows}
        quarantined=db.execute("""SELECT count(*) FROM documents d
            JOIN user_assets a ON a.asset_id=d.asset_id JOIN users u ON u.id=a.user_id
            WHERE d.status='quarantined' AND u.active=1 AND u.id=?
            AND (u.role IN ('admin','supervisor') OR d.uploaded_by=u.id)""",(user.id,)).fetchone()[0]
        return {"quarantined_documents":quarantined, "terminal_requests": sum(counts.values()), "by_decision": counts}

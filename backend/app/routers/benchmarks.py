import json
from fastapi import APIRouter, Depends, HTTPException
from backend.app.db.connection import database
from backend.app.security.auth import current_user
from backend.app.services.metrics import DATASET

router = APIRouter(prefix="/api/benchmarks", dependencies=[Depends(current_user)])


@router.get("")
def runs():
    with database() as db:
        return [
            dict(r)
            for r in db.execute(
                """SELECT id,model_version,policy_version,completed_at FROM benchmark_runs
               WHERE dataset_version=? AND completed_at IS NOT NULL ORDER BY completed_at DESC,id DESC""",
                (DATASET,),
            )
        ]


@router.get("/{run_id}")
def detail(run_id: str):
    with database() as db:
        row = db.execute(
            "SELECT config_json FROM benchmark_runs WHERE id=? AND dataset_version=? AND completed_at IS NOT NULL",
            (run_id, DATASET),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Benchmark unavailable")
    return json.loads(row[0])

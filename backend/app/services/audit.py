import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from time import monotonic
from uuid import uuid4

from fastapi import HTTPException

from backend.app.db.connection import database
from backend.app.security import policy


def now():
    return datetime.now(UTC).isoformat()


@contextmanager
def transaction():
    try:
        with database() as db:
            db.execute("BEGIN IMMEDIATE")
            yield db
    except sqlite3.Error:
        raise HTTPException(503, "PROTECTED_STORE_UNAVAILABLE") from None


def principal(db, user_id):
    row = db.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        return policy.Principal(user_id, "", "", frozenset(), False)
    grants = db.execute("SELECT asset_id FROM user_assets WHERE user_id=?", (user_id,))
    return policy.Principal(
        user_id, row["username"], row["role"], frozenset(r[0] for r in grants), bool(row["active"])
    )


def start(db, user, source):
    rid = uuid4().hex
    db.execute(
        """INSERT INTO requests(id,user_id,source_type,mode,status,created_at)
                  VALUES(?,?,?,'protected','pending',?)""",
        (rid, user.id, source, now()),
    )
    return rid


def record(
    db,
    rid,
    user,
    stage,
    decision,
    reason,
    asset=None,
    *,
    action=None,
    chunk=None,
    model=None,
    policy_version=policy.version,
    score=None,
    started=None,
    terminal=False,
):
    stamp = now()
    if started is None:
        received = db.execute("SELECT created_at FROM requests WHERE id=?", (rid,)).fetchone()[0]
        elapsed = max(
            0.0, (datetime.fromisoformat(stamp) - datetime.fromisoformat(received)).total_seconds() * 1000
        )
    else:
        elapsed = (monotonic() - started) * 1000
    db.execute(
        """INSERT INTO security_events
        (id,request_id,source_type,actor_id,actor_role,asset_id,stage,decision,reason_code,
         action_id,chunk_id,model_version,policy_version,score,elapsed_ms,created_at)
        VALUES(?,?,(SELECT source_type FROM requests WHERE id=?),?,?,
        (SELECT id FROM simulated_assets WHERE id=?),?,?,?,?,?,?,?,?,?,?)""",
        (
            uuid4().hex,
            rid,
            rid,
            user.id,
            user.role,
            asset,
            stage,
            decision,
            reason,
            action,
            chunk,
            model,
            policy_version,
            score,
            elapsed,
            stamp,
        ),
    )
    if terminal:
        db.execute("UPDATE requests SET status=?,completed_at=? WHERE id=?", (decision, stamp, rid))

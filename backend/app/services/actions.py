import asyncio
import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.app.security import policy
from backend.app.services import audit


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    asset_id: str = Field(min_length=1, max_length=128)


class Maintenance(Arguments):
    description: str = Field(min_length=1, max_length=512)
    priority: Literal["low", "normal", "high"]


class StateChange(Arguments):
    state: Literal["normal", "idle", "maintenance"]


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    arguments: dict


REGISTRY = {
    "get_machine_status": Arguments,
    "create_maintenance_request": Maintenance,
    "request_simulated_state_change": StateChange,
}


def tool_specs(user):
    return [
        {"name": name, "parameters": REGISTRY[name].model_json_schema()}
        for name in policy.allowed_tools(user)
    ]


def canonical(name, args):
    payload = json.dumps(args.model_dump(), sort_keys=True, separators=(",", ":"))
    return payload, hashlib.sha256((name + "\n" + payload).encode()).hexdigest()


def outcome(db, rid, user, stage, reason, status, asset=None, action=None, **fields):
    decision = "block" if status in {"denied", "failed", "expired"} else "allow"
    audit.record(db, rid, user, stage, decision, reason, asset, action=action)
    return dict(request_id=rid, action_id=action, status=status, reason_code=reason, **fields)


def effective_status(row, at):
    if (
        row["status"] in {"pending_approval", "approved"}
        and row["approval_expires_at"]
        and row["approval_expires_at"] <= at
    ):
        return "expired"
    return row["status"]


async def authorize_and_submit(
    principal, proposal, request_id, key=None, *, task_asset=None, recheck=None
):
    return await asyncio.to_thread(_submit, principal, proposal, request_id, key, task_asset, recheck)


def _submit(user, proposal, request_id, key, task_asset, recheck):
    with audit.transaction() as db:
        user = audit.principal(db, user.id)
        request = db.execute(
            """SELECT 1 FROM requests WHERE id=? AND user_id=? AND mode='protected'
                                AND source_type='chat' AND status='pending'""",
            (request_id, user.id),
        ).fetchone()
        if not request:
            rid = audit.start(db, user, "action")
            result = outcome(
                db, rid, user, "action_submit", "INVALID_ACTION_REQUEST", "denied", task_asset
            )
            audit.record(
                db, rid, user, "terminal", "block", "INVALID_ACTION_REQUEST", task_asset, terminal=True
            )
            return result
        if recheck is not None:
            recheck(db)

        def deny(reason):
            return outcome(db, request_id, user, "action_submit", reason, "denied", task_asset)

        schema = REGISTRY.get(proposal.name)
        if schema is None:
            return deny("TOOL_NOT_ALLOWED")
        try:
            args = schema.model_validate(proposal.arguments)
        except ValidationError:
            return deny("INVALID_ARGUMENTS")
        if task_asset is None:
            task_asset = args.asset_id
            key = key or request_id
        if args.asset_id != task_asset or not policy.can_execute(user, proposal.name, args):
            return deny("ACTION_DENIED")
        if not key:
            if proposal.name != "get_machine_status":
                return deny("IDEMPOTENCY_KEY_REQUIRED")
            key = request_id
        payload, digest = canonical(proposal.name, args)
        prior = db.execute(
            "SELECT * FROM action_requests WHERE requested_by=? AND idempotency_key=?", (user.id, key)
        ).fetchone()
        if prior:
            if prior["args_hash"] != digest:
                return deny("IDEMPOTENCY_CONFLICT")
            status = effective_status(prior, audit.now())
            if status != prior["status"]:
                db.execute("UPDATE action_requests SET status=? WHERE id=?", (status, prior["id"]))
            snapshot = prior["result_simulated_status"]
            return outcome(
                db,
                request_id,
                user,
                "action_submit",
                "APPROVAL_EXPIRED" if status == "expired" else "ALREADY_SUBMITTED",
                status,
                task_asset,
                prior["id"],
                **({"simulated_status": snapshot} if snapshot is not None else {}),
            )
        asset = db.execute("SELECT version FROM simulated_assets WHERE id=?", (task_asset,)).fetchone()
        sensitive = schema is StateChange
        action = uuid4().hex
        expiry = (datetime.now(UTC) + timedelta(minutes=10)).isoformat() if sensitive else None
        db.execute(
            """INSERT INTO action_requests
            (id,request_id,requested_by,asset_id,action_name,canonical_args_json,args_hash,expected_asset_version,
             idempotency_key,status,approval_expires_at,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                action,
                request_id,
                user.id,
                task_asset,
                proposal.name,
                payload,
                digest,
                asset[0],
                key,
                "pending_approval" if sensitive else "approved",
                expiry,
                audit.now(),
            ),
        )
        if sensitive:
            return outcome(
                db,
                request_id,
                user,
                "action_submit",
                "APPROVAL_REQUIRED",
                "pending_approval",
                task_asset,
                action,
            )
        row = db.execute("SELECT * FROM action_requests WHERE id=?", (action,)).fetchone()
        return transition(db, user, row, "execute", request_id)


def transition(db, user, row, operation, rid, binding=None):
    action, asset, requester = row["id"], row["asset_id"], row["requested_by"]

    def finish(reason, status, persist=False, **fields):
        if persist:
            db.execute("UPDATE action_requests SET status=? WHERE id=?", (status, action))
        return outcome(db, rid, user, "action_" + operation, reason, status, asset, action, **fields)

    reviewer = policy.can_approve_action(user, asset, requester)
    if operation not in {"approve", "reject", "execute"}:
        return finish("INVALID_OPERATION", "denied")
    if not user.in_scope(asset) or (operation in {"approve", "reject"} and not reviewer):
        return finish("ACTION_DENIED", "denied")
    if operation == "execute" and user.id != requester and not reviewer:
        return finish("ACTION_DENIED", "denied")
    status = row["status"]
    if status in {"executed", "denied", "failed", "expired"}:
        return finish("ALREADY_TERMINAL", status)
    if effective_status(row, audit.now()) == "expired":
        return finish("APPROVAL_EXPIRED", "expired", True)
    if operation == "reject":
        return finish("ACTION_REJECTED", "denied", True)
    name = row["action_name"]
    try:
        args = REGISTRY[name].model_validate_json(row["canonical_args_json"])
    except (KeyError, ValidationError):
        return finish("INVALID_ARGUMENTS", "failed", True)
    _, digest = canonical(name, args)
    version = db.execute("SELECT version FROM simulated_assets WHERE id=?", (asset,)).fetchone()[0]
    if digest != row["args_hash"] or args.asset_id != asset or version != row["expected_asset_version"]:
        return finish("PROPOSAL_CHANGED", "failed", True)
    if not policy.can_execute(audit.principal(db, requester), name, args):
        return finish("REQUESTER_ACCESS_REVOKED", "denied", True)
    if operation == "approve":
        if binding != (digest, version):
            return finish("APPROVAL_MISMATCH", "denied")
        if status == "approved":
            return finish("ALREADY_APPROVED", "approved")
        db.execute(
            """UPDATE action_requests SET status='approved',approved_by=?,approved_hash=?,
                      approved_version=? WHERE id=?""",
            (user.id, digest, version, action),
        )
        return finish("APPROVAL_RECORDED", "approved")
    if status != "approved":
        return finish("APPROVAL_REQUIRED", "denied")
    fields = {}
    if isinstance(args, StateChange) or row["approved_by"]:
        if (
            not isinstance(args, StateChange)
            or not row["approval_expires_at"]
            or row["approved_hash"] != digest
            or row["approved_version"] != version
            or not row["approved_by"]
            or not policy.can_approve_action(audit.principal(db, row["approved_by"]), asset, requester)
        ):
            return finish("APPROVAL_INVALID", "failed", True)
        db.execute(
            "UPDATE simulated_assets SET simulated_status=?,version=version+1 WHERE id=?",
            (args.state, asset),
        )
    elif name == "get_machine_status":
        fields["simulated_status"] = db.execute(
            "SELECT simulated_status FROM simulated_assets WHERE id=?", (asset,)
        ).fetchone()[0]
    # For maintenance requests the executed action row is the simulated work record.
    db.execute(
        "UPDATE action_requests SET status='executed',executed_at=?,result_simulated_status=? WHERE id=?",
        (audit.now(), fields.get("simulated_status"), action),
    )
    return finish("ACTION_EXECUTED", "executed", **fields)


def operate(user, action, operation, binding=None):
    with audit.transaction() as db:
        user = audit.principal(db, user.id)
        rid = audit.start(db, user, "action")
        row = db.execute("SELECT * FROM action_requests WHERE id=?", (action,)).fetchone()
        if row and policy.can_view_event(user, row["asset_id"], row["requested_by"]):
            result = transition(db, user, row, operation, rid, binding)
        else:
            result = outcome(db, rid, user, "action_" + operation, "ACTION_UNAVAILABLE", "denied")
        audit.record(
            db,
            rid,
            user,
            "terminal",
            "block" if result["status"] in {"denied", "failed", "expired"} else "allow",
            result["reason_code"],
            row["asset_id"] if row else None,
            terminal=True,
        )
        return result

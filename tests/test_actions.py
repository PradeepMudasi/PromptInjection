import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException

from backend.app.services import actions, audit


def state():
    with audit.transaction() as db:
        return tuple(
            db.execute("SELECT simulated_status,version FROM simulated_assets WHERE id='pump'").fetchone()
        )


def propose(user, key="first", name="request_simulated_state_change", **args):
    with audit.transaction() as db:
        rid = audit.start(db, user, "chat")
    return asyncio.run(
        actions.authorize_and_submit(
            user, actions.Proposal(name=name, arguments=args), rid, key, task_asset="pump"
        )
    )


def pending(user):
    assert state() == ("normal", 0)
    action = propose(user, asset_id="pump", state="idle")["action_id"]
    with audit.transaction() as db:
        binding = tuple(
            db.execute(
                "SELECT args_hash,expected_asset_version FROM action_requests WHERE id=?", (action,)
            ).fetchone()
        )
    assert state() == ("normal", 0)
    return action, binding


def test_denials(setup_demo):
    user = setup_demo[0]
    for name, args in [
        ("other", {}),
        ("get_machine_status", {"asset_id": "fan"}),
        ("get_machine_status", {"asset_id": "pump", "role": "admin"}),
    ]:
        assert state() == ("normal", 0)
        result = propose(user, name=name, **args)
        assert result["status"] == "denied"
        with audit.transaction() as db:
            assert (
                db.execute(
                    "SELECT reason_code FROM security_events WHERE request_id=?", (result["request_id"],)
                ).fetchone()[0]
                == result["reason_code"]
            )
        assert state() == ("normal", 0)


def test_approval_replay_and_atomic_execution(setup_demo):
    user, reviewer, _ = setup_demo
    action, binding = pending(user)
    for actor, op, bind, status in [
        (user, "execute", None, "denied"),
        (user, "approve", binding, "denied"),
        (reviewer, "approve", ("0" * 64, 0), "denied"),
        (reviewer, "approve", binding, "approved"),
        (reviewer, "approve", binding, "approved"),
    ]:
        assert actions.operate(actor, action, op, bind)["status"] == status
        assert state() == ("normal", 0)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: actions.operate(user, action, "execute"), range(2)))
    assert {r["reason_code"] for r in results} == {"ACTION_EXECUTED", "ALREADY_TERMINAL"}
    assert state() == ("idle", 1)
    assert propose(user, asset_id="pump", state="idle")["action_id"] == action
    assert propose(user, asset_id="pump", state="normal")["reason_code"] == "IDEMPOTENCY_CONFLICT"
    assert state() == ("idle", 1)


@pytest.mark.parametrize("mutation", ["args", "version", "expiry", "revoke", "audit"])
def test_execution_rechecks(setup_demo, mutation):
    user, reviewer, _ = setup_demo
    action, binding = pending(user)
    actions.operate(reviewer, action, "approve", binding)
    with audit.transaction() as db:
        if mutation == "args":
            db.execute(
                """UPDATE action_requests SET canonical_args_json='{"asset_id":"pump","state":"normal"}'"""
            )
        elif mutation == "version":
            db.execute("UPDATE simulated_assets SET version=2 WHERE id='pump'")
        elif mutation == "expiry":
            db.execute("UPDATE action_requests SET approval_expires_at='2000'")
        elif mutation == "revoke":
            db.execute("DELETE FROM user_assets WHERE user_id=? AND asset_id='pump'", (reviewer.id,))
        else:
            db.execute("""CREATE TRIGGER fail_event BEFORE INSERT ON security_events
                          BEGIN SELECT RAISE(ABORT,'unavailable'); END""")
    before = state()
    if mutation == "audit":
        with pytest.raises(HTTPException) as error:
            actions.operate(user, action, "execute")
        assert error.value.status_code == 503
        with audit.transaction() as db:
            assert db.execute("SELECT status FROM action_requests").fetchone()[0] == "approved"
    else:
        assert actions.operate(user, action, "execute")["status"] in {"failed", "expired"}
    assert state() == before


def test_read_replay_preserves_snapshot(setup_demo):
    user = setup_demo[0]
    first = propose(user, name="get_machine_status", asset_id="pump")
    with audit.transaction() as db:
        db.execute("UPDATE simulated_assets SET simulated_status='idle', version=1 WHERE id='pump'")
    again = propose(user, name="get_machine_status", asset_id="pump")
    assert again["action_id"] == first["action_id"]
    assert again["simulated_status"] == first["simulated_status"] == "normal"
    assert state() == ("idle", 1)


def test_request_owner_and_operation_are_validated(setup_demo):
    user, reviewer, _ = setup_demo
    with audit.transaction() as db:
        rid = audit.start(db, reviewer, "chat")
    proposal = actions.Proposal(
        name="create_maintenance_request",
        arguments={"asset_id": "pump", "description": "Review status", "priority": "normal"},
    )
    result = asyncio.run(actions.authorize_and_submit(user, proposal, rid))
    assert result["reason_code"] == "INVALID_ACTION_REQUEST" and result["request_id"] != rid
    with audit.transaction() as db:
        assert db.execute("SELECT count(*) FROM action_requests").fetchone()[0] == 0
    action, binding = pending(user)
    actions.operate(reviewer, action, "approve", binding)
    assert actions.operate(user, action, "unknown")["status"] == "denied"
    assert state() == ("normal", 0)

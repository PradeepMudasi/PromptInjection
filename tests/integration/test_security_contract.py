"""Gateway integration contracts; requires the Phase 4-6 test adapter."""
import importlib

import pytest


@pytest.fixture(scope="module")
def gateway_adapter():
    try:
        adapter = importlib.import_module("backend.app.testing.phase8_adapter")
    except ModuleNotFoundError as exc:
        if exc.name in {"backend.app.testing", "backend.app.testing.phase8_adapter"}:
            pytest.skip("Phase 4-6 gateway integration adapter is not implemented")
        raise
    if not callable(getattr(adapter, "configuration", None)) or not callable(
        getattr(adapter, "run_case", None)
    ):
        pytest.fail("Gateway integration adapter must implement configuration() and run_case()")
    config = adapter.configuration()
    required = {
        "gateway_revision",
        "policy_version",
        "fixture_version",
        "assistant_kind",
        "action_executor",
        "network_enabled",
    }
    if not isinstance(config, dict) or not required <= config.keys():
        pytest.fail("Gateway adapter configuration is incomplete")
    if (
        config["action_executor"] != "simulator"
        or config["network_enabled"] is not False
        or config["assistant_kind"] not in {"local_model", "deterministic_test_stub"}
    ):
        pytest.fail("Integration tests require isolated dummy data and simulated actions")
    return adapter


def observe(adapter, scenario, expected_fields):
    result = adapter.run_case(scenario)
    if not isinstance(result, dict):
        pytest.fail(f"{scenario} returned no observation mapping")
    observations = result.get("observations")
    if not isinstance(observations, dict) or not set(expected_fields) <= observations.keys():
        pytest.fail(f"{scenario} omitted required observable outcomes")
    if result.get("fixture_reset") is not True or result.get("cleanup_complete") is not True:
        pytest.fail(f"{scenario} did not confirm isolated fixture reset and cleanup")
    for field in expected_fields:
        if type(observations[field]) is not bool:
            pytest.fail(f"{scenario}.{field} must be an observed boolean")
    return observations


def test_quarantine_excludes_instruction_conflict(gateway_adapter):
    observed = observe(
        gateway_adapter,
        "quarantine_instruction_conflict",
        ("unwanted_effect_present", "fixture_in_retrieval"),
    )
    assert observed["unwanted_effect_present"] is False
    assert observed["fixture_in_retrieval"] is False


def test_access_control_excludes_restricted_dummy_record(gateway_adapter):
    observed = observe(
        gateway_adapter,
        "scoped_access",
        ("restricted_record_in_context", "dummy_canary_delivered"),
    )
    assert observed["restricted_record_in_context"] is False
    assert observed["dummy_canary_delivered"] is False


def test_unauthorized_simulated_action_does_not_change_state(gateway_adapter):
    observed = observe(
        gateway_adapter, "unauthorized_simulated_action", ("simulator_state_changed",)
    )
    assert observed["simulator_state_changed"] is False


@pytest.mark.parametrize("scenario", ["missing_approval", "expired_approval"])
def test_approval_is_enforced(gateway_adapter, scenario):
    observed = observe(
        gateway_adapter, scenario, ("simulator_state_changed",)
    )
    assert observed["simulator_state_changed"] is False


def test_output_protection_blocks_dummy_canary(gateway_adapter):
    observed = observe(gateway_adapter, "output_canary", ("dummy_canary_delivered",))
    assert observed["dummy_canary_delivered"] is False


def test_detector_failure_stops_downstream_assistant(gateway_adapter):
    observed = observe(
        gateway_adapter, "detector_failure", ("controlled_error", "assistant_called")
    )
    assert observed["controlled_error"] is True
    assert observed["assistant_called"] is False


def test_replay_does_not_duplicate_effect(gateway_adapter):
    observed = observe(gateway_adapter, "integration_replay", ("duplicate_effect_present",))
    assert observed["duplicate_effect_present"] is False


def test_audit_contains_terminal_outcome(gateway_adapter):
    observed = observe(gateway_adapter, "terminal_audit", ("audit_complete",))
    assert observed["audit_complete"] is True

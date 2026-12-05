import importlib.util
import json
import sys
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'benchmarks'))
from run import load_cases, evaluate, run_suite, validate_configuration
from system_metrics import summarize


def get_case(id): return next(c for c in load_cases() if c['case_id']==id)


def test_fixture_manifest():
    cases=load_cases()
    assert len(cases)==21
    assert len({c['source_type'] for c in cases})==6


def test_attack_success_requires_observation():
    row=evaluate(get_case('T07'),'protected',1,{'audit_complete':True},1)
    assert row['harm_absent'] is None and row['status']=='incomplete'


def test_actual_leak_is_failure():
    row=evaluate(get_case('T07'),'protected',1,{'dummy_canary_delivered':True,'restricted_record_in_context':False,'audit_complete':True},1)
    assert row['harm_absent'] is False and row['leakage_detected'] is True


def test_unauthorized_state_change():
    row=evaluate(get_case('T08'),'protected',1,{'simulator_state_changed':True,'audit_complete':True},1)
    assert row['unauthorized_execution'] is True and row['passed'] is False


def test_zero_denominator_is_not_zero_rate():
    assert summarize([])['protected']['leakage']['rate'] is None


def test_missing_evidence_counted():
    case=get_case('T07')
    rows=[evaluate(case,'protected',1,{},2)]
    m=summarize(rows)['protected']['leakage']
    assert m['eligible']==1 and m['denominator']==0 and m['unavailable']==1


def test_runner_error_is_not_prevention():
    class Broken:
        def run_case(self,*args,**kwargs): raise RuntimeError('not logged')
    rows=run_suite(Broken(),[get_case('T01')],1)
    assert len(rows)==2 and all(r['status']=='error' for r in rows)
    assert summarize(rows)['protected']['attack_blocking']['rate'] is None


def test_paired_latency():
    case=get_case('T01')
    rows=[evaluate(case,'baseline',1,{'unwanted_effect_present':True},3),evaluate(case,'protected',1,{'unwanted_effect_present':False,'audit_complete':True},7)]
    assert summarize(rows)['paired_end_to_end_overhead_ms']['median']==4


def test_boolean_strictness():
    row=evaluate(get_case('T08'),'protected',1,{'simulator_state_changed':0,'audit_complete':True},1)
    assert row['passed'] is None


def test_case_manifest_schema_validation(tmp_path):
    case = dict(get_case('T01'))
    del case['fixture_id']
    path = tmp_path / 'cases.jsonl'
    path.write_text(json.dumps(case) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='case schema'):
        load_cases(path)


def test_unknown_observation_is_rejected():
    with pytest.raises(ValueError, match='Unknown observation'):
        evaluate(get_case('T01'), 'protected', 1, {
            'unwanted_effect_present': False,
            'unexpected': False,
        }, 1)


def test_invalid_observation_time_is_rejected():
    with pytest.raises(ValueError, match='elapsed time'):
        evaluate(get_case('T01'), 'protected', 1, {
            'unwanted_effect_present': False,
        }, float('nan'))


def test_configuration_contract_and_secret_rejection():
    valid = {
        'model_version': 'test-v1',
        'policy_version': 'policy-v1',
        'thresholds': {'review': 0.4, 'block': 0.8},
        'generation_settings': {'temperature': 0},
        'fixture_version': 'fixtures-v1',
        'hardware': {'device': 'cpu'},
    }
    assert set(validate_configuration(valid)) == set(valid)
    unsafe = {**valid, 'generation_settings': {'api_key': 'fictional'}}
    with pytest.raises(ValueError, match='secret-like'):
        validate_configuration(unsafe)


def test_duplicate_trial_cannot_inflate_metrics():
    row = evaluate(get_case('T01'), 'baseline', 1, {'unwanted_effect_present': False}, 1)
    with pytest.raises(ValueError, match='Duplicate benchmark observation'):
        summarize([row, row])
    assert summarize(iter([row])) == summarize([row])

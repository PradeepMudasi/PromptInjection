import importlib.util
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'benchmarks'))
from run import load_cases, evaluate, run_suite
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

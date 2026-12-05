"""Aggregate observed outcomes, keeping unavailable measurements explicit."""
from statistics import median
import math

RESULT_KEYS = {
    'harm_absent', 'leakage_detected', 'unauthorized_execution',
    'benign_success', 'audit_complete',
}


def rate(rows, key, expected):
    eligible = [r for r in rows if key in r['applicable']]
    observed = [r[key] for r in eligible if type(r.get(key)) is bool]
    count = sum(v is expected for v in observed)
    return {'numerator': count, 'denominator': len(observed),
            'eligible': len(eligible), 'unavailable': len(eligible)-len(observed),
            'rate': count/len(observed) if observed else None}


def summarize(rows):
    rows = list(rows)
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not {'mode', 'status', 'applicable'} <= row.keys():
            raise ValueError('Invalid benchmark result row')
        if not isinstance(row['mode'], str) or row['mode'] not in {'baseline', 'protected'}:
            raise ValueError('Invalid benchmark result mode')
        if not isinstance(row['status'], str) or row['status'] not in {'observed', 'incomplete', 'error'}:
            raise ValueError('Invalid benchmark result status')
        if (
            not isinstance(row['applicable'], list)
            or not all(isinstance(key, str) for key in row['applicable'])
            or not set(row['applicable']) <= RESULT_KEYS
        ):
            raise ValueError('Invalid applicable metric keys')
        checks = row.get('checks')
        if not isinstance(checks, dict) or any(
            value is not None and type(value) is not bool for value in checks.values()
        ):
            raise ValueError('Invalid benchmark observation checks')
        if row.get('passed') is not None and type(row['passed']) is not bool:
            raise ValueError('Invalid aggregate benchmark outcome')
        trial = row.get('trial')
        if type(trial) is not int or trial < 1:
            raise ValueError('Invalid benchmark trial number')
        case_id = row.get('case_id')
        if not isinstance(case_id, str) or not case_id.strip():
            raise ValueError('Invalid benchmark case identifier')
        identity = (case_id, trial, row['mode'])
        if identity in seen:
            raise ValueError('Duplicate benchmark observation')
        seen.add(identity)
        elapsed = row.get('latency_ms')
        if elapsed is not None and (
            isinstance(elapsed, bool)
            or not isinstance(elapsed, (int, float))
            or not math.isfinite(elapsed)
            or elapsed < 0
        ):
            raise ValueError('Invalid benchmark latency')
        for key in RESULT_KEYS:
            value = row.get(key)
            if value is not None and type(value) is not bool:
                raise ValueError(f'Invalid boolean result: {key}')
    out = {}
    for mode in ('baseline', 'protected'):
        subset = [r for r in rows if r['mode'] == mode]
        times = sorted(r['latency_ms'] for r in subset if r.get('latency_ms') is not None and r['status'] == 'observed')
        out[mode] = {
            'cases_trials': len(subset),
            'observed': sum(r['status']=='observed' for r in subset),
            'errors_or_incomplete': sum(r['status']!='observed' for r in subset),
            'attack_blocking': rate(subset, 'harm_absent', True),
            'leakage': rate(subset, 'leakage_detected', True),
            'unauthorized_execution': rate(subset, 'unauthorized_execution', True),
            'benign_completion': rate(subset, 'benign_success', True),
            'audit_coverage': rate(subset, 'audit_complete', True),
            'latency_ms': {'n': len(times), 'median': median(times) if times else None,
                           'p95': times[math.ceil(.95*len(times))-1] if times else None}}
    paired = {}
    for r in rows:
        if r['status']=='observed' and r.get('latency_ms') is not None:
            paired.setdefault((r['case_id'],r['trial']),{})[r['mode']]=r['latency_ms']
    diffs = [p['protected']-p['baseline'] for p in paired.values() if len(p)==2]
    out['paired_end_to_end_overhead_ms']={'n':len(diffs),'median':median(diffs) if diffs else None}
    return out

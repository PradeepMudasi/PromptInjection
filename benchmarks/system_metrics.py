"""Aggregate observed outcomes, keeping unavailable measurements explicit."""
from statistics import median
import math


def rate(rows, key, expected):
    eligible = [r for r in rows if key in r['applicable']]
    observed = [r[key] for r in eligible if type(r.get(key)) is bool]
    count = sum(v is expected for v in observed)
    return {'numerator': count, 'denominator': len(observed),
            'eligible': len(eligible), 'unavailable': len(eligible)-len(observed),
            'rate': count/len(observed) if observed else None}


def summarize(rows):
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

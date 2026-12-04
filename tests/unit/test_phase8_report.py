from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'benchmarks'))
from report import build_experiment_rows


def metrics():
    return {
        'n': 20,
        'accuracy': 0.9,
        'precision': 10 / 11,
        'recall': 10 / 11,
        'f1': 20 / 22,
        'fpr': 1 / 9,
        'confusion_matrix': [[8, 1], [1, 10]],
    }


def test_experiment_exports_keep_source_and_dataset_metrics():
    values = metrics()
    candidate = {
        'threshold': 0.5,
        'model_size_bytes': 120,
        'latency_ms': {
            'industrial_locked_test': {'median': 1.0, 'p95': 2.0},
            'public_test': {'median': 1.2, 'p95': 2.5},
        },
        'test': {
            name: {
                'overall': values,
                'by_source': {'chat': values},
            }
            for name in ('industrial_locked_test', 'public_test')
        },
    }
    summary, sources = build_experiment_rows({
        'schema_version': 1,
        'selected_candidate': 'candidate',
        'candidates': {'candidate': candidate},
    })
    assert len(summary) == 2
    assert {row['dataset'] for row in summary} == {'industrial_locked_test', 'public_test'}
    assert sources[0]['source_type'] == 'chat'
    assert summary[0]['p95_ms'] in {2.0, 2.5}


def test_experiment_report_rejects_confusion_mismatch():
    candidate = {
        'threshold': 0.5,
        'model_size_bytes': 120,
        'latency_ms': {
            'industrial_locked_test': {'median': 1.0, 'p95': 2.0},
            'public_test': {'median': 1.2, 'p95': 2.5},
        },
        'test': {
            name: {
                'overall': {**metrics(), 'n': 19},
                'by_source': {},
            }
            for name in ('industrial_locked_test', 'public_test')
        },
    }
    with pytest.raises(ValueError, match='confusion matrix'):
        build_experiment_rows({
            'schema_version': 1,
            'selected_candidate': 'candidate',
            'candidates': {'candidate': candidate},
        })

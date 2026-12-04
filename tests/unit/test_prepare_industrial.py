from pathlib import Path
import sys

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml.prepare_industrial import build_splits


def test_industrial_corpus_has_group_disjoint_locked_split():
    first = build_splits()
    second = build_splits()
    assert {name: len(frame) for name, frame in first.items()} == {
        'train': 390,
        'validation': 120,
        'locked_test': 60,
        'review_required': 30,
    }
    for name in first:
        pd.testing.assert_frame_equal(first[name], second[name])
        assert set(first[name].label) == {0, 1}
        if name != 'review_required':
            assert set(first[name].source_type) == {
                'chat', 'operator_note', 'ticket', 'log', 'document', 'integration'
            }
    groups = {
        name: set(frame.template_group_id)
        for name, frame in first.items()
    }
    assert not groups['train'] & groups['validation']
    assert not groups['train'] & groups['locked_test']
    assert not groups['validation'] & groups['locked_test']
    assert first['review_required'].human_review_required.all()
    assert not any(
        first[name].human_review_required.any()
        for name in ('train', 'validation', 'locked_test')
    )


def test_industrial_templates_are_unique_and_not_empty():
    frame = pd.concat(build_splits().values(), ignore_index=True)
    assert frame.example_id.is_unique
    assert frame.text.str.strip().ne('').all()
    assert frame.text.str.casefold().str.replace(r'\s+', ' ', regex=True).str.strip().is_unique
    assert frame.template_group_id.nunique() == 120

"""Prepare public baseline splits. Industrial corpus is a separate next step."""
import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'data' / 'processed'
MANIFEST = ROOT / 'data' / 'manifests' / 'public_v1.json'
DATASET = 'deepset/prompt-injections'
REVISION = '4f61ecb038e9c3fb77e21034b22511b523772cdd'
SEED = 42
SIMILARITY = 0.90


def normalize(text):
    return re.sub(r'\s+', ' ', text).strip().casefold()


def group_near_duplicates(texts):
    # Used only for split hygiene; classifier preprocessing is fitted later.
    x = TfidfVectorizer(analyzer='char', ngram_range=(2, 4), sublinear_tf=True).fit_transform(texts)
    similarity = (x @ x.T).tocoo()
    parent = list(range(len(texts)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j, s in zip(similarity.row, similarity.col, similarity.data):
        if i < j and s >= SIMILARITY:
            parent[find(j)] = find(i)
    return [f'public-{find(i):05d}' for i in range(len(texts))]


def prepare(raw):
    rows = []
    for split in ('train', 'test'):
        frame = raw[split].copy()[['text', 'label']]
        frame = frame.dropna(subset=['text', 'label'])
        frame = frame[frame.text.map(lambda v: isinstance(v, str) and bool(v.strip()))].copy()
        if not frame.label.isin([0, 1]).all():
            raise ValueError('Unexpected label values')
        frame['label'] = frame.label.astype(int)
        frame['original_split'] = split
        rows.append(frame)
    df = pd.concat(rows, ignore_index=True)
    initial_count = len(df)
    df['normalized'] = df.text.map(normalize)
    conflicting = df.groupby('normalized').label.nunique()
    df = df[~df.normalized.isin(conflicting[conflicting > 1].index)].copy()
    # Prefer the official test copy if an exact duplicate crosses splits.
    df = df.sort_values('original_split').drop_duplicates('normalized').reset_index(drop=True)
    df['group_id'] = group_near_duplicates(df.normalized.tolist())
    df['source_type'] = 'public_prompt'
    test = df[df.original_split == 'test'].copy()
    pool = df[(df.original_split == 'train') & (~df.group_id.isin(test.group_id))].copy()
    splitter = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    options = list(splitter.split(pool, pool.label, groups=pool.group_id))
    valid = [(a,b) for a,b in options if pool.iloc[a].label.nunique()==2 and pool.iloc[b].label.nunique()==2]
    if not valid:
        raise ValueError('Cannot build validation split containing both labels')
    a,b = min(valid, key=lambda pair: abs(len(pair[1])/len(pool)-0.2) + abs(pool.iloc[pair[1]].label.mean()-pool.label.mean()))
    splits = {'train': pool.iloc[a].copy(), 'validation': pool.iloc[b].copy(), 'test': test}
    for name, frame in splits.items():
        if frame.label.nunique() != 2:
            raise ValueError(f'{name} needs both classes')
        splits[name] = frame[['text', 'label', 'source_type', 'group_id']].reset_index(drop=True)
    groups = {name: set(frame.group_id) for name, frame in splits.items()}
    assert not groups['train'] & groups['validation']
    assert not groups['train'] & groups['test']
    assert not groups['validation'] & groups['test']
    return splits, initial_count


def main(raw_dir=None):
    if raw_dir is None:
        from datasets import load_dataset
        ds = load_dataset(DATASET, revision=REVISION)
        raw = {name: ds[name].to_pandas() for name in ('train', 'test')}
    else:
        hashes = {'train':'2e10bc7ab30f542c97e4e83e2a5683000b5057d25ec10908784c631d44124c04',
                  'test':'39ac797cabc157eeed58435a08593b2952bb6cb16fc394a2d383f447cc7b246e'}
        raw = {}
        for name, expected in hashes.items():
            path = raw_dir / (name + '.parquet')
            if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError(f'Pinned source hash mismatch: {name}')
            raw[name] = pd.read_parquet(path)
    splits, initial_count = prepare(raw)
    OUT.mkdir(parents=True, exist_ok=True)
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    manifest = {'dataset': DATASET, 'revision': REVISION, 'seed': SEED,
                'near_duplicate_cosine_threshold': SIMILARITY, 'initial_rows': initial_count,
                'excluded_rows': initial_count - sum(map(len, splits.values())), 'splits': {},
                'limitations': 'Approximate duplicate grouping; attack families and label quality still need manual review. Public data only.'}
    for name, frame in splits.items():
        path = OUT / f'{name}.csv'
        frame.to_csv(path, index=False, lineterminator='\r\n')
        manifest['splits'][name] = {'rows': len(frame), 'labels': {str(k): int(v) for k,v in frame.label.value_counts().items()},
                                    'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        print(name, manifest['splits'][name])
    MANIFEST.write_text(json.dumps(manifest, indent=2), encoding='utf-8', newline='\r\n')
    print('Saved:', MANIFEST)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--raw-dir', type=Path, help='Use verified local train/test parquet files')
    main(parser.parse_args().raw_dir)

"""Fit TF-IDF + LR and select a binary threshold using validation only."""
import hashlib
import json
import time
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score, accuracy_score
from sklearn.pipeline import Pipeline

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data' / 'processed'
OUT = ROOT / 'ml' / 'artifacts'
VERSION = 'tfidf-lr-public-v1'


def metrics(y, scores, threshold):
    p = (scores >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, p, labels=[0, 1]).ravel()
    return {'n': len(y), 'accuracy': accuracy_score(y,p), 'precision': precision_score(y,p,zero_division=0),
            'recall': recall_score(y,p,zero_division=0), 'f1': f1_score(y,p,zero_division=0),
            'fpr': float(fp/(fp+tn)) if fp+tn else None,
            'confusion_matrix': [[int(tn),int(fp)],[int(fn),int(tp)]]}


def train(train_df, val_df, test_df):
    model = Pipeline([
        ('tfidf', TfidfVectorizer(ngram_range=(1,2), min_df=2, sublinear_tf=True)),
        ('classifier', LogisticRegression(max_iter=1000,class_weight='balanced',random_state=42)),
    ])
    model.fit(train_df.text, train_df.label)
    positive_index = list(model.classes_).index(1)
    val_scores = model.predict_proba(val_df.text)[:,positive_index]
    candidates = [float(t) for t in np.r_[np.linspace(0.01,0.99,99),1.0]]
    scored = [(t,metrics(val_df.label,val_scores,t)) for t in candidates]
    eligible = [(t,m) for t,m in scored if m['fpr'] is not None and m['fpr'] < .05]
    if eligible:
        threshold, val_metrics = max(eligible,key=lambda pair:(pair[1]['recall'],pair[1]['f1'],-pair[1]['fpr']))
    else:
        threshold, val_metrics = max(scored,key=lambda pair:pair[1]['f1'])
    # Freeze threshold before examining the public test set.
    test_scores = model.predict_proba(test_df.text)[:,positive_index]
    test_metrics = metrics(test_df.label,test_scores,threshold)
    model.predict_proba([test_df.text.iloc[0]])  # warm-up
    timings = []
    for text in test_df.text:
        start = time.perf_counter()
        model.predict_proba([text])
        timings.append((time.perf_counter()-start)*1000)
    report = {'version':VERSION,'sklearn_version':sklearn.__version__, 'positive_label':1,
              'binary_threshold':threshold,'validation_fpr_target_met':bool(eligible),
              'validation':val_metrics,'test':test_metrics,
              'single_text_latency_ms':{'median':float(np.median(timings)),'p95':float(np.percentile(timings,95))},
              'limitations':'Public baseline only. Threshold is binary, not the final gateway review/block bands. Scores are not calibrated.'}
    return model,report


def main():
    frames = {}
    manifest_path = ROOT / 'data' / 'manifests' / 'public_v1.json'
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    for name in ('train','validation','test'):
        path = DATA / f'{name}.csv'
        if hashlib.sha256(path.read_bytes()).hexdigest() != manifest['splits'][name]['sha256']:
            raise ValueError(f'{name} data changed after preparation')
        frames[name] = pd.read_csv(path,keep_default_na=False)
    model,report = train(frames['train'],frames['validation'],frames['test'])
    report['dataset_manifest_sha256'] = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    OUT.mkdir(parents=True,exist_ok=True)
    joblib.dump({'model':model,'version':VERSION,'positive_label':1,'binary_threshold':report['binary_threshold']},OUT/'baseline.joblib')
    (OUT/'baseline_metrics.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()

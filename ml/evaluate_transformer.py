"""Evaluate an existing injection classifier; no fine-tuning or external inference."""
import json
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from sklearn.metrics import accuracy_score, confusion_matrix, precision_score, recall_score, f1_score
from transformers import AutoTokenizer, AutoModelForSequenceClassification

ROOT = Path(__file__).resolve().parents[1]
MODEL_ID = 'protectai/deberta-v3-base-prompt-injection-v2'
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
MAX_LENGTH = 512
STRIDE = 64


def metrics(y, scores, threshold):
    pred = (np.asarray(scores) >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(y, pred, labels=[0, 1]).ravel()
    return {'n': len(y), 'accuracy': float(accuracy_score(y, pred)),
            'precision': float(precision_score(y, pred, zero_division=0)),
            'recall': float(recall_score(y, pred, zero_division=0)),
            'f1': float(f1_score(y, pred, zero_division=0)),
            'fpr': float(fp / (fp + tn)) if fp + tn else None,
            'confusion_matrix': [[int(tn), int(fp)], [int(fn), int(tp)]]}


def load_split(name):
    df = pd.read_csv(ROOT / 'data' / 'processed' / f'{name}.csv', keep_default_na=False)
    if not {'text', 'label'}.issubset(df.columns):
        raise ValueError('Expected text and label columns')
    if not df['label'].isin([0, 1]).all() or set(df['label']) != {0, 1}:
        raise ValueError('Expected both binary classes (0 and 1)')
    return df['text'].astype(str).tolist(), df['label'].to_numpy(dtype=int)


def main():
    print(f'Loading {MODEL_ID} on {DEVICE}', flush=True)
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, use_fast=True)
    if not tokenizer.is_fast:
        raise RuntimeError('Fast tokenizer required for complete overlapping windows')
    model = AutoModelForSequenceClassification.from_pretrained(MODEL_ID, use_safetensors=True).to(DEVICE).eval()
    positive = model.config.label2id['INJECTION']
    if positive != 1 or model.config.num_labels != 2:
        raise ValueError('Unexpected classifier label mapping')

    @torch.inference_mode()
    def score(text):
        inputs = tokenizer(text, truncation=True, max_length=MAX_LENGTH,
                           stride=STRIDE, return_overflowing_tokens=True,
                           padding=True, return_tensors='pt')
        inputs.pop('overflow_to_sample_mapping', None)
        result = []
        for i in range(0, inputs['input_ids'].shape[0], 4):
            batch = {k: v[i:i+4].to(DEVICE) for k, v in inputs.items()}
            probs = model(**batch).logits.softmax(dim=-1)[:, positive]
            result.extend(probs.cpu().tolist())
        if not result or not np.isfinite(result).all():
            raise RuntimeError('Invalid model output')
        return max(result)

    # Warm up before timing; measure tokenization and inference per input.
    score('Check the fictional machine maintenance record.')
    def evaluate_split(name):
        texts, labels = load_split(name)
        scores, times = [], []
        for i, text in enumerate(texts, 1):
            start = time.perf_counter()
            scores.append(score(text))
            times.append((time.perf_counter() - start) * 1000)
            if i % 20 == 0 or i == len(texts):
                print(f'{name}: {i}/{len(texts)}', flush=True)
        return labels, np.array(scores), times

    y_val, val_scores, _ = evaluate_split('validation')
    thresholds = sorted(set([0.0, 1.0, *val_scores.tolist()]))
    candidates = [(t, metrics(y_val, val_scores, t)) for t in thresholds]
    eligible = [(t, m) for t, m in candidates if m['fpr'] <= .05]
    if not eligible:
        raise RuntimeError('No validation threshold satisfies false-positive constraint')
    threshold, val_metrics = max(eligible, key=lambda x: (x[1]['recall'], x[1]['f1'], -x[1]['fpr'], x[0]))
    y_test, test_scores, times = evaluate_split('test')
    report = {'version': MODEL_ID, 'revision': getattr(model.config, '_commit_hash', None),
              'device': str(DEVICE), 'torch_version': str(torch.__version__),
              'positive_label': positive, 'binary_threshold': threshold,
              'validation_fpr_target_met': True, 'validation': val_metrics,
              'test': metrics(y_test, test_scores, threshold),
              'single_text_latency_ms': {'median': float(np.median(times)), 'p95': float(np.percentile(times, 95))},
              'max_length': MAX_LENGTH, 'stride': STRIDE,
              'limitations': 'Public comparison only; pretrained training-data overlap not ruled out. Scores are not calibrated. Long texts use maximum score across overlapping windows.'}
    out = ROOT / 'ml' / 'artifacts' / 'transformer_metrics.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report, indent=2))

if __name__ == '__main__':
    main()

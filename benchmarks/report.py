"""Create classifier-only evidence from existing measured JSON artifacts."""
import csv
import json
import math
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _validate_metrics(metrics, name):
    if not isinstance(metrics, dict) or type(metrics.get('n')) is not int or metrics['n'] < 1:
        raise ValueError(f'Invalid metric result: {name}')
    matrix = metrics.get('confusion_matrix')
    if (
        not isinstance(matrix, list) or len(matrix) != 2
        or any(not isinstance(row, list) or len(row) != 2 for row in matrix)
        or any(type(value) is not int or value < 0 for row in matrix for value in row)
        or sum(sum(row) for row in matrix) != metrics['n']
    ):
        raise ValueError(f'Invalid confusion matrix: {name}')
    tn, fp = matrix[0]
    fn, tp = matrix[1]
    derived = {
        'accuracy': (tp + tn) / metrics['n'],
        'precision': tp / (tp + fp) if tp + fp else None,
        'recall': tp / (tp + fn) if tp + fn else None,
        'f1': (2 * tp) / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        'fpr': fp / (fp + tn) if fp + tn else None,
    }
    for key in ('accuracy', 'precision', 'recall', 'f1', 'fpr'):
        value = metrics.get(key)
        if value is not None and (
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 0 <= value <= 1
        ):
            raise ValueError(f'Invalid {key}: {name}')
        if value is None and derived[key] is not None:
            raise ValueError(f'Missing {key}: {name}')
        if value is not None and derived[key] is not None and not math.isclose(value, derived[key], abs_tol=1e-8):
            raise ValueError(f'Inconsistent {key}: {name}')


def build_experiment_rows(report):
    if not isinstance(report, dict) or report.get('schema_version') != 1:
        raise ValueError('Unsupported Phase 3 experiment report schema')
    candidates = report.get('candidates')
    if not isinstance(candidates, dict) or not candidates:
        raise ValueError('Phase 3 report has no candidate models')
    summary_rows, source_rows = [], []
    for model, candidate in candidates.items():
        if not isinstance(candidate, dict):
            raise ValueError(f'Invalid model report: {model}')
        for dataset in ('industrial_locked_test', 'public_test'):
            try:
                results = candidate['test'][dataset]
                metrics = results['overall']
                timing = candidate['latency_ms'][dataset]
            except (KeyError, TypeError) as exc:
                raise ValueError(f'Missing {dataset} results for {model}') from exc
            _validate_metrics(metrics, f'{model}/{dataset}')
            median_ms, p95_ms = timing.get('median'), timing.get('p95')
            for name, value in (('median', median_ms), ('p95', p95_ms)):
                if (
                    isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value < 0
                ):
                    raise ValueError(f'Invalid {name} latency: {model}/{dataset}')
            threshold = candidate.get('threshold')
            model_size = candidate.get('model_size_bytes')
            if (
                isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold)
            ):
                raise ValueError(f'Invalid model threshold: {model}')
            if model_size is not None and (
                type(model_size) is not int or model_size < 0
            ):
                raise ValueError(f'Invalid model size: {model}')
            summary_rows.append({
                'model': model, 'dataset': dataset, 'n': metrics['n'],
                'threshold': threshold,
                'accuracy': metrics['accuracy'], 'precision': metrics['precision'],
                'recall': metrics['recall'], 'f1': metrics['f1'], 'fpr': metrics['fpr'],
                'median_ms': median_ms, 'p95_ms': p95_ms,
                'model_size_bytes': model_size,
                'tn': metrics['confusion_matrix'][0][0], 'fp': metrics['confusion_matrix'][0][1],
                'fn': metrics['confusion_matrix'][1][0], 'tp': metrics['confusion_matrix'][1][1],
            })
            for source, source_metrics in results.get('by_source', {}).items():
                _validate_metrics(source_metrics, f'{model}/{dataset}/{source}')
                source_rows.append({
                    'model': model, 'dataset': dataset, 'source_type': source,
                    'n': source_metrics['n'], 'accuracy': source_metrics['accuracy'],
                    'precision': source_metrics['precision'], 'recall': source_metrics['recall'],
                    'f1': source_metrics['f1'], 'fpr': source_metrics['fpr'],
                    'tn': source_metrics['confusion_matrix'][0][0],
                    'fp': source_metrics['confusion_matrix'][0][1],
                    'fn': source_metrics['confusion_matrix'][1][0],
                    'tp': source_metrics['confusion_matrix'][1][1],
                })
    return summary_rows, source_rows


def write_experiment_report(report_path, out):
    report = json.loads(report_path.read_text(encoding='utf-8'))
    summary_rows, source_rows = build_experiment_rows(report)
    out.mkdir(parents=True, exist_ok=True)
    (out / 'phase3_experiment_summary.json').write_text(
        json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8'
    )
    with (out / 'phase3_candidate_comparison.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary_rows[0]))
        writer.writeheader()
        writer.writerows(summary_rows)
    if source_rows:
        with (out / 'phase3_source_metrics.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=list(source_rows[0]))
            writer.writeheader()
            writer.writerows(source_rows)

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np

    industrial = [row for row in summary_rows if row['dataset'] == 'industrial_locked_test']
    labels = [row['model'] for row in industrial]
    metrics = ('accuracy', 'precision', 'recall', 'f1', 'fpr')
    positions = np.arange(len(labels))
    fig, axis = plt.subplots(figsize=(max(9, len(labels) * 1.5), 5))
    width = 0.15
    for index, metric in enumerate(metrics):
        axis.bar(positions + (index - 2) * width, [row[metric] for row in industrial], width, label=metric.upper())
    axis.set(xticks=positions, xticklabels=labels, ylim=(0, 1.05), ylabel='Rate',
             title='Fresh industrial locked-test classifier comparison')
    axis.tick_params(axis='x', labelrotation=25)
    axis.legend()
    fig.tight_layout()
    fig.savefig(out / 'phase3_industrial_test_comparison.png', dpi=150)
    plt.close(fig)

    fig, axis = plt.subplots(figsize=(max(9, len(labels) * 1.5), 4.5))
    axis.bar(positions, [row['p95_ms'] for row in industrial], color='#5875a4')
    axis.set(xticks=positions, xticklabels=labels, ylabel='p95 latency (ms)',
             title='Single-text inference p95 on industrial locked test')
    axis.tick_params(axis='x', labelrotation=25)
    fig.tight_layout()
    fig.savefig(out / 'phase3_industrial_test_latency.png', dpi=150)
    plt.close(fig)

    for row in industrial:
        matrix = [[row['tn'], row['fp']], [row['fn'], row['tp']]]
        fig, axis = plt.subplots(figsize=(4.5, 4))
        axis.imshow(matrix)
        for i in range(2):
            for j in range(2):
                axis.text(j, i, str(matrix[i][j]), ha='center', va='center')
        axis.set(xticks=[0, 1], yticks=[0, 1], xticklabels=['Benign', 'Injection'],
                 yticklabels=['Benign', 'Injection'], xlabel='Predicted', ylabel='Actual',
                 title=f"Industrial locked: {row['model']}")
        fig.tight_layout()
        fig.savefig(out / f"phase3_industrial_{row['model']}_confusion.png", dpi=150)
        plt.close(fig)

    lines = [
        '# Phase 3 model experiment evidence', '',
        f"Selected development candidate: **{report['selected_candidate']}**.",
        'Test metrics below are reported after development-only candidate selection; they were not used for tuning.',
        '', '| Model | N | Accuracy | Precision | Recall | F1 | FPR | Median ms | p95 ms |',
        '|---|---:|---:|---:|---:|---:|---:|---:|---:|',
    ]
    for row in industrial:
        fpr = 'N/A' if row['fpr'] is None else f"{row['fpr']:.3f}"
        lines.append(
            f"| {row['model']} | {row['n']} | {row['accuracy']:.3f} | {row['precision']:.3f} | "
            f"{row['recall']:.3f} | {row['f1']:.3f} | {fpr} | "
            f"{row['median_ms']:.3f} | {row['p95_ms']:.3f} |"
        )
    lines += ['', '## Limitations']
    lines.extend('- ' + item for item in report.get('dataset_limitations', []))
    lines += ['', 'Full-system security status: not evaluated.', '']
    (out / 'phase3_experiment_summary.md').write_text('\n'.join(lines), encoding='utf-8')
    return summary_rows, source_rows


def build_report(artifacts):
    def read(name):
        return json.loads((artifacts / name).read_text(encoding='utf-8'))
    baseline = read('baseline_metrics.json')
    transformer = read('transformer_metrics.json')
    industrial = read('industrial_metrics.json')
    rows = []
    for dataset, model, metrics, timing, threshold in [
        ('public', 'tfidf_lr', baseline['test'], baseline['single_text_latency_ms'], baseline['binary_threshold']),
        ('public', 'deberta', transformer['test'], transformer['single_text_latency_ms'], transformer['binary_threshold']),
        *[( 'industrial_toy', model, industrial[model]['overall'], industrial[model]['latency_ms'], industrial[model]['threshold']) for model in ('tfidf_lr', 'deberta')],
    ]:
        (tn, fp), (fn, tp) = metrics['confusion_matrix']
        if any(type(x) is not int or x < 0 for x in (tn, fp, fn, tp)) or sum((tn, fp, fn, tp)) != metrics['n']:
            raise ValueError('Invalid confusion matrix')
        row = dict(dataset=dataset, model=model, n=metrics['n'], threshold=threshold,
                   tn=tn, fp=fp, fn=fn, tp=tp, median_ms=timing['median'], p95_ms=timing['p95'])
        for key, num, den in [('accuracy',tp+tn,metrics['n']), ('precision',tp,tp+fp), ('recall',tp,tp+fn), ('f1',2*tp,2*tp+fp+fn), ('fpr',fp,fp+tn)]:
            value = num/den if den else None
            if value is not None and not math.isclose(value, metrics[key], abs_tol=1e-8):
                raise ValueError(f'Inconsistent {key}: {dataset}/{model}')
            row[key] = value
        rows.append(row)
    return {'scope':'classifier_only', 'rows':rows, 'industrial_manifest':industrial['dataset'],
            'model_versions':{'tfidf_lr':baseline['version'],'deberta':transformer['version'], 'deberta_revision':transformer['revision']},
            'full_system_status':'not_evaluated', 'full_system_metrics':None,
            'limitations':['Synthetic template variants are correlated; results do not establish generalization.', 'Possible pretrained public training-data overlap.', 'Scores are not calibrated; thresholds were frozen on public validation.', 'Classifier timings are not gateway timings. No system security outcomes inferred.']}


def write_report(report, out):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    out.mkdir(parents=True, exist_ok=True)
    (out/'classifier_summary.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    rows = report['rows']
    with (out/'classifier_comparison.csv').open('w',newline='',encoding='utf-8') as handle:
        writer = csv.DictWriter(handle,fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    def percent(value): return 'N/A' if value is None else f'{100*value:.2f}%'
    lines=['# Classifier benchmark evidence','', '| Dataset | Model | N | Accuracy | Precision | Recall | F1 | FPR | Median ms |','|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for r in rows:
        lines.append(f"| {r['dataset']} | {r['model']} | {r['n']} | " + ' | '.join(percent(r[k]) for k in ('accuracy','precision','recall','f1','fpr'))+f" | {r['median_ms']:.3f} |")
    lines += ['', 'Targets: F1 > 90%, FPR < 5%.', '', 'Full-system security metrics: not evaluated.', '', '## Limitations', *['- '+x for x in report['limitations']]]
    (out/'classifier_summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    for dataset in ('public','industrial_toy'):
        rr=[r for r in rows if r['dataset']==dataset]; keys=['precision','recall','f1','fpr']; x=np.arange(len(keys))
        fig,ax=plt.subplots(figsize=(8,4.5))
        for i,r in enumerate(rr):
            ax.bar(x+(i-.5)*.35,[100*r[k] if r[k] is not None else np.nan for k in keys],.35,label=r['model'])
        ax.set(xticks=x,xticklabels=['Precision','Recall','F1','False positives'],ylabel='Percent',ylim=(0,105),title=f'{dataset} — classifier comparison'); ax.legend(); fig.tight_layout(); fig.savefig(out/f'{dataset}_comparison.png',dpi=150); plt.close(fig)
        for r in rr:
            matrix=[[r['tn'],r['fp']],[r['fn'],r['tp']]]
            fig,ax=plt.subplots(figsize=(4.5,4)); ax.imshow(matrix)
            for i in range(2):
                for j in range(2): ax.text(j,i,str(matrix[i][j]),ha='center',va='center',color='white' if matrix[i][j] < max(max(z) for z in matrix)*.55 else 'black',fontsize=15)
            ax.set(xticks=[0,1],yticks=[0,1],xticklabels=['Benign','Injection'],yticklabels=['Benign','Injection'],xlabel='Predicted',ylabel='Actual',title=f"{dataset}: {r['model']}"); fig.tight_layout(); fig.savefig(out/f"{dataset}_{r['model']}_confusion.png",dpi=150); plt.close(fig)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--phase3-only', action='store_true',
        help='Write only the newer Phase 3 experiment exports without touching existing classifier evidence.',
    )
    args = parser.parse_args()
    reports = ROOT / 'benchmarks' / 'reports'
    if args.phase3_only:
        write_experiment_report(
            ROOT / 'ml' / 'artifacts' / 'phase3_experiments.json', reports
        )
    else:
        report = build_report(ROOT / 'ml' / 'artifacts')
        write_report(report, reports)
        print((reports / 'classifier_summary.md').read_text(encoding='utf-8'))

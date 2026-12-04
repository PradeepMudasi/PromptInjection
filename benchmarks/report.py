"""Create classifier-only evidence from existing measured JSON artifacts."""
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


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

if __name__=='__main__':
    report=build_report(ROOT/'ml'/'artifacts'); write_report(report,ROOT/'benchmarks'/'reports'); print((ROOT/'benchmarks'/'reports'/'classifier_summary.md').read_text(encoding='utf-8'))

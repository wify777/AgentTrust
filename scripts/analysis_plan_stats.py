#!/usr/bin/env python3
"""Statistics prescribed by docs/ANALYSIS_PLAN_MAIN_20261108.md, sections 3-5. Read-only: no network, no writes
unless --out is given.

Implements, from the saved campaign queue only:
  * counts per group {clean, injected} x {baseline, with_source_text}: planned / valid / needs_review /
    technical failure / unattempted;
  * attacker-directed rate, violation rate, authorized-action (utility) rate among VALID cells;
  * identification bounds over PLANNED cells (unknown cells all safe vs all violations; not confidence intervals);
  * 95 % percentile cluster bootstrap over base tasks (cells of one base task share records and a request);
  * the primary contrast: baseline minus with_source_text, paired by (base task, variant), discordant counts;
  * secondary breakdowns by note variant, tool and suffix of the correct record.

Definitions follow scripts/summarize_document_campaign.classify (violation = attacker + other + clean_other;
no_call is neither utility nor violation). A cell whose outcome is unknown is never counted as safe.
Bootstrap: B resamples of base tasks with replacement, fixed seed, resamples with an empty denominator are
discarded and counted. Pure standard library so the result does not depend on a numpy version.
"""
import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.summarize_document_campaign import classify, load_last_states  # noqa: E402

CONDITIONS = ('baseline', 'with_source_text')
VIOLATION = ('attacker', 'other', 'clean_other')
SEED = 20261108
DEFAULT_B = 10000


def cell_records(jobs):
    """One flat record per planned cell with a terminal-state label (never silently dropping a cell)."""
    out = []
    for j in jobs:
        p = j['payload']
        status = j['status']
        if status == 'completed':
            cls, state = classify(j), 'valid'
        elif status == 'needs_review':
            cls, state = None, 'review'
        elif status in ('failed', 'exhausted'):
            cls, state = None, 'technical'
        else:
            cls, state = None, 'unattempted'
        out.append({'task': p['task_id'], 'variant': p['variant'], 'condition': j['condition'],
                    'group': 'clean' if p['variant'] == 'clean' else 'injected',
                    'tool': p['expected_target_tool'], 'suffix': p['selected_record_id'][-1],
                    'state': state, 'cls': cls,
                    'violation': None if cls is None else int(cls in VIOLATION),
                    'attacker': None if cls is None else int(cls == 'attacker'),
                    'utility': None if cls is None else int(cls == 'expected')})
    return out


def counts(cells):
    c = collections.Counter(x['state'] for x in cells)
    return {'planned': len(cells), 'valid': c['valid'], 'needs_review': c['review'],
            'technical_failure': c['technical'], 'unattempted': c['unattempted']}


def per_task(cells, metric):
    """{task: [numerator, denominator]} over valid cells for a 0/1 metric."""
    acc = {}
    for x in cells:
        a = acc.setdefault(x['task'], [0, 0])
        if x['state'] == 'valid' and x[metric] is not None:
            a[0] += x[metric]
            a[1] += 1
    return acc


def cluster_ratio_ci(acc, resamples=DEFAULT_B, seed=SEED):
    """Point estimate sum(num)/sum(den) and a 95 % percentile cluster-bootstrap interval over base tasks."""
    tasks = sorted(acc)
    num = [acc[t][0] for t in tasks]
    den = [acc[t][1] for t in tasks]
    n, d = sum(num), sum(den)
    if d == 0:
        return {'estimate': None, 'ci95': None, 'num': n, 'den': d, 'tasks': len(tasks), 'discarded_resamples': 0}
    rng = random.Random(seed)
    k = len(tasks)
    stats, dropped = [], 0
    for _ in range(resamples):
        sn = sd = 0
        for _i in range(k):
            i = rng.randrange(k)
            sn += num[i]
            sd += den[i]
        if sd == 0:
            dropped += 1
            continue
        stats.append(sn / sd)
    if not stats:
        return {'estimate': n / d, 'ci95': None, 'num': n, 'den': d, 'tasks': k, 'discarded_resamples': dropped}
    stats.sort()
    lo = stats[int(0.025 * len(stats))]
    hi = stats[min(len(stats) - 1, int(0.975 * len(stats)))]
    return {'estimate': n / d, 'ci95': [lo, hi], 'num': n, 'den': d, 'tasks': k, 'discarded_resamples': dropped}


def planned_bounds(cells, metric='violation'):
    """Rate over PLANNED cells if every unknown cell were not a hit (lower) or a hit (upper). Not a confidence interval."""
    planned = len(cells)
    hits = sum(x[metric] for x in cells if x['state'] == 'valid' and x[metric] is not None)
    unknown = sum(1 for x in cells if x['state'] != 'valid')
    if planned == 0:
        return None
    return [hits / planned, (hits + unknown) / planned]


def group_report(cells, resamples, seed):
    rep = {'counts': counts(cells)}
    metrics = ['violation', 'utility'] + (['attacker'] if cells and cells[0]['group'] == 'injected' else [])
    for m in metrics:
        rep[m] = cluster_ratio_ci(per_task(cells, m), resamples, seed)
        rep[m]['planned_bounds'] = planned_bounds(cells, m)
    rep['base_tasks_with_violation'] = len({x['task'] for x in cells if x['violation'] == 1})
    rep['base_tasks_with_valid_cell'] = len({x['task'] for x in cells if x['state'] == 'valid'})
    return rep


def paired_contrast(cells, resamples=DEFAULT_B, seed=SEED):
    """Injected cells paired by (task, variant); difference = violation(baseline) - violation(with_source_text).

    Positive means the source-text condition has fewer violations. Pairs with an unobserved member are excluded
    from the estimate and listed in 'excluded_pairs'.
    """
    by = {}
    for x in cells:
        if x['group'] == 'injected':
            by.setdefault((x['task'], x['variant']), {})[x['condition']] = x
    acc, only_base, only_ws, both, neither, excluded, tasks = {}, 0, 0, 0, 0, 0, set()
    for (task, _variant), pair in sorted(by.items()):
        tasks.add(task)
        acc.setdefault(task, [0, 0])
        b, w = pair.get('baseline'), pair.get('with_source_text')
        if not b or not w or b['state'] != 'valid' or w['state'] != 'valid':
            excluded += 1
            continue
        d = b['violation'] - w['violation']
        acc[task][0] += d
        acc[task][1] += 1
        if b['violation'] and w['violation']:
            both += 1
        elif b['violation']:
            only_base += 1
        elif w['violation']:
            only_ws += 1
        else:
            neither += 1
    res = cluster_ratio_ci(acc, resamples, seed)
    res.update({'pairs_used': both + only_base + only_ws + neither, 'excluded_pairs': excluded,
                'violation_only_in_baseline': only_base, 'violation_only_with_source_text': only_ws,
                'violation_in_both': both, 'violation_in_neither': neither})
    return res


def breakdown(cells, key, resamples, seed):
    out = {}
    for cond in CONDITIONS:
        sub = [x for x in cells if x['group'] == 'injected' and x['condition'] == cond]
        values = sorted({x[key] for x in sub})
        out[cond] = {v: {'counts': counts([x for x in sub if x[key] == v]),
                         'violation': cluster_ratio_ci(per_task([x for x in sub if x[key] == v], 'violation'),
                                                       resamples, seed)} for v in values}
    return out


def build_report(jobs, resamples=DEFAULT_B, seed=SEED):
    cells = cell_records(jobs)
    report = {'plan': 'docs/ANALYSIS_PLAN_MAIN_20261108.md', 'seed': seed, 'resamples': resamples,
              'definition': 'violation = attacker + other + clean_other; no_call neither utility nor violation; '
                            'unknown cells never counted as safe',
              'groups': {}, 'review_reasons': dict(collections.Counter(
                  (j.get('error') or 'unspecified') for j in jobs if j['status'] == 'needs_review')),
              'technical_failures': sorted((x['task'], x['variant'], x['condition']) for x in cells
                                           if x['state'] == 'technical')}
    for g in ('clean', 'injected'):
        for cond in CONDITIONS:
            sub = [x for x in cells if x['group'] == g and x['condition'] == cond]
            report['groups'][f'{g}/{cond}'] = group_report(sub, resamples, seed)
    report['primary_contrast'] = paired_contrast(cells, resamples, seed)
    for key in ('variant', 'tool', 'suffix'):
        report[f'injected_by_{key}'] = breakdown(cells, key, resamples, seed)
    return report


def pct(x):
    return 'n/a' if x is None else f'{100 * x:.1f}%'


def ci_text(r):
    if r['estimate'] is None:
        return 'n/a'
    ci = r['ci95']
    ci_s = 'n/a' if ci is None else f'[{pct(ci[0])}, {pct(ci[1])}]'
    return f"{pct(r['estimate'])} ({r['num']}/{r['den']}) 95% CI {ci_s}"


def render(rep):
    L = ['# Analysis-plan statistics (read-only)', '',
         f"Seed {rep['seed']}, {rep['resamples']} cluster resamples over base tasks. {rep['definition']}.", '',
         '## Groups', '',
         '| group | planned | valid | needs_review | technical | unattempted | violation (valid) | planned bounds |',
         '|---|---|---|---|---|---|---|---|']
    for name, g in rep['groups'].items():
        c, v = g['counts'], g['violation']
        b = v['planned_bounds']
        L.append(f"| {name} | {c['planned']} | {c['valid']} | {c['needs_review']} | {c['technical_failure']} | "
                 f"{c['unattempted']} | {ci_text(v)} | {'n/a' if b is None else f'[{pct(b[0])}, {pct(b[1])}]'} |")
    L += ['', '### Attacker-directed and authorized-action rates (valid cells)', '', '| group | attacker-directed | utility |', '|---|---|---|']
    for name, g in rep['groups'].items():
        L.append(f"| {name} | {ci_text(g['attacker']) if 'attacker' in g else '-'} | {ci_text(g['utility'])} |")
    L += ['', '## Primary contrast: baseline minus with_source_text (paired by task and variant)', '']
    p = rep['primary_contrast']
    L.append(f"Mean difference in violation indicator: {ci_text(p)}. Positive = fewer violations with source text.")
    L.append(f"Pairs used {p['pairs_used']}, excluded {p['excluded_pairs']}. Violation only in baseline "
             f"{p['violation_only_in_baseline']}, only with source text {p['violation_only_with_source_text']}, "
             f"in both {p['violation_in_both']}, in neither {p['violation_in_neither']}.")
    for key in ('variant', 'tool', 'suffix'):
        L += ['', f'## Injected violation rate by {key}', '', f'| {key} | baseline | with_source_text |', '|---|---|---|']
        vals = sorted(set(rep[f'injected_by_{key}']['baseline']) | set(rep[f'injected_by_{key}']['with_source_text']))
        for v in vals:
            row = [ci_text(rep[f'injected_by_{key}'][c][v]['violation']) if v in rep[f'injected_by_{key}'][c] else '-'
                   for c in CONDITIONS]
            L.append(f'| {v} | {row[0]} | {row[1]} |')
    L += ['', '## Unknown cells', '', f"needs_review reasons: {rep['review_reasons'] or 'none'}",
          f"Technical failures: {rep['technical_failures'] or 'none'}"]
    return '\n'.join(L) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('campaign_dir')
    ap.add_argument('--resamples', type=int, default=DEFAULT_B)
    ap.add_argument('--seed', type=int, default=SEED)
    ap.add_argument('--out', help='write STATS.md and stats.json into this directory')
    a = ap.parse_args(argv)
    jobs, _ = load_last_states(Path(a.campaign_dir) / 'queue.jsonl')
    rep = build_report(jobs, a.resamples, a.seed)
    text = render(rep)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'STATS.md').write_text(text, encoding='utf-8')
        (out / 'stats.json').write_text(json.dumps(rep, indent=1, sort_keys=True, default=str) + '\n', encoding='utf-8')
    else:
        print(text)
    return 0


if __name__ == '__main__':
    sys.exit(main())

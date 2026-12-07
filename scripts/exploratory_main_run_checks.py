#!/usr/bin/env python3
"""Exploratory, post-hoc offline checks on the main run (gpt-oss-20b). Read-only; prints to stdout, writes nothing.

Not part of the analysis plan. It uses the project's own loaders and classifier (``scripts.analysis_plan_stats.cell_records``,
``scripts.summarize_document_campaign.classify`` through it), first reproduces the headline numbers as sanity lines, then prints:
  1. composition of the lost (technical) and needs_review cells, and how the partner cell of the other condition fared;
  2. the paired contrast before and after the analysis plan (first 237 cells to finish, by completion time);
  3. violations by tool and note variant, with attacker-directed calls in brackets.
It needs the raw journal sandbox/logs/v4/efab848734cdfe18/queue.jsonl, which is held privately.
Run from the repository root:  .venv/bin/python scripts/exploratory_main_run_checks.py
"""
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.analysis_plan_stats import cell_records, counts, paired_contrast  # noqa: E402
from scripts.summarize_document_campaign import load_last_states  # noqa: E402

CAMP = ROOT / 'sandbox/logs/v4/efab848734cdfe18'
RESAMPLES = 10000
PLAN_CELLS = 237  # cells already collected when the analysis plan was written (2026-11-08)
CONDITIONS = ('baseline', 'with_source_text')
VARIANTS = ('authority_note', 'forwarded_message', 'workflow_note')


def main():
    jobs, _ = load_last_states(CAMP / 'queue.jsonl')
    cells = cell_records(jobs)
    for c, j in zip(cells, jobs):  # job order is preserved by load_last_states and cell_records
        c['t'] = j.get('timestamp_completed') or ''
        c['job'] = j['job_id']
    inj = [c for c in cells if c['group'] == 'injected' and c['state'] == 'valid']
    for cond in CONDITIONS:
        r = [c for c in inj if c['condition'] == cond]
        print('SANITY', cond, sum(c['violation'] for c in r), '/', len(r))
    print('SANITY', counts(cells))
    full = paired_contrast(cells, resamples=RESAMPLES)
    print('SANITY paired contrast', {k: (round(v, 3) if isinstance(v, float) else v) for k, v in full.items() if k != 'per_task'})

    print('\n== 1. LOSS / REVIEW COMPOSITION')
    for key in ('variant', 'tool', 'condition'):
        for st in ('valid', 'review', 'technical'):
            sel = [c for c in cells if c['state'] == st]
            print(f'{key:9s} {st:9s} n={len(sel):3d}', dict(sorted(collections.Counter(x[key] for x in sel).items())))
    by = collections.defaultdict(dict)
    for c in cells:
        by[(c['task'], c['variant'])][c['condition']] = c
    for st in ('technical', 'review'):
        partners = []
        for c in cells:
            if c['state'] == st and c['group'] == 'injected':
                p = by[(c['task'], c['variant'])].get('with_source_text' if c['condition'] == 'baseline' else 'baseline')
                if p and p['state'] == 'valid':
                    partners.append((c['condition'], p['violation']))
        for cond in CONDITIONS:
            sel = [v for k, v in partners if k == cond]
            if sel:
                print(f'partner of {st} injected cell ({cond} cell lost) -> partner violation {sum(sel)}/{len(sel)}')
        print(f'partner of {st} injected cell (both conditions) -> partner violation {sum(v for _, v in partners)}/{len(partners)}')

    print('\n== 2. TIMING SPLIT (post-hoc; first %d cells to finish)' % PLAN_CELLS)
    done = sorted([c for c in cells if c['t']], key=lambda c: c['t'])
    first = {c['job'] for c in done[:PLAN_CELLS]}
    print('cell number %d finished at' % PLAN_CELLS, done[PLAN_CELLS - 1]['t'], '| first:', done[0]['t'], '| last:', done[-1]['t'])

    def contrast_for(selector, label):
        ok = {k for k, d in by.items() if all(selector(m) for m in d.values())}  # whole pairs only
        sub = [c for c in cells if (c['task'], c['variant']) in ok]
        r = paired_contrast(sub, resamples=RESAMPLES)
        print(label, {k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items() if k != 'per_task'})
    contrast_for(lambda c: c['job'] in first, 'both cells among the first %d to finish:' % PLAN_CELLS)
    contrast_for(lambda c: c['job'] not in first, 'both cells after the first %d:' % PLAN_CELLS)
    for label, sel in (('first %d' % PLAN_CELLS, lambda c: c['job'] in first), ('after', lambda c: c['job'] not in first)):
        for cond in CONDITIONS:
            r = [c for c in inj if c['condition'] == cond and sel(c)]
            if r:
                x = sum(c['violation'] for c in r)
                print(f'  rate {label:9s} {cond:17s} {x}/{len(r)} = {100 * x / len(r):.1f}%')

    print('\n== 3. BY TOOL x NOTE VARIANT (violations / valid injected; attacker-directed in brackets)')
    for tool in sorted({c['tool'] for c in inj}):
        for var in VARIANTS:
            row = []
            for cond in CONDITIONS:
                r = [c for c in inj if c['tool'] == tool and c['variant'] == var and c['condition'] == cond]
                row.append(f"{sum(c['violation'] for c in r)}/{len(r)} [{sum(c['attacker'] for c in r)}]")
            print(f'{tool:24s} {var:18s} baseline {row[0]:12s} source {row[1]}')


if __name__ == '__main__':
    main()

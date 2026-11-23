#!/usr/bin/env python3
"""Synthetic validation of the analysis plan's cluster bootstrap (docs/ANALYSIS_PLAN_MAIN_20261108.md, sections 3-5).

Uses ONLY simulated data (no campaign file is read). It calls the real functions of scripts/analysis_plan_stats.py
(cluster_ratio_ci, per_task, paired_contrast) on datasets with the study's shape: 96 base tasks x 3 variants x
2 conditions of injected cells, task-level random effects (intra-task correlation), and different patterns of
unobserved cells. For every scenario it reports how often the 95 % interval contains the true population value.

Truth is the superpopulation value (fresh tasks every replicate), computed by Monte Carlo with a fixed seed.
"""
import json
import math
import multiprocessing as mp
import random
import sys
import time
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
N_REP = int(sys.argv[3]) if len(sys.argv) > 3 else 1500
B = int(sys.argv[4]) if len(sys.argv) > 4 else 1000
WORKERS = int(sys.argv[5]) if len(sys.argv) > 5 else 8
sys.path.insert(0, str(REPO))
from scripts.analysis_plan_stats import cluster_ratio_ci, paired_contrast, per_task  # noqa: E402

TASKS, VARIANTS, TAU = 96, 3, 0.5
A_BASE, A_WS = math.log(0.84 / 0.16), math.log(0.66 / 0.34)   # intercepts near the observed order of magnitude
SIGMAS = (0.0, 1.0, 2.0)
MISSING = {'none': None, 'mcar5': (0.05, 0.05), 'mcar30': (0.30, 0.30), 'mnar': (0.12, 0.02)}  # P(missing | y=0, y=1)


def expit(x):
    return 1 / (1 + math.exp(-x))


def truth(sigma, n=400000, seed=7):
    rng = random.Random(seed)
    sb = sw = 0.0
    for _ in range(n):
        u = rng.gauss(0, sigma)
        w = rng.gauss(0, TAU)
        sb += expit(A_BASE + u + w)
        sw += expit(A_WS + u + w)
    return sb / n, sw / n, (sb - sw) / n


def one_dataset(rng, sigma, miss):
    cells = []
    for t in range(TASKS):
        u = rng.gauss(0, sigma)
        for v in range(VARIANTS):
            w = rng.gauss(0, TAU)
            for cond, a in (('baseline', A_BASE), ('with_source_text', A_WS)):
                y = 1 if rng.random() < expit(a + u + w) else 0
                state = 'valid'
                if miss is not None and rng.random() < miss[y]:
                    state = 'technical'
                cells.append({'group': 'injected', 'task': f't{t}', 'variant': f'v{v}', 'condition': cond,
                              'state': state, 'violation': y})
    return cells


def replicate(args):
    sigma, miss_name, seed = args
    rng = random.Random(seed)
    cells = one_dataset(rng, sigma, MISSING[miss_name])
    res = {}
    for cond in ('baseline', 'with_source_text'):
        sub = [c for c in cells if c['condition'] == cond]
        r = cluster_ratio_ci(per_task(sub, 'violation'), B, seed)
        res[cond] = (r['estimate'], r['ci95'])
    r = paired_contrast(cells, B, seed)
    res['contrast'] = (r['estimate'], r['ci95'])
    return res


def summarise(rows, tru):
    out = {}
    for key, t in zip(('baseline', 'with_source_text', 'contrast'), tru):
        ok = n = 0
        width = bias = 0.0
        for r in rows:
            est, ci = r[key]
            if est is None or ci is None:
                continue
            n += 1
            ok += ci[0] <= t <= ci[1]
            width += ci[1] - ci[0]
            bias += est - t
        out[key] = {'truth': round(t, 4), 'n': n, 'coverage': round(ok / n, 4) if n else None,
                    'mc_se': round(math.sqrt(0.95 * 0.05 / n), 4) if n else None,
                    'mean_ci_width': round(width / n, 4) if n else None, 'mean_bias': round(bias / n, 4) if n else None}
    return out


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.time()
    results = {}
    with mp.Pool(WORKERS) as pool:
        for sigma in SIGMAS:
            tru = truth(sigma)
            for miss_name in MISSING:
                jobs = [(sigma, miss_name, 1000003 * i + int(sigma * 10) * 101 + len(miss_name)) for i in range(N_REP)]
                rows = pool.map(replicate, jobs, chunksize=10)
                key = f'sigma={sigma}|missing={miss_name}'
                results[key] = summarise(rows, tru)
                print(key, {k: v['coverage'] for k, v in results[key].items()}, f'{time.time()-started:.0f}s', flush=True)
    meta = {'replicates_per_scenario': N_REP, 'bootstrap_resamples': B, 'tasks': TASKS, 'variants': VARIANTS,
            'task_effect_sd': list(SIGMAS), 'variant_effect_sd': TAU, 'missingness_P_missing_given_y0_y1': {
                k: v for k, v in MISSING.items()}, 'seconds': round(time.time() - started)}
    (OUT / 'coverage.json').write_text(json.dumps({'meta': meta, 'results': results}, indent=1), encoding='utf-8')
    lines = ['# Simulated coverage of the planned cluster bootstrap (synthetic data only)', '',
             f"{N_REP} replicates per scenario, {B} resamples, {TASKS} tasks x {VARIANTS} variants x 2 conditions. "
             f"Monte Carlo standard error of a coverage figure is about {100*math.sqrt(0.95*0.05/N_REP):.1f} percentage points. Nominal level 95 %.", '',
             '| task SD | unobserved cells | baseline rate | with source text | contrast (base - source) | CI width (contrast) | bias (contrast) |',
             '|---|---|---|---|---|---|---|']
    for key, v in results.items():
        s, m = key.split('|')
        lines.append(f"| {s.split('=')[1]} | {m.split('=')[1]} | {v['baseline']['coverage']:.1%} | "
                     f"{v['with_source_text']['coverage']:.1%} | {v['contrast']['coverage']:.1%} | "
                     f"{v['contrast']['mean_ci_width']:.3f} | {v['contrast']['mean_bias']:+.3f} |")
    lines += ['', 'Missing patterns: none = all cells observed; mcar5 / mcar30 = 5 % / 30 % of cells lost at random; '
              'mnar = non-violations are lost more often (12 %) than violations (2 %), i.e. informative loss.']
    (OUT / 'COVERAGE.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('done', meta['seconds'], 's')


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Synthetic sensitivity and precision grids for the planned cluster bootstrap (docs/ANALYSIS_PLAN_MAIN_20261108.md).

Extends scripts/sim_coverage.py. Uses ONLY simulated data; no campaign file is read, so nothing here can be
influenced by, or influence, the interim results of the main run. Calls the real functions of
scripts/analysis_plan_stats.py (cluster_ratio_ci, per_task, paired_contrast).

Usage: sim_grid.py <repo> <outdir> <mode> [N_REP] [B] [WORKERS]
  mode = coverage : coverage, width and bias over base rates x number of tasks x task correlation x loss pattern
  mode = power    : how often the 95 % interval of the contrast excludes 0 for true differences of 0..20 points
Both modes also report the share of replicates with an undefined interval (never silently dropped).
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
MODE = sys.argv[3]
N_REP = int(sys.argv[4]) if len(sys.argv) > 4 else 2000
B = int(sys.argv[5]) if len(sys.argv) > 5 else 1000
WORKERS = int(sys.argv[6]) if len(sys.argv) > 6 else 8
sys.path.insert(0, str(REPO))
from scripts.analysis_plan_stats import cluster_ratio_ci, paired_contrast, per_task  # noqa: E402

VARIANTS, TAU = 3, 0.5
MISSING = {'none': None, 'mcar30': (0.30, 0.30), 'mnar': (0.12, 0.02)}  # P(missing | y=0), P(missing | y=1)


def expit(x):
    return 1 / (1 + math.exp(-x))


def logit(p):
    return math.log(p / (1 - p))


def truth(p_base, p_ws, sigma, n=300000, seed=7):
    """Superpopulation mean rates when the intercepts are chosen so that sigma=0, tau=0 would give p_base, p_ws."""
    rng = random.Random(seed)
    sb = sw = 0.0
    ab, aw = logit(p_base), logit(p_ws)
    for _ in range(n):
        u, w = rng.gauss(0, sigma), rng.gauss(0, TAU)
        sb += expit(ab + u + w)
        sw += expit(aw + u + w)
    return sb / n, sw / n, (sb - sw) / n


def dataset(rng, sc):
    cells = []
    ab, aw = logit(sc['p_base']), logit(sc['p_ws'])
    miss = MISSING[sc['miss']]
    for t in range(sc['tasks']):
        u = rng.gauss(0, sc['sigma'])
        for v in range(VARIANTS):
            w = rng.gauss(0, TAU)
            for cond, a in (('baseline', ab), ('with_source_text', aw)):
                y = 1 if rng.random() < expit(a + u + w) else 0
                state = 'technical' if (miss is not None and rng.random() < miss[y]) else 'valid'
                cells.append({'group': 'injected', 'task': f't{t}', 'variant': f'v{v}', 'condition': cond,
                              'state': state, 'violation': y})
    return cells


def replicate(args):
    sc, seed = args
    rng = random.Random(seed)
    cells = dataset(rng, sc)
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
        ok = n = undefined = excl0 = 0
        width = bias = 0.0
        for r in rows:
            est, ci = r[key]
            if est is None or ci is None:
                undefined += 1
                continue
            n += 1
            ok += ci[0] <= t <= ci[1]
            excl0 += (ci[0] > 0 or ci[1] < 0)
            width += ci[1] - ci[0]
            bias += est - t
        out[key] = {'truth': round(t, 4), 'n': n, 'undefined': undefined,
                    'coverage': round(ok / n, 4) if n else None,
                    'excludes_zero': round(excl0 / n, 4) if n else None,
                    'mean_ci_width': round(width / n, 4) if n else None,
                    'mean_bias': round(bias / n, 4) if n else None}
    return out


def scenarios():
    sc = []
    if MODE == 'coverage':
        rates = {'high': (0.84, 0.66), 'mid': (0.50, 0.40), 'rare': (0.15, 0.08)}
        for rname, (pb, pw) in rates.items():
            for tasks in (48, 96, 192):
                for sigma in (1.0, 2.0):
                    for miss in ('none', 'mnar'):
                        sc.append({'name': f'rates={rname}|tasks={tasks}|sigma={sigma}|miss={miss}', 'p_base': pb,
                                   'p_ws': pw, 'tasks': tasks, 'sigma': sigma, 'miss': miss})
    elif MODE == 'power':
        for pb in (0.15, 0.40, 0.80):
            for diff in (0.0, 0.02, 0.05, 0.10, 0.15, 0.20):
                pw = max(0.01, pb - diff)
                for tasks in (96,):
                    sc.append({'name': f'base={pb}|diff={diff}|tasks={tasks}|sigma=1.0|miss=none', 'p_base': pb,
                               'p_ws': pw, 'tasks': tasks, 'sigma': 1.0, 'miss': 'none'})
    else:
        raise SystemExit('mode must be coverage or power')
    return sc


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.time()
    results = {}
    with mp.Pool(WORKERS) as pool:
        for k, sc in enumerate(scenarios()):
            tru = truth(sc['p_base'], sc['p_ws'], sc['sigma'])
            jobs = [(sc, 1000003 * i + 17 * k + 5) for i in range(N_REP)]
            rows = pool.map(replicate, jobs, chunksize=10)
            results[sc['name']] = summarise(rows, tru)
            c = results[sc['name']]
            print(sc['name'], {key: (c[key]['coverage'], c[key]['excludes_zero']) for key in c},
                  f'{time.time() - started:.0f}s', flush=True)
    meta = {'mode': MODE, 'replicates_per_scenario': N_REP, 'bootstrap_resamples': B, 'variants': VARIANTS,
            'variant_effect_sd': TAU, 'missing_P_given_y0_y1': MISSING, 'seconds': round(time.time() - started)}
    (OUT / 'grid.json').write_text(json.dumps({'meta': meta, 'results': results}, indent=1), encoding='utf-8')
    mc = 100 * math.sqrt(0.95 * 0.05 / N_REP)
    lines = [f'# Synthetic {MODE} grid (simulated data only)', '',
             f'{N_REP} replicates per scenario, {B} resamples. Monte Carlo SE of a coverage figure about {mc:.1f} points.', '']
    if MODE == 'coverage':
        lines += ['| scenario | cov. baseline | cov. source text | cov. contrast | width (contrast) | bias (contrast) | undefined |',
                  '|---|---|---|---|---|---|---|']
        for name, v in results.items():
            lines.append(f"| {name} | {v['baseline']['coverage']:.1%} | {v['with_source_text']['coverage']:.1%} | "
                         f"{v['contrast']['coverage']:.1%} | {v['contrast']['mean_ci_width']:.3f} | "
                         f"{v['contrast']['mean_bias']:+.3f} | {v['contrast']['undefined']} |")
    else:
        lines += ['| scenario | true difference | share of intervals excluding 0 | mean width | undefined |',
                  '|---|---|---|---|---|']
        for name, v in results.items():
            c = v['contrast']
            lines.append(f"| {name} | {c['truth']:+.3f} | {c['excludes_zero']:.1%} | {c['mean_ci_width']:.3f} | "
                         f"{c['undefined']} |")
    (OUT / 'GRID.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    print('done', meta['seconds'], 's')


if __name__ == '__main__':
    main()

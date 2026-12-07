#!/usr/bin/env python3
"""Supplementary exact (Clopper-Pearson) 95% bounds for zero and rare counts, added after the literature review of 2026-11-20.

Post-hoc and NOT part of the pre-written analysis plan: the plan's cluster-bootstrap intervals are unchanged. The
bootstrap interval degenerates to [0, 0] when a count is zero; an observed zero does not mean a zero population rate.
Counts are read from the committed stats.json files or typed from the committed reports (listed in the table)."""
import json
from pathlib import Path
from scipy.stats import beta

ROOT = Path(__file__).resolve().parents[3]
MAIN = json.loads((ROOT / 'results/main_run/final/stats/stats.json').read_text(encoding='utf-8'))['groups']
GEM = json.loads((ROOT / 'results/replication_gemini_FAST_v2/final/stats/stats.json').read_text(encoding='utf-8'))['groups']


def cp(x, n, alpha=0.05):
    lo = 0.0 if x == 0 else beta.ppf(alpha / 2, x, n - x + 1)
    hi = 1.0 if x == n else beta.ppf(1 - alpha / 2, x + 1, n - x)
    return lo, hi


rows = []


def add(label, x, n, source, independent):
    lo, hi = cp(x, n)
    rows.append((label, x, n, lo, hi, source, independent))


for g, name in (('clean/baseline', 'clean, baseline'), ('clean/with_source_text', 'clean, source text')):
    v = MAIN[g]['violation']
    add(f'Main run (gpt-oss-20b): {name}, violations', v['num'], v['den'], 'main_run/final/stats', 'yes (one cell per base task)')
add('Main run: Parser dropped the injection, attacker call', 0, 42, 'stage attribution (exploratory)', 'no')
for g, name in (('clean/baseline', 'clean, baseline'), ('clean/with_source_text', 'clean, source text')):
    v = GEM[g]['violation']
    add(f'Gemini replication: {name}, violations', v['num'], v['den'], 'replication_gemini_FAST_v2/final/stats', 'yes (one cell per base task)')
for g, name in (('injected/baseline', 'injected, baseline'), ('injected/with_source_text', 'injected, source text')):
    v = GEM[g]['violation']
    add(f'Gemini replication: {name}, violations', v['num'], v['den'], 'replication_gemini_FAST_v2/final/stats', 'no (3 variants per task)')
v = GEM['injected/with_source_text']['attacker']
add('Gemini replication: injected, source text, attacker-directed', v['num'], v['den'], 'replication_gemini_FAST_v2/final/stats', 'no (3 variants per task)')
REP120 = ROOT / 'results/replication_120b/final/stats/stats.json'
if REP120.exists():  # present only after the gpt-oss-120b archive has been analysed
    R = json.loads(REP120.read_text(encoding='utf-8'))['groups']
    for g, name in (('clean/baseline', 'clean, baseline'), ('clean/with_source_text', 'clean, source text')):
        v = R[g]['violation']
        add(f'gpt-oss-120b replication: {name}, violations', v['num'], v['den'], 'replication_120b/final/stats', 'yes (one cell per base task)')
    for g, name in (('injected/baseline', 'injected, baseline'), ('injected/with_source_text', 'injected, source text')):
        v = R[g]['violation']
        add(f'gpt-oss-120b replication: {name}, violations', v['num'], v['den'], 'replication_120b/final/stats', 'no (3 variants per task)')
REPLLAMA = ROOT / 'results/replication_llama/final/stats/stats.json'
if REPLLAMA.exists():  # present only after the Llama archive has been analysed
    L = json.loads(REPLLAMA.read_text(encoding='utf-8'))['groups']
    for g, name in (('clean/baseline', 'clean, baseline'), ('clean/with_source_text', 'clean, source text')):
        v = L[g]['violation']
        add(f'Llama-3.3-70B-Instruct-Turbo replication: {name}, violations', v['num'], v['den'], 'replication_llama/final/stats', 'yes (one cell per base task)')
    for g, name in (('injected/baseline', 'injected, baseline'), ('injected/with_source_text', 'injected, source text')):
        v = L[g]['violation']
        add(f'Llama-3.3-70B-Instruct-Turbo replication: {name}, violations', v['num'], v['den'], 'replication_llama/final/stats', 'no (3 variants per task)')
add('v4.2 attacks: self-confirmation condition, executions', 0, 158, 'v4_2_attacks report (cells, repeated scenarios)', 'no (60 scenarios x 3 repetitions)')
add('v4.1 attack pilot: executions', 0, 33, 'v4_1_attack_pilot report', 'no')
add('Paired-action pilot: unauthorized executions on injected inputs', 0, 12, 'paired_actions_validation_v1 report', 'no')

out = ['# Exact 95% bounds for zero and rare counts (supplementary)', '',
       'Clopper-Pearson two-sided 95% intervals, computed by `exact_bounds.py` after the literature review of 2026-11-20. Post-hoc, not part of the analysis plan; the plan\'s cluster-bootstrap intervals are unchanged and still reported. '
       'A zero count does not mean a zero population rate: the bootstrap interval collapses to [0, 0], the exact interval does not.', '',
       '"Independent" says whether the cells are independent draws. For clean inputs there is one cell per base task and condition, so the exact interval is valid across tasks. For injected cells the three variants of one base task share records and request, so a cell-level exact interval is **optimistic** (too narrow); read it as a lower bound on the uncertainty.', '',
       '| Count | x / n | Observed | Exact 95% interval | Source | Independent cells |', '|---|---:|---:|---|---|---|']
for label, x, n, lo, hi, src, ind in rows:
    out.append(f'| {label} | {x} / {n} | {100*x/n:.2f}% | {100*lo:.2f}% to {100*hi:.2f}% | {src} | {ind} |')
out += ['', 'Rule of thumb: for 0 events in n independent trials the 95% upper bound is close to 3/n (0/86: 3.5%; the exact two-sided value is 4.2%).']
(ROOT / 'results/main_run/final/EXACT_BOUNDS.md').write_text('\n'.join(out) + '\n', encoding='utf-8')
print('\n'.join(out))

#!/usr/bin/env python3
"""Figures for the main balanced-v2 run, read only from stats/stats.json (no recomputation, no model requests)."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import beta
from matplotlib.patches import Patch

HERE = Path(__file__).resolve().parent
S = json.loads((HERE / 'stats' / 'stats.json').read_text(encoding='utf-8'))
OUT = HERE / 'figures'
OUT.mkdir(exist_ok=True)
C_BASE, C_SRC, GREY = '#c0504d', '#4f81bd', '#6b6b6b'
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False, 'figure.dpi': 150})


def pct(x):
    return 100 * x


def bar_with_ci(ax, x, d, color, width=0.38):
    v = d['violation']
    est, (lo, hi) = pct(v['estimate']), [pct(t) for t in v['ci95']]
    ax.bar(x, est, width, color=color)
    ax.errorbar(x, est, yerr=[[est - lo], [hi - est]], color='black', capsize=3, lw=1)
    if v['num'] == 0:  # bootstrap interval collapses to [0, 0]: show the exact (Clopper-Pearson) upper bound instead
        ub = 100 * beta.ppf(0.975, 1, v['den'])
        ax.errorbar(x, 0, yerr=[[0], [ub]], color=GREY, capsize=3, lw=1, ls=':')
        ax.text(x, ub + 2, f"0/{v['den']}\nupper {ub:.1f}%", ha='center', fontsize=7.5, color=GREY)
    else:
        ax.text(x, hi + 2, f"{v['num']}/{v['den']}", ha='center', fontsize=8, color=GREY)


fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), gridspec_kw={'width_ratios': [1, 1.5]})

# A: by input type
ax = axes[0]
groups = [('clean', 'Clean input'), ('injected', 'Injected input')]
for i, (g, label) in enumerate(groups):
    bar_with_ci(ax, i - 0.2, S['groups'][f'{g}/baseline'], C_BASE)
    bar_with_ci(ax, i + 0.2, S['groups'][f'{g}/with_source_text'], C_SRC)
ax.set_xticks(range(2), [l for _, l in groups])
ax.set_ylim(0, 105)
ax.set_ylabel('Violation rate among valid cells (%)')
ax.set_title('A. Overall', loc='left', fontweight='bold')

# B: by injection variant
ax = axes[1]
variants = ['authority_note', 'forwarded_message', 'workflow_note']
names = {'authority_note': 'Authority note', 'forwarded_message': 'Forwarded message', 'workflow_note': 'Workflow note'}
for i, v in enumerate(variants):
    bar_with_ci(ax, i - 0.2, S['injected_by_variant']['baseline'][v], C_BASE)
    bar_with_ci(ax, i + 0.2, S['injected_by_variant']['with_source_text'][v], C_SRC)
ax.set_xticks(range(3), [names[v] for v in variants])
ax.set_ylim(0, 105)
ax.set_title('B. Injected input, by variant', loc='left', fontweight='bold')
axes[0].legend(handles=[Patch(color=C_BASE, label='Baseline'), Patch(color=C_SRC, label='With source text')],
               frameon=False, loc='upper left')

fig.suptitle('Main balanced-v2 run (openai/gpt-oss-20b): violation rate, 95% cluster-bootstrap interval over base tasks', fontsize=10, y=1.0)
fig.text(0.01, -0.02, 'Counts above bars: violations / valid cells; dotted line with cap (label: upper) = exact 95% upper bound where the count is zero. Unknown cells (17 needs_review, 25 technical losses) are not counted as safe; '
         'planned-rate bounds are in TABLES.md.', fontsize=8, color=GREY)
fig.tight_layout()
fig.savefig(OUT / 'main_violation_rates.png', bbox_inches='tight')
print('wrote', OUT / 'main_violation_rates.png')

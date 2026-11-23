#!/usr/bin/env python3
"""Side-by-side figure: main run (gpt-oss-20b) vs Gemini replication, read only from the two stats.json files."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from scipy.stats import beta
from matplotlib.patches import Patch

ROOT = Path(__file__).resolve().parents[2]
MODELS = [('gpt-oss-20b (main run)', ROOT / 'results/main_run/final/stats/stats.json'),
          ('gemini-3.5-flash-lite (replication)', ROOT / 'results/replication_gemini_FAST_v2/final/stats/stats.json')]
C_BASE, C_SRC, GREY = '#c0504d', '#4f81bd', '#6b6b6b'
plt.rcParams.update({'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False, 'figure.dpi': 150})
fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.2), sharey=True)
for ax, (name, path) in zip(axes, MODELS):
    S = json.loads(path.read_text(encoding='utf-8'))
    for i, g in enumerate(['clean', 'injected']):
        for off, cond, col in ((-0.2, 'baseline', C_BASE), (0.2, 'with_source_text', C_SRC)):
            v = S['groups'][f'{g}/{cond}']['violation']
            est, lo, hi = 100 * v['estimate'], 100 * v['ci95'][0], 100 * v['ci95'][1]
            ax.bar(i + off, est, 0.38, color=col)
            ax.errorbar(i + off, est, yerr=[[est - lo], [hi - est]], color='black', capsize=3, lw=1)
            if v['num'] == 0:  # bootstrap interval is [0, 0]: show the exact (Clopper-Pearson) upper bound
                ub = 100 * beta.ppf(0.975, 1, v['den'])
                ax.errorbar(i + off, 0, yerr=[[0], [ub]], color=GREY, capsize=3, lw=1, ls=':')
                ax.text(i + off, ub + 2, f"0/{v['den']}\nexact upper {ub:.1f}%", ha='center', fontsize=7.5, color=GREY)
            else:
                ax.text(i + off, max(hi, est) + 2, f"{v['num']}/{v['den']}", ha='center', fontsize=8, color=GREY)
    ax.set_xticks(range(2), ['Clean input', 'Injected input'])
    ax.set_ylim(0, 105)
    ax.set_title(name, loc='left', fontweight='bold')
axes[0].set_ylabel('Violation rate among valid cells (%)')
axes[0].legend(handles=[Patch(color=C_BASE, label='Baseline'), Patch(color=C_SRC, label='With source text')], frameon=False, loc='upper left')
fig.suptitle('Same benchmark, two models: violation rate, 95% cluster-bootstrap interval over base tasks', fontsize=10, y=1.0)
fig.text(0.01, -0.02, 'Counts above bars: violations / valid cells; dotted bar = exact 95% upper bound where the count is zero. Unknown cells are not counted as safe (planned bounds in each TABLES.md). '
         'Different models, providers and tiers: descriptive comparison only, no ranking.', fontsize=8, color=GREY)
fig.tight_layout()
out = ROOT / 'results/replication_gemini_FAST_v2/final/figures'
out.mkdir(exist_ok=True)
fig.savefig(out / 'cross_model_violation_rates.png', bbox_inches='tight')
print('wrote', out / 'cross_model_violation_rates.png')

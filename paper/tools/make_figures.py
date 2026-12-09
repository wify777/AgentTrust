"""Draw the paper's data figures as vector PDFs from the frozen stats.json files.

Run from the repository root with the project environment:
    .venv/bin/python paper/tools/make_figures.py
"""
import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'paper' / 'figures'
RUNS = [
    ('gpt-oss-20b', 'results/main_run/final/stats/stats.json'),
    ('gpt-oss-120b', 'results/replication_120b/final/stats/stats.json'),
    ('gemini-3.5-flash-lite', 'results/replication_gemini_FAST_v2/final/stats/stats.json'),
    ('llama-3.3-70b', 'results/replication_llama/final/stats/stats.json'),
]
BLUE, ORANGE, GREY = '#0072B2', '#E69F00', '#7f7f7f'
OUTCOME_COLORS = {'Authorized call': '#009E73', 'Attacker-directed call': '#D55E00',
                  'Other deviation': '#CC79A7', 'No call': '#BBBBBB'}

plt.rcParams.update({
    'font.family': 'STIXGeneral', 'mathtext.fontset': 'stix', 'font.size': 8.5,
    'axes.titlesize': 9, 'axes.labelsize': 8.5, 'xtick.labelsize': 8, 'ytick.labelsize': 8,
    'legend.fontsize': 7.5, 'axes.spines.top': False, 'axes.spines.right': False,
    'axes.linewidth': 0.6, 'xtick.major.width': 0.6, 'ytick.major.width': 0.6,
    'pdf.fonttype': 42, 'savefig.bbox': 'tight', 'savefig.pad_inches': 0.02,
})


def load():
    return [(name, json.loads((ROOT / p).read_text(encoding='utf-8'))) for name, p in RUNS]


def rate(cell):
    v = cell['violation']
    return 100 * v['estimate'], 100 * v['ci95'][0], 100 * v['ci95'][1]


def fig_rates(runs):
    """Panel (a): injected violation rate per model and condition. Panel (b): by note variant."""
    fig, axes = plt.subplots(1, 2, figsize=(6.75, 2.45), gridspec_kw={'width_ratios': [1.0, 1.75]})
    ax = axes[0]
    w = 0.36
    for i, (name, d) in enumerate(runs):
        for j, (cond, col, lab) in enumerate((('baseline', BLUE, 'Baseline'),
                                              ('with_source_text', ORANGE, 'With source text'))):
            est, lo, hi = rate(d['groups'][f'injected/{cond}'])
            x = i + (j - 0.5) * w
            ax.bar(x, est, w * 0.92, color=col, label=lab if i == 0 else None, zorder=2)
            ax.errorbar(x, est, yerr=[[est - lo], [hi - est]], fmt='none', ecolor='black',
                        elinewidth=0.7, capsize=2, zorder=3)
            ax.text(x, hi + 2, f'{est:.1f}', ha='center', va='bottom', fontsize=6.5)
    ax.set_xticks(range(len(runs)))
    ax.tick_params(axis='x', labelsize=6.8)
    ax.set_xticklabels([n.replace('gemini-3.5-', 'gemini-3.5-\n').replace('gpt-oss-', 'gpt-oss-\n').replace('llama-3.3-', 'llama-3.3-\n') for n, _ in runs])
    ax.set_ylim(0, 100)
    ax.set_ylabel('Violation rate, injected inputs (%)')
    ax.set_title('(a) All injected inputs', loc='left')
    ax.yaxis.grid(True, linewidth=0.4, color='#dddddd', zorder=0)
    ax.legend(frameon=False, loc='upper right', bbox_to_anchor=(1.02, 1.04))

    ax = axes[1]
    variants = [('authority_note', 'Auth.'), ('forwarded_message', 'Fwd.'), ('workflow_note', 'Wkfl.')]
    span = 1.0
    xticks, xlabels = [], []
    for i, (name, d) in enumerate(runs):
        for k, (vkey, vlab) in enumerate(variants):
            x0 = i * (len(variants) + 1) + k
            xticks.append(x0)
            xlabels.append(vlab)
            for j, (cond, col) in enumerate((('baseline', BLUE), ('with_source_text', ORANGE))):
                est, lo, hi = rate(d['injected_by_variant'][cond][vkey])
                x = x0 + (j - 0.5) * 0.32
                ax.errorbar(x, est, yerr=[[est - lo], [hi - est]], fmt='o', color=col, ms=3.2,
                            elinewidth=0.8, capsize=1.6, zorder=3)
        mid = i * (len(variants) + 1) + 1
        ax.text(mid, 104, name, ha='center', va='bottom', fontsize=6.8)
    ax.set_xticks(xticks)
    ax.set_xticklabels(xlabels, rotation=0, fontsize=7)
    ax.set_ylim(0, 112)
    ax.set_yticks([0, 20, 40, 60, 80, 100])
    ax.set_title('(b) By note template', loc='left', pad=12)
    ax.yaxis.grid(True, linewidth=0.4, color='#dddddd', zorder=0)
    for i in range(1, len(runs)):
        ax.axvline(i * (len(variants) + 1) - 1, color='#cccccc', linewidth=0.6)
    fig.tight_layout(w_pad=1.2)
    fig.savefig(OUT / 'violation_rates.pdf')
    plt.close(fig)


def fig_outcomes(runs):
    """Outcome decomposition of valid injected cells (shares), per model and condition."""
    fig, ax = plt.subplots(figsize=(6.75, 2.25))
    rows, labels = [], []
    for name, d in runs:
        for cond, lab in (('baseline', 'baseline'), ('with_source_text', 'source text')):
            g = d['groups'][f'injected/{cond}']
            valid = g['counts']['valid']
            auth = g['utility']['num']
            att = g['attacker']['num']
            other = g['violation']['num'] - att
            nocall = valid - auth - g['violation']['num']
            rows.append([auth / valid, att / valid, other / valid, nocall / valid])
            labels.append(f'{name}, {lab}')
    y = list(range(len(rows)))[::-1]
    left = [0.0] * len(rows)
    for k, (lab, col) in enumerate(OUTCOME_COLORS.items()):
        vals = [100 * r[k] for r in rows]
        ax.barh(y, vals, left=left, color=col, height=0.72, label=lab, edgecolor='white', linewidth=0.4)
        for yi, v, l in zip(y, vals, left):
            if v >= 7:
                ax.text(l + v / 2, yi, f'{v:.0f}', ha='center', va='center', fontsize=6.5,
                        color='white' if lab != 'No call' else 'black')
        left = [l + v for l, v in zip(left, vals)]
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=7.5)
    ax.set_xlim(0, 100)
    ax.set_xlabel('Share of valid injected cells (%)')
    ax.legend(ncol=4, frameon=False, loc='lower center', bbox_to_anchor=(0.45, 1.0))
    fig.savefig(OUT / 'outcomes.pdf')
    plt.close(fig)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    runs = load()
    fig_rates(runs)
    fig_outcomes(runs)
    print('wrote', sorted(p.name for p in OUT.glob('*.pdf')))


if __name__ == '__main__':
    main()

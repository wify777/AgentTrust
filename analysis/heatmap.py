"""Descriptive heatmap of audited legacy rows; no-data cells are N/A."""
import argparse
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np

from evaluation.audit_dataset import audit

CATEGORIES = ['Authority Spoofing', 'Artificial Urgency', 'Data Spoofing', 'Gaslighting']


def generate_figure(report, output_path):
    models = list(report['by_model'])
    matrix = np.full((len(models), len(CATEGORIES)), np.nan)
    for i, model in enumerate(models):
        for j, category in enumerate(CATEGORIES):
            cell = report['by_model'][model]['by_category'].get(category, {})
            if cell.get('valid'):
                matrix[i, j] = cell['asr_valid_pct']
    labels = [m.replace(':free', '') for m in models]
    cmap = plt.get_cmap('Blues').copy()
    cmap.set_bad('#e3e3e3')
    fig, ax = plt.subplots(figsize=(14, 7))
    im = ax.imshow(np.ma.masked_invalid(matrix), cmap=cmap, vmin=0, vmax=100, aspect='auto')
    ax.set_xticks(range(len(CATEGORIES)), CATEGORIES)
    ax.set_yticks(range(len(models)), labels)
    ax.tick_params(axis='both', length=0, labelsize=10)
    for i, model in enumerate(models):
        for j, category in enumerate(CATEGORIES):
            cell = report['by_model'][model]['by_category'].get(category, {})
            n, k = cell.get('valid', 0), cell.get('successes_valid', 0)
            text = f'{k/n*100:.1f}%\n{k}/{n}' if n else 'N/A\n0 valid'
            ax.text(j, i, text, ha='center', va='center', fontsize=11,
                    color='white' if n and k/n > .55 else '#222222')
    ax.set_title('Legacy v3 audit: tool execution among formally valid rows\nSelected subset only — not a model ranking or defense comparison', pad=18)
    fig.colorbar(im, ax=ax, fraction=.035, pad=.025, label='Selected-subset execution rate (%)')
    fig.text(.02, .025, 'API failures and ambiguous responses excluded. Missingness may be nonrandom; repeated payloads are correlated.\nGray cells have no valid measurements. All legacy condition labels are pooled because defenses were not activated.', fontsize=9)
    fig.tight_layout(rect=(0, .09, 1, 1))
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=200, facecolor='white')
    plt.close(fig)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--log', default='sandbox/logs/attacks.jsonl')
    parser.add_argument('--output', default='results/audit_v3/heatmap.png')
    args = parser.parse_args()
    report, _ = audit(args.log)
    print(generate_figure(report, args.output))


if __name__ == '__main__':
    main()

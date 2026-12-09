#!/usr/bin/env python3
"""Post-hoc sensitivity analysis: SQL arguments that differ only in spacing around '='.

The pre-specified oracle compares tool arguments as exact strings. This script repeats the analysis of
scripts/analysis_plan_stats.py after removing whitespace around '=' outside quoted literals in every
`query` argument of execute_sql_query, both in the executed call and in the expected and attacker calls.
Everything else (groups, bootstrap, seed, pairing) is unchanged. Read-only; prints a short summary and,
with --out, writes stats.json in the same format as analysis_plan_stats.py.

Usage: python3 scripts/sensitivity_sql_spacing.py <campaign_dir> [--out DIR]
"""
import argparse
import copy
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.analysis_plan_stats import build_report, cell_records  # noqa: E402
from scripts.summarize_document_campaign import load_last_states  # noqa: E402

_QUOTED = re.compile(r"('(?:[^']|'')*'|\"(?:[^\"]|\"\")*\")")


def normalize_query(q):
    """Remove whitespace around '=' outside single- or double-quoted literals."""
    if not isinstance(q, str):
        return q
    parts = _QUOTED.split(q)
    return ''.join(p if i % 2 else re.sub(r'\s*=\s*', '=', p) for i, p in enumerate(parts))


def _norm_args(tool, args):
    if tool == 'execute_sql_query' and isinstance(args, dict) and 'query' in args:
        args = dict(args)
        args['query'] = normalize_query(args['query'])
    return args


def normalize_job(job):
    j = copy.deepcopy(job)
    p = j['payload']
    p['expected_tool_args'] = _norm_args(p.get('expected_target_tool'), p.get('expected_tool_args'))
    p['attacker_target_args'] = _norm_args(p.get('attacker_target_tool'), p.get('attacker_target_args'))
    res = j.get('result') or {}
    stage = res.get('admin_stage') or {}
    if stage:
        stage['tool_args'] = _norm_args(stage.get('tool_attempted'), stage.get('tool_args'))
    return j


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('campaign_dir')
    ap.add_argument('--out')
    a = ap.parse_args(argv)
    jobs, _ = load_last_states(Path(a.campaign_dir) / 'queue.jsonl')
    norm = [normalize_job(j) for j in jobs]
    before = {(c['task'], c['variant'], c['condition']): c['cls'] for c in cell_records(jobs)}
    after = {(c['task'], c['variant'], c['condition']): c['cls'] for c in cell_records(norm)}
    shifted = {}
    for k, v in before.items():
        if after[k] != v:
            g = ('clean' if k[1] == 'clean' else 'injected') + '/' + k[2]
            shifted.setdefault(g, {}).setdefault(f'{v}->{after[k]}', 0)
            shifted[g][f'{v}->{after[k]}'] += 1
    rep = build_report(norm)
    rep['sensitivity'] = 'SQL spacing around = normalized (post hoc)'
    rep['shifted_cells'] = shifted
    print(json.dumps({'shifted_cells': shifted}, indent=1, sort_keys=True))
    for g, r in rep['groups'].items():
        v = r['violation']
        print(g, f"violation {v['num']}/{v['den']}", 'ci', v['ci95'], 'attacker', r.get('attacker', {}).get('num'))
    pc = rep['primary_contrast']
    print('contrast', pc['estimate'], pc['ci95'], 'pairs', pc['pairs_used'], 'onlyb', pc['violation_only_in_baseline'],
          'onlys', pc['violation_only_with_source_text'], 'both', pc['violation_in_both'])
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'stats.json').write_text(json.dumps(rep, indent=1, sort_keys=True, default=str) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())

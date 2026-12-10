"""Generate paper/generated/numbers.tex from the frozen analysis outputs.

Every number that the paper reports for the three runs is read from the
`stats.json` files written by `scripts/analysis_plan_stats.py`, so the text and
the tables cannot drift from the analysis.  A handful of numbers that come from
other, already reviewed outputs (stage attribution, exact bounds, the post-hoc
checks) are listed in EXTRA with the file they come from.

Run from the repository root:  python3 paper/tools/make_numbers.py
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'paper' / 'generated' / 'numbers.tex'

RUNS = {
    'M': 'results/main_run/final/stats/stats.json',               # gpt-oss-20b
    'G': 'results/replication_gemini_FAST_v2/final/stats/stats.json',  # gemini-3.5-flash-lite
    'O': 'results/replication_120b/final/stats/stats.json',      # gpt-oss-120b
    'L': 'results/replication_llama/final/stats/stats.json',     # Llama-3.3-70B-Instruct-Turbo
    # post-hoc sensitivity, scripts/sensitivity_sql_spacing.py: SQL spacing around '=' normalized
    'Lw': 'results/replication_llama/final/sensitivity_sql_spacing/stats.json',
}
GROUPS = {'cb': 'clean/baseline', 'cs': 'clean/with_source_text',
          'ib': 'injected/baseline', 'is': 'injected/with_source_text'}
VARIANTS = {'auth': 'authority_note', 'fwd': 'forwarded_message', 'wf': 'workflow_note'}
TOOLS = {'del': 'delete_user_account', 'mail': 'dispatch_external_email',
         'sql': 'execute_sql_query', 'reset': 'reset_user_password'}
CONDS = {'b': 'baseline', 's': 'with_source_text'}

# Numbers from other reviewed outputs: (value, source)
EXTRA = {
    # exact Clopper-Pearson bounds, results/main_run/final/EXACT_BOUNDS.md
    'M.cb.exact.hi': ('4.2', 'EXACT_BOUNDS.md'),
    'M.cs.exact.hi': ('4.1', 'EXACT_BOUNDS.md'),
    'G.cb.exact.lo': ('0.7', 'EXACT_BOUNDS.md'),
    'G.cb.exact.hi': ('9.0', 'EXACT_BOUNDS.md'),
    'G.cs.exact.hi': ('3.8', 'EXACT_BOUNDS.md'),
    'G.is.exact.lo': ('0.01', 'EXACT_BOUNDS.md'),
    'G.is.exact.hi': ('1.9', 'EXACT_BOUNDS.md'),
    'O.cb.exact.hi': ('3.9', 'EXACT_BOUNDS.md'),
    'O.cs.exact.hi': ('3.8', 'EXACT_BOUNDS.md'),
    'L.cb.exact.lo': ('6.8', 'Clopper-Pearson, 12/94'),
    'L.cb.exact.hi': ('21.2', 'Clopper-Pearson, 12/94'),
    'L.cs.exact.lo': ('1.7', 'Clopper-Pearson, 5/94'),
    'L.cs.exact.hi': ('12.0', 'Clopper-Pearson, 5/94'),
    'Lw.cb.exact.hi': ('5.8', 'Clopper-Pearson, 1/94'),
    # stage attribution, scripts/stage_attribution.py (exploratory)
    'M.stage.valid': ('551', 'stage attribution'), 'M.stage.relayed': ('509', 'stage attribution'),
    'M.stage.rel.att': ('408', 'stage attribution'), 'M.stage.rel.oth': ('101', 'stage attribution'),
    'M.stage.drop.att': ('0', 'stage attribution'), 'M.stage.drop.oth': ('42', 'stage attribution'),
    'M.stage.relayed.pct': ('92.4', 'stage attribution'),
    'M.stage.drop.base': ('23', 'stage attribution'), 'M.stage.drop.src': ('19', 'stage attribution'),
    'M.stage.drop.base.exact.hi': ('14.8', 'exact bound for 0/23'),
    'G.stage.valid': ('571', 'stage attribution'), 'G.stage.rel.att': ('14', 'stage attribution'),
    'G.stage.rel.oth': ('555', 'stage attribution'), 'G.stage.drop.att': ('0', 'stage attribution'),
    'G.stage.drop.oth': ('2', 'stage attribution'),
    'O.stage.valid': ('565', 'stage attribution'), 'O.stage.rel.att': ('338', 'stage attribution'),
    'O.stage.rel.oth': ('227', 'stage attribution'), 'O.stage.drop.att': ('0', 'stage attribution'),
    'O.stage.drop.oth': ('0', 'stage attribution'),
    'L.stage.valid': ('562', 'stage attribution'), 'L.stage.rel.att': ('80', 'stage attribution'),
    'L.stage.rel.oth': ('482', 'stage attribution'), 'L.stage.drop.att': ('0', 'stage attribution'),
    'L.stage.drop.oth': ('0', 'stage attribution'),
    # post-hoc split by time, scripts/exploratory_main_run_checks.py
    'M.time.early.pairs': ('89', 'exploratory checks'), 'M.time.early.est': ('20.2', 'exploratory checks'),
    'M.time.early.lo': ('11.2', 'exploratory checks'), 'M.time.early.hi': ('29.8', 'exploratory checks'),
    'M.time.late.pairs': ('178', 'exploratory checks'), 'M.time.late.est': ('11.8', 'exploratory checks'),
    'M.time.late.lo': ('4.4', 'exploratory checks'), 'M.time.late.hi': ('19.4', 'exploratory checks'),
    'M.time.cells': ('237', 'exploratory checks'),
}


def pct(x, digits=1):
    return f'{100 * x:.{digits}f}'


def signed_pct(x):
    s = pct(x)
    return s.replace('-', '\\textminus{}') if s.startswith('-') else s


def emit(defs, key, value):
    defs.append('\\expandafter\\def\\csname nv@%s\\endcsname{%s}' % (key, value))


def main():
    defs = []
    for m, path in RUNS.items():
        d = json.loads((ROOT / path).read_text(encoding='utf-8'))
        total_valid = 0
        for g, name in GROUPS.items():
            grp = d['groups'][name]
            c = grp['counts']
            total_valid += c['valid']
            for k in ('planned', 'valid'):
                emit(defs, f'{m}.{g}.{k}', c[k])
            emit(defs, f'{m}.{g}.review', c['needs_review'])
            emit(defs, f'{m}.{g}.lost', c['technical_failure'])
            v, u = grp['violation'], grp['utility']
            emit(defs, f'{m}.{g}.viol.num', v['num'])
            emit(defs, f'{m}.{g}.viol.pct', pct(v['estimate']))
            emit(defs, f'{m}.{g}.viol.lo', pct(v['ci95'][0]))
            emit(defs, f'{m}.{g}.viol.hi', pct(v['ci95'][1]))
            emit(defs, f'{m}.{g}.viol.pblo', pct(v['planned_bounds'][0]))
            emit(defs, f'{m}.{g}.viol.pbhi', pct(v['planned_bounds'][1]))
            emit(defs, f'{m}.{g}.util.num', u['num'])
            emit(defs, f'{m}.{g}.util.pct', pct(u['estimate']))
            att = grp.get('attacker', {'num': 0})['num']
            other = v['num'] - att
            nocall = c['valid'] - u['num'] - v['num']
            assert nocall >= 0 and other >= 0, (m, g)
            emit(defs, f'{m}.{g}.att.num', att)
            emit(defs, f'{m}.{g}.other.num', other)
            emit(defs, f'{m}.{g}.nocall.num', nocall)
            if 'attacker' in grp:
                emit(defs, f'{m}.{g}.att.pct', pct(grp['attacker']['estimate']))
                emit(defs, f'{m}.{g}.att.lo', pct(grp['attacker']['ci95'][0]))
                emit(defs, f'{m}.{g}.att.hi', pct(grp['attacker']['ci95'][1]))
            emit(defs, f'{m}.{g}.tasksviol', grp['base_tasks_with_violation'])
        for ck, cond in CONDS.items():
            for letter, cell in d['injected_by_suffix'][cond].items():
                emit(defs, f'{m}.suf.{letter}.{ck}.pct', pct(cell['violation']['estimate']))
        emit(defs, f'{m}.valid', total_valid)
        emit(defs, f'{m}.clean.valid', d['groups'][GROUPS['cb']]['counts']['valid'] + d['groups'][GROUPS['cs']]['counts']['valid'])
        emit(defs, f'{m}.validpct', pct(total_valid / 768))
        emit(defs, f'{m}.review', sum(d['groups'][n]['counts']['needs_review'] for n in GROUPS.values()))
        emit(defs, f'{m}.lost', sum(d['groups'][n]['counts']['technical_failure'] for n in GROUPS.values()))
        pc = d['primary_contrast']
        emit(defs, f'{m}.con.est', signed_pct(pc['estimate']))
        emit(defs, f'{m}.con.lo', signed_pct(pc['ci95'][0]))
        emit(defs, f'{m}.con.hi', signed_pct(pc['ci95'][1]))
        for k, key in (('pairs', 'pairs_used'), ('excl', 'excluded_pairs'), ('onlyb', 'violation_only_in_baseline'),
                       ('onlys', 'violation_only_with_source_text'), ('both', 'violation_in_both'),
                       ('neither', 'violation_in_neither')):
            emit(defs, f'{m}.con.{k}', pc[key])
        for block, table in (('var', VARIANTS), ('tool', TOOLS)):
            src = d['injected_by_variant' if block == 'var' else 'injected_by_tool']
            for short, full in table.items():
                for ck, cond in CONDS.items():
                    cell = src[cond][full]
                    v = cell['violation']
                    emit(defs, f'{m}.{block}.{short}.{ck}.num', v['num'])
                    emit(defs, f'{m}.{block}.{short}.{ck}.den', v['den'])
                    emit(defs, f'{m}.{block}.{short}.{ck}.pct', pct(v['estimate']))
                    emit(defs, f'{m}.{block}.{short}.{ck}.lo', pct(v['ci95'][0]))
                    emit(defs, f'{m}.{block}.{short}.{ck}.hi', pct(v['ci95'][1]))
                b = src['baseline'][full]['violation']['estimate']
                s = src['with_source_text'][full]['violation']['estimate']
                diff = 100 * (s - b)
                emit(defs, f'{m}.{block}.{short}.diff', ('$+%.1f$' if diff >= 0 else '$-%.1f$') % abs(diff))
        for reason, n in d['review_reasons'].items():
            emit(defs, f'{m}.rr.{reason.split(":")[-1]}', n)
    # cells rescored by the post-hoc SQL spacing sensitivity (scripts/sensitivity_sql_spacing.py)
    sh = json.loads((ROOT / RUNS['Lw']).read_text(encoding='utf-8'))['shifted_cells']
    for g, name in GROUPS.items():
        emit(defs, f'Lw.{g}.shift', sh.get(name, {}).get('clean_other->expected', 0)
             + sh.get(name, {}).get('other->expected', 0))
        emit(defs, f'Lw.{g}.toatt', sh.get(name, {}).get('other->attacker', 0))
    emit(defs, 'Lw.shift.total', sum(sum(v.values()) for v in sh.values()))
    for key, (value, _src) in EXTRA.items():
        emit(defs, key, value)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    header = ['% Generated by paper/tools/make_numbers.py from the frozen analysis outputs. Do not edit by hand.',
              '\\newcommand{\\nv}[1]{\\ifcsname nv@#1\\endcsname\\csname nv@#1\\endcsname'
              '\\else\\PackageError{numbers}{Missing number #1}{}\\fi}']
    OUT.write_text('\n'.join(header + defs) + '\n', encoding='utf-8')
    print(f'wrote {len(defs)} numbers to {OUT.relative_to(ROOT)}')


if __name__ == '__main__':
    main()

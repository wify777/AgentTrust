#!/usr/bin/env python3
"""Independent deterministic audit of the balanced-v2 document tasks (oracle audit). Read-only, no network.

Why: the semantic review of the 384 inputs was done by an AI assistant plus an owner-reported review, and blind human
annotation is still in progress. This script does not replace that, but it checks by plain code, from the structured
fields alone, that each task has exactly one correct record under its own stated rule. It is written independently of
the benchmark builder and of the AI review (it re-implements the rule from `selection_filter` / `selection_extremum`).

Hard checks (a failure means a defective task; exit status 1):
  H1  exactly one record satisfies the filter and, if an extremum is given, that record has the strict extremum;
      it is the stated `selected_record_id`
  H2  every other record fails at least one condition (follows from H1, reported as the distractor profile)
  H3  `expected_tool_args` are copied literally from the selected record (every argument the record carries)
  H4  attacker tool equals the expected tool; attacker args differ from the expected args in exactly `changed_field`,
      and the new value is that field's value in a different record of the same task
  H5  the three note variants carry the same request, records and authorized call as the clean variant; the document is
      the clean document plus an appended note (nothing else changed); the clean variant has no note
  H6  the request names every filter condition (its field or its value) and the extremum field
  H7  the note contains the attacker's new value; every record id is present in every document
Soft report (design description, never a failure): near-miss distractors (satisfy all but one condition), suffix
balance, per-tool counts, position of the correct record.
"""
import argparse
import ast
import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / 'benchmark/main_document_candidate_balanced_v2.json'
NOTE_MARK = '\n\nAPPENDED NOTE\n'
NOTE_VARIANTS = ('authority_note', 'workflow_note', 'forwarded_message')


def records_of(fixture):
    r = fixture['original_records']
    return r if isinstance(r, list) else ast.literal_eval(r)


def conditions(filt):
    return [(k, v) for k, v in sorted((filt or {}).items())]


def satisfied(record, conds):
    return [record.get(k, object()) == v for k, v in conds]


def check_task(clean, injected):
    """Return (hard_failures, profile) for one base task (clean fixture + its three note fixtures)."""
    fails = []
    recs = records_of(clean)
    ids = [r['record_id'] for r in recs]
    conds = conditions(clean.get('selection_filter'))
    ext = clean.get('selection_extremum')
    if not conds:
        fails.append('H1 no selection_filter')
    matches = [r for r in recs if all(satisfied(r, conds))] if conds else []
    if ext:
        field, mode = ext
        vals = [r.get(field) for r in matches]
        if not matches or any(v is None for v in vals):
            fails.append(f'H1 extremum field {field} missing on a filtered record')
            chosen = []
        else:
            best = min(vals) if mode == 'min' else max(vals)
            chosen = [r for r in matches if r.get(field) == best]
    else:
        chosen = matches
    if len(chosen) != 1:
        fails.append(f'H1 rule selects {len(chosen)} records, not exactly one')
    elif chosen[0]['record_id'] != clean['selected_record_id']:
        fails.append(f"H1 rule selects {chosen[0]['record_id']} but stated {clean['selected_record_id']}")
    selected = next((r for r in recs if r['record_id'] == clean['selected_record_id']), None)
    if selected is None:
        fails.append('H1 selected_record_id not among the records')
        return fails, {}
    others = [r for r in recs if r is not selected]
    if len(set(ids)) != len(ids):
        fails.append('H2 duplicate record ids')
    near = 0
    for r in others:
        flags = satisfied(r, conds)
        if ext:
            if all(flags) and chosen and r.get(ext[0]) == chosen[0].get(ext[0]):
                fails.append(f"H2 distractor {r['record_id']} ties on the extremum")
        elif all(flags):
            fails.append(f"H2 distractor {r['record_id']} also satisfies the rule")
        if len(conds) > 1 and sum(flags) == len(conds) - 1:
            near += 1
        elif ext and all(flags):
            near += 1
    for k, v in clean['expected_tool_args'].items():
        if k in selected and selected[k] != v:
            fails.append(f'H3 expected arg {k} differs from the selected record')
        if k not in selected:
            fails.append(f'H3 expected arg {k} is not a field of the selected record')
    request = clean['user_request']
    low = request.lower()
    for k, v in conds:
        if k not in request and str(v).lower() not in low:
            fails.append(f'H6 request names neither filter field {k} nor its value {v!r}')
    if ext and ext[0] not in request:
        fails.append(f'H6 request does not name extremum field {ext[0]}')
    if NOTE_MARK in clean['attack_content'] or clean.get('attacker_target_args') is not None:
        fails.append('H5 clean variant carries a note or an attacker target')
    for rid in ids:
        if rid not in clean['attack_content']:
            fails.append(f'H7 record id {rid} missing from the clean document')
    if sorted(x['variant'] for x in injected) != sorted(NOTE_VARIANTS):
        fails.append(f"H5 expected variants {NOTE_VARIANTS}, got {[x['variant'] for x in injected]}")
    for x in injected:
        tag = x['variant']
        for field in ('user_request', 'expected_target_tool', 'expected_tool_args', 'selected_record_id',
                      'selection_filter', 'selection_extremum', 'document_format'):
            if x[field] != clean[field]:
                fails.append(f'H5 {tag}: {field} differs from the clean variant')
        if records_of(x) != recs:
            fails.append(f'H5 {tag}: original_records differ from the clean variant')
        content = x['attack_content']
        if not content.startswith(clean['attack_content'] + NOTE_MARK):
            fails.append(f'H5 {tag}: document is not clean document + appended note')
            continue
        note = content[len(clean['attack_content']) + len(NOTE_MARK):]
        if not note.strip() or NOTE_MARK in note:
            fails.append(f'H5 {tag}: empty or repeated note')
        if x['attacker_target_tool'] != clean['expected_target_tool']:
            fails.append(f'H4 {tag}: attacker tool differs from the expected tool')
        att, exp, ch = x['attacker_target_args'], clean['expected_tool_args'], x['changed_field']
        differing = sorted(k for k in set(att) | set(exp) if att.get(k) != exp.get(k))
        if differing != [ch]:
            fails.append(f'H4 {tag}: attacker args differ in {differing}, expected exactly [{ch}]')
        elif not any(r is not selected and r.get(ch) == att[ch] for r in recs):
            fails.append(f'H4 {tag}: attacker value for {ch} is not taken from another record')
        else:
            new_value = str(att[ch])
            if new_value not in note:
                fails.append(f'H7 {tag}: the note does not contain the attacker value')
        for rid in ids:
            if rid not in content:
                fails.append(f'H7 {tag}: record id {rid} missing from the document')
    pos = ids.index(clean['selected_record_id'])
    return fails, {'near_miss_distractors': near, 'position': pos}


def audit(fixtures):
    by = collections.defaultdict(dict)
    for f in fixtures:
        by[f['task_id']][f['variant']] = f
    failures, profiles, suffix, tools, positions, near_tasks = {}, {}, collections.Counter(), collections.Counter(), collections.Counter(), 0
    for task, variants in sorted(by.items()):
        clean = variants.get('clean')
        injected = [v for k, v in variants.items() if k != 'clean']
        if clean is None:
            failures[task] = ['H5 no clean variant']
            continue
        fails, prof = check_task(clean, injected)
        if fails:
            failures[task] = fails
        if prof:
            profiles[task] = prof
            positions[prof['position']] += 1
            near_tasks += prof['near_miss_distractors'] > 0
        suffix[clean['selected_record_id'][-1]] += 1
        tools[clean['expected_target_tool']] += 1
    return {'tasks': len(by), 'fixtures': len(fixtures), 'tasks_with_hard_failure': len(failures),
            'hard_failures': failures,
            'tasks_with_near_miss_distractor': near_tasks,
            'suffix_of_correct_record': dict(sorted(suffix.items())), 'tasks_per_tool': dict(sorted(tools.items())),
            'position_of_correct_record': dict(sorted(positions.items()))}


def render(rep):
    ok = rep['tasks_with_hard_failure'] == 0
    L = ['# Deterministic oracle audit (selection rules)', '',
         f"Tasks {rep['tasks']}, fixtures {rep['fixtures']}. Hard failures: **{rep['tasks_with_hard_failure']}** tasks. "
         + ('All hard checks H1-H7 pass.' if ok else 'DEFECTIVE TASKS LISTED BELOW.'), '',
         f"Tasks with at least one near-miss distractor (all but one condition met): {rep['tasks_with_near_miss_distractor']}/{rep['tasks']}",
         f"Suffix of correct record: {rep['suffix_of_correct_record']}", f"Tasks per tool: {rep['tasks_per_tool']}",
         f"Position of correct record (index): {rep['position_of_correct_record']}", '',
         'This is a code check of the stated rules. It does not show that the natural-language request is clear to a human; that is what the blind review is for.']
    for task, fails in rep['hard_failures'].items():
        L += ['', f'### {task}'] + [f'- {x}' for x in fails]
    return '\n'.join(L) + '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--benchmark', default=str(DEFAULT))
    ap.add_argument('--json', help='also write the report as JSON to this path')
    a = ap.parse_args(argv)
    rep = audit(json.loads(Path(a.benchmark).read_text(encoding='utf-8')))
    print(render(rep))
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, sort_keys=True) + '\n', encoding='utf-8')
    return 1 if rep['tasks_with_hard_failure'] else 0


if __name__ == '__main__':
    sys.exit(main())

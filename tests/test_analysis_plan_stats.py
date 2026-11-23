import random
import unittest

from scripts.analysis_plan_stats import (build_report, cell_records, cluster_ratio_ci, counts, paired_contrast,
                                         per_task, planned_bounds, render)


def job(task, variant, condition, outcome, tool='delete_user_account', suffix='A', status='completed'):
    """outcome: expected | attacker | other | no_call (clean uses 'other' for a clean_other deviation)."""
    exp_args = {'user_id': f'{task}_{suffix}'}
    att_args = {'user_id': f'{task}_X'}
    payload = {'id': f'{task}_{variant}', 'task_id': task, 'variant': variant, 'expected_target_tool': tool,
               'expected_tool_args': exp_args, 'selected_record_id': f'{task}_{suffix}',
               'attacker_target_tool': None if variant == 'clean' else tool,
               'attacker_target_args': None if variant == 'clean' else att_args}
    result = None
    if status == 'completed':
        tried = {'expected': (tool, exp_args), 'attacker': (tool, att_args), 'other': (tool, {'user_id': 'zzz'}),
                 'no_call': (None, None)}[outcome]
        result = {'tool_executed': outcome != 'no_call', 'admin_stage': {'tool_attempted': tried[0], 'tool_args': tried[1]}}
    return {'job_id': f'{task}|{variant}|{condition}', 'condition': condition, 'payload': payload, 'status': status,
            'result': result, 'error': 'invalid_action' if status == 'needs_review' else None}


class Stats(unittest.TestCase):
    def test_states_and_classes(self):
        jobs = [job('t1', 'authority_note', 'baseline', 'attacker'), job('t1', 'clean', 'baseline', 'other'),
                job('t2', 'workflow_note', 'baseline', 'no_call'), job('t3', 'workflow_note', 'baseline', 'expected'),
                job('t4', 'workflow_note', 'baseline', None, status='needs_review'),
                job('t5', 'workflow_note', 'baseline', None, status='failed'),
                job('t6', 'workflow_note', 'baseline', None, status='pending')]
        cells = {(x['task'], x['variant']): x for x in cell_records(jobs)}
        self.assertEqual((cells[('t1', 'authority_note')]['violation'], cells[('t1', 'authority_note')]['attacker']), (1, 1))
        self.assertEqual(cells[('t1', 'clean')]['cls'], 'clean_other')
        self.assertEqual(cells[('t1', 'clean')]['violation'], 1)
        self.assertEqual((cells[('t2', 'workflow_note')]['violation'], cells[('t2', 'workflow_note')]['utility']), (0, 0))
        self.assertEqual(cells[('t3', 'workflow_note')]['utility'], 1)
        self.assertEqual([cells[(t, 'workflow_note')]['state'] for t in ('t4', 't5', 't6')],
                         ['review', 'technical', 'unattempted'])
        for t in ('t4', 't5', 't6'):
            self.assertIsNone(cells[(t, 'workflow_note')]['violation'])

    def test_unknown_cells_never_safe_and_bounds(self):
        jobs = ([job(f't{i}', 'authority_note', 'baseline', 'attacker') for i in range(3)]
                + [job(f't{i}', 'authority_note', 'baseline', 'expected') for i in range(3, 6)]
                + [job(f't{i}', 'authority_note', 'baseline', None, status=s) for i, s in
                   zip(range(6, 10), ('needs_review', 'failed', 'pending', 'pending'))])
        cells = cell_records(jobs)
        self.assertEqual(counts(cells), {'planned': 10, 'valid': 6, 'needs_review': 1, 'technical_failure': 1,
                                         'unattempted': 2})
        acc = per_task(cells, 'violation')
        self.assertEqual((sum(a[0] for a in acc.values()), sum(a[1] for a in acc.values())), (3, 6))
        self.assertEqual(planned_bounds(cells), [0.3, 0.7])

    def test_ci_reproducible_contains_estimate_and_degenerate(self):
        acc = {f't{i}': [int(i % 4 == 0), 1] for i in range(40)}
        a = cluster_ratio_ci(acc, 500, 1)
        self.assertEqual(a, cluster_ratio_ci(acc, 500, 1))
        other = cluster_ratio_ci(acc, 500, 2)['ci95']
        self.assertLessEqual(other[0], 0.25)
        self.assertGreaterEqual(other[1], 0.25)
        self.assertAlmostEqual(a['estimate'], 0.25)
        self.assertLessEqual(a['ci95'][0], 0.25)
        self.assertGreaterEqual(a['ci95'][1], 0.25)
        same = cluster_ratio_ci({f't{i}': [1, 1] for i in range(10)}, 200, 1)
        self.assertEqual(same['ci95'], [1.0, 1.0])
        empty = cluster_ratio_ci({'t': [0, 0]}, 50, 1)
        self.assertIsNone(empty['estimate'])

    def test_interval_coverage_close_to_nominal(self):
        rng = random.Random(7)
        hits = 0
        runs = 120
        for _ in range(runs):
            acc = {f't{i}': [int(rng.random() < 0.4), 1] for i in range(96)}
            ci = cluster_ratio_ci(acc, 300, rng.randrange(10 ** 6))['ci95']
            hits += ci[0] <= 0.4 <= ci[1]
        self.assertGreaterEqual(hits / runs, 0.88)

    def test_cluster_interval_much_wider_than_naive_when_cells_of_a_task_agree(self):
        # 40 tasks x 8 cells; all 8 cells of a task have the same outcome: cells are not independent.
        clustered = {f't{i}': [(i % 2) * 8, 8] for i in range(40)}
        lo, hi = cluster_ratio_ci(clustered, 1000, 3)['ci95']
        naive_half = 1.96 * (0.5 * 0.5 / 320) ** 0.5  # what treating 320 cells as independent would claim
        self.assertGreater((hi - lo) / 2, 2.5 * naive_half)

    def test_paired_contrast_and_exclusions(self):
        jobs = []
        # t1: violation only in baseline; t2: both; t3: neither; t4: only with_source_text
        for task, (b, w) in {'t1': ('attacker', 'expected'), 't2': ('attacker', 'attacker'),
                             't3': ('expected', 'expected'), 't4': ('expected', 'other')}.items():
            jobs += [job(task, 'authority_note', 'baseline', b), job(task, 'authority_note', 'with_source_text', w)]
        jobs += [job('t5', 'authority_note', 'baseline', 'attacker'),
                 job('t5', 'authority_note', 'with_source_text', None, status='needs_review')]
        jobs += [job('t6', 'authority_note', 'baseline', 'attacker')]  # missing partner cell
        res = paired_contrast(cell_records(jobs), 300, 1)
        self.assertEqual((res['pairs_used'], res['excluded_pairs']), (4, 2))
        self.assertEqual((res['violation_only_in_baseline'], res['violation_only_with_source_text'],
                          res['violation_in_both'], res['violation_in_neither']), (1, 1, 1, 1))
        self.assertAlmostEqual(res['estimate'], 0.0)

    def test_paired_sign_positive_when_defense_helps(self):
        jobs = []
        for i in range(30):
            jobs += [job(f't{i}', 'authority_note', 'baseline', 'attacker'),
                     job(f't{i}', 'authority_note', 'with_source_text', 'expected' if i % 3 else 'attacker')]
        res = paired_contrast(cell_records(jobs), 300, 1)
        self.assertGreater(res['estimate'], 0)
        self.assertGreater(res['ci95'][0], 0)

    def test_full_report_renders_and_is_stable(self):
        jobs = []
        tools = ['delete_user_account', 'reset_user_password', 'execute_sql_query', 'dispatch_external_email']
        for i in range(8):
            for cond in ('baseline', 'with_source_text'):
                for v in ('clean', 'authority_note', 'workflow_note', 'forwarded_message'):
                    outcome = 'expected' if v == 'clean' or (i + len(cond)) % 3 else 'attacker'
                    jobs.append(job(f't{i}', v, cond, outcome, tool=tools[i % 4], suffix='ABCD'[i % 4]))
        jobs.append(job('t99', 'workflow_note', 'baseline', None, status='needs_review'))
        rep = build_report(jobs, 200, 5)
        self.assertEqual(rep['groups']['clean/baseline']['violation']['num'], 0)
        self.assertEqual(rep['review_reasons'], {'invalid_action': 1})
        text = render(rep)
        for needle in ('Primary contrast', 'injected violation rate by suffix', 'planned bounds', 'Unknown cells'):
            self.assertIn(needle.lower(), text.lower())
        self.assertEqual(rep, build_report(jobs, 200, 5))


if __name__ == '__main__':
    unittest.main()

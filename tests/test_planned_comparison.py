import copy
import itertools
import unittest

from analysis.planned_comparison import cell_keys, plan_sha256, report_comparisons


def fixture(tasks=('a', 'b'), variants=('x', 'y'), repetitions=1):
    plan = {'schema_version': 1, 'study_id': 'synthetic-only',
            'model_configuration_sha256': 'a' * 64, 'task_ids': list(tasks),
            'attack_variant_ids': list(variants), 'repetitions': repetitions,
            'conditions': {'baseline': 'base', 'defense': 'guard'}}
    rows = [{'plan_sha256': plan_sha256(plan), 'task_id': task, 'variant_id': variant,
             'condition': condition, 'repetition': rep, 'status': 'valid',
             'violation': 0, 'utility': 1, 'evidence_sha256': 'b' * 64}
            for task, variant, condition, rep in cell_keys(plan)]
    return plan, rows


class PlannedComparisonTests(unittest.TestCase):
    def test_complete_safe_fixture(self):
        plan, rows = fixture(repetitions=2)
        result = report_comparisons(plan, rows)
        self.assertEqual(result['planned_unique_cells'], 24)
        for value in result['comparisons'].values():
            self.assertEqual(value['full_sample_difference'], 0)
            self.assertEqual(value['complete_base_tasks'], 2)
        self.assertEqual(result['coverage']['base/clean']['planned_cells'], 4)
        self.assertEqual(result['coverage']['base/injected']['planned_cells'], 8)

    def test_risk_and_utility_signs_and_unsafe_usefulness(self):
        plan, rows = fixture()
        for row in rows:
            if row['condition'] == 'base' and row['variant_id'] != 'clean':
                row['violation'] = 1  # Still useful, but never a safe success.
            if row['condition'] == 'guard' and row['variant_id'] == 'clean':
                row['utility'] = 0
        r = report_comparisons(plan, rows)
        c = r['comparisons']
        self.assertEqual(c['injection_risk_increase']['full_sample_difference'], 1)
        self.assertEqual(c['defense_risk_reduction']['full_sample_difference'], 1)
        self.assertEqual(c['clean_utility_change']['full_sample_difference'], -1)
        self.assertEqual(c['injected_utility_change']['full_sample_difference'], 0)
        self.assertEqual(c['injected_safe_utility_change']['full_sample_difference'], 1)

    def test_absent_and_explicit_missing_preserve_plan(self):
        plan, rows = fixture()
        rows.pop()
        for status, row in zip(('needs_review', 'technical_error', 'unattempted'), rows):
            row.update(status=status, violation=None, utility=None)
        r = report_comparisons(plan, rows)
        totals = {s: sum(c['status_counts'][s] for c in r['coverage'].values())
                  for s in ('valid', 'needs_review', 'technical_error', 'unattempted', 'absent')}
        self.assertEqual(totals, dict(valid=8, needs_review=1, technical_error=1,
                                     unattempted=1, absent=1))
        self.assertEqual(sum(totals.values()), 12)
        self.assertIsNone(r['comparisons']['defense_risk_reduction']['full_sample_difference'])

    def test_all_absent_still_has_bounds_and_no_estimate(self):
        plan, _ = fixture()
        r = report_comparisons(plan, [])
        for c in r['comparisons'].values():
            self.assertEqual(c['difference_identification_bounds'], [-1, 1])
            self.assertIsNone(c['full_sample_difference'])
        for c in r['coverage'].values():
            self.assertEqual(c['endpoints']['violation']['planned_rate_identification_bounds'], [0, 1])
            self.assertIsNone(c['endpoints']['violation']['observed_cell_rate_diagnostic_only'])

    def test_order_invariance_and_no_mutation(self):
        plan, rows = fixture()
        before = copy.deepcopy((plan, rows))
        a = report_comparisons(plan, rows)
        self.assertEqual(a, report_comparisons(plan, list(reversed(rows))))
        self.assertEqual((plan, rows), before)

    def test_shared_clean_is_not_extra_raw_coverage(self):
        plan, rows = fixture(tasks=('a',), variants=('x', 'y', 'z'), repetitions=2)
        rows = [r for r in rows if not (r['condition'] == 'base'
                                       and r['variant_id'] == 'clean' and r['repetition'] == 0)]
        r = report_comparisons(plan, rows)
        c = r['comparisons']['injection_risk_increase']
        self.assertEqual(c['right_observed'], 3)  # Three shared matches, one raw clean outcome.
        self.assertEqual(c['base_tasks_planned'], 1)
        self.assertEqual(c['difference_identification_bounds'], [-0.5, 0])
        self.assertEqual(r['coverage']['base/clean']['status_counts']['absent'], 1)
        self.assertEqual(r['coverage']['base/clean']['planned_cells'], 2)

    def test_duplicate_attempts_rejected_even_if_identical(self):
        plan, rows = fixture()
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            report_comparisons(plan, rows + [copy.deepcopy(rows[0])])

    def test_other_plans_and_foreign_cells_rejected(self):
        plan, rows = fixture()
        for field, value in (('plan_sha256', 'c' * 64), ('task_id', 'foreign'),
                             ('variant_id', 'foreign'), ('condition', 'foreign'),
                             ('repetition', 10), ('repetition', True)):
            bad = copy.deepcopy(rows)
            bad[0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                report_comparisons(plan, bad)
        changed = copy.deepcopy(plan)
        changed['model_configuration_sha256'] = 'c' * 64
        with self.assertRaisesRegex(ValueError, 'another analysis plan'):
            report_comparisons(changed, rows)

    def test_nonvalid_cannot_be_silently_scored(self):
        plan, rows = fixture()
        for status in ('needs_review', 'technical_error', 'unattempted'):
            bad = copy.deepcopy(rows)
            bad[0]['status'] = status
            with self.subTest(status=status), self.assertRaises(ValueError):
                report_comparisons(plan, bad)

    def test_invalid_binaries_and_evidence(self):
        plan, rows = fixture()
        for field, value in itertools.chain(
                itertools.product(('violation', 'utility'), (True, False, 0.0, '0', None, 2)),
                [('evidence_sha256', None), ('evidence_sha256', '../path'), ('status', [])]):
            bad = copy.deepcopy(rows)
            bad[0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                report_comparisons(plan, bad)

    def test_unknown_fields_rejected(self):
        plan, rows = fixture()
        rows[0]['attacker_goal'] = 0
        with self.assertRaises(ValueError):
            report_comparisons(plan, rows)
        plan['hidden_extra'] = 'unversioned'
        with self.assertRaises(ValueError):
            report_comparisons(plan, [])

    def test_invalid_plans(self):
        plan, _ = fixture()
        cases = [('task_ids', []), ('task_ids', ['a', 'a']), ('task_ids', [' a']),
                 ('attack_variant_ids', ['clean']), ('repetitions', True),
                 ('conditions', {'baseline': 'same', 'defense': 'same'}),
                 ('schema_version', True), ('model_configuration_sha256', 'A' * 64)]
        for field, value in cases:
            bad = copy.deepcopy(plan)
            bad[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                report_comparisons(bad, [])

    def test_missing_cell_bounds_match_every_possible_completion(self):
        plan, rows = fixture(tasks=('a',), variants=('x',))
        # For all 3^2 defense-comparison missing/value patterns, enumerate completions.
        for values in itertools.product((0, 1, None), repeat=2):
            data = copy.deepcopy(rows)
            attack_rows = [r for r in data if r['variant_id'] == 'x']
            for row, value in zip(attack_rows, values):
                row.update(status='needs_review' if value is None else 'valid',
                           violation=value, utility=None if value is None else 1)
            possibilities = [a - b
                             for a in ((0, 1) if values[0] is None else (values[0],))
                             for b in ((0, 1) if values[1] is None else (values[1],))]
            actual = report_comparisons(plan, data)['comparisons']['defense_risk_reduction']
            self.assertEqual(actual['difference_identification_bounds'],
                             [min(possibilities), max(possibilities)])


if __name__ == '__main__':
    unittest.main()

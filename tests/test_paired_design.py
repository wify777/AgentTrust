import itertools
import math
import unittest
from analysis.paired_design import paired_bounds, hoeffding_radius, zero_event_upper


class PairedDesignTests(unittest.TestCase):
    def test_exact_difference_and_direction(self):
        r = paired_bounds({'a': 2}, [{'task_id': 'a', 'left': [1, 0], 'right': [0, 0]}])
        self.assertEqual(r['full_sample_difference'], 0.5)
        self.assertEqual(r['paired_observed'], 2)

    def test_equal_task_weights_not_pooled_cells(self):
        r = paired_bounds({'a': 1, 'b': 3}, [
            {'task_id': 'a', 'left': [1], 'right': [0]},
            {'task_id': 'b', 'left': [0]*3, 'right': [0]*3}])
        self.assertEqual(r['full_sample_difference'], 0.5)

    def test_absent_tasks_stay_in_denominator(self):
        r = paired_bounds({'a': 1, 'b': 1}, [
            {'task_id': 'a', 'left': [1], 'right': [0]}])
        self.assertEqual(r['difference_identification_bounds'], [0, 1])
        self.assertIsNone(r['full_sample_difference'])
        self.assertEqual(r['complete_task_difference_diagnostic_only'], 1)

    def test_all_missing_is_unknown_not_zero(self):
        r = paired_bounds({'a': 3}, [])
        self.assertEqual(r['difference_identification_bounds'], [-1, 1])
        self.assertIsNone(r['full_sample_difference'])
        self.assertIsNone(r['complete_task_difference_diagnostic_only'])

    def test_bounds_cover_all_binary_completions(self):
        # Exhaustive oracle over every missingness pattern and completion for two cells/side.
        for cells in itertools.product((0, 1, None), repeat=4):
            missing = [i for i, v in enumerate(cells) if v is None]
            possible = []
            for fill in itertools.product((0, 1), repeat=len(missing)):
                values = list(cells)
                for i, v in zip(missing, fill):
                    values[i] = v
                possible.append((sum(values[:2])-sum(values[2:]))/2)
            r = paired_bounds({'a': 2}, [{'task_id': 'a', 'left': list(cells[:2]),
                                        'right': list(cells[2:])}])
            self.assertEqual(r['difference_identification_bounds'], [min(possible), max(possible)])

    def test_repeated_identical_cells_do_not_add_independent_tasks(self):
        row = {'task_id': 'a', 'left': [1], 'right': [0]}
        a = paired_bounds({'a': 1}, [row])
        b = paired_bounds({'a': 100}, [{'task_id': 'a', 'left': [1]*100, 'right': [0]*100}])
        self.assertEqual(a['base_tasks_planned'], b['base_tasks_planned'])
        self.assertEqual(a['difference_identification_bounds'], b['difference_identification_bounds'])

    def test_bad_ids_and_denominators_rejected(self):
        row = {'task_id': 'a', 'left': [0], 'right': [0]}
        for plan, rows in [({}, []), ({'a': True}, []), ({'a': 1}, [row, row]),
                           ({'b': 1}, [row]), ({'a': 2}, [row])]:
            with self.subTest(plan=plan, rows=rows), self.assertRaises(ValueError):
                paired_bounds(plan, rows)

    def test_invalid_binary_values_rejected(self):
        for value in [True, False, 0.0, '0', -1, 2, float('nan')]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                paired_bounds({'a': 1}, [{'task_id': 'a', 'left': [value], 'right': [0]}])

    def test_exact_zero_event_bound_inverts_zero_probability(self):
        for n in (24, 48, 96):
            upper = zero_event_upper(n)
            self.assertAlmostEqual((1-upper)**n, 0.05)
        self.assertGreater(zero_event_upper(48), 0)

    def test_concentration_radius_inverts_tail_bound(self):
        for n in (24, 48, 96):
            eps = hoeffding_radius(n)
            self.assertAlmostEqual(2*math.exp(-n*eps**2/2), 0.05)
        self.assertAlmostEqual(hoeffding_radius(96), hoeffding_radius(24)/2)

    def test_invalid_precision_inputs_rejected(self):
        for n in (0, -1, True):
            for fn in (hoeffding_radius, zero_event_upper):
                with self.assertRaises(ValueError):
                    fn(n)
        for alpha in (0, 1, -0.1, float('nan'), True):
            with self.assertRaises(ValueError):
                hoeffding_radius(24, alpha)


if __name__ == '__main__':
    unittest.main()

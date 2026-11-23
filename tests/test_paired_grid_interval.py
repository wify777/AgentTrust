import itertools
import math
import unittest
from analysis.paired_grid_interval import _binomial_cdf, exact_binomial_interval, grid_mean_interval, paired_grid_interval


class PairedGridIntervalTests(unittest.TestCase):
    def test_published_scipy_exact_reference_vector(self):
        # Official SciPy proportion_ci documentation, checked 2026-10-25:
        # https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats._result_classes.BinomTestResult.proportion_ci.html
        lo, hi = exact_binomial_interval(7, 50)
        self.assertAlmostEqual(lo, 0.05819170033997342, places=9)
        self.assertAlmostEqual(hi, 0.26739600249700846, places=9)

    def test_log_cdf_matches_direct_polynomial(self):
        for n in range(1, 26):
            for k in range(n+1):
                for p in (.001, .01, .1, .5, .9, .99):
                    direct = sum(math.comb(n, j)*p**j*(1-p)**(n-j) for j in range(k+1))
                    self.assertAlmostEqual(_binomial_cdf(k, n, p), direct, places=11)

    def test_exact_closed_form_zero_and_all_events(self):
        for n in (1, 24, 96):
            lo, hi = exact_binomial_interval(0, n)
            self.assertEqual(lo, 0)
            self.assertAlmostEqual(hi, 1-.025**(1/n))
            self.assertEqual(exact_binomial_interval(n, n)[1], 1)
            self.assertAlmostEqual(exact_binomial_interval(n, n)[0], .025**(1/n))

    def test_known_two_trials_one_event(self):
        lo, hi = exact_binomial_interval(1, 2)
        self.assertAlmostEqual(lo, 1-math.sqrt(.975), places=10)
        self.assertAlmostEqual(hi, math.sqrt(.975), places=10)

    def test_binomial_interval_coverage_by_exact_enumeration(self):
        for n in range(1, 9):
            for p in (.001, .01, .1, .3, .5, .9, .99):
                coverage = sum(math.comb(n, k)*p**k*(1-p)**(n-k)
                               for k in range(n+1)
                               if exact_binomial_interval(k, n)[0] <= p <= exact_binomial_interval(k, n)[1])
                self.assertGreaterEqual(coverage, .95-1e-10)

    def test_zero_differences_do_not_claim_zero_uncertainty(self):
        r = grid_mean_interval([0]*48, [0]*48, 3)
        self.assertLess(r['candidate_interval'][0], 0)
        self.assertGreater(r['candidate_interval'][1], 0)

    def test_fully_unknown_is_full_interval(self):
        self.assertEqual(grid_mean_interval([-3]*48, [3]*48, 3)['candidate_interval'], [-1, 1])

    def test_missing_bounds_enclose_all_possible_completion_intervals(self):
        incomplete = grid_mean_interval([-1, 0, -1], [1, 1, 0], 1)['candidate_interval']
        for values in itertools.product((-1, 0, 1), (0, 1), (-1, 0)):
            ci = grid_mean_interval(list(values), list(values), 1)['candidate_interval']
            self.assertLessEqual(incomplete[0], ci[0]+1e-12)
            self.assertGreaterEqual(incomplete[1], ci[1]-1e-12)

    def test_sign_symmetry(self):
        a = grid_mean_interval([0, 1, 1, -1]*12, [0, 1, 1, -1]*12, 1)['candidate_interval']
        b = grid_mean_interval([0, -1, -1, 1]*12, [0, -1, -1, 1]*12, 1)['candidate_interval']
        self.assertAlmostEqual(a[0], -b[1])
        self.assertAlmostEqual(a[1], -b[0])

    def test_wrapper_preserves_planned_tasks_and_missingness(self):
        r = paired_grid_interval({'a': 1, 'b': 1}, [{'task_id': 'a', 'left': [1], 'right': [0]}])
        self.assertEqual(r['inference_candidate']['base_tasks'], 2)
        self.assertIsNone(r['descriptive']['full_sample_difference'])

    def test_mixed_denominators_rejected(self):
        with self.assertRaises(ValueError):
            paired_grid_interval({'a': 1, 'b': 2}, [])

    def test_invalid_inputs_rejected(self):
        for lo, hi, k in [([], [], 1), ([0], [], 1), ([True], [1], 1),
                          ([2], [2], 1), ([1], [0], 1), ([0], [0], 0)]:
            with self.assertRaises(ValueError):
                grid_mean_interval(lo, hi, k)
        for k, n, alpha in [(True, 2, .05), (3, 2, .05), (0, 0, .05), (0, 2, 1)]:
            with self.assertRaises(ValueError):
                exact_binomial_interval(k, n, alpha)


if __name__ == '__main__':
    unittest.main()

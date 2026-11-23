import unittest
from decimal import Decimal
from evaluation.cost_envelope import BASIS, PER_REQUEST_USD, validate_cost, before_request
from evaluation.budget import BudgetExceeded


class CostEnvelopeTests(unittest.TestCase):
    def test_exact_decimal_upper_envelope_not_price_prediction(self):
        self.assertEqual(PER_REQUEST_USD, Decimal('0.039936'))
        cap = validate_cost(dict(max_usd='0.25', pricing_basis=BASIS), 6)
        for used in range(6): before_request(cap, used)
        with self.assertRaises(BudgetExceeded): before_request(cap, 6)

    def test_invalid_price_basis_cap_and_unfunded_retry_ceiling_rejected(self):
        for value in ('0', '-1', 'NaN', 'Infinity', 'bad', '0.01', 0.25, True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_cost(dict(max_usd=value, pricing_basis=BASIS), 6)
        with self.assertRaises(ValueError): validate_cost(dict(max_usd='0.25',pricing_basis='other'),6)
        self.assertEqual(validate_cost(dict(max_usd='0.25',pricing_basis=BASIS),64), Decimal('0.25'))

    def test_cumulative_reservations_not_success_count(self):
        cap=validate_cost(dict(max_usd='0.25', pricing_basis=BASIS), 6)
        # Crash, failure and retry reservations stay charged; no refunds on restart.
        with self.assertRaises(BudgetExceeded): before_request(cap, 100)
        for invalid in (True, -1, 1.5):
            with self.assertRaises(ValueError): before_request(cap,invalid)

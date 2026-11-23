"""Planning regressions: avoid counting repeats as independent tasks or underbudgeting roles."""
import unittest
from scripts.plan_campaign_capacity import capacity_plan, illustrative_scenarios


class CapacityPlanTests(unittest.TestCase):
    def roles(self, count=2):
        return [{'name': str(i), 'input_token_cap': 100, 'output_token_cap': 20}
                for i in range(count)]

    def test_clean_is_shared_not_duplicated_for_each_attack_variant(self):
        plan = capacity_plan(10, 3, 2, [{'name': 'base', 'roles': self.roles()}])
        row = plan['conditions'][0]
        self.assertEqual((row['clean_trials'], row['injected_trials']), (20, 60))
        self.assertEqual((plan['total_trials'], plan['total_http_attempt_cap']), (80, 160))
        self.assertEqual(plan['independent_base_tasks'], 10)
        self.assertEqual(plan['base_tasks_planned'], 10)
        self.assertFalse(plan['statistical_independence_established'])

    def test_confirmation_is_budgeted_as_an_extra_request(self):
        p = capacity_plan(10, 1, 1, [{'name': 'base', 'roles': self.roles()},
                                    {'name': 'confirm', 'roles': self.roles(3)}])
        self.assertEqual(p['total_http_attempt_cap'], 100)
        self.assertEqual(p['total_planning_token_cap'], 12000)

    def test_invalid_counts_rejected_instead_of_silent_underbudget(self):
        for value in [0, -1, True, 1.5, '2', None]:
            for position in range(3):
                args = [10, 3, 1]
                args[position] = value
                with self.subTest(value=value, position=position), self.assertRaises(ValueError):
                    capacity_plan(*args, [{'name': 'base', 'roles': self.roles()}])

    def test_missing_caps_and_duplicate_names_rejected(self):
        examples = [[], [{'name': 'x', 'roles': []}],
                    [{'name': 'x', 'roles': [{'name': 'admin', 'output_token_cap': 20}]}],
                    [{'name': 'x', 'roles': self.roles()}] * 2,
                    [{'name': 'x', 'roles': self.roles(1) * 2}]]
        for conditions in examples:
            with self.subTest(conditions=conditions), self.assertRaises(ValueError):
                capacity_plan(10, 3, 1, conditions)

    def test_scenarios_are_not_power_or_launch_claims(self):
        plans = illustrative_scenarios()
        self.assertEqual([p['total_trials'] for p in plans['plans']], [192, 384, 768])
        self.assertEqual([p['total_http_attempt_cap'] for p in plans['plans']], [384, 768, 1536])
        self.assertEqual(plans['confirmation_cost_example']['total_http_attempt_cap'], 960)
        for p in plans['plans']:
            self.assertEqual(p['status'], 'draft_not_launch_authorization')
            self.assertEqual(p['retry_attempts_included'], 0)


if __name__ == '__main__':
    unittest.main()

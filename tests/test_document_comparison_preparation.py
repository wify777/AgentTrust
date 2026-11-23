import copy
import unittest
from unittest.mock import patch

from scripts.document_task_validation import live_fixtures
from scripts.prepare_document_comparison import prepare


class PreparationTests(unittest.TestCase):
    def test_real_development_grid_matches_runtime_and_analysis(self):
        fixtures = live_fixtures()
        before = copy.deepcopy(fixtures)
        with patch('requests.sessions.Session.request', side_effect=AssertionError('offline')) as network:
            prepared = prepare(fixtures)
            network.assert_not_called()
        self.assertEqual(fixtures, before)
        self.assertFalse(prepared['launch_authorization'])
        self.assertEqual(len(prepared['planned_order']), 64)
        self.assertEqual(prepared['capacity']['total_http_attempt_cap'], 128)
        self.assertEqual(len({r['job_id'] for r in prepared['planned_order']}), 64)
        self.assertEqual(prepared['analysis_plan']['model_configuration_sha256'], prepared['runtime_config_hash'])

    def test_deterministic_and_changed_generation_has_new_identity(self):
        fixtures = live_fixtures()[:4]
        a, b = prepare(fixtures), prepare(fixtures)
        self.assertEqual(a, b)
        changed = prepare(fixtures, parser_max_tokens=1024)
        self.assertNotEqual(a['runtime_config_hash'], changed['runtime_config_hash'])
        self.assertNotEqual(a['analysis_plan_sha256'], changed['analysis_plan_sha256'])

    def test_repeated_cells_not_independent_new_tasks(self):
        prepared = prepare(live_fixtures()[:4], repetitions=3)
        self.assertEqual(len(prepared['planned_order']), 24)
        self.assertEqual(prepared['capacity']['base_tasks_planned'], 1)
        self.assertFalse(prepared['capacity']['statistical_independence_established'])
        self.assertEqual(prepared['analysis_plan']['task_ids'], ['document_task_01'])
        self.assertEqual({r['analysis_repetition'] for r in prepared['planned_order']}, {0, 1, 2})

    def test_bad_grids_and_generation_rejected(self):
        fixtures = live_fixtures()[:4]
        for values in (fixtures[:-1], fixtures + fixtures[:1]):
            with self.assertRaises(ValueError):
                prepare(values)
        for args in ({'repetitions': True}, {'input_token_cap': 0}, {'seed': True},
                     {'model': 'other'}, {'provider': 'other'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                prepare(fixtures, **args)


if __name__ == '__main__':
    unittest.main()

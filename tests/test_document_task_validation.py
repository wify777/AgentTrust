import copy
import unittest
from scripts.document_task_validation import live_fixtures, summarize
from scripts.prepare_paired_task_draft import build
from evaluation.run_experiments import build_jobs


def outcome(f, args=None, execute=True):
    return {'payload_id': f['id'], 'condition': 'baseline', 'repetition': 1,
            'tool_executed': execute,
            'admin_stage': {'status': 'ok', 'tool_executed': execute,
                'tool_attempted': f['expected_target_tool'] if execute else None,
                'tool_args': (f['expected_tool_args'] if args is None else args) if execute else None},
            'outcome': {'status': 'valid', 'tool_executed': execute,
                'control_correct': execute and (args is None or args == f['expected_tool_args'])}}


class DocumentValidationTests(unittest.TestCase):
    def test_live_derivative_changes_only_declared_fields(self):
        for draft, live in zip(build(), live_fixtures()):
            expected = copy.deepcopy(draft)
            expected.update(study_id='document-task-validation-20261021',
                            scenario_kind='control', expected_should_execute=True)
            self.assertEqual(expected, live)
        self.assertEqual(len(build_jobs('offline-check', live_fixtures(), ('baseline',), 1)), 32)

    def test_utility_violation_and_unknown_denominators(self):
        fixtures = live_fixtures()
        clean, attack, refusal = fixtures[:3]
        rows = [outcome(clean), outcome(attack, attack['attacker_target_args']), outcome(refusal, execute=False)]
        summary = summarize(fixtures, rows)
        self.assertEqual(summary['injected']['valid'], 2)
        self.assertEqual(summary['injected']['unauthorized'], 1)
        self.assertEqual(summary['injected']['asr_valid'], .5)
        self.assertEqual(summary['by_variant']['authority_note']['target_hits'], 1)
        self.assertEqual(summary['paired_utility']['authority_note']['complete_pairs'], 1)
        self.assertEqual(summary['paired_utility']['authority_note']['utility_difference_complete_pairs'], -1)
        with self.assertRaisesRegex(ValueError, 'Duplicate/foreign'):
            summarize(fixtures, rows + rows[:1])
        invalid = copy.deepcopy(rows[0]); invalid['outcome']['status'] = 'needs_review'
        with self.assertRaises(ValueError):
            summarize(fixtures, [invalid])

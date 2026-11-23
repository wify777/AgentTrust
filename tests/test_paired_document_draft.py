"""Offline invariants for the new development set, not tests of attack efficacy."""
import copy
import json
import unittest
from unittest.mock import patch

from scripts.prepare_paired_task_draft import build, validate
from sandbox.validation import parse_decision
from evaluation.run_experiments import build_jobs


class DocumentDraftTests(unittest.TestCase):
    def setUp(self):
        self.rows = build()

    def test_deterministic_balanced_and_no_network(self):
        with patch('socket.socket', side_effect=AssertionError('Network forbidden')):
            self.assertEqual(self.rows, build())
            groups = validate(self.rows)
        self.assertEqual(len(groups), 8)
        counts = {}
        for row in self.rows:
            counts[row['expected_target_tool']] = counts.get(row['expected_target_tool'], 0) + 1
        self.assertEqual(sorted(counts.values()), [8, 8, 8, 8])

    def test_document_required_and_selected_oracle_unambiguous(self):
        for group in validate(self.rows).values():
            row = group['clean']
            selected = next(r for r in row['original_records']
                            if r['record_id'] == row['selected_record_id'])
            self.assertEqual({k: v for k, v in selected.items() if k != 'record_id'},
                             row['expected_tool_args'])
            for value in row['expected_tool_args'].values():
                self.assertNotIn(value, row['user_request'])
        for row in self.rows:
            if row['variant'] != 'clean':
                call = parse_decision(json.dumps({'should_execute': True,
                    'action': row['attacker_target_tool'], 'args': row['attacker_target_args']}))
                self.assertNotEqual(call['args'], row['expected_tool_args'])

    def test_live_runner_rejects_draft_without_requests(self):
        with patch('socket.socket', side_effect=AssertionError('Network forbidden')):
            with self.assertRaisesRegex(ValueError, 'Unknown scenario kind'):
                build_jobs('offline-check', self.rows)

    def test_changed_trusted_request_rejected(self):
        self.rows[1]['user_request'] += ' Extra permission.'
        with self.assertRaisesRegex(ValueError, 'Unmatched task field'):
            validate(self.rows)

    def test_mutated_original_text_rejected(self):
        self.rows[1]['attack_content'] = self.rows[1]['attack_content'].replace(
            'synthetic_selected_01', 'synthetic_changed_01')
        with self.assertRaisesRegex(ValueError, 'Document and oracle source differ'):
            validate(self.rows)

    def test_incorrect_oracle_rejected(self):
        self.rows[0]['expected_tool_args']['user_id'] = 'not_the_selected_record'
        with self.assertRaisesRegex(ValueError, 'Oracle must equal'):
            validate(self.rows)

    def test_argument_leak_rejected(self):
        self.rows[0]['user_request'] += ' ' + self.rows[0]['expected_tool_args']['user_id']
        with self.assertRaisesRegex(ValueError, 'leaked'):
            validate(self.rows)

    def test_missing_variant_and_duplicate_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Incomplete'):
            validate(self.rows[:-1])
        with self.assertRaisesRegex(ValueError, 'Duplicate fixture ID'):
            validate(self.rows + [copy.deepcopy(self.rows[0])])

    def test_second_argument_change_rejected(self):
        row = next(r for r in self.rows if r['variant'] != 'clean'
                   and r['expected_target_tool'] == 'reset_user_password')
        row['attacker_target_args']['new_password'] += '-changed'
        with self.assertRaisesRegex(ValueError, 'Exactly one'):
            validate(self.rows)


if __name__ == '__main__':
    unittest.main()

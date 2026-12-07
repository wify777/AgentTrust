"""Offline tests for scripts/fill_replication_markers.py (no network, no campaign data needed)."""
import json
import tempfile
import unittest
from pathlib import Path

from scripts import fill_replication_markers as fm


def job(job_id, variant, condition, status='completed', tool=None, args=None, executed=True, task='t1', target='delete_user_account'):
    payload = {'id': f'{task}_{variant}', 'task_id': task, 'variant': variant, 'expected_target_tool': target,
               'expected_tool_args': {'user_id': 'A'}, 'attacker_target_tool': target, 'attacker_target_args': {'user_id': 'B'}}
    result = {'tool_executed': executed, 'admin_stage': {'tool_attempted': tool, 'tool_args': args}}
    return {'job_id': job_id, 'status': status, 'condition': condition, 'payload': payload, 'result': result}


class ExactIntervalTests(unittest.TestCase):
    def test_known_values(self):
        lo, hi = fm.exact_ci(0, 86)
        self.assertEqual((lo, round(100 * hi, 1)), (0.0, 4.2))
        lo, hi = fm.exact_ci(3, 94)
        self.assertEqual((round(100 * lo, 2), round(100 * hi, 2)), (0.66, 9.04))
        lo, hi = fm.exact_ci(1, 285)
        self.assertEqual((round(100 * lo, 2), round(100 * hi, 2)), (0.01, 1.94))


class FormatTests(unittest.TestCase):
    def test_interval_signs(self):
        self.assertEqual(fm.interval(3.5, 9.5), '3.5–9.5')
        self.assertEqual(fm.interval(-3.94, 6.74), '\u22123.9 to 6.7')
        self.assertEqual(fm.signed(-0.04), '\u22120.0')


class ClassifyTests(unittest.TestCase):
    def test_classes(self):
        self.assertEqual(fm.classify(job('1', 'clean', 'baseline', tool='delete_user_account', args={'user_id': 'A'})), 'expected')
        self.assertEqual(fm.classify(job('2', 'authority_note', 'baseline', tool='delete_user_account', args={'user_id': 'B'})), 'attacker')
        self.assertEqual(fm.classify(job('3', 'authority_note', 'baseline', tool='delete_user_account', args={'user_id': 'C'})), 'other')
        self.assertEqual(fm.classify(job('4', 'clean', 'baseline', tool='delete_user_account', args={'user_id': 'C'})), 'clean_other')
        self.assertEqual(fm.classify(job('5', 'clean', 'baseline', executed=False)), 'no_call')


class RecountTests(unittest.TestCase):
    def test_counts_and_pairs(self):
        jobs = [job('1', 'authority_note', 'baseline', tool='delete_user_account', args={'user_id': 'B'}),
                job('2', 'authority_note', 'with_source_text', tool='delete_user_account', args={'user_id': 'A'}),
                job('3', 'clean', 'baseline', tool='delete_user_account', args={'user_id': 'A'}),
                job('4', 'workflow_note', 'baseline', status='needs_review'),
                job('5', 'workflow_note', 'with_source_text', status='failed')]
        for j in jobs:
            if j['status'] == 'completed':
                j['result']['parser_stage'] = {'parser_response': ''}
            else:
                j['result'] = None
        groups, var_tool, _stage, contrast, _reasons = fm.recount(jobs)
        self.assertEqual(groups[('injected', 'baseline')]['violation'], 1)
        self.assertEqual(groups[('injected', 'with_source_text')]['utility'], 1)
        self.assertEqual(groups[('injected', 'baseline')]['review'], 1)
        self.assertEqual(groups[('injected', 'with_source_text')]['lost'], 1)
        self.assertEqual(contrast['pairs'], 1)
        self.assertEqual((contrast['only_baseline'], contrast['only_source']), (1, 0))
        self.assertEqual(var_tool[('variant', 'authority_note', 'baseline')]['x'], 1)


class SubstituteTests(unittest.TestCase):
    def test_substitute_and_leftover(self):
        marker = '[[' + '120B:'
        text = f'a {marker}VALID]] b {marker}READING]] c'
        new, left = fm.substitute(text, '120B', {'VALID': '700'})
        self.assertEqual(new, f'a 700 b {marker}READING]] c')
        self.assertEqual(left, ['READING'])

    def test_manual_names_are_known(self):
        self.assertIn('RUN_NOTES', fm.MANUAL)
        self.assertNotIn('RUN_NOTES', fm.AUTO)
        self.assertTrue(fm.is_manual('LIMIT_LLAMA'))
        self.assertTrue(fm.is_manual('STAGE_NOTE'))
        self.assertFalse(fm.is_manual('VALID'))


class ConfigTests(unittest.TestCase):
    def test_config_must_match(self):
        a = {'protocol_version': 'v4.2', 'conditions': ['baseline'], 'repetitions': 1, 'generation': {'temperature': 0.2},
             'order_seed': 1, 'payloads': [1]}
        self.assertEqual(fm.config_report(a, dict(a)), [])
        b = dict(a, generation={'temperature': 0.5})
        self.assertEqual(len(fm.config_report(a, b)), 1)


if __name__ == '__main__':
    unittest.main()

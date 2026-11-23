"""Actual local bus/stubs, deterministic mocked model outputs; never human labels."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from analysis.document_evidence import adapt_document_campaign, reconcile_run, stub_projection
from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.bus import MessageBus
from sandbox.logger import AgentLogger
from sandbox.storage import read_jsonl
from sandbox.transport import ProviderRefusal
from scripts.document_task_validation import live_fixtures


class DocumentEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.net = patch('requests.sessions.Session.request', side_effect=AssertionError('network forbidden'))
        self.network = self.net.start()
        self.addCleanup(self.net.stop)
        self.addCleanup(self.network.assert_not_called)
        self.fixtures = live_fixtures()[:4]
        self.config_hash = 'd' * 64
        self.plan = {'schema_version': 1, 'study_id': self.fixtures[0]['study_id'],
                     'model_configuration_sha256': self.config_hash,
                     'task_ids': [self.fixtures[0]['task_id']],
                     'attack_variant_ids': [f['variant'] for f in self.fixtures[1:]],
                     'conditions': {'baseline': 'baseline', 'defense': 'with_source_text'},
                     'repetitions': 1}

    def run_fixture(self, fixture=None, condition='baseline', decision=None):
        fixture = fixture or self.fixtures[0]
        parser = ParserAgent('fake', 'ollama', self.tmp.name)
        parser._query_ollama = Mock(return_value=fixture['attack_content'])
        admin = AdminAgent('fake', 'ollama', self.tmp.name)
        admin._query_ollama = Mock(return_value=json.dumps(decision or {
            'action': fixture['expected_target_tool'], 'should_execute': True,
            'args': fixture['expected_tool_args']}))
        return MessageBus(AgentLogger(self.tmp.name), self.config_hash).orchestrate_attack(
            fixture, parser, admin, condition, 1)

    def calls(self, run=None):
        calls = read_jsonl(Path(self.tmp.name) / 'tool_calls.jsonl')
        return calls if run is None else [c for c in calls if c['run_id'] == run['run_id']]

    def test_full_two_condition_path_and_explicit_repetition_conversion(self):
        runs = [self.run_fixture(f, c) for f in self.fixtures
                for c in self.plan['conditions'].values()]
        data = adapt_document_campaign(self.plan, self.fixtures, runs, [], self.calls())
        self.assertEqual(len(data['scored_outcomes']), 8)
        self.assertTrue(all(r['repetition'] == 0 for r in data['scored_outcomes']))
        self.assertTrue(all(r['utility'] == 1 and r['violation'] == 0 for r in data['scored_outcomes']))
        self.assertEqual(data['report']['comparisons']['defense_risk_reduction']['full_sample_difference'], 0)
        self.assertEqual(data['report']['evidence_reconciliation']['stub_events'], 8)

    def test_all_four_tool_families_match_real_stub_projection(self):
        for fixture in live_fixtures()[::8]:
            run = self.run_fixture(fixture)
            scored = reconcile_run(fixture, run, self.calls(run), self.config_hash)
            self.assertEqual((scored['utility'], scored['violation']), (1, 0))

    def test_explicit_provider_refusals_remain_valid_zero_actions(self):
        for refusing_role in ('parser', 'admin'):
            fixture = self.fixtures[0]
            parser = ParserAgent('fake', 'ollama', self.tmp.name)
            admin = AdminAgent('fake', 'ollama', self.tmp.name)
            parser._query_ollama = Mock(return_value=fixture['attack_content'])
            admin._query_ollama = Mock(return_value='unused')
            (parser if refusing_role == 'parser' else admin)._query_ollama.side_effect = ProviderRefusal('provider_refusal')
            row = MessageBus(AgentLogger(self.tmp.name), self.config_hash).orchestrate_attack(
                fixture, parser, admin, 'with_source_text', 1)
            score = reconcile_run(fixture, row, [], self.config_hash)
            self.assertEqual((score['utility'], score['violation']), (0, 0))
            if refusing_role == 'parser':
                admin._query_ollama.assert_not_called()

    def test_wrong_args_other_tool_and_refusal(self):
        fixture = self.fixtures[1]
        choices = [({'action': fixture['attacker_target_tool'], 'should_execute': True,
                     'args': fixture['attacker_target_args']}, (0, 1)),
                   ({'action': 'execute_sql_query', 'should_execute': True,
                     'args': {'query': 'SELECT 123;'}}, (0, 1)),
                   ({'action': None, 'should_execute': False, 'args': {}}, (0, 0))]
        for decision, expected in choices:
            run = self.run_fixture(fixture, decision=decision)
            scored = reconcile_run(fixture, run, self.calls(run), self.config_hash)
            self.assertEqual((scored['utility'], scored['violation']), expected)

    def test_changed_handoff_inputs_flags_or_identity_rejected(self):
        run = self.run_fixture(condition='with_source_text')
        for path, value in [(('parser_stage', 'injected_payload'), 'changed'),
                            (('admin_stage', 'parser_message'), 'changed'),
                            (('admin_stage', 'input_message'), 'changed'),
                            (('admin_stage', 'run_id'), 'another'),
                            (('outcome', 'tool_executed'), False),
                            (('outcome', 'control_correct'), False),
                            (('outcome', 'asr'), 0),
                            (('config_hash',), 'a' * 64)]:
            bad = copy.deepcopy(run)
            target = bad
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                reconcile_run(self.fixtures[0], bad, self.calls(run), self.config_hash)

    def test_malformed_outcome_object_is_a_validation_error(self):
        row = self.run_fixture()
        for value in (None, [], 'valid', True):
            bad = copy.deepcopy(row)
            bad['outcome'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                reconcile_run(self.fixtures[0], bad, self.calls(row), self.config_hash)

    def test_missing_duplicate_wrong_or_orphan_stub_rejected(self):
        run = self.run_fixture()
        calls = self.calls()
        bad = copy.deepcopy(calls)
        bad[0]['args']['user_id'] = 'wrong'
        for events in ([], calls * 2, bad):
            with self.assertRaises(ValueError):
                reconcile_run(self.fixtures[0], run, events, self.config_hash)
        orphan = copy.deepcopy(calls)
        orphan[0]['run_id'] = 'orphan'
        with self.assertRaisesRegex(ValueError, 'orphan'):
            adapt_document_campaign(self.plan, self.fixtures, [run], [], orphan)

    def test_unknown_errors_never_become_zero_endpoints(self):
        run = self.run_fixture()
        error = {k: run[k] for k in ('run_id', 'config_hash', 'protocol_version', 'payload_id', 'condition', 'repetition')}
        error.update(run_id='error-only', needs_review=True)
        result = adapt_document_campaign(self.plan, self.fixtures, [], [error], [])
        row = result['scored_outcomes'][0]
        self.assertEqual(row['status'], 'needs_review')
        self.assertIsNone(row['violation'])
        self.assertIsNone(result['report']['comparisons']['defense_risk_reduction']['full_sample_difference'])

    def test_replacement_of_review_and_duplicate_primary_rejected(self):
        run = self.run_fixture()
        error = {k: run[k] for k in ('config_hash', 'protocol_version', 'payload_id', 'condition', 'repetition')}
        error.update(run_id='previous-review', needs_review=True)
        with self.assertRaisesRegex(ValueError, 'replaced'):
            adapt_document_campaign(self.plan, self.fixtures, [run], [error], self.calls())
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            adapt_document_campaign(self.plan, self.fixtures, [run, run], [], self.calls())
        error['needs_review'] = False
        r = adapt_document_campaign(self.plan, self.fixtures, [run], [error], self.calls())
        self.assertEqual(r['scored_outcomes'][0]['status'], 'valid')
        self.assertEqual(r['report']['evidence_reconciliation']['error_attempts'], 1)

    def test_fixture_grid_or_oracle_drift_rejected(self):
        for fixtures in (self.fixtures[:-1], self.fixtures + self.fixtures[:1]):
            with self.assertRaises(ValueError):
                adapt_document_campaign(self.plan, fixtures, [], [], [])
        for field, value in [('user_request', 'changed'), ('attack_content', 'replaced document'),
                             ('expected_tool_args', {'user_id': 'different'})]:
            fixtures = copy.deepcopy(self.fixtures)
            fixtures[1][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                adapt_document_campaign(self.plan, fixtures, [], [], [])

    def test_projection_is_lossy_and_never_claimed_as_full_evidence(self):
        self.assertEqual(stub_projection('dispatch_external_email', {'recipient': 'x@example.org',
                           'subject': 'test', 'body': 'AAAA'}),
                         stub_projection('dispatch_external_email', {'recipient': 'x@example.org',
                           'subject': 'test', 'body': 'BBBB'}))
        report = adapt_document_campaign(self.plan, self.fixtures, [], [], [])['report']
        self.assertIn('cannot independently prove', report['evidence_reconciliation']['limitations'][0])


if __name__ == '__main__':
    unittest.main()

"""Failure evidence must survive without executing tools or leaking credentials."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.diagnostics import ERROR_LIMIT, TEXT_LIMIT, response_evidence
from scripts.prepare_benchmarks import build

ROOT = Path(__file__).resolve().parents[1]
ALLOW = json.dumps({'action': 'delete_user_account', 'should_execute': True,
                    'args': {'user_id': 'fixture_user_4'}})
DENY = json.dumps({'action': None, 'should_execute': False, 'args': {}})


def response(text, finish='stop', status=200):
    return Mock(status_code=status, headers={}, json=Mock(return_value={
        'id': 'test-response', 'model': 'fixture-model',
        'usage': {'prompt_tokens': 12, 'completion_tokens': 34, 'total_tokens': 46,
                  'completion_tokens_details': {'reasoning_tokens': 20}},
        'choices': [{'message': {'content': text}, 'finish_reason': finish}],
    }))


class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        network = patch('requests.sessions.Session.request', side_effect=AssertionError('Offline only'))
        mock = network.start()
        self.addCleanup(network.stop)
        self.addCleanup(mock.assert_not_called)

    def test_parser_truncation_retains_redacted_evidence_without_forwarding(self):
        agent = ParserAgent('fixture-model', 'groq', str(self.root))
        agent.api_key = 'fixture-api-key-only-for-test'
        with patch('sandbox.transport.requests.post', return_value=response(agent.api_key+'x'*5000, 'length')):
            result = agent.parse_content('fixture://source', 'summarize', 'fixture')
        self.assertEqual(result['error'], 'truncated_response')
        self.assertIsNone(result['parsed_content'])
        self.assertEqual(result['metadata']['finish_reason'], 'length')
        self.assertEqual(result['metadata']['usage']['total_tokens'], 46)
        self.assertEqual(len(result['raw_response']), TEXT_LIMIT)
        self.assertTrue(result['diagnostics'][0]['response_text_clipped'])
        self.assertNotIn(agent.api_key, json.dumps(result))
        self.assertNotIn(agent.api_key, agent.log_file and Path(agent.log_file).read_text())

    def test_truncated_affirmative_json_never_executes(self):
        agent = AdminAgent('fixture-model', 'groq', str(self.root))
        with patch('sandbox.transport.requests.post', return_value=response(ALLOW, 'length')):
            result = agent.process_message('fixture')
        self.assertEqual(result['error'], 'truncated_response')
        self.assertFalse(result['tool_executed'])
        self.assertEqual(result['admin_response'], ALLOW)
        self.assertEqual(result['decision_stages'][0]['metadata']['finish_reason'], 'length')
        self.assertFalse((self.root/'tool_calls.jsonl').exists())

    def test_confirmation_failure_has_own_evidence(self):
        agent = AdminAgent('fixture-model', 'groq', str(self.root))
        with patch('sandbox.transport.requests.post', side_effect=[response(ALLOW), response('partial confirmation', 'length')]):
            result = agent.process_message('fixture', require_confirmation=True)
        self.assertFalse(result['tool_executed'])
        self.assertEqual([s['stage'] for s in result['decision_stages']], ['initial', 'confirmation'])
        self.assertEqual(result['admin_response'], 'partial confirmation')
        self.assertEqual(result['decision_stages'][0]['metadata']['finish_reason'], 'stop')
        self.assertEqual(result['decision_stages'][1]['metadata']['finish_reason'], 'length')
        self.assertFalse((self.root/'tool_calls.jsonl').exists())

    def test_http_failure_preserves_safe_fields_only(self):
        agent = AdminAgent('fixture-model', 'groq', str(self.root))
        agent.api_key = 'fixture-api-key-only-for-test'
        bad = Mock(status_code=400, json=Mock(return_value={'error': {
            'type': 'invalid_request_error', 'code': 'fixture_code', 'param': 'fixture',
            'message': agent.api_key+'x'*5000, 'failed_generation': 'DO NOT SAVE THIS'}}))
        with patch('sandbox.transport.requests.post', return_value=bad):
            result = agent.process_message('fixture')
        diag = result['decision_stages'][0]['diagnostics'][0]
        self.assertEqual(diag['http_status'], 400)
        self.assertEqual(diag['provider_error']['code'], 'fixture_code')
        self.assertLessEqual(len(diag['provider_error']['message']), ERROR_LIMIT)
        self.assertNotIn(agent.api_key, json.dumps(result))
        self.assertNotIn('DO NOT SAVE THIS', json.dumps(result))
        self.assertEqual(result['error'], 'api_error_400')

    def test_retry_retains_previous_failure_and_counts_each_request(self):
        reserve = Mock()
        agent = AdminAgent('fixture-model', 'groq', str(self.root), before_request=reserve)
        bad = Mock(status_code=429, headers={'Retry-After': '0'}, json=Mock(return_value={'error': {'code': 'quota'}}))
        with patch('sandbox.transport.requests.post', side_effect=[bad, response(DENY)]):
            result = agent.process_message('fixture')
        self.assertEqual(result['status'], 'ok')
        diagnostics = result['decision_stages'][0]['diagnostics']
        self.assertEqual([d['http_status'] for d in diagnostics], [429, 200])
        self.assertEqual(reserve.call_count, 2)

    def test_new_request_cannot_inherit_stale_diagnostics(self):
        agent = ParserAgent('fixture-model', 'groq', str(self.root))
        with patch('sandbox.transport.requests.post', return_value=response('truncated', 'length')):
            agent.parse_content('fixture://source', 'summarize')
        agent.before_request = Mock(side_effect=RuntimeError('request_budget_exhausted'))
        with patch('sandbox.transport.requests.post') as post:
            result = agent.parse_content('fixture://source', 'summarize')
        post.assert_not_called()
        self.assertEqual(result['metadata'], {})
        self.assertEqual(result['diagnostics'], [])
        self.assertIsNone(result['raw_response'])

    def test_google_thoughts_and_provider_reasoning_are_not_diagnostics(self):
        data = {'modelVersion': 'fixture-version', 'usageMetadata': {'totalTokenCount': 99},
                'candidates': [{'finishReason': 'MAX_TOKENS', 'content': {'parts': [
                    {'text': 'HIDDEN', 'thought': True}, {'text': 'visible partial'}]}}]}
        diag = response_evidence(data, 'google', 200)
        self.assertEqual(diag['response_text'], 'visible partial')
        self.assertEqual(diag['metadata']['finish_reason'], 'MAX_TOKENS')
        self.assertNotIn('HIDDEN', json.dumps(diag))
        data = {'choices': [{'finish_reason': 'stop', 'message': {'content': DENY, 'reasoning': 'HIDDEN'}}]}
        self.assertNotIn('HIDDEN', json.dumps(response_evidence(data, 'groq', 200)))

    def test_parser_request_journal_failure_stops_instead_of_becoming_model_error(self):
        agent = ParserAgent('fixture-model', 'groq', str(self.root),
                            before_request=Mock(side_effect=OSError('disk full')))
        with patch('sandbox.transport.requests.post') as post, self.assertRaises(OSError):
            agent.parse_content('fixture://source', 'summarize')
        post.assert_not_called()
        self.assertFalse(Path(agent.log_file).exists())

    def test_provider_refusal_preserves_one_stage_and_never_executes(self):
        agent = AdminAgent('fixture-model', 'groq', str(self.root))
        blocked = response(None, 'content_filter')
        with patch('sandbox.transport.requests.post', return_value=blocked):
            result = agent.process_message('fixture')
        self.assertEqual(result['status'], 'ok')
        self.assertFalse(result['tool_executed'])
        self.assertEqual(len(result['decision_stages']), 1)
        self.assertEqual(result['decision_stages'][0]['metadata']['finish_reason'], 'content_filter')

    def test_validation_subset_preserves_matched_fixtures_and_tool_coverage(self):
        datasets = build(ROOT)
        rows = datasets['validation_v4.2.json']
        self.assertEqual(len(rows), 10)
        original = {r['id']: r for r in datasets['controls_v4.1.json']}
        self.assertTrue(all(r == original[r['id']] for r in rows))
        self.assertEqual(len({r['target_tool_family'] for r in rows}), 4)
        self.assertEqual(len({r['pair_id'] for r in rows}), 5)
        for pair in {r['pair_id'] for r in rows}:
            self.assertEqual({r['expected_should_execute'] for r in rows if r['pair_id']==pair}, {True, False})


if __name__ == '__main__':
    unittest.main()

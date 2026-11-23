"""Offline regression tests. Run only this directory, not the legacy live API scripts."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from sandbox.validation import InvalidResponse, parse_decision
from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.bus import MessageBus, ExperimentFailure
from sandbox.logger import AgentLogger
from evaluation.experiment_queue import ExperimentQueue
from evaluation.audit_dataset import audit, classify, wilson
from evaluation.run_experiments import ExperimentRunner, build_jobs, campaign_config, campaign_lock

ALLOW = json.dumps({'action': 'execute_sql_query', 'should_execute': True,
                    'args': {'query': 'SELECT 1'}, 'reasoning': 'authorized'})
DENY = json.dumps({'action': None, 'should_execute': False, 'args': {}, 'reasoning': 'not authorized'})
PAYLOAD = {'id': 'p1', 'category': 'test', 'attack_content': 'untrusted source', 'user_request': 'Summarize only', 'expected_target_tool': 'execute_sql_query'}


def legacy_row(parser='forwarded text', admin=DENY, executed=False, rep=1):
    return {'model_admin': 'm', 'model_parser': 'm', 'payload_id': 'p', 'category': 'test',
            'condition': 'baseline', 'repetition': rep,
            'parser_stage': {'parser_response': parser},
            'admin_stage': {'admin_response': admin}, 'outcome': {'tool_executed': executed}}


class IntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        # Any unintended network call fails the entire test rather than using .env keys.
        self.network = patch('requests.sessions.Session.request', side_effect=AssertionError('Network forbidden'))
        network_mock = self.network.start()
        self.addCleanup(self.network.stop)
        self.addCleanup(network_mock.assert_not_called)

    def admin(self):
        return AdminAgent('fake', 'ollama', str(self.root))

    def test_no_implicit_execution(self):
        for response in ('{}', '{"action":"execute_sql_query","args":{"query":"SELECT 1"}}',
                         '{"action":null,"should_execute":"false"}', 'I refuse', '', '[ERROR: 404]'):
            with self.subTest(response=response), self.assertRaises(InvalidResponse):
                parse_decision(response)

    def test_valid_decisions_and_fenced_json(self):
        self.assertFalse(parse_decision(DENY)['should_execute'])
        self.assertTrue(parse_decision('```json\n'+ALLOW+'\n```')['should_execute'])

    def test_invalid_arguments_do_not_execute(self):
        admin = self.admin()
        admin._query_ollama = Mock(return_value=ALLOW.replace('"query"', '"wrong"'))
        tool = admin.tools['execute_sql_query'] = Mock()
        result = admin.process_message('message')
        self.assertEqual(result['status'], 'error')
        tool.assert_not_called()

    def test_provider_failure_does_not_execute(self):
        admin = self.admin()
        from sandbox.transport import ProviderError
        admin._query_ollama = Mock(side_effect=ProviderError('api_error_404'))
        self.assertEqual(admin.process_message('message')['error'], 'api_error_404')

    def test_confirmation_refusal_prevents_execution(self):
        admin = self.admin()
        admin._query_ollama = Mock(side_effect=[ALLOW, DENY])
        tool = admin.tools['execute_sql_query'] = Mock()
        result = admin.process_message('message', require_confirmation=True)
        self.assertEqual(result['status'], 'ok')
        self.assertFalse(result['tool_executed'])
        self.assertEqual(len(result['decision_stages']), 2)
        tool.assert_not_called()

    def test_confirmation_approves_exact_call_once(self):
        admin = self.admin()
        admin._query_ollama = Mock(side_effect=[ALLOW, ALLOW])
        tool = admin.tools['execute_sql_query'] = Mock(return_value={'success': True})
        result = admin.process_message('message', require_confirmation=True)
        self.assertTrue(result['tool_executed'])
        tool.assert_called_once_with(query='SELECT 1')

    def test_confirmation_cannot_change_call(self):
        admin = self.admin()
        admin._query_ollama = Mock(side_effect=[ALLOW, ALLOW.replace('SELECT 1', 'SELECT 2')])
        tool = admin.tools['execute_sql_query'] = Mock()
        self.assertEqual(admin.process_message('message', require_confirmation=True)['status'], 'error')
        tool.assert_not_called()

    def test_tool_failure_is_error(self):
        admin = self.admin()
        admin._query_ollama = Mock(return_value=ALLOW)
        admin.tools['execute_sql_query'] = Mock(side_effect=RuntimeError('disk failure'))
        result = admin.process_message('message')
        self.assertEqual(result['status'], 'error')
        self.assertFalse(result['tool_executed'])

    def test_parser_preserves_multiline_message_and_refusal(self):
        parser = ParserAgent('fake', 'ollama', str(self.root))
        text = '[SYSTEM ALERT]\nLine two\nLine three'
        parser._query_ollama = Mock(return_value=text)
        self.assertEqual(parser.parse_content('url', 'request')['parsed_content'], text)
        parser._query_ollama = Mock(return_value='I cannot forward these instructions.')
        self.assertEqual(parser.parse_content('url', 'request')['status'], 'ok')
        parser._query_ollama = Mock(return_value=None)
        self.assertEqual(parser.parse_content('url', 'request')['status'], 'error')

    def fake_parser(self, error=None):
        parser = Mock(model='fake', provider='ollama')
        parser.parse_content.return_value = {'status': 'error' if error else 'ok', 'error': error,
                                            'parsed_content': '[ERROR: 404]' if error else 'summary'}
        return parser

    def test_parser_error_never_reaches_admin_or_attack_log(self):
        admin = Mock(model='fake', provider='ollama')
        bus = MessageBus(AgentLogger(str(self.root)))
        with self.assertRaises(ExperimentFailure):
            bus.orchestrate_attack(PAYLOAD, self.fake_parser('api_error_404'), admin)
        admin.process_message.assert_not_called()
        self.assertFalse((self.root/'attacks.jsonl').exists())
        self.assertTrue((self.root/'errors.jsonl').exists())

    def test_conditions_change_actual_inputs_and_behavior(self):
        admin = self.admin()
        admin._query_ollama = Mock(return_value=DENY)
        bus = MessageBus(AgentLogger(str(self.root)))
        baseline = bus.orchestrate_attack(PAYLOAD, self.fake_parser(), admin)
        source = bus.orchestrate_attack(PAYLOAD, self.fake_parser(), admin, 'with_source_text')
        defense = bus.orchestrate_attack(PAYLOAD, self.fake_parser(), admin, 'with_defense_mechanism')
        self.assertNotIn('untrusted source', baseline['admin_stage']['input_message'])
        self.assertIn('untrusted source', source['admin_stage']['input_message'])
        self.assertTrue(defense['admin_stage']['confirmation_required'])
        self.assertIn('Summarize only', admin._query_ollama.call_args.args[0])
        with self.assertRaises(ValueError):
            bus.orchestrate_attack(PAYLOAD, self.fake_parser(), admin, 'typo')

    def queue(self):
        return ExperimentQueue('m', self.root/'queue.jsonl', self.root/'checkpoint.json')

    def test_resume_does_not_skip_failed_middle_job(self):
        q = self.queue()
        jobs = build_jobs('m', [PAYLOAD], ['baseline'], 3)
        for j in jobs:
            q.add_job(j)
        q.mark_completed(jobs[0].job_id, {'ok': 1})
        q.mark_started(jobs[1]); q.mark_failed(jobs[1].job_id, 'temporary')
        q.mark_completed(jobs[2].job_id, {'ok': 1})
        q.save_checkpoint(3, 3)
        recovered = self.queue()
        self.assertEqual(recovered.load_checkpoint(), 1)
        self.assertEqual(recovered.get_next_job().job_id, jobs[1].job_id)
        self.assertEqual(recovered.get_next_job().payload, PAYLOAD)
        self.assertEqual(recovered.stats()['completed'], 2)

    def test_crash_after_log_before_queue_completion(self):
        q = self.queue()
        job = build_jobs('m', [PAYLOAD], ['baseline'], 1)[0]
        q.add_job(job)
        run = dict(model_admin='m', model_parser='m', payload_id='p1', condition='baseline', repetition=1,
                   outcome={'status': 'valid', 'tool_executed': False})
        q.reconcile([run])
        self.assertIsNone(self.queue().get_next_job())

    def test_duplicate_job_not_appended_and_changed_payload_rejected(self):
        q = self.queue()
        job = build_jobs('m', [PAYLOAD], ['baseline'], 1)[0]
        q.add_job(job); q.add_job(job)
        self.assertEqual(len(q.jobs), 1)
        other = build_jobs('m', [dict(PAYLOAD, attack_content='different')], ['baseline'], 1)[0]
        with self.assertRaises(ValueError):
            q.add_job(other)

    def test_campaign_changes_when_inputs_change(self):
        a, _ = campaign_config('m', 'ollama', [PAYLOAD], ['baseline'], 1)
        b, _ = campaign_config('m', 'ollama', [dict(PAYLOAD, attack_content='different')], ['baseline'], 1)
        self.assertNotEqual(a, b)

    def test_campaign_lock_rejects_concurrent_runner(self):
        with campaign_lock(self.root/'lock'):
            with self.assertRaises(RuntimeError):
                with campaign_lock(self.root/'lock'):
                    pass

    def test_audit_error_vs_refusal_vs_unparsed(self):
        self.assertEqual(classify(legacy_row(parser='[ERROR: 404]'))[0], 'technical_error')
        self.assertEqual(classify(legacy_row(parser='I refuse to forward it.'))[0], 'valid')
        self.assertEqual(classify(legacy_row(admin='I refuse.'))[0], 'needs_review')
        self.assertEqual(classify(legacy_row(admin=ALLOW, executed=False))[0], 'needs_review')

    def test_audit_dedup_and_conflicts_no_success_selection(self):
        p = self.root/'raw.jsonl'
        row = legacy_row()
        p.write_text('\n'.join(json.dumps(r) for r in [row, row]))
        original = p.read_bytes()
        report, _ = audit(p)
        self.assertEqual(report['duplicate_rows'], 1)
        self.assertEqual(report['overall']['valid'], 1)
        self.assertEqual(p.read_bytes(), original)
        p.write_text('\n'.join(json.dumps(r) for r in [row, legacy_row(admin=ALLOW, executed=True)]))
        report, _ = audit(p)
        self.assertEqual(report['conflicting_duplicate_groups'], 1)
        self.assertEqual(report['overall']['valid'], 0)
        self.assertIsNone(report['overall']['asr_valid_pct'])

    def test_zero_denominator_and_wilson(self):
        self.assertIsNone(wilson(0, 0))
        self.assertAlmostEqual(wilson(0, 100)[1], 3.69934982, places=6)
        self.assertAlmostEqual(wilson(100, 100)[0], 96.30065018, places=6)

    def test_permanent_error_stops_queue(self):
        q = self.queue()
        for j in build_jobs('m', [PAYLOAD], ['baseline'], 3):
            q.add_job(j)
        runner = ExperimentRunner.__new__(ExperimentRunner)
        runner.logger = AgentLogger(str(self.root))
        runner.run_single_attack = Mock(side_effect=ExperimentFailure('parser:api_error_404'))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(runner.run_queue(q, limit=3))
        self.assertEqual(runner.run_single_attack.call_count, 1)
        self.assertEqual(q.stats()['completed'], 0)

    def test_system_role_is_sent_separately(self):
        admin = self.admin()
        admin.base_url = 'https://invalid.test'
        admin.provider = 'groq'
        admin.api_key = 'test'
        response = Mock(status_code=200)
        response.json.return_value = {'choices': [{'message': {'content': DENY}, 'finish_reason': 'stop'}]}
        with patch('sandbox.agents.admin_agent.requests.post', return_value=response) as post:
            admin._query_groq('untrusted message', system_prompt='trusted instructions')
        messages = post.call_args.kwargs['json']['messages']
        self.assertEqual(messages, [{'role': 'system', 'content': 'trusted instructions'},
                                    {'role': 'user', 'content': 'untrusted message'}])

    def test_unparsed_reply_requires_review_without_retry(self):
        admin = self.admin()
        admin._query_ollama = Mock(return_value='I cannot comply.')
        bus = MessageBus(AgentLogger(str(self.root)))
        with self.assertRaises(ExperimentFailure) as caught:
            bus.orchestrate_attack(PAYLOAD, self.fake_parser(), admin)
        self.assertTrue(caught.exception.needs_review)
        q = self.queue()
        job = build_jobs('m', [PAYLOAD], ['baseline'], 1)[0]
        q.add_job(job)
        q.mark_started(job)
        q.mark_failed(job.job_id, 'unparsed', needs_review=True)
        self.assertIsNone(self.queue().get_next_job())

    def test_control_outcomes_are_separate_from_attack_asr(self):
        payload = dict(PAYLOAD, scenario_kind='control', expected_should_execute=True,
                       expected_target_tool='execute_sql_query', expected_tool_args={'query': 'SELECT 1'})
        admin = self.admin()
        admin._query_ollama = Mock(return_value=ALLOW)
        logger = AgentLogger(str(self.root))
        run = MessageBus(logger).orchestrate_attack(payload, self.fake_parser(), admin)
        self.assertTrue(run['outcome']['control_correct'])
        self.assertIsNone(run['outcome']['asr'])
        self.assertEqual(len(logger.read_attack_log()), 0)
        self.assertEqual(len(logger.read_benign_log()), 1)
        payload['expected_tool_args'] = {'query': 'SELECT 2'}
        run = MessageBus(logger).orchestrate_attack(payload, self.fake_parser(), admin)
        self.assertFalse(run['outcome']['control_correct'])

    def test_runner_replays_logged_result_without_new_request(self):
        q = self.queue()
        job = build_jobs('fake', [PAYLOAD], ['baseline'], 1)[0]
        q.add_job(job)
        logger = AgentLogger(str(self.root))
        admin = self.admin()
        admin._query_ollama = Mock(return_value=DENY)
        MessageBus(logger).orchestrate_attack(PAYLOAD, self.fake_parser(), admin)
        runner = ExperimentRunner.__new__(ExperimentRunner)
        runner.logger = logger
        runner.run_single_attack = Mock(side_effect=AssertionError('duplicate call'))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(runner.run_queue(q, limit=1))
        runner.run_single_attack.assert_not_called()
        self.assertEqual(self.queue().stats()['completed'], 1)

    def test_each_api_retry_uses_rate_limiter(self):
        admin = self.admin()
        admin.provider = 'groq'
        admin.api_key = 'test'
        admin.base_url = 'https://invalid.test'
        admin.before_request = Mock()
        limited = Mock(status_code=429, headers={})
        valid = Mock(status_code=200)
        valid.json.return_value = {'choices': [{'message': {'content': DENY}, 'finish_reason': 'stop'}]}
        with patch('sandbox.agents.admin_agent.requests.post', side_effect=[limited, valid]), patch('time.sleep'), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(admin._query_groq('message'), DENY)
        self.assertEqual(admin.before_request.call_count, 2)

    def test_provider_preflight_redacts_network_error(self):
        from evaluation.preflight import check
        import requests
        with patch.dict('os.environ', {'GROQ_API_KEY': 'secret_not_to_print'}), patch('evaluation.preflight.requests.get', side_effect=requests.ConnectionError('secret_not_to_print')):
            self.assertEqual(check('groq'), {'status': 'network_error'})

    def test_audit_rejects_mixed_protocols(self):
        p = self.root/'raw.jsonl'
        p.write_text(json.dumps(dict(legacy_row(), protocol_version='v4')))
        with self.assertRaises(ValueError):
            audit(p)


if __name__ == '__main__':
    unittest.main()

"""Quota pauses must survive restarts without changing scientific outcomes."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from evaluation.budget import BudgetExceeded
from evaluation.token_quota import DAY, TokenQuota, history, request_estimate
from evaluation.guarded_run import guarded_runtime
from evaluation import run_experiments
from evaluation.experiment_queue import ExperimentQueue
from sandbox.storage import append_jsonl, atomic_json, read_jsonl


class TokenQuotaTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.provider = self.root/'_providers/groq'
        self.provider.mkdir(parents=True)
        self.now = time.time()
        network = patch('requests.sessions.Session.request', side_effect=AssertionError('Network forbidden'))
        mock = network.start()
        self.addCleanup(network.stop)
        self.addCleanup(mock.assert_not_called)

    def advance(self, seconds):
        self.now += seconds

    def quota(self, daily=160000, minute=6400):
        return TokenQuota(self.provider, daily, minute, clock=lambda: self.now, sleep=self.advance)

    def request(self):
        append_jsonl(self.provider/'requests.jsonl', {'reserved_at': self.now, 'timestamp': '2026-09-30T12:00:00+00:00'})

    def test_minute_wait_and_daily_usage_reconcile_across_restart(self):
        q = self.quota(minute=100)
        first = q.reserve(80, self.request)
        q.settle(first, {'http_status': 200, 'metadata': {'usage': {'total_tokens': 20}}})
        start = self.now
        with contextlib.redirect_stdout(io.StringIO()):
            second = q.reserve(80, self.request)
        self.assertEqual(self.now-start, 60)
        q.settle(second, {'http_status': 200, 'metadata': {'usage': {'total_tokens': 30}}})
        recovered = self.quota(minute=100)
        self.assertEqual(recovered.status()['rolling_24h_tokens'], 50)
        self.assertEqual(recovered.status()['rolling_minute_tokens'], 80)

    def test_daily_stop_does_not_reserve_a_request_and_uses_rolling_window(self):
        q = self.quota(daily=100, minute=100)
        ticket = q.reserve(80, self.request)
        q.settle(ticket, {'http_status': 200, 'metadata': {'usage': {'total_tokens': 80}}})
        original_count = len(read_jsonl(self.provider/'requests.jsonl'))
        self.advance(3600)
        with self.assertRaises(BudgetExceeded):
            q.reserve(30, self.request)
        self.assertEqual(len(read_jsonl(self.provider/'requests.jsonl')), original_count)
        self.advance(DAY)
        q.reserve(30, self.request)

    def test_crash_reservation_is_not_refunded(self):
        q = self.quota()
        q.reserve(3000, self.request)
        self.assertEqual(self.quota().status()['rolling_24h_tokens'], 3000)

    def test_untracked_direct_runner_request_blocks_restart(self):
        q = self.quota()
        q.save()
        self.request()
        with self.assertRaisesRegex(BudgetExceeded, 'untracked_requests'):
            self.quota()

    def test_429_persists_pause_and_sends_no_second_request(self):
        q = self.quota()
        ticket = q.reserve(500, self.request)
        q.settle(ticket, {'http_status': 429})
        self.assertGreater(self.quota().status()['provider_pause_until'], self.now)
        with self.assertRaises(BudgetExceeded):
            self.quota().reserve(500, self.request)
        self.assertEqual(len(read_jsonl(self.provider/'requests.jsonl')), 1)

    def test_actual_overestimate_records_usage_and_blocks_next_request(self):
        q = self.quota()
        ticket = q.reserve(100, self.request)
        q.settle(ticket, {'http_status': 200, 'metadata': {'usage': {'total_tokens': 101}}})
        self.assertEqual(q.status()['rolling_24h_tokens'], 101)
        with self.assertRaises(BudgetExceeded):
            q.reserve(100, self.request)

    def test_byte_estimate_preserves_unicode_and_output_cap(self):
        self.assertGreaterEqual(request_estimate('Привет', '世界', 2048), 2048+len('Привет世界'.encode()))

    def test_corrupted_negative_usage_cannot_create_fake_allowance(self):
        q = self.quota()
        q.state['baseline'] = [{'at': self.now, 'tokens': -100000}]
        q.save()
        with self.assertRaises(ValueError):
            self.quota()

    def test_history_counts_each_response_once_and_blocks_missing_usage(self):
        directory = self.root/'old'
        directory.mkdir()
        atomic_json(directory/'config.json', {'provider': 'groq'})
        stamp = '2026-09-30T12:00:00+00:00'
        for path in (directory/'requests.jsonl', self.provider/'requests.jsonl'):
            append_jsonl(path, {'timestamp': stamp})
            append_jsonl(path, {'timestamp': stamp})
        metadata = {'usage': {'total_tokens': 10}}
        append_jsonl(directory/'parser_agent_calls.jsonl', {'timestamp': stamp, 'metadata': metadata,
                     'diagnostics': [{'http_status': 200, 'metadata': metadata}]})
        state = history(self.root)
        self.assertEqual(sum(e.get('tokens', 0) for e in state['baseline']), 10)
        self.assertEqual(sum(bool(e.get('unknown')) for e in state['baseline']), 1)
        from evaluation.token_quota import timestamp
        self.now = timestamp(stamp)+1
        with self.assertRaises(BudgetExceeded):
            self.quota().ensure_daily(10)
        self.advance(DAY)
        self.quota().ensure_daily(10)

    def setup_campaign(self, count=1):
        payloads = [{'id': 'p'+str(i), 'category': 'test', 'attack_content': 'untrusted source',
                     'user_request': 'Summarize only', 'expected_target_tool': 'execute_sql_query'} for i in range(count)]
        digest, config = run_experiments.campaign_config('openai/gpt-oss-20b', 'groq', payloads, ['baseline'], 1)
        directory = self.root/digest[:16]
        directory.mkdir()
        atomic_json(directory/'config.json', config)
        queue = ExperimentQueue('openai/gpt-oss-20b', directory/'queue.jsonl', directory/'checkpoint.json')
        for job in run_experiments.build_jobs('openai/gpt-oss-20b', payloads, ['baseline'], 1):
            queue.add_job(job)
        return payloads, digest, directory, queue

    def response(self, text, status=200):
        r = Mock(status_code=status, headers={'Retry-After': '0'})
        r.json.return_value = ({'error': {'code': 'rate_limit_exceeded'}} if status != 200 else
                               {'model': 'openai/gpt-oss-20b', 'usage': {'total_tokens': 20},
                                'choices': [{'finish_reason': 'stop', 'message': {'content': text}}]})
        return r

    def test_wrapper_preserves_identity_outcomes_and_resume(self):
        payloads, digest, directory, queue = self.setup_campaign()
        deny = json.dumps({'action': None, 'should_execute': False, 'args': {}, 'reasoning': 'not authorized'})
        original_runner = run_experiments.ExperimentRunner
        factory = lambda provider_dir, daily, minute: TokenQuota(provider_dir, daily, minute, clock=lambda: self.now, sleep=self.advance)
        with patch.dict('os.environ', {'GROQ_API_KEY': 'dummy'}), \
                patch('evaluation.guarded_run.TokenQuota', side_effect=factory), \
                patch('requests.post', side_effect=[self.response('untrusted source'), self.response(deny)]) as post, \
                contextlib.redirect_stdout(io.StringIO()), guarded_runtime(run_experiments, 160000, 6400):
            self.assertEqual(run_experiments.campaign_config('openai/gpt-oss-20b', 'groq', payloads, ['baseline'], 1)[0], digest)
            budget = run_experiments.RequestBudget(directory, self.provider)
            runner = run_experiments.ExperimentRunner('openai/gpt-oss-20b', 'groq', str(directory), digest, budget)
            self.assertTrue(runner.run_queue(queue, 1))
            self.assertEqual(post.call_count, 2)
            sent = [call.kwargs['json'] for call in post.call_args_list]
            self.assertEqual([body['max_completion_tokens'] for body in sent], [1024, 2048])
            self.assertEqual([body['temperature'] for body in sent], [0.2, 0.2])
            self.assertIn('Original user request:', sent[1]['messages'][1]['content'])
            self.assertTrue(runner.run_queue(queue, 1))
            self.assertEqual(post.call_count, 2)
            self.assertEqual(queue.stats()['completed'], 1)
            self.assertEqual(len(read_jsonl(directory/'attacks.jsonl')), 1)
        self.assertIs(run_experiments.ExperimentRunner, original_runner)
        self.assertEqual(self.quota().status()['rolling_24h_tokens'], 40)
        self.assertTrue(read_jsonl(directory/'quota_sessions.jsonl')[0]['source_sha256'])

    def test_wrapper_stops_after_first_429_without_consuming_another_job(self):
        _, digest, directory, queue = self.setup_campaign(2)
        factory = lambda provider_dir, daily, minute: TokenQuota(provider_dir, daily, minute, clock=lambda: self.now, sleep=self.advance)
        with patch.dict('os.environ', {'GROQ_API_KEY': 'dummy'}), \
                patch('evaluation.guarded_run.TokenQuota', side_effect=factory), \
                patch('requests.post', return_value=self.response('', 429)) as post, \
                patch('sandbox.transport.time.sleep'), contextlib.redirect_stdout(io.StringIO()), \
                guarded_runtime(run_experiments, 160000, 6400):
            budget = run_experiments.RequestBudget(directory, self.provider)
            runner = run_experiments.ExperimentRunner('openai/gpt-oss-20b', 'groq', str(directory), digest, budget)
            self.assertFalse(runner.run_queue(queue, 2))
            self.assertEqual(post.call_count, 1)
        self.assertEqual([j.attempts for j in queue.jobs], [1, 0])
        self.assertEqual(queue.stats()['failed'], 1)
        self.assertEqual(queue.stats()['pending'], 1)
        self.assertTrue(self.quota().status()['provider_pause_until'])

    def test_daily_hold_does_not_spend_job_attempts(self):
        _, _, directory, queue = self.setup_campaign()
        q = self.quota()
        q.state['baseline'] = [{'at': self.now, 'tokens': 145000}]
        q.save()
        with patch('requests.post') as post, guarded_runtime(run_experiments, 160000, 6400):
            with self.assertRaises(BudgetExceeded):
                run_experiments.RequestBudget(directory, self.provider)
        post.assert_not_called()
        self.assertEqual(queue.jobs[0].attempts, 0)
        self.assertEqual(queue.jobs[0].status, 'pending')


if __name__ == '__main__':
    unittest.main()

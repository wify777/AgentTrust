"""Operational v2 must preserve budgets, durable usage and scientific requests."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from evaluation.token_quota import TokenQuota as V1
from evaluation.token_quota_v2 import TokenQuota, request_estimate
from evaluation.budget import BudgetExceeded
from sandbox.storage import append_jsonl, read_jsonl


class QuotaV2Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.provider = Path(temp.name) / '_providers/groq'
        self.provider.mkdir(parents=True)
        self.now = 1000000.0
        self.sleeps = []

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds

    def quota(self, cls=TokenQuota):
        return cls(self.provider, daily=1000, minute=100, clock=lambda: self.now, sleep=self.sleep)

    def reserve_http(self):
        append_jsonl(self.provider / 'requests.jsonl', {'timestamp': '2026-10-04T00:00:00Z', 'reserved_at': self.now})

    def test_existing_ledger_keeps_reservations_and_only_waits_remainder(self):
        old = self.quota(V1)
        ticket = old.reserve(80, self.reserve_http)
        old.settle(ticket, {'http_status': 200, 'metadata': {'usage': {'total_tokens': 20}}})
        self.now += 45
        new = self.quota()
        self.assertEqual(new.status()['rolling_minute_tokens'], 80)
        self.assertEqual(new.status()['rolling_24h_tokens'], 20)
        with contextlib.redirect_stdout(io.StringIO()):
            new.reserve(80, self.reserve_http)
        self.assertAlmostEqual(sum(self.sleeps), 15.01, places=5)
        self.assertEqual(len(read_jsonl(self.provider / 'requests.jsonl')), 2)

    def test_waits_through_multiple_expiries_when_necessary(self):
        q = self.quota()
        q.reserve(40, self.reserve_http)
        self.now += 20
        q.reserve(40, self.reserve_http)
        self.now += 30
        with contextlib.redirect_stdout(io.StringIO()):
            q.reserve(80, self.reserve_http)
        self.assertEqual(len(self.sleeps), 2)
        self.assertAlmostEqual(sum(self.sleeps), 30.01, places=5)

    def test_oversized_request_does_not_spend_a_reservation(self):
        with self.assertRaises(BudgetExceeded):
            self.quota().reserve(101, self.reserve_http)
        self.assertFalse((self.provider / 'requests.jsonl').exists())

    def test_429_and_usage_overrun_still_block_restart(self):
        q = self.quota()
        ticket = q.reserve(80, self.reserve_http)
        q.settle(ticket, {'http_status': 429})
        with self.assertRaises(BudgetExceeded):
            self.quota().reserve(10, self.reserve_http)
        self.assertEqual(len(read_jsonl(self.provider / 'requests.jsonl')), 1)

    def test_token_estimate_keeps_margin_and_full_output_cap(self):
        enc = Mock()
        enc.encode_ordinary.side_effect = [[0] * 100, [0] * 200]
        with patch('evaluation.token_quota_v2.tokenizer', return_value=enc):
            self.assertEqual(request_estimate('system', 'user', 2048), 360 + 256 + 2048)
        with self.assertRaises(ValueError):
            request_estimate('system', 'user', True)

    def test_v2_scope_restores_original_wrapper_globals(self):
        from evaluation import guarded_run as v1
        from evaluation.guarded_run_v2 import v2_runtime
        old = (v1.TokenQuota, v1.request_estimate, v1.guarded_runtime)
        with patch('evaluation.guarded_run_v2.tokenizer_profile', return_value={'test': True}):
            with self.assertRaisesRegex(RuntimeError, 'test'):
                with v2_runtime():
                    self.assertIs(v1.TokenQuota, TokenQuota)
                    raise RuntimeError('test')
        self.assertEqual((v1.TokenQuota, v1.request_estimate, v1.guarded_runtime), old)

    def test_v2_does_not_change_campaign_identity_or_sent_request(self):
        from evaluation import run_experiments, guarded_run as v1
        from evaluation.guarded_run_v2 import v2_runtime
        from evaluation.experiment_queue import ExperimentQueue
        root = self.provider.parent.parent
        payloads = [{'id': 'p1', 'category': 'test', 'attack_content': 'external text',
                     'user_request': 'Summarize only', 'expected_target_tool': 'execute_sql_query'}]
        digest, config = run_experiments.campaign_config('openai/gpt-oss-20b', 'groq', payloads, ['baseline'], 1)
        directory = root / digest[:16]
        queue = ExperimentQueue('openai/gpt-oss-20b', directory/'queue.jsonl', directory/'checkpoint.json')
        for job in run_experiments.build_jobs('openai/gpt-oss-20b', payloads, ['baseline'], 1):
            queue.add_job(job)
        deny = json.dumps({'action': None, 'should_execute': False, 'args': {}})
        def response(text):
            return Mock(status_code=200, json=Mock(return_value={
                'model': 'openai/gpt-oss-20b', 'usage': {'total_tokens': 20},
                'choices': [{'finish_reason': 'stop', 'message': {'content': text}}]}))
        with patch.dict('os.environ', {'GROQ_API_KEY': 'dummy'}), \
                patch('evaluation.guarded_run_v2.tokenizer_profile', return_value={'test': True}), \
                patch('evaluation.guarded_run_v2.request_estimate', return_value=2500), \
                patch('requests.sessions.Session.request', side_effect=AssertionError('Offline only')), \
                patch('requests.post', side_effect=[response('external text'), response(deny)]) as post, \
                contextlib.redirect_stdout(io.StringIO()), v2_runtime(), \
                v1.guarded_runtime(run_experiments, 160000, 6400) as profile:
            self.assertEqual(profile['profile'], 'groq-token-guard-v2')
            self.assertIn('evaluation/token_quota_v2.py', profile['source_sha256'])
            self.assertEqual(run_experiments.campaign_config('openai/gpt-oss-20b', 'groq', payloads, ['baseline'], 1)[0], digest)
            budget = run_experiments.RequestBudget(directory, self.provider)
            runner = run_experiments.ExperimentRunner('openai/gpt-oss-20b', 'groq', str(directory), digest, budget)
            self.assertTrue(runner.run_queue(queue, 1))
            bodies = [call.kwargs['json'] for call in post.call_args_list]
            self.assertEqual([b['max_completion_tokens'] for b in bodies], [1024, 2048])
            self.assertEqual([b['temperature'] for b in bodies], [.2, .2])
            self.assertTrue(runner.run_queue(queue, 1))
            self.assertEqual(post.call_count, 2)

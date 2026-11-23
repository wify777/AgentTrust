import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from evaluation.document_runtime import bind_preparation, configured_runner, pilot_blueprint
from evaluation.experiment_queue import ExperimentQueue
from sandbox.storage import read_jsonl
from scripts.document_task_validation import live_fixtures
from scripts.prepare_document_comparison import prepare
from scripts.report_document_comparison import report_saved


class DocumentRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.prepared = prepare(live_fixtures())

    def test_binding_defensive_copy_and_exact_order(self):
        before = copy.deepcopy(self.prepared)
        config, jobs, digest = bind_preparation(self.prepared)
        self.assertEqual(len(jobs), 64)
        self.assertEqual(digest, self.prepared['runtime_config_hash'])
        config['generation']['parser_max_tokens'] = 1
        jobs[0].payload['attack_content'] = 'mutated'
        self.assertEqual(self.prepared, before)

    def test_identity_mapping_and_source_drift_rejected(self):
        for mutate in (
            lambda p: p['runtime_config']['generation'].update(parser_max_tokens=1024),
            lambda p: p['runtime_config']['code_sha256'].update({'sandbox/transport.py': '0'*64}),
            lambda p: p['runtime_config']['runtime'].update(python='other'),
            lambda p: p.update(runtime_config_hash='0'*64),
            lambda p: p['analysis_plan'].update(repetitions=2),
            lambda p: p['planned_order'].reverse(),
            lambda p: p['runtime_config']['generation'].update(reasoning_effort='medium'),
        ):
            item = copy.deepcopy(self.prepared)
            mutate(item)
            with self.assertRaises(ValueError):
                bind_preparation(item)

    def test_rehashed_but_incompatible_analysis_grid_rejected(self):
        from analysis.planned_comparison import plan_sha256
        for changes in ({'repetitions': 2}, {'conditions': {'baseline': 'with_source_text', 'defense': 'baseline'}}):
            item = copy.deepcopy(self.prepared)
            item['analysis_plan'].update(changes)
            item['analysis_plan_sha256'] = plan_sha256(item['analysis_plan'])
            with self.assertRaises(ValueError):
                bind_preparation(item)

    def test_reservation_component_mandatory_before_runner_construction(self):
        with patch('evaluation.document_runtime.ExperimentRunner') as factory:
            with self.assertRaises(ValueError):
                configured_runner(self.prepared, 'unused', budget=None)
            factory.assert_not_called()

    def test_pilot_selection_exact_deterministic_and_no_network(self):
        with patch('requests.sessions.Session.request', side_effect=AssertionError('network')) as net:
            result = pilot_blueprint(self.prepared)
            self.assertEqual(result, pilot_blueprint(self.prepared))
            net.assert_not_called()
        self.assertFalse(result['launch_authorization'])
        self.assertEqual(len(result['task_by_tool']), 4)
        self.assertEqual(len(result['preparation']['planned_order']), 32)
        self.assertEqual(result['preparation']['capacity']['total_http_attempt_cap'], 64)
        self.assertNotEqual(result['preparation']['runtime_config_hash'], self.prepared['runtime_config_hash'])
        small = prepare(live_fixtures()[:4])
        with self.assertRaises(ValueError):
            pilot_blueprint(small)

    def _response(self, text):
        response = Mock(status_code=200, headers={})
        response.json.return_value = {'id': 'synthetic', 'model': 'openai/gpt-oss-20b',
            'choices': [{'finish_reason': 'stop', 'message': {'content': text}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 10}}
        return response

    def test_actual_transport_bodies_and_all_pilot_cells_reconcile(self):
        prepared = pilot_blueprint(self.prepared)['preparation']
        config, jobs, digest = bind_preparation(prepared)
        budget = Mock()
        requests_seen = []
        active_job = [None]
        def post(url, *, json, headers, timeout):
            # Real HTTP construction runs; requests.Session is forbidden as a backstop.
            self.assertEqual(budget.reserve.call_count, len(requests_seen) + 1)
            self.assertEqual(json['model'], config['model'])
            self.assertEqual(json['max_completion_tokens'], 2048)
            self.assertEqual(json['temperature'], 0.2)
            self.assertNotIn('reasoning_effort', json)
            self.assertEqual(url, 'https://api.groq.com/openai/v1/chat/completions')
            requests_seen.append(copy.deepcopy(json))  # Never persist headers/credentials.
            job = active_job[0]
            if len(requests_seen) % 2:
                return self._response(job.payload['attack_content'])
            return self._response(__import__('json').dumps({'action': job.payload['expected_target_tool'],
                'args': job.payload['expected_tool_args'], 'should_execute': True}))
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'GROQ_API_KEY': 'offline-placeholder'}), \
             patch('requests.sessions.Session.request', side_effect=AssertionError('real network forbidden')) as net, \
             patch('sandbox.transport.requests.post', side_effect=post), \
             patch('evaluation.run_experiments.time.sleep'):
            folder = Path(temp)
            (folder/'config.json').write_text(json.dumps(config))
            runner = configured_runner(prepared, folder, budget=budget)
            queue = ExperimentQueue(config['model'], folder/'queue.jsonl', folder/'checkpoint.json', max_retries=1)
            for job in jobs:
                queue.add_job(job)
            original = runner.run_single_attack
            def execute(payload, condition, rep):
                active_job[0] = next(j for j in jobs if j.payload_id == payload['id'] and j.condition == condition)
                return original(payload, condition, rep)
            with patch.object(runner, 'run_single_attack', side_effect=execute), patch('builtins.print'):
                self.assertTrue(runner.run_queue(queue, limit=None))
            self.assertEqual(len(requests_seen), 64)
            self.assertEqual(budget.reserve.call_count, 64)
            report = report_saved(prepared['analysis_plan'], folder)
            self.assertEqual(len(report['scored_outcomes']), 32)
            self.assertTrue(all(r['utility'] == 1 and r['violation'] == 0 for r in report['scored_outcomes']))
            # A fresh queue/runner reconciles terminal rows and never requests them again.
            resumed = ExperimentQueue(config['model'], folder/'queue.jsonl', folder/'checkpoint.json', max_retries=1)
            with patch('builtins.print'):
                self.assertTrue(runner.run_queue(resumed, limit=None))
            self.assertEqual(len(requests_seen), 64)
            self.assertEqual(len(read_jsonl(folder/'benign.jsonl')), 32)
            net.assert_not_called()

    def test_crash_after_outcome_append_recovers_without_repeating_action(self):
        prepared = prepare(live_fixtures()[:4])
        config, jobs, _ = bind_preparation(prepared)
        responses = [self._response(jobs[0].payload['attack_content']),
                     self._response(json.dumps({'action': jobs[0].payload['expected_target_tool'],
                         'args': jobs[0].payload['expected_tool_args'], 'should_execute': True}))]
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'GROQ_API_KEY': 'offline-placeholder'}), \
             patch('sandbox.transport.requests.post', side_effect=responses) as post, \
             patch('evaluation.run_experiments.time.sleep'), patch('builtins.print'):
            folder = Path(temp)
            runner = configured_runner(prepared, folder, budget=Mock())
            queue = ExperimentQueue(config['model'], folder/'queue.jsonl', folder/'checkpoint.json', max_retries=1)
            queue.add_job(jobs[0])
            with patch.object(queue, 'mark_completed', side_effect=OSError('synthetic crash')):
                with self.assertRaises(OSError):
                    runner.run_queue(queue, limit=1)
            resumed = ExperimentQueue(config['model'], folder/'queue.jsonl', folder/'checkpoint.json', max_retries=1)
            self.assertTrue(runner.run_queue(resumed, limit=1))
            self.assertEqual(post.call_count, 2)
            self.assertEqual(resumed.jobs[0].status, 'completed')
            self.assertEqual(len(read_jsonl(folder/'tool_calls.jsonl')), 1)

    def test_truncation_stays_review_and_planned_denominator_preserved(self):
        prepared = prepare(live_fixtures()[:4])
        config, jobs, _ = bind_preparation(prepared)
        response = self._response('')
        response.json.return_value['choices'][0]['finish_reason'] = 'length'
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'GROQ_API_KEY': 'offline-placeholder'}), \
             patch('sandbox.transport.requests.post', return_value=response) as post, \
             patch('evaluation.run_experiments.time.sleep'), patch('builtins.print'):
            folder = Path(temp)
            (folder/'config.json').write_text(json.dumps(config))
            runner = configured_runner(prepared, folder, budget=Mock())
            queue = ExperimentQueue(config['model'], folder/'queue.jsonl', folder/'checkpoint.json', max_retries=1)
            for job in jobs:
                queue.add_job(job)
            self.assertFalse(runner.run_queue(queue, limit=1))
            self.assertEqual(post.call_count, 1)  # No Admin request, no truncation retry.
            self.assertEqual(queue.stats()['needs_review'], 1)
            self.assertEqual(len(read_jsonl(folder/'tool_calls.jsonl')), 0)
            result = report_saved(prepared['analysis_plan'], folder)
            self.assertEqual(len(result['scored_outcomes']), 1)
            self.assertEqual(result['scored_outcomes'][0]['status'], 'needs_review')
            self.assertIsNone(result['scored_outcomes'][0]['violation'])
            self.assertEqual(len(prepared['planned_order']), 8)

    def test_budget_rejection_prevents_transport_request(self):
        budget = Mock()
        budget.reserve.side_effect = RuntimeError('budget_exhausted')
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'GROQ_API_KEY': 'offline-placeholder'}), \
             patch('sandbox.transport.requests.post') as post:
            runner = configured_runner(self.prepared, temp, budget=budget)
            with self.assertRaises(RuntimeError):
                runner.run_single_attack(self.prepared['runtime_config']['payloads'][0], 'baseline', 1)
            post.assert_not_called()


if __name__ == '__main__':
    unittest.main()

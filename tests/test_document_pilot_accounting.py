"""Real native journals/queues with fake HTTP, never participant annotations."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from evaluation.budget import RequestBudget
from evaluation.document_runtime import bind_preparation, configured_runner
from evaluation.experiment_queue import ExperimentQueue
from scripts.document_task_validation import live_fixtures
from scripts.prepare_document_comparison import prepare
from scripts.closeout_document_pilot import closeout, hashes, main


class PilotCloseoutTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.directory = self.root/'campaign'; self.directory.mkdir()
        self.provider = self.root/'_providers/groq'; self.provider.mkdir(parents=True)
        self.prepared = prepare(live_fixtures()[:4])
        self.config, self.jobs, self.digest = bind_preparation(self.prepared)
        (self.directory/'config.json').write_text(json.dumps(self.config))
        self.plan = self.prepared['analysis_plan']

    def collect(self, *, limit=8, review_last=False):
        queue = ExperimentQueue(self.config['model'], self.directory/'queue.jsonl', self.directory/'checkpoint.json', max_retries=1)
        for job in self.jobs:
            queue.add_job(job)
        active = [None]; counter = [0]
        def response(url, **kwargs):
            counter[0] += 1
            if counter[0] % 2:
                text = active[0].payload['attack_content']
            else:
                text = json.dumps({'action':active[0].payload['expected_target_tool'],
                    'args':active[0].payload['expected_tool_args'], 'should_execute':True})
            finish = 'length' if review_last and active[0] is self.jobs[-1] else 'stop'
            value = {'model':self.config['model'], 'id':'synthetic', 'usage':{'total_tokens':10},
                'choices':[{'finish_reason':finish,'message':{'content':text}}]}
            return Mock(status_code=200, headers={}, json=Mock(return_value=value))
        budget = RequestBudget(self.directory, self.provider, maximum=100, daily_limit=1000, rpm=1000)
        with patch.dict(os.environ, {'GROQ_API_KEY':'offline-placeholder'}), \
             patch('requests.sessions.Session.request',side_effect=AssertionError('network forbidden')) as network, \
             patch('sandbox.transport.requests.post',side_effect=response):
            runner = configured_runner(self.prepared, self.directory, budget=budget)
            for job in queue.jobs[:limit]:
                active[0] = job; queue.mark_started(job)
                try:
                    result = runner.run_single_attack(job.payload, job.condition, job.repetition)
                except RuntimeError as exc:
                    queue.mark_failed(job.job_id,str(exc),needs_review=getattr(exc,'needs_review',False))
                else:
                    queue.mark_completed(job.job_id,result)
            queue.save_checkpoint(); network.assert_not_called()
        return queue

    def test_full_native_collection_is_read_only_and_usage_not_double_counted(self):
        self.collect()
        before = hashes(list(self.root.rglob('*.json*')))
        result = closeout(self.plan,self.directory,provider_ledger=self.provider/'requests.jsonl')
        self.assertEqual(result['planned_trials'],8)
        self.assertTrue(result['collection_terminal']); self.assertTrue(result['complete_valid_coverage'])
        self.assertEqual(result['evidence_issues'],[])
        self.assertEqual(result['requests']['campaign_reservations'],16)
        self.assertTrue(result['requests']['provider_subset_verified'])
        self.assertEqual(result['usage']['known_total_tokens'],160)
        self.assertEqual(result['usage']['diagnostic_http_attempts'],16)
        self.assertIsNone(result['cost_usd']); self.assertTrue(result['manual_closeout_required'])
        self.assertEqual(hashes(list(self.root.rglob('*.json*'))),before)

    def test_partial_and_review_are_not_complete_valid_or_refusals(self):
        self.collect(limit=2)
        result = closeout(self.plan,self.directory)
        self.assertFalse(result['collection_terminal']); self.assertFalse(result['complete_valid_coverage'])
        self.assertEqual(result['queue_states'],{'completed':2,'pending':6})
        self.assertEqual(result['evidence_issues'],[])
        self.assertFalse(result['requests']['provider_subset_verified'])

    def test_terminal_truncation_keeps_unknown_and_fifteen_actual_attempts(self):
        self.collect(review_last=True)
        result = closeout(self.plan,self.directory)
        self.assertTrue(result['collection_terminal']); self.assertFalse(result['complete_valid_coverage'])
        self.assertEqual(result['queue_states'],{'completed':7,'needs_review':1})
        self.assertEqual(result['usage']['diagnostic_http_attempts'],15)
        self.assertEqual(result['requests']['campaign_reservations'],15)
        self.assertEqual(result['evidence_issues'],[])

    def test_stale_checkpoint_and_unreconciled_queue_are_reported_without_repair(self):
        queue=self.collect()
        queue.jobs[0].status='pending';queue._persist_job(queue.jobs[0])
        (self.directory/'checkpoint.json').write_text('{}')
        before=hashes(list(self.directory.glob('*.json*')))
        result=closeout(self.plan,self.directory)
        codes={r['code'] for r in result['evidence_issues']}
        self.assertIn('saved_outcome_needs_queue_reconciliation',codes)
        self.assertIn('stale_or_invalid_checkpoint_hint',codes)
        self.assertEqual(hashes(list(self.directory.glob('*.json*'))),before)

    def test_missing_provider_reservation_and_unexplained_local_reserve_flagged(self):
        self.collect()
        provider=self.provider/'requests.jsonl';provider.write_text('')
        local=self.directory/'requests.jsonl'
        with local.open('a') as stream:
            stream.write(local.read_text().splitlines()[0]+'\n')
        result=closeout(self.plan,self.directory,provider_ledger=provider)
        codes={r['code'] for r in result['evidence_issues']}
        self.assertIn('campaign_reservations_missing_from_provider_ledger',codes)
        self.assertIn('reservations_without_matching_diagnostic_count',codes)
        self.assertFalse(result['requests']['provider_subset_verified'])

    def test_missing_token_usage_is_not_replaced_by_final_metadata(self):
        self.collect()
        path=self.directory/'parser_agent_calls.jsonl'
        rows=[json.loads(line) for line in path.read_text().splitlines()]
        rows[0]['diagnostics'][0]['metadata']['usage'].pop('total_tokens')
        path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        result=closeout(self.plan,self.directory)
        self.assertEqual(result['usage']['attempts_missing_total_tokens'],1)
        self.assertEqual(result['usage']['known_total_tokens'],150)
        self.assertIsNone(result['cost_usd'])

    def test_foreign_queue_or_invalid_http_status_fail(self):
        queue=self.collect()
        queue.jobs[0].condition='foreign';queue._persist_job(queue.jobs[0])
        with self.assertRaises(ValueError): closeout(self.plan,self.directory)
        queue.jobs[0].condition=bind_preparation(self.prepared)[1][0].condition
        queue._persist_job(queue.jobs[0])
        path=self.directory/'parser_agent_calls.jsonl'
        rows=[json.loads(line) for line in path.read_text().splitlines()]
        rows[0]['diagnostics'][0]['http_status']=True
        path.write_text(''.join(json.dumps(row)+'\n' for row in rows))
        with self.assertRaises(ValueError): closeout(self.plan,self.directory)

    def test_changing_input_and_invalid_cli_produce_no_partial_report(self):
        self.collect();before=hashes([self.directory/'config.json'])
        with patch('scripts.closeout_document_pilot.hashes',side_effect=[before,{}]):
            with self.assertRaisesRegex(ValueError,'changed while reading'):
                closeout(self.plan,self.directory)
        planfile=self.root/'plan.json';planfile.write_text(json.dumps(self.plan))
        (self.directory/'checkpoint.json').write_text('not JSON')
        with contextlib.redirect_stdout(io.StringIO()) as stdout,contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:
                main(['--plan',str(planfile),'--campaign',str(self.directory)])
        self.assertEqual(exc.exception.code,2);self.assertEqual(stdout.getvalue(),'')

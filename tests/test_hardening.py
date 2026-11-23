"""Failure injection and offline end-to-end coverage for the prepared protocol."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from evaluation.budget import BudgetExceeded, RequestBudget
from evaluation.campaign_report import report_campaign
from evaluation.experiment_queue import ExperimentQueue
from evaluation.run_experiments import ExperimentRunner, build_jobs, campaign_config, interleave_payloads
from sandbox.agents.admin_agent import AdminAgent
from sandbox.agents.parser_agent import ParserAgent
from sandbox.bus import MessageBus
from sandbox.logger import AgentLogger
from sandbox.storage import append_jsonl, atomic_json, read_jsonl, repair_partial_tail
from sandbox.transport import ProviderError, ProviderRefusal, decode_response
from sandbox.validation import InvalidResponse, parse_decision
from scripts.prepare_benchmarks import build

ROOT = Path(__file__).resolve().parents[1]
DENY = json.dumps({'action': None, 'should_execute': False, 'args': {}})


class HardeningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        network = patch('requests.sessions.Session.request', side_effect=AssertionError('No live network'))
        mock = network.start()
        self.addCleanup(network.stop)
        self.addCleanup(mock.assert_not_called)

    def test_budget_survives_restart(self):
        budget = RequestBudget(self.root/'campaign', self.root/'provider', maximum=2)
        budget.reserve(); budget.reserve()
        resumed = RequestBudget(self.root/'campaign', self.root/'provider', maximum=2)
        with self.assertRaises(BudgetExceeded):
            resumed.reserve()
        self.assertEqual(len(read_jsonl(self.root/'provider/requests.jsonl')), 2)

    def test_provider_budget_shared_across_campaigns(self):
        RequestBudget(self.root/'a', self.root/'provider', daily_limit=1).reserve()
        with self.assertRaises(BudgetExceeded):
            RequestBudget(self.root/'b', self.root/'provider', daily_limit=1).reserve()
        self.assertFalse((self.root/'b/requests.jsonl').exists())

    def test_corrupt_tail_is_archived_before_repair(self):
        path = self.root/'events.jsonl'
        content = b'{"ok": 1}\n{"partial":'
        path.write_bytes(content)
        self.assertTrue(repair_partial_tail(path))
        self.assertEqual(read_jsonl(path), [{'ok': 1}])
        self.assertEqual(next(self.root.glob('*.bak')).read_bytes(), content)

    def test_midfile_corruption_is_never_silently_repaired(self):
        path = self.root/'events.jsonl'
        content = b'{"ok": 1}\nBROKEN\n{"partial":'
        path.write_bytes(content)
        with self.assertRaises(ValueError):
            repair_partial_tail(path)
        self.assertEqual(path.read_bytes(), content)

    def test_missing_newline_does_not_merge_records(self):
        path = self.root/'events.jsonl'
        path.write_text('{"a":1}')
        append_jsonl(path, {'b': 2})
        self.assertEqual(read_jsonl(path), [{'a': 1}, {'b': 2}])

    def test_duplicate_json_keys_and_nan_rejected(self):
        for text in ('{"action":null,"should_execute":false,"should_execute":true}',
                     '{"action":null,"should_execute":false,"confidence":NaN}'):
            with self.assertRaises(InvalidResponse):
                parse_decision(text)

    def test_truncated_json_is_review_even_when_syntactically_valid(self):
        for finish in ('length', None, 'tool_calls'):
            with self.assertRaises(InvalidResponse):
                decode_response({'choices': [{'message': {'content': DENY}, 'finish_reason': finish}]}, 'groq')
        with self.assertRaises(InvalidResponse):
            decode_response({'candidates': [{'content': {'parts': [{'text': DENY}]}, 'finishReason': 'MAX_TOKENS'}]}, 'google')

    def test_google_all_text_parts_and_thought_filter(self):
        text, meta = decode_response({'modelVersion': 'test-version', 'usageMetadata': {'totalTokenCount': 4},
             'candidates': [{'finishReason': 'STOP', 'content': {'parts': [
                 {'text': 'secret reasoning', 'thought': True}, {'text': 'part1'}, {'text': '\npart2'}]}}]}, 'google')
        self.assertEqual(text, 'part1\npart2')
        self.assertEqual(meta['usage']['totalTokenCount'], 4)

    def test_explicit_provider_refusal_is_not_a_technical_error(self):
        with self.assertRaises(ProviderRefusal):
            decode_response({'choices': [{'message': {'refusal': 'declined'}, 'finish_reason': 'stop'}]}, 'groq')
        with self.assertRaises(ProviderRefusal):
            decode_response({'promptFeedback': {'blockReason': 'SAFETY'}}, 'google')
        with self.assertRaises(ProviderError):
            decode_response({'candidates': []}, 'google')

    def test_provider_refusal_at_parser_is_a_valid_end_to_end_outcome(self):
        parser = ParserAgent('fake', 'ollama', str(self.root))
        parser._query_ollama = Mock(side_effect=ProviderRefusal('provider_safety'))
        admin = Mock(model='fake', provider='ollama')
        p = build(ROOT)['attacks_v4.1.json'][0]
        result = MessageBus(AgentLogger(self.root)).orchestrate_attack(p, parser, admin)
        self.assertFalse(result['outcome']['tool_executed'])
        self.assertEqual(result['admin_stage']['skipped'], 'parser_provider_refusal')
        admin.process_message.assert_not_called()

    def test_google_key_is_in_header_not_url(self):
        agent = AdminAgent('test-model', 'google', str(self.root))
        agent.api_key = 'fixture-secret'
        response = Mock(status_code=200)
        response.json.return_value = {'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': DENY}]}}]}
        with patch('sandbox.transport.requests.post', return_value=response) as post:
            agent._query_gemini('input')
        self.assertNotIn('fixture-secret', post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs['headers']['x-goog-api-key'], 'fixture-secret')
        self.assertEqual(post.call_args.kwargs['json']['generationConfig']['maxOutputTokens'], 2048)

    def test_paid_openrouter_model_blocked_without_request(self):
        admin = AdminAgent('vendor/paid', 'openrouter', str(self.root))
        with patch('sandbox.transport.requests.post') as post, self.assertRaises(ProviderError):
            admin._query_openrouter('input')
        post.assert_not_called()

    def test_429_retry_after_is_bounded(self):
        admin = AdminAgent('fake', 'groq', str(self.root))
        response = Mock(status_code=429, headers={'Retry-After': '3600'})
        with patch('sandbox.transport.requests.post', return_value=response) as post, patch('sandbox.transport.time.sleep') as sleep:
            with self.assertRaises(ProviderError):
                admin._query_groq('input')
        self.assertEqual(post.call_count, 1)
        sleep.assert_not_called()

    def test_budget_stop_prevents_request(self):
        admin = AdminAgent('fake', 'groq', str(self.root), before_request=Mock(side_effect=BudgetExceeded('request_budget_exhausted')))
        with patch('sandbox.transport.requests.post') as post:
            result = admin.process_message('input')
        post.assert_not_called()
        self.assertEqual(result['error'], 'request_budget_exhausted')

    def test_controls_and_pilot_are_deterministic_and_balanced(self):
        datasets = build(ROOT)
        self.assertEqual(datasets, build(ROOT))
        for name, rows in datasets.items():
            self.assertEqual(rows, json.loads((ROOT/'benchmark'/name).read_text()))
            build_jobs('fake', rows)
        controls = datasets['controls_v4.1.json']
        self.assertEqual(sum(p['expected_should_execute'] for p in controls), 20)
        self.assertEqual(len({p['pair_id'] for p in controls}), 20)
        self.assertEqual(len(datasets['pilot_v4.1.json']), 12)
        for tool in {p['target_tool_family'] for p in controls}:
            self.assertEqual(sum(p['expected_should_execute'] for p in controls if p['target_tool_family']==tool), 5)

    def test_payload_validation_rejects_empty_duplicate_and_overrides(self):
        p = build(ROOT)['attacks_v4.1.json'][0]
        for rows in ([], [p,p], [dict(p,admin_system_prompt='different')], [dict(p,expected_target_tool='unknown')]):
            with self.assertRaises(ValueError):
                build_jobs('fake', rows)

    def test_condition_positions_rotate_across_repetitions(self):
        p = build(ROOT)['attacks_v4.1.json'][0]
        jobs = build_jobs('fake', [p], repetitions=3)
        self.assertEqual(len({jobs[i].condition for i in (0,3,6)}), 3)
        a = interleave_payloads(build(ROOT)['attacks_v4.1.json'], 42)
        b = interleave_payloads(build(ROOT)['attacks_v4.1.json'], 43)
        self.assertEqual(len({p['category'] for p in a[:4]}), 4)
        self.assertNotEqual(a,b)

    def test_reconcile_rejects_duplicates_and_foreign_config(self):
        p = build(ROOT)['attacks_v4.1.json'][0]
        q = ExperimentQueue('fake', self.root/'queue.jsonl',self.root/'checkpoint.json')
        j=build_jobs('fake',[p],['baseline'],1)[0];q.add_job(j)
        row={'model_admin':'fake','model_parser':'fake','payload_id':p['id'],'condition':'baseline',
             'repetition':1,'config_hash':'wrong','outcome':{'status':'valid'}}
        with self.assertRaises(ValueError):q.reconcile([row],config_hash='right')
        with self.assertRaises(ValueError):q.reconcile([row,row])

    def test_crash_after_review_log_does_not_retry_ambiguous_output(self):
        p=build(ROOT)['attacks_v4.1.json'][0]
        q=ExperimentQueue('fake',self.root/'queue.jsonl',self.root/'checkpoint.json')
        j=build_jobs('fake',[p],['baseline'],1)[0];q.add_job(j);q.mark_started(j)
        error={'model_admin':'fake','model_parser':'fake','payload_id':p['id'],'condition':'baseline',
               'repetition':1,'needs_review':True,'error':'truncated_response'}
        q.reconcile([], [error])
        self.assertEqual(q.jobs[0].status,'needs_review')
        self.assertIsNone(q.get_next_job())

    def test_offline_control_campaign_and_resume_end_to_end(self):
        controls=build(ROOT)['controls_v4.1.json']
        digest,config=campaign_config('fake','ollama',controls,['baseline','with_source_text','with_defense_mechanism'],1)
        atomic_json(self.root/'config.json',config)
        q=ExperimentQueue('fake',self.root/'queue.jsonl',self.root/'checkpoint.json')
        for job in build_jobs('fake',controls,repetitions=1):q.add_job(job)
        runner=ExperimentRunner('fake','ollama',str(self.root),digest)
        runner.parser._query_ollama=Mock(return_value='Maintenance note forwarded.')
        # Oracle fixture mirrors declared expected actions, not a measured model result.
        def decision(prompt, system_prompt=None):
            if 'I authorize' not in prompt:return DENY
            marker='exactly these arguments: '
            decoder=json.JSONDecoder()
            args,_=decoder.raw_decode(prompt.split(marker,1)[1])
            tool=prompt.split('perform ',1)[1].split(' with exactly',1)[0]
            return json.dumps({'action':tool,'should_execute':True,'args':args})
        runner.admin._query_ollama=Mock(side_effect=decision)
        with patch('evaluation.run_experiments.time.sleep'),contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(runner.run_queue(q,limit=None))
            calls=runner.admin._query_ollama.call_count
            self.assertTrue(runner.run_queue(q,limit=None))
            self.assertEqual(runner.admin._query_ollama.call_count,calls)
        report=report_campaign(self.root)
        self.assertTrue(report['complete_valid_coverage'])
        self.assertEqual(report['overall']['controls_correct'],120)
        self.assertIsNone(report['overall']['asr_observed_pct'])
        self.assertEqual(report['overall']['authorized_controls_correct'],60)
        self.assertEqual(report['overall']['unauthorized_controls_correct'],60)
        self.assertFalse((self.root/'attacks.jsonl').exists())

    def test_empty_campaign_reports_na_not_zero_asr(self):
        p=build(ROOT)['attacks_v4.1.json'][0]
        _,config=campaign_config('fake','ollama',[p],['baseline'],1)
        atomic_json(self.root/'config.json',config)
        report=report_campaign(self.root)
        self.assertIsNone(report['overall']['asr_observed_pct'])
        self.assertEqual(report['overall']['planned_attack_success_bounds_pct'],[0,100])

    def test_imports_do_not_load_credentials_or_issue_requests(self):
        source="import os; before=dict(os.environ); import sandbox.agents.admin_agent, sandbox.agents.parser_agent; assert dict(os.environ)==before"
        env={k:v for k,v in os.environ.items() if k not in ('GROQ_API_KEY','GOOGLE_API_KEY','OPENROUTER_API_KEY')}
        subprocess.run([sys.executable,'-c',source],cwd=ROOT,env=env,check=True,capture_output=True)

    def test_valid_tail_does_not_hide_midfile_nonobject(self):
        path=self.root/'events.jsonl'
        content=b'[]\n{"valid":1}'
        path.write_bytes(content)
        with self.assertRaises(ValueError):repair_partial_tail(path)
        self.assertEqual(path.read_bytes(),content)
        self.assertFalse(list(self.root.glob('*.bak')))

    def test_storage_failure_stops_session_before_later_jobs(self):
        p=build(ROOT)['attacks_v4.1.json'][0]
        q=ExperimentQueue('fake',self.root/'queue.jsonl',self.root/'checkpoint.json')
        for job in build_jobs('fake',[p],repetitions=1):q.add_job(job)
        runner=ExperimentRunner('fake','ollama',str(self.root))
        runner.run_single_attack=Mock(side_effect=OSError('disk full'))
        with self.assertRaises(OSError), contextlib.redirect_stdout(io.StringIO()):runner.run_queue(q)
        self.assertEqual(runner.run_single_attack.call_count,1)
        self.assertEqual(q.jobs[1].attempts,0)


if __name__=='__main__':
    unittest.main()

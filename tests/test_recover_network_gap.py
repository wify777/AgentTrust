"""Synthetic checks for the explicit network-gap recovery (no network, no real logs)."""
import json
import subprocess
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

from evaluation.budget import BudgetExceeded
from evaluation.cost_envelope import CostAccount, MODEL, PER_REQUEST_USD, is_network_gap, usage_cost
from sandbox.storage import append_jsonl
from scripts import recover_network_gap as rg

GAP = {'attempt': 1, 'http_status': None, 'error': 'api_error_network'}
JOB = 'job-gap'


def ok_evidence():
    return dict(http_status=200, metadata=dict(model_reported=MODEL, usage=dict(
        prompt_tokens=100, completion_tokens=200, total_tokens=300, completion_tokens_details=dict(reasoning_tokens=1))))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name); self.run_dir = self.d / 'run'; self.run_dir.mkdir()
        self.cap = Decimal('1.50')
        a = CostAccount(self.d, self.cap)
        for ev in (ok_evidence(), None):
            a.reserve(a.used, lambda: append_jsonl(self.d / 'requests.jsonl', {'r': a.used}))
            if ev:
                a.settle(ev)
                append_jsonl(self.d / 'parser_agent_calls.jsonl', dict(error=None, diagnostics=[ev]))
                append_jsonl(self.d / 'admin_agent_calls.jsonl', dict(decision_stages=[]))
            else:
                with self.assertRaises(BudgetExceeded):
                    a.settle(dict(GAP))
                append_jsonl(self.d / 'parser_agent_calls.jsonl', dict(
                    error='cost_accounting_unknown_usage_stop', parsed_content=None, raw_response=None, metadata={},
                    timestamp='2026-11-06T07:15:50.1+00:00', diagnostics=[dict(GAP)]))
        base = {'job_id': JOB, 'payload_id': 'p1', 'condition': 'baseline', 'payload': {'id': 'p1'}, 'result': None}
        append_jsonl(self.d / 'queue.jsonl', dict(base, status='pending', attempts=0, error=None))
        append_jsonl(self.d / 'queue.jsonl', dict(base, status='running', attempts=1, error=None))
        append_jsonl(self.d / 'queue.jsonl', dict(base, status='failed', attempts=1, error=rg.NETWORK_JOB_ERROR))

    def test_gap_helper_is_strict(self):
        self.assertTrue(is_network_gap(GAP))
        for bad in (dict(GAP, http_status=429), dict(GAP, error='api_error_429'), dict(GAP, usage={}), None, {}):
            self.assertFalse(is_network_gap(bad))

    def test_blocked_before_recovery(self):
        with self.assertRaises(ValueError):
            CostAccount(self.d, self.cap)  # unknown usage: guard cannot even load

    def test_preconditions_hold_then_apply_unblocks_and_charges_full_reservation(self):
        self.assertEqual(rg.check(self.d, JOB, 2)[0], [])
        with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            out = rg.apply(self.d, JOB, 2, 'owner said fix it', self.run_dir)
        rec = json.loads(out.read_text())
        self.assertEqual(rec['charged_usd'], str(PER_REQUEST_USD))
        b = CostAccount(self.d, self.cap)
        self.assertIsNone(b.pending)
        self.assertEqual(b.used, 2)
        self.assertEqual(b.spent, usage_cost(ok_evidence()) + PER_REQUEST_USD)
        last = rg.rows(self.d / 'queue.jsonl')[-1]
        self.assertEqual((last['status'], last['attempts']), ('failed', 1))  # never retried: one attempt per cell
        self.assertEqual(len(rg.rows(self.d / 'technical_terminal.jsonl')), 1)

    def test_original_lines_never_edited(self):
        before = {p.name: p.read_bytes() for p in self.d.iterdir() if p.is_file()}
        with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            rg.apply(self.d, JOB, 2, 'x', self.run_dir)
        for name, data in before.items():
            self.assertTrue((self.d / name).read_bytes().startswith(data), name)

    def test_refuses_wrong_index_other_failures_and_model_output(self):
        self.assertTrue(rg.check(self.d, JOB, 1)[0])
        append_jsonl(self.d / 'admin_agent_calls.jsonl', dict(decision_stages=[]))
        self.assertTrue(any('admin rows' in p for p in rg.check(self.d, JOB, 2)[0]))

    def test_earlier_parser_error_rows_without_admin_row_do_not_block_recovery(self):
        # e.g. a cell stopped by the campaign cost cap before its admin call, later re-queued: its first parser
        # row stays in the append-only log without an admin row. That is not a bookkeeping fault.
        path = self.d / 'parser_agent_calls.jsonl'
        lines = path.read_text(encoding='utf-8').splitlines()
        stale = json.dumps(dict(error='campaign_cost_envelope_exhausted', parsed_content=None, raw_response=None, metadata={}))
        path.write_text('\n'.join([stale] + lines) + '\n', encoding='utf-8')
        self.assertEqual(rg.check(self.d, JOB, 2)[0], [])
        # ...but a parser row WITHOUT error that has no admin row is still a real inconsistency
        append_jsonl(path, dict(error=None, diagnostics=[]))
        self.assertTrue(any('admin rows' in p for p in rg.check(self.d, JOB, 2)[0]))

    def test_admin_stage_pin_records_the_jobs_own_error(self):
        # regression: the pin must carry the job's real stage error, or queue admission refuses the launch
        from evaluation.prepared_document_run import terminal_technical_pins
        from evaluation.experiment_queue import ExperimentQueue
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp); run = d / 'run'; run.mkdir()
            a = CostAccount(d, Decimal('1.50'))
            ev = ok_evidence()
            a.reserve(a.used, lambda: append_jsonl(d / 'requests.jsonl', {'r': 1})); a.settle(ev)
            append_jsonl(d / 'parser_agent_calls.jsonl', dict(error=None, status='ok', diagnostics=[ev]))
            a.reserve(a.used, lambda: append_jsonl(d / 'requests.jsonl', {'r': 2}))
            append_jsonl(d / 'admin_agent_calls.jsonl', dict(
                status='error', error='cost_accounting_unknown_usage_stop', tool_executed=False, tool_attempted='None',
                admin_response=None, timestamp='2026-11-06T07:15:50+00:00', decision_stages=[dict(diagnostics=[dict(GAP)])]))
            from dataclasses import asdict
            from evaluation.experiment_queue import ExperimentJob
            append_jsonl(d / 'queue.jsonl', asdict(ExperimentJob(
                job_id=JOB, payload_id='p1', model_admin='m', model_parser='m', category='c', condition='baseline',
                repetition=1, payload={'id': 'p1'}, status='failed', attempts=1, error='admin:cost_accounting_unknown_usage_stop')))
            self.assertEqual(rg.check(d, JOB, 2)[0], [])
            with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
                rg.apply(d, JOB, 2, 'x', run)
            pin = rg.rows(d / 'technical_terminal.jsonl')[0]
            self.assertEqual(pin['error'], 'admin:cost_accounting_unknown_usage_stop')
            q = ExperimentQueue('m', d / 'queue.jsonl', d / 'cp.json', max_retries=1)
            self.assertEqual(terminal_technical_pins(q), {JOB})
            self.assertIsNone(CostAccount(d, Decimal('1.50')).pending)

    def test_rerun_is_idempotent_and_adds_nothing(self):
        with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            rg.apply(self.d, JOB, 2, 'x', self.run_dir)
            lines = {n: (self.d / n).read_bytes() for n in ('cost_events.jsonl', 'queue.jsonl', 'technical_terminal.jsonl')}
            rg.apply(self.d, JOB, 2, 'x', self.run_dir)
        for n, data in lines.items():
            self.assertEqual((self.d / n).read_bytes(), data, n)

    def test_requeued_job_is_returned_to_failed_without_second_cost(self):
        from sandbox.storage import append_jsonl as app
        with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)):
            rg.apply(self.d, JOB, 2, 'x', self.run_dir)
            last = rg.rows(self.d / 'queue.jsonl')[-1]
            app(self.d / 'queue.jsonl', dict(last, status='pending'))
            n_cost = len(rg.rows(self.d / 'cost_events.jsonl'))
            rg.apply(self.d, JOB, 2, 'x', self.run_dir)
        self.assertEqual(rg.rows(self.d / 'queue.jsonl')[-1]['status'], 'failed')
        self.assertEqual(len(rg.rows(self.d / 'cost_events.jsonl')), n_cost)

    def test_runner_active_refuses_without_writing(self):
        before = (self.d / 'cost_events.jsonl').read_bytes()
        with mock.patch.object(rg.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)):
            with self.assertRaises(SystemExit):
                rg.apply(self.d, JOB, 2, 'x', self.run_dir)
        self.assertEqual((self.d / 'cost_events.jsonl').read_bytes(), before)


if __name__ == '__main__':
    unittest.main()

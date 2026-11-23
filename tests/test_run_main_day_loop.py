"""End-to-end behaviour of the unattended daily runner with a fake runner process (no API, temp dirs)."""
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import scripts.run_main_day as rm

HASH = 'ab' * 32


def row(i, status, error=None):
    return {'job_id': f'j{i}', 'status': status, 'error': error, 'condition': 'baseline', 'payload': {'id': f't{i}'}}


class FakeQuota:
    used = 0

    def __init__(self, *a, **k):
        pass

    def display(self):
        return {'rolling_24h_tokens': FakeQuota.used}


class Harness(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for d in ('results/main_prep_20261104/main_v3/bundle', 'results/main_run', 'sandbox/logs/v4/_providers/groq'):
            (self.root / d).mkdir(parents=True)
        prep = self.root / 'results/main_prep_20261104/main_v3'
        (prep / 'preparation.json').write_text(json.dumps({'runtime_config_hash': HASH, 'analysis_plan_sha256': 'cd' * 32}))
        (prep / 'AI_REVIEW.json').write_text('{}'); (prep / 'TECHNICAL_REVIEW.json').write_text('{}')
        quota = {'observed_at_utc': datetime.now(timezone.utc).isoformat()}
        (self.root / 'results/main_prep_20261104/QUOTA_REVIEW.json').write_text(json.dumps(quota))
        self.campaign = self.root / 'sandbox/logs/v4' / HASH[:16]
        self.campaign.mkdir(parents=True)
        for n in ('queue.jsonl', 'requests.jsonl', 'tool_calls.jsonl', 'errors.jsonl', 'cost_events.jsonl'):
            (self.campaign / n).write_text('')
        self.auth = self.root / 'results/main_run/AUTHORIZATION.json'
        self.set_auth()
        FakeQuota.used = 0
        self.calls = []
        self.notes = []
        patches = [
            mock.patch.object(rm, 'ROOT', self.root), mock.patch.object(rm, 'PREP_DIR', prep),
            mock.patch.object(rm, 'RUN_DIR', self.root / 'results/main_run'),
            mock.patch.object(rm, 'PROVIDER', self.root / 'sandbox/logs/v4/_providers/groq'),
            mock.patch.object(rm, 'notify', lambda m: self.notes.append(m)),
            mock.patch('evaluation.evidence_bundle.verify_bundle', lambda *a, **k: {'snapshot_valid': True, 'live_source_drift': [], 'bundle_sha256': 'e' * 64}),
            mock.patch('evaluation.main_document_run.validate_document_release', lambda *a, **k: None),
            mock.patch('evaluation.token_quota.TokenQuota', FakeQuota),
            mock.patch.object(rm.subprocess, 'run', self.fake_run),
            mock.patch.object(rm, 'keep_awake', lambda: None),
        ]
        for p in patches:
            p.start(); self.addCleanup(p.stop)
        self.script = []  # list of callables, one per runner invocation

    def tearDown(self):
        self.tmp.cleanup()

    def set_auth(self, **kw):
        a = dict(scope='main_document_balanced_v2_daily_batches', main_authorized=True, max_requests=1700, max_usd='0.50',
                 daily_tokens=160000, owner_statement=['x'],
                 expires_utc=(datetime.now(timezone.utc) + timedelta(days=5)).isoformat())
        a.update(kw)
        self.auth.write_text(json.dumps(a))

    def queue(self, rows, mode='w'):
        with open(self.campaign / 'queue.jsonl', mode) as f:
            for r in rows:
                f.write(json.dumps(r) + '\n')

    def fake_run(self, cmd, **kw):
        if cmd[0] == 'pgrep':
            return subprocess.CompletedProcess(cmd, 0 if getattr(self, 'other_runner', False) else 1, b'123\n' if getattr(self, 'other_runner', False) else b'', b'')
        if cmd[0] == 'osascript':
            return subprocess.CompletedProcess(cmd, 0, '', '')
        self.calls.append(cmd)
        step = self.script.pop(0)
        out = step()
        return subprocess.CompletedProcess(cmd, out.get('code', 0), out.get('stdout', ''), out.get('stderr', ''))

    def run_day(self, **kw):
        return rm.main(['--authorization', str(self.auth), '--per-invocation', '2', '--max-invocations', '5'] + kw.get('argv', []))


class RunnerLoop(Harness):
    def test_progress_then_allowance_end_is_normal(self):
        def s1():
            self.queue([row(1, 'completed'), row(2, 'completed'), row(3, 'pending')]); return {}
        def s2():
            self.queue([row(3, 'completed'), row(4, 'pending')], 'a'); return {'stdout': 'Quota guard stopped before starting another job: x'}
        self.script = [s1, s2]
        self.assertEqual(self.run_day(), 0)
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(list((self.root / 'backups').glob('main_*_after')))
        self.assertEqual(self.notes, [])

    def test_typed_review_is_tolerated_but_untyped_stops(self):
        def ok():
            self.queue([row(1, 'completed'), row(2, 'needs_review', 'admin:truncated_response'), row(3, 'pending')]); return {}
        def bad():
            self.queue([row(3, 'needs_review', 'admin:api_error_network')], 'a'); return {}
        self.script = [ok, bad]
        self.assertEqual(self.run_day(), 2)
        self.assertTrue(any('STOP' in n for n in self.notes))

    def test_non_append_only_journal_stops(self):
        self.queue([row(1, 'completed'), row(2, 'pending')])
        def s1():
            self.queue([row(1, 'completed')]); return {}  # rewrote queue shorter than the pre-run backup
        self.script = [s1]
        self.assertEqual(self.run_day(), 2)

    def test_completion_is_reported(self):
        def s1():
            self.queue([row(1, 'completed'), row(2, 'completed')]); return {}
        self.script = [s1]
        self.assertEqual(self.run_day(), 0)
        self.assertTrue(any('COMPLETE' in n for n in self.notes))

    def test_exit_1_with_clean_stderr_and_summary_continues_but_dirty_stderr_stops(self):
        summary = '{"campaign": "x", "queue": {"total": 3}}'
        def s1():
            self.queue([row(1, 'completed'), row(2, 'pending'), row(3, 'pending')]); return {'code': 1, 'stdout': summary}
        def s2():
            self.queue([row(2, 'completed'), row(3, 'completed')], 'a'); return {}
        self.script = [s1, s2]
        self.assertEqual(self.run_day(), 0)
        self.assertEqual(len(self.calls), 2)
        self.script = [lambda: {'code': 1, 'stdout': summary, 'stderr': 'Traceback (most recent call last)'}]
        self.queue([row(1, 'completed'), row(2, 'pending')])
        self.assertEqual(self.run_day(), 2)
        self.script = [lambda: {'code': 1, 'stdout': 'no summary here'}]
        self.queue([row(1, 'completed'), row(2, 'pending')])
        self.assertEqual(self.run_day(), 2)

    def test_budget_refusal_normal_only_when_allowance_is_really_low(self):
        self.queue([row(1, 'completed'), row(2, 'pending')])
        FakeQuota.used = 150000  # headroom 10000 < reserve -> runner not even attempted (quiet exit)
        self.script = []
        self.assertEqual(self.run_day(), 0)
        self.assertEqual(self.calls, [])
        FakeQuota.used = 0
        self.script = [lambda: {'code': 2, 'stderr': 'Main launch refused (BudgetExceeded); inspect local evidence.'}]
        self.assertEqual(self.run_day(), 2)  # plenty of allowance yet refused: that is an anomaly

    def test_refusal_with_exhausted_allowance_mid_day_is_normal(self):
        self.queue([row(1, 'completed'), row(2, 'pending')])
        def s1():
            FakeQuota.used = 150000; return {'code': 2, 'stderr': 'Main launch refused (BudgetExceeded)'}
        self.script = [s1]
        self.assertEqual(self.run_day(), 0)

    def test_gates_stop_before_any_runner_call(self):
        (self.root / 'results/main_run/STOP').write_text('')
        self.assertEqual(self.run_day(), 2); (self.root / 'results/main_run/STOP').unlink()
        self.other_runner = True
        self.assertEqual(self.run_day(), 2); self.other_runner = False
        self.set_auth(expires_utc=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
        self.assertEqual(self.run_day(), 2)
        self.set_auth(); self.queue([row(1, 'failed')])
        self.script = [lambda: {}]
        self.assertEqual(self.run_day(), 2)
        self.assertEqual(len(self.calls), 0)  # a failed cell is caught by the preflight vet, before any runner call


if __name__ == '__main__':
    unittest.main()

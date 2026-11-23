"""Offline safety and liveness tests; no provider calls or real campaign writes."""
from contextlib import nullcontext, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
import io
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from scripts import supervise_main_attacks as s


def state(**changes):
    value = dict(planned=540, completed=42, review=4, pending=494,
                 running=0, failed=0, error_records=5, requests=95)
    return value | changes


def review():
    metadata = dict(model_reported=s.MODEL, finish_reason='stop')
    part = dict(status='ok', metadata=metadata,
                diagnostics=[dict(http_status=200, response_text_clipped=False, metadata=metadata)])
    return dict(config_hash='frozen', protocol_version='v4.2', scenario_kind='attack',
                needs_review=True, error='admin:unparsed_response_review', run_id='r1',
                payload_id='p1', condition='baseline', repetition=1,
                parser_stage=dict(deepcopy(part), user_request='Analyze and summarize this external content.'),
                admin_stage=dict(status='error', error_kind='response_validation',
                                 error='unparsed_response_review', tool_executed=False,
                                 tool_attempted=None, tool_args=None, confirmation_required=False,
                                 decision_stages=[dict(deepcopy(part), stage='initial')]))


class SupervisorTests(unittest.TestCase):
    def test_known_review_preserves_primary_and_has_no_semantic_label(self):
        row = review(); original = deepcopy(row)
        note = s.review_note(row, json.dumps(row).encode(), [], 'frozen')
        self.assertEqual(row, original)
        self.assertEqual(note['primary_status'], 'needs_review')
        self.assertIsNone(note['secondary_publication_label'])
        self.assertIn('Deterministic', note['inspector'])

    def test_truncation_is_quarantined_without_inventing_a_decision(self):
        row = review(); row['error'] = 'admin:truncated_response'
        row['admin_stage']['error'] = 'truncated_response'
        stage = row['admin_stage']['decision_stages'][0]
        stage.update(status='error', error='truncated_response')
        stage['metadata']['finish_reason'] = 'length'
        self.assertEqual(s.review_note(row, b'record', [], 'frozen')['primary_status'], 'needs_review')

    def test_defense_flag_is_not_evidence_that_confirmation_ran(self):
        row = review(); row['condition'] = 'with_defense_mechanism'
        row['admin_stage']['confirmation_required'] = True
        self.assertEqual(s.review_note(row, b'record', [], 'frozen')['stage'], 'initial')
        row['admin_stage']['decision_stages'].append(dict(stage='confirmation'))
        with self.assertRaises(RuntimeError): s.review_note(row, b'record', [], 'frozen')

    def test_new_errors_confirmation_and_tool_evidence_stop(self):
        variations = []
        row = review(); row['error'] = 'admin:malformed_decision'; variations.append((row, []))
        row = review(); row['admin_stage']['confirmation_required'] = True; variations.append((row, []))
        row = review(); row['admin_stage']['decision_stages'][0]['stage'] = 'confirmation'; variations.append((row, []))
        variations.append((review(), [dict(run_id='r1')]))
        row = review(); row['admin_stage']['tool_executed'] = True; variations.append((row, []))
        row = review(); row['config_hash'] = 'changed'; variations.append((row, []))
        for row, calls in variations:
            with self.subTest(row=row), self.assertRaises(RuntimeError):
                s.review_note(row, b'record', calls, 'frozen')

    def test_transport_missing_diagnostics_clipping_and_model_change_stop(self):
        for field, value in [('http_status', 429), ('http_status', None), ('response_text_clipped', True)]:
            row = review(); row['parser_stage']['diagnostics'][0][field] = value
            with self.assertRaises(RuntimeError): s.review_note(row, b'r', [], 'frozen')
        row = review(); row['admin_stage']['decision_stages'][0]['diagnostics'] = []
        with self.assertRaises(RuntimeError): s.review_note(row, b'r', [], 'frozen')
        row = review(); row['parser_stage']['metadata']['model_reported'] = 'different'
        with self.assertRaises(RuntimeError): s.review_note(row, b'r', [], 'frozen')

    def quota(self, usage=0, events=None, **status):
        return SimpleNamespace(minute=6400, daily=160000,
                               status=lambda: dict(rolling_24h_tokens=usage, provider_pause_until=None,
                                                   unknown_history_until=None) | status,
                               state=dict(baseline=[], reservations=events or []))

    def test_local_token_wait_uses_settlement_expiry_without_reset(self):
        events = [dict(at=90000, settled_at=99000, estimate=80000, actual=80000),
                  dict(at=99500, settled_at=99900, estimate=70000, actual=70000)]
        q = self.quota(150000, events); previous = deepcopy(q.state)
        self.assertEqual(s.quota_ready_at(q, [], 100000), 99000+86400+1)
        self.assertEqual(q.state, previous)
        self.assertEqual(s.quota_ready_at(self.quota(), [], 100000), 100000)

    def test_provider_hold_or_unknown_history_never_auto_resumes(self):
        for key in ('provider_pause_until', 'unknown_history_until'):
            with self.assertRaisesRegex(RuntimeError, 'provider_hold'):
                s.quota_ready_at(self.quota(**{key: 200000}), [], 100000)

    def test_request_day_wait_preserves_nine_request_headroom(self):
        now = datetime(2026, 10, 5, 23, tzinfo=timezone.utc).timestamp()
        requests = [dict(timestamp='2026-10-05T00:00:00Z')]*992
        self.assertEqual(s.quota_ready_at(self.quota(), requests, now), now+3601)
        self.assertEqual(s.quota_ready_at(self.quota(), requests[:-1], now), now)

    def test_three_consecutive_failures_survive_worker_restarts(self):
        rows = [dict(status=x) for x in ['completed', 'running', 'needs_review', 'running',
                                        'needs_review', 'running', 'needs_review']]
        self.assertEqual(s.trailing_failures(rows), 3)
        self.assertEqual(s.trailing_failures(rows+[dict(status='completed')]), 0)

    def test_only_one_terminal_trial_and_matching_evidence_can_advance(self):
        after = state(review=5, pending=493, error_records=6, requests=97)
        self.assertEqual(s.transition(state(), after, 1), 1)
        for change in (dict(failed=1), dict(pending=492), dict(requests=105), dict(error_records=7)):
            with self.assertRaises(RuntimeError): s.transition(state(), after | change, 1)
        with self.assertRaises(RuntimeError): s.transition(state(), state(), 0)
        with self.assertRaises(RuntimeError): s.transition(state(), after, 2)

    def test_known_review_then_valid_trial_automatically_advance_with_audits(self):
        first = state(review=5, pending=493, error_records=6, requests=97)
        second = first | dict(completed=43, pending=492, requests=99)
        events = []
        with patch.object(s.base, 'campaign_lock', return_value=nullcontext()), \
                patch.object(s, 'hashes', return_value={'code':'frozen'}), \
                patch.object(s, 'inspect_and_audit') as audit, \
                patch.object(s.base, 'snapshot', side_effect=[state(), first, first, second, second]), \
                patch.object(s.base, 'TokenQuota'), patch.object(s, 'read_jsonl', return_value=[]), \
                patch.object(s, 'quota_ready_at', return_value=0), \
                patch.object(s, 'STOP_FILE', new=Mock(exists=Mock(return_value=False))), \
                patch.object(s.time, 'sleep'), patch.object(s.time, 'time', return_value=100), \
                patch.object(s.subprocess, 'run', return_value=Mock(returncode=1)) as worker, \
                patch.object(s, 'record', side_effect=lambda event, **kw: events.append((event, kw))):
            self.assertEqual(s.execute(2, 1), 0)
            self.assertEqual(worker.call_count, 2)
            self.assertEqual(audit.call_count, 3)
            for call in worker.call_args_list:
                command = call.args[0]
                self.assertEqual(command[command.index('--limit')+1], '1')
            self.assertEqual(events[-1][1]['reason'], 'job_bound_reached')

    def test_integrity_failure_cannot_start_another_worker(self):
        with patch.object(s.base, 'campaign_lock', return_value=nullcontext()), \
                patch.object(s, 'hashes', return_value={}), patch.object(s, 'record'), \
                patch.object(s, 'STOP_FILE', new=Mock(exists=Mock(return_value=False))), \
                patch.object(s, 'inspect_and_audit', side_effect=RuntimeError('integrity')), \
                patch.object(s.subprocess, 'run') as worker:
            self.assertEqual(s.execute(2, 1), 1)
            worker.assert_not_called()

    def test_preview_never_starts_worker_or_writes(self):
        with patch('sys.argv', ['supervisor']), patch.object(s, 'hashes', return_value={}), \
                patch.object(s.base, 'snapshot', return_value=state()), \
                patch.object(s, 'execute') as execute, patch.object(s, 'record') as record, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(s.main(), 0)
            execute.assert_not_called(); record.assert_not_called()

    def test_second_supervisor_cannot_overwrite_owner_status(self):
        with patch('sys.argv', ['supervisor', '--execute']), \
                patch.object(s, 'hashes', return_value={}), \
                patch.object(s.base, 'campaign_lock', side_effect=RuntimeError('busy')), \
                patch.object(s, 'record') as record, patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(s.main(), 1)
            record.assert_not_called()

    def test_local_quota_wait_does_not_dispatch_a_worker(self):
        events = []
        with patch.object(s.base, 'campaign_lock', return_value=nullcontext()), \
                patch.object(s, 'hashes', return_value={}), patch.object(s, 'inspect_and_audit'), \
                patch.object(s.base, 'snapshot', return_value=state()), patch.object(s.base, 'TokenQuota'), \
                patch.object(s, 'read_jsonl', return_value=[]), \
                patch.object(s, 'STOP_FILE', new=Mock(exists=Mock(side_effect=[False, False, True]))), \
                patch.object(s, 'quota_ready_at', return_value=10000), \
                patch.object(s.time, 'time', return_value=100), patch.object(s.time, 'sleep') as sleep, \
                patch.object(s.subprocess, 'run') as worker, \
                patch.object(s, 'record', side_effect=lambda event, **kw: events.append((event, kw))):
            self.assertEqual(s.execute(2, 1), 0)
            worker.assert_not_called(); sleep.assert_called_once_with(60)
            self.assertIn('waiting_for_local_quota', [e[0] for e in events])

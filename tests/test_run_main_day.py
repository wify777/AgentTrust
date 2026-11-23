"""Pure-logic checks for the guarded daily runner; no API, no campaign files."""
import unittest
from datetime import datetime, timedelta, timezone

from scripts.run_main_day import check_authorization, check_evidence_age, check_queue

NOW = datetime(2026, 11, 5, tzinfo=timezone.utc)


def auth(**kw):
    a = dict(scope='main_document_balanced_v2_daily_batches', expires_utc=(NOW + timedelta(days=3)).isoformat(),
             max_requests=1, max_usd='1', daily_tokens=1, owner_statement=['x'], main_authorized=True)
    a.update(kw)
    return a


def job(status, error=None):
    return {'status': status, 'error': error, 'payload': {'id': 't'}, 'job_id': 'j'}


class RunnerChecks(unittest.TestCase):
    def test_authorization_gates(self):
        self.assertIsNone(check_authorization(auth(), NOW))
        self.assertEqual(check_authorization(auth(expires_utc=(NOW - timedelta(seconds=1)).isoformat()), NOW), 'authorization expired')
        self.assertEqual(check_authorization(auth(scope='pilot'), NOW), 'authorization scope mismatch')
        self.assertEqual(check_authorization(auth(main_authorized=False), NOW), 'main not authorized')
        self.assertEqual(check_authorization({}, NOW), 'authorization file incomplete')

    def test_stale_console_evidence_stops(self):
        self.assertIsNone(check_evidence_age({'observed_at_utc': (NOW - timedelta(days=2)).isoformat()}, NOW))
        self.assertIn('older', check_evidence_age({'observed_at_utc': (NOW - timedelta(days=11)).isoformat()}, NOW))

    def test_queue_anomalies(self):
        self.assertEqual(check_queue([job('completed'), job('pending'), job('needs_review', 'admin:unparsed_response_review')]), [])
        self.assertTrue(check_queue([job('failed')]))
        net = 'parser:cost_accounting_unknown_usage_stop'
        self.assertEqual(check_queue([job('failed', net)], {'j'}), [])          # pinned technical gap is accepted
        self.assertEqual(check_queue([job('failed', 'admin:cost_accounting_unknown_usage_stop')], {'j'}), [])
        self.assertTrue(check_queue([job('failed', net)], {'other'}))             # not pinned: stop
        self.assertTrue(check_queue([job('failed', 'parser:api_error_500')], {'j'}))  # pinned id but other error: stop
        self.assertTrue(check_queue([job('exhausted', net)], {'j'}))              # exhausted never accepted
        self.assertTrue(check_queue([job('running', net)], {'j'}))
        self.assertTrue(check_queue([job('exhausted')]))
        self.assertTrue(check_queue([job('running')]))
        self.assertTrue(check_queue([job('needs_review', 'parser:truncated')]))
        self.assertTrue(check_queue([job('needs_review', 'admin:http_error')]))


if __name__ == '__main__':
    unittest.main()

"""Offline failure injection for bounded continuation; never run a real worker."""
from contextlib import nullcontext, redirect_stdout
import io
import unittest
from unittest.mock import Mock, patch

from scripts import continue_main_attacks as c


def state(**changes):
    result = {'planned': 540, 'completed': 14, 'review': 1, 'running': 0,
              'failed': 0, 'pending': 525, 'error_records': 1, 'requests': 30}
    result.update(changes)
    return result


class ContinuationTests(unittest.TestCase):
    def test_request_headroom_never_exceeds_ceiling(self):
        self.assertEqual(c.batch_limits(state()), (12, 138))
        self.assertEqual(c.batch_limits(state(requests=1491)), (1, 1500))
        self.assertEqual(c.batch_limits(state(requests=1492)), (0, 1492))
        self.assertEqual(c.batch_limits(state(pending=2)), (2, 48))

    def test_historical_review_exit_does_not_discard_a_clean_batch(self):
        before = state()
        after = state(completed=26, pending=513, requests=54)
        self.assertIsNone(c.stop_reason(before, after, 12, 1))
        self.assertEqual(c.stop_reason(before, after, 12, 2), 'runner_error')
        self.assertEqual(c.stop_reason(state(review=0), after | {'review': 0}, 12, 1), 'runner_error')

    def test_new_review_and_quota_stop_do_not_trigger_next_batch(self):
        for after in (state(completed=15, review=2, error_records=2, pending=523),
                      state(completed=16, pending=523)):
            events = []
            with patch.object(c, 'campaign_lock', return_value=nullcontext()), \
                    patch.object(c, 'hashes', return_value={'source': 'frozen'}), \
                    patch.object(c, 'snapshot', side_effect=[state(), state(), after]), \
                    patch.object(c, 'audit') as audit, patch.object(c, 'TokenQuota') as quota, \
                    patch.object(c, 'record', side_effect=lambda event, **kw: events.append((event, kw))), \
                    patch.object(c.subprocess, 'run', return_value=Mock(returncode=1)) as worker:
                quota.return_value.minute = 6400
                self.assertEqual(c.execute(8), 1)
                worker.assert_called_once()
                audit.assert_called_once()
                self.assertEqual(events[-1][0], 'stopped')

    def test_successful_batches_are_audited_before_continuation(self):
        before, first, second = state(), state(completed=26, pending=513, requests=54), state(completed=38, pending=501, requests=78)
        events = []
        with patch.object(c, 'campaign_lock', return_value=nullcontext()), \
                patch.object(c, 'hashes', return_value={'source': 'frozen'}), \
                patch.object(c, 'snapshot', side_effect=[before, before, first, first, second, second]), \
                patch.object(c, 'audit') as audit, patch.object(c, 'TokenQuota') as quota, \
                patch.object(c, 'record', side_effect=lambda event, **kw: events.append((event, kw))), \
                patch.object(c.subprocess, 'run', return_value=Mock(returncode=1)) as worker:
            quota.return_value.minute = 6400
            self.assertEqual(c.execute(2), 0)
            self.assertEqual(worker.call_count, 2)
            self.assertEqual(audit.call_count, 3)
            self.assertEqual(events[-1][1]['reason'], 'bounded_session_complete')
            self.assertEqual([e[0] for e in events].count('batch_verified'), 2)

    def test_quota_rejection_prevents_worker_start(self):
        with patch.object(c, 'campaign_lock', return_value=nullcontext()), \
                patch.object(c, 'hashes', return_value={'source': 'frozen'}), \
                patch.object(c, 'snapshot', return_value=state()), patch.object(c, 'audit'), \
                patch.object(c, 'TokenQuota') as quota, patch.object(c, 'record') as record, \
                patch.object(c.subprocess, 'run') as worker:
            quota.return_value.minute = 6400
            quota.return_value.ensure_daily.side_effect = RuntimeError('budget stop')
            self.assertEqual(c.execute(2), 1)
            worker.assert_not_called()
            self.assertEqual(record.call_args.kwargs['reason'], 'local_quota_stop')

    def test_preview_is_offline_and_does_not_write(self):
        with patch('sys.argv', ['continue_main_attacks.py', '--batches', '2']), \
                patch.object(c, 'snapshot', return_value=state()), patch.object(c, 'TokenQuota') as quota, \
                patch.object(c.subprocess, 'run') as worker, patch.object(c, 'record') as record, \
                redirect_stdout(io.StringIO()):
            quota.return_value.display.return_value = {}
            self.assertEqual(c.main(), 0)
            worker.assert_not_called()
            record.assert_not_called()

    def test_current_batch_wait_is_bounded(self):
        with patch.object(c, 'campaign_lock', side_effect=RuntimeError('busy')), \
                patch.object(c, 'record'), patch.object(c.time, 'monotonic', side_effect=[0, 1801]), \
                patch.object(c.time, 'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                c.wait_for_current_batch()
            sleep.assert_not_called()

    def test_second_invoker_cannot_overwrite_active_status(self):
        with patch('sys.argv', ['continue_main_attacks.py', '--execute']), \
                patch.object(c, 'execute', side_effect=RuntimeError('This model/campaign is already running')), \
                patch.object(c, 'record') as record, patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(c.main(), 1)
            record.assert_not_called()

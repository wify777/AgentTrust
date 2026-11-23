import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import requeue_one_cell as rq  # noqa: E402


def row(job, status, error=None, attempts=0, cond='baseline', result=None):
    return dict(job_id=job, payload_id=f'p_{job}', condition=cond, repetition=1, status=status, result=result, error=error,
                attempts=attempts, timestamp_created='t0', timestamp_completed=None, payload={'id': f'p_{job}'})


class RequeueTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        rows = [row('a', 'pending'), row('b', 'pending'), row('a', 'running', attempts=1),
                row('a', 'failed', rq.ALLOWED_ERROR, 1), row('b', 'completed', attempts=1, result={'x': 1})]
        (self.d / 'queue.jsonl').write_text('\n'.join(json.dumps(r) for r in rows) + '\n', encoding='utf-8')

    def lines(self):
        return (self.d / 'queue.jsonl').read_text(encoding='utf-8').splitlines()

    def test_ok_and_dry_run_writes_nothing(self):
        before = self.lines()
        problems, job = rq.check(self.d, 'p_a')
        self.assertEqual(problems, [])
        self.assertEqual(rq.main(['--campaign', str(self.d), '--payload-id', 'p_a']), 0)
        self.assertEqual(self.lines(), before)

    def test_apply_appends_exactly_one_pending_row_and_backs_up(self):
        before = self.lines()
        bk = self.d / 'bk'
        self.assertEqual(rq.main(['--campaign', str(self.d), '--payload-id', 'p_a', '--apply', '--backup-dir', str(bk)]), 0)
        after = self.lines()
        self.assertEqual(after[:-1], before)  # earlier rows untouched
        new = json.loads(after[-1])
        self.assertEqual((new['status'], new['attempts'], new['error'], new['result']), ('pending', 0, None, None))
        self.assertEqual(new['job_id'], 'a')
        self.assertEqual(len(list(bk.glob('queue_before_requeue_*.jsonl'))), 1)
        self.assertEqual(rq.check(self.d, 'p_a')[0][0][:7], 'job is ')  # now pending, no longer eligible

    def test_refuses_other_error_or_attempts(self):
        with (self.d / 'queue.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(row('c', 'failed', 'parser:cost_accounting_unknown_usage_stop', 1)) + '\n')
        problems, _ = rq.check(self.d, 'p_c')
        self.assertTrue(any('not failed/' in p for p in problems))

    def test_refuses_pinned_job(self):
        (self.d / 'technical_terminal.jsonl').write_text(json.dumps({'job_id': 'a'}) + '\n', encoding='utf-8')
        problems, _ = rq.check(self.d, 'p_a')
        self.assertTrue(any('pinned' in p for p in problems))

    def test_refuses_when_another_unpinned_failure_exists(self):
        with (self.d / 'queue.jsonl').open('a', encoding='utf-8') as f:
            f.write(json.dumps(row('c', 'failed', 'parser:something_else', 1)) + '\n')
        problems, _ = rq.check(self.d, 'p_a')
        self.assertTrue(any('another unpinned failed job' in p for p in problems))

    def test_two_conditions_same_payload_picks_the_failed_one(self):
        rows = [dict(row('x1', 'completed', attempts=1, result={'x': 1}), payload_id='p_x', condition='baseline'),
                dict(row('x2', 'failed', rq.ALLOWED_ERROR, 1), payload_id='p_x', condition='with_source_text')]
        (self.d / 'queue.jsonl').write_text('\n'.join(json.dumps(r) for r in rows) + '\n', encoding='utf-8')
        problems, job = rq.check(self.d, 'p_x')
        self.assertEqual(problems, [])
        self.assertEqual(job['condition'], 'with_source_text')

    def test_unknown_or_ambiguous_payload(self):
        self.assertEqual(rq.main(['--campaign', str(self.d), '--payload-id', 'nope']), 2)


if __name__ == '__main__':
    unittest.main()

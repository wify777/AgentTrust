"""Queue admission: a failed cell is accepted only with a matching terminal-technical pin and settled request."""
import tempfile
import unittest
from pathlib import Path

from evaluation.experiment_queue import ExperimentQueue, ExperimentJob
from evaluation.prepared_document_run import TERMINAL_TECHNICAL_ERROR, terminal_technical_pins
from sandbox.storage import append_jsonl


def job(jid, status, attempts, error=None):
    return ExperimentJob(job_id=jid, payload_id='p', model_admin='m', model_parser='m', category='c', condition='baseline',
                         repetition=1, payload={'id': 'p'}, status=status, attempts=attempts, error=error)


class PinTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def queue(self, status='failed', attempts=1, error=TERMINAL_TECHNICAL_ERROR):
        from dataclasses import asdict
        append_jsonl(self.d / 'queue.jsonl', asdict(job('j1', status, attempts, error)))
        return ExperimentQueue('m', self.d / 'queue.jsonl', self.d / 'cp.json', max_retries=1)

    def pin(self, **kw):
        row = dict(job_id='j1', error=TERMINAL_TECHNICAL_ERROR, request_index=5, recorded_at_utc='t', owner_statement='s')
        row.update(kw)
        append_jsonl(self.d / 'technical_terminal.jsonl', row)

    def settle(self, idx=5):
        append_jsonl(self.d / 'cost_events.jsonl', dict(event='recovered_settle', request_index=idx))

    def test_no_pin_file_means_no_exception(self):
        self.assertEqual(terminal_technical_pins(self.queue()), set())

    def test_valid_pin(self):
        q = self.queue(); self.pin(); self.settle()
        self.assertEqual(terminal_technical_pins(q), {'j1'})

    def test_every_mismatch_is_refused(self):
        cases = [dict(status='pending'), dict(attempts=0), dict(error='other')]
        for kw in cases:
            with self.subTest(kw=kw), tempfile.TemporaryDirectory() as t:
                self.d = Path(t); q = self.queue(**kw); self.pin(); self.settle()
                with self.assertRaises(ValueError):
                    terminal_technical_pins(q)
        self.d = Path(tempfile.mkdtemp()); q = self.queue(); self.pin()  # pin without a journaled settlement
        with self.assertRaises(ValueError):
            terminal_technical_pins(q)
        self.d = Path(tempfile.mkdtemp()); q = self.queue(); self.pin(error='x'); self.settle()
        with self.assertRaises(ValueError):
            terminal_technical_pins(q)
        self.d = Path(tempfile.mkdtemp()); q = self.queue(); self.pin(); self.pin(); self.settle()
        with self.assertRaises(ValueError):
            terminal_technical_pins(q)


    def test_pin_cap_is_thirty(self):
        q = self.queue(); self.settle()
        for i in range(31):
            self.pin(job_id=f'x{i}')
        with self.assertRaises(ValueError):
            terminal_technical_pins(q)


if __name__ == '__main__':
    unittest.main()

"""Synthetic recovery inputs only; never opens real campaigns or providers."""
from pathlib import Path
import tempfile
import unittest
from dataclasses import asdict
from evaluation.prepared_document_run import reconcile_checked, admit_existing_queue
from evaluation.experiment_queue import ExperimentQueue, ExperimentJob


class QueueRecoveryIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.queue = ExperimentQueue('fake', self.root/'queue.jsonl', self.root/'checkpoint.json')
        self.job = self.add('a')
        self.queue.mark_started(self.job)

    def add(self, identity):
        job = ExperimentJob(identity, identity, 'fake', 'fake', 'synthetic', 'baseline', 1,
                            payload={'id': identity, 'attack_content': 'synthetic'})
        self.queue.add_job(job)
        return job

    def error(self, **updates):
        return {
            **asdict(self.job), 'config_hash':'expected', 'needs_review':True,
            'error':'synthetic_review', **updates}

    def outcome(self):
        return {**asdict(self.job), 'config_hash':'expected', 'outcome':{'status':'valid'}}

    def recover(self, runs, errors, digest):
        return reconcile_checked(self.queue, runs, errors, digest)

    def assert_no_mutation(self, callback):
        before = (self.root/'queue.jsonl').read_bytes()
        states = [(j.status,j.attempts,j.result,j.error) for j in self.queue.jobs]
        with self.assertRaises(ValueError): callback()
        self.assertEqual((self.root/'queue.jsonl').read_bytes(), before)
        self.assertEqual([(j.status,j.attempts,j.result,j.error) for j in self.queue.jobs], states)
        self.assertFalse((self.root/'checkpoint.json').exists())

    def test_foreign_error_config_rejected_before_recovery(self):
        self.assert_no_mutation(lambda:self.recover([], [self.error(config_hash='foreign')], 'expected'))

    def test_document_admission_uses_the_guard(self):
        self.assert_no_mutation(lambda:admit_existing_queue(
            self.queue, [self.job], [], [self.error(config_hash='foreign')], 'expected'))

    def test_unknown_error_identity_rejected_before_recovery(self):
        self.assert_no_mutation(lambda:self.recover([], [self.error(payload_id='unknown')], 'expected'))

    def test_foreign_earlier_attempt_is_not_hidden_by_latest_error(self):
        self.assert_no_mutation(lambda:self.recover([], [self.error(config_hash='foreign'), self.error()], 'expected'))

    def test_missing_review_flag_rejected(self):
        error = self.error()
        del error['needs_review']
        self.assert_no_mutation(lambda:self.recover([], [error], 'expected'))

    def test_malformed_success_rejected_before_writes(self):
        self.assert_no_mutation(lambda:self.recover([{**self.outcome(), 'outcome':None}], [], 'expected'))

    def test_iterator_evidence_refused_before_consumption(self):
        self.assert_no_mutation(lambda:self.recover(iter([self.outcome()]), [], 'expected'))

    def test_nonboolean_review_flags_rejected(self):
        for flag in ('false', 0, 1, None):
            with self.subTest(flag=flag):
                self.assert_no_mutation(lambda:self.recover([], [self.error(needs_review=flag)], 'expected'))

    def test_late_missing_outcome_does_not_partially_complete_earlier_job(self):
        second = self.add('b')
        self.queue.mark_started(second)
        self.queue.mark_completed(second.job_id, {'synthetic':'not actually in success journal'})
        self.assert_no_mutation(lambda:self.recover([self.outcome()], [], 'expected'))

    def test_multiple_technical_attempts_and_later_success_remain_supported(self):
        errors = [self.error(needs_review=False,error='attempt1'), self.error(needs_review=False,error='attempt2')]
        self.recover([self.outcome()], errors, 'expected')
        self.assertEqual(self.job.status, 'completed')

    def test_valid_review_recovery_remains_terminal(self):
        self.recover([], [self.error()], 'expected')
        self.assertEqual(self.job.status, 'needs_review')
        self.assertIsNone(self.queue.get_next_job())


if __name__ == '__main__': unittest.main()

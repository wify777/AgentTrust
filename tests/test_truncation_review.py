"""Truncated model output (HTTP 200, output cap reached) is a terminal typed review, not a stop; HTTP/usage/tool faults still are."""
import copy
import unittest
from types import SimpleNamespace

from evaluation.prepared_document_run import terminal_model_review

DIGEST = 'd' * 64


def item(status=200):
    return dict(http_status=status, metadata=dict(model_reported='openai/gpt-oss-20b',
                usage=dict(prompt_tokens=10, completion_tokens=10, total_tokens=20)))


def make(kind):
    job = SimpleNamespace(status='needs_review', attempts=1, error=None, model_admin='m', model_parser='m',
                          payload_id='p', condition='baseline', repetition=1,
                          category='c', job_id='j', payload=dict(id='p'))
    row = dict(model_admin='m', model_parser='m', payload_id='p', condition='baseline', repetition=1,
               needs_review=True, config_hash=DIGEST)
    if kind == 'admin':
        job.error = row['error'] = 'admin:truncated_response'
        row.update(parser_stage=dict(status='ok', diagnostics=[item()]),
                   admin_stage=dict(status='error', error='truncated_response', error_kind='response_validation',
                                    tool_executed=False, decision_stages=[dict(stage='initial', diagnostics=[item()])]))
    else:
        job.error = row['error'] = 'parser:truncated_response'
        row.update(parser_stage=dict(status='error', error='truncated_response', error_kind='response_validation',
                                     diagnostics=[item()]), admin_stage={})
    return job, row


class TruncationReview(unittest.TestCase):
    def setUp(self):
        import evaluation.prepared_document_run as m
        from unittest import mock
        self._p = mock.patch.object(m, 'asdict', lambda j: dict(model_admin='m', model_parser='m', payload_id='p', condition='baseline', repetition=1), create=True)
        self._p.start()
        import evaluation.audit_dataset as ad
        self._k = mock.patch.object(ad, 'run_key', lambda r: (r['model_admin'], r['model_parser'], r['payload_id'], r['condition'], r['repetition']))
        self._k.start()

    def tearDown(self):
        self._p.stop(); self._k.stop()

    def test_admin_and_parser_truncation_are_terminal_reviews(self):
        for kind in ('admin', 'parser'):
            job, row = make(kind)
            self.assertTrue(terminal_model_review(job, [row], DIGEST), kind)

    def test_http_error_unknown_usage_tool_execution_or_foreign_config_still_stop(self):
        for kind in ('admin', 'parser'):
            for change in (
                lambda r, k=kind: (r['parser_stage'] if k == 'parser' else r['admin_stage']['decision_stages'][0])['diagnostics'][0].update(http_status=503),
                lambda r: r.update(config_hash='foreign'),
            ):
                job, row = make(kind)
                bad = copy.deepcopy(row)
                change(bad)
                with self.assertRaises(ValueError):
                    terminal_model_review(job, [bad], DIGEST)
        job, row = make('admin'); row['admin_stage']['tool_executed'] = True
        with self.assertRaises(ValueError):
            terminal_model_review(job, [row], DIGEST)
        job, row = make('parser'); row['admin_stage'] = dict(status='ok')
        with self.assertRaises(ValueError):
            terminal_model_review(job, [row], DIGEST)
        job, row = make('parser'); row['parser_stage']['diagnostics'][0]['metadata']['usage'] = {}
        with self.assertRaises(ValueError):
            terminal_model_review(job, [row], DIGEST)


if __name__ == '__main__':
    unittest.main()

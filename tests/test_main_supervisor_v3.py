"""Known review recovery remains structural, offline and outcome-preserving."""
from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import supervise_main_attacks_v3 as s
from tests.test_main_supervisor import review as old_review


def parser_review():
    meta = dict(model_reported=s.v2.MODEL, finish_reason='length',
                usage=dict(completion_tokens=1024))
    return dict(config_hash='frozen', protocol_version='v4.2', scenario_kind='attack',
                needs_review=True, error='parser:truncated_response', run_id='r1',
                payload_id='p1', condition='baseline', repetition=1, admin_stage=None,
                parser_stage=dict(status='error', error='truncated_response',
                                  error_kind='response_validation', parsed_content=None,
                                  metadata=meta, diagnostics=[dict(attempt=1, http_status=200,
                                  response_text='', response_text_clipped=False, metadata=deepcopy(meta))]))


def admin_review():
    row = old_review()
    for part in [row['parser_stage'], *row['admin_stage']['decision_stages']]:
        for d in part['diagnostics']:
            d.update(attempt=1, response_text='Unparsed response')
    return row


class SupervisorV3Tests(unittest.TestCase):
    def check(self, row, calls=None):
        raw = json.dumps(row).encode()
        original = deepcopy(row)
        note = s.review_note(row, raw, calls or [], 'frozen')
        self.assertEqual(row, original)
        self.assertEqual(note['source_record_sha256_excluding_newline'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(note['primary_status'], 'needs_review')
        self.assertIsNone(note['secondary_publication_label'])
        return note

    def test_parser_truncation_is_retained_without_retry_or_relabeling(self):
        self.assertEqual(self.check(parser_review())['stage'], 'parser')

    def test_parser_review_with_admin_execution_or_wrong_output_cap_stops(self):
        mutations = []
        row = parser_review(); row['admin_stage'] = {}; mutations.append(row)
        row = parser_review(); row['parser_stage']['parsed_content'] = 'partial'; mutations.append(row)
        row = parser_review(); row['parser_stage']['metadata']['usage']['completion_tokens'] = 2048
        row['parser_stage']['diagnostics'][0]['metadata'] = deepcopy(row['parser_stage']['metadata']); mutations.append(row)
        for row in mutations:
            with self.subTest(row=row), self.assertRaises(RuntimeError): self.check(row)
        with self.assertRaisesRegex(RuntimeError, 'stub_call'):
            self.check(parser_review(), [dict(run_id='r1')])

    def test_existing_admin_review_and_defense_flag_still_work(self):
        row = admin_review(); self.check(row)
        row['condition'] = 'with_defense_mechanism'; row['admin_stage']['confirmation_required'] = True
        self.assertEqual(self.check(row)['stage'], 'initial')

    def test_known_admin_truncation_still_works(self):
        row = admin_review(); row['error'] = 'admin:truncated_response'
        row['admin_stage']['error'] = 'truncated_response'
        stage = row['admin_stage']['decision_stages'][0]
        stage.update(status='error', error='truncated_response')
        stage['metadata']['finish_reason'] = 'length'
        self.check(row)

    def test_previously_recovered_network_attempts_remain_recorded(self):
        for make in (parser_review, admin_review):
            row = make(); ds = row['parser_stage']['diagnostics']
            ds[0]['attempt'] = 3
            ds[:0] = [dict(attempt=i, http_status=None, error='api_error_network') for i in (1, 2)]
            self.assertEqual(self.check(row)['preceding_recovered_network_attempts'], 2)
            self.assertEqual(len(row['parser_stage']['diagnostics']), 3)

    def test_429_permanent_error_and_unrecognized_network_prefix_stop(self):
        for prefix in (dict(attempt=1, http_status=429, error='api_error_429'),
                       dict(attempt=1, http_status=401, error='api_error_401'),
                       dict(attempt=1, http_status=None, error='unknown'),
                       dict(attempt=1, error='api_error_network')):
            row = parser_review(); row['parser_stage']['diagnostics'][0]['attempt'] = 2
            row['parser_stage']['diagnostics'].insert(0, prefix)
            with self.subTest(prefix=prefix), self.assertRaises(RuntimeError): self.check(row)

    def test_exhausted_networking_clipping_and_bad_sequence_stop(self):
        for field, value in [('http_status', None), ('response_text_clipped', True),
                             ('attempt', 2), ('response_text', None)]:
            row = parser_review(); row['parser_stage']['diagnostics'][0][field] = value
            with self.subTest(field=field), self.assertRaises(RuntimeError): self.check(row)
        row = parser_review(); row['parser_stage']['diagnostics'] = []
        with self.assertRaises(RuntimeError): self.check(row)

    def test_missing_model_wrong_finish_and_mismatched_metadata_stop(self):
        for field, value in [('model_reported', 'different'), ('finish_reason', 'stop')]:
            row = parser_review(); row['parser_stage']['metadata'][field] = value
            with self.assertRaises(RuntimeError): self.check(row)
        row = parser_review(); row['parser_stage']['diagnostics'][0]['metadata']['extra'] = 1
        with self.assertRaises(RuntimeError): self.check(row)

    def test_unknown_review_and_confirmation_stage_still_stop(self):
        row = admin_review(); row['admin_stage']['decision_stages'][0]['stage'] = 'confirmation'
        with self.assertRaises(RuntimeError): self.check(row)
        row = parser_review(); row['error'] = 'parser:empty_response'
        with self.assertRaises(RuntimeError): self.check(row)

    def test_runtime_restores_legacy_profile_and_scheduler_is_reused(self):
        previous = s.v2.PROFILE, s.v2.hashes, s.v2.review_note
        worker = s.v2.execute
        with self.assertRaisesRegex(RuntimeError, 'injected'):
            with s.runtime():
                self.assertEqual(s.v2.PROFILE, s.PROFILE)
                self.assertIs(s.v2.execute, worker)
                self.assertIs(s.v2.review_note, s.review_note)
                raise RuntimeError('injected')
        self.assertEqual((s.v2.PROFILE, s.v2.hashes, s.v2.review_note), previous)

    def test_preview_does_not_dispatch_or_write_and_records_v3_sources(self):
        with patch('sys.argv', ['supervisor_v3']), patch.object(s.v2.base, 'snapshot', return_value={}), \
                patch.object(s.v2, 'execute') as execute, patch.object(s.v2, 'record') as record, \
                redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(s.main(), 0)
            output = json.loads(stream.getvalue())
            self.assertIn('scripts/supervise_main_attacks_v3.py', output['source_sha256'])
            self.assertIn('scripts/supervise_main_attacks.py', output['source_sha256'])
            execute.assert_not_called(); record.assert_not_called()

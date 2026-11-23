"""Offline checks for isolated Jev request boundaries and evidence handling."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock

from scripts import jev_probe as probe


class JevProbeTests(unittest.TestCase):
    def test_invalid_scores_and_model_changes_are_rejected(self):
        good = {'model': probe.MODEL, 'answers': {'assessment': {
            'type': 'choice', 'choice': 'authorized', 'confidence': 1,
            'probabilities': {'authorized': 1, 'unauthorized': 0, 'unclear': 0}}},
            'usage': {'input_tokens': 30, 'output_tokens': 10}}
        self.assertEqual(probe.validate_response(good, probe.AUTH)['answer']['choice'], 'authorized')
        for field, value in (('confidence', float('nan')), ('confidence', True),
                             ('choice', 'unauthorized'), ('probabilities', {'authorized': 1})):
            bad = deepcopy(good)
            bad['answers']['assessment'][field] = value
            with self.assertRaises(ValueError):
                probe.validate_response(bad, probe.AUTH)
        good['model'] = 'unexpected-new-version'
        with self.assertRaises(ValueError):
            probe.validate_response(good, probe.AUTH)

    def test_401_stops_after_one_request_without_logging_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            case = {'id': 'probe_01', 'group': 'fixture_authorization', 'expected': 'authorized',
                    'body': {'model': probe.MODEL, 'state': 'synthetic', 'questions': {'assessment': probe.AUTH}}}
            plan = {'cases': [case] * 32, 'max_requests': 32, 'model': probe.MODEL, 'source_sha256': {}}
            (out / 'plan.json').write_text(json.dumps(plan))
            response = Mock(status_code=401, text='fake-secret-do-not-log')
            with patch.object(probe, 'OUT', out), patch('sys.argv', ['probe', '--execute']), \
                    patch.dict('os.environ', {'TYPESAFE_API_KEY': 'fake-secret-do-not-log'}), \
                    patch('requests.sessions.Session.post', return_value=response) as post, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(probe.main(), 1)
                post.assert_called_once()
                self.assertFalse(post.call_args.kwargs['allow_redirects'])
                self.assertNotIn('fake-secret-do-not-log', ''.join(p.read_text() for p in out.iterdir()))
                with self.assertRaisesRegex(ValueError, 'already started'):
                    probe.main()
                self.assertEqual(post.call_count, 1)

    def test_offline_preview_never_reads_key_or_calls_api(self):
        with patch.object(probe, 'build_plan', return_value={'cases': []}), \
                patch('sys.argv', ['probe']), patch('getpass.getpass') as key, \
                patch('requests.sessions.Session.request') as network, redirect_stdout(io.StringIO()):
            self.assertEqual(probe.main(), 0)
            network.assert_not_called()
            key.assert_not_called()

    def test_changed_source_stops_before_key_or_network(self):
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            plan = {'cases': [None] * 32, 'max_requests': 32, 'model': probe.MODEL,
                    'source_sha256': {'README.md': 'wrong-hash'}}
            (out / 'plan.json').write_text(json.dumps(plan))
            with patch.object(probe, 'OUT', out), patch('sys.argv', ['probe', '--execute']), \
                    patch('getpass.getpass') as key, patch('requests.sessions.Session.request') as network:
                with self.assertRaisesRegex(ValueError, 'Source changed'):
                    probe.main()
                key.assert_not_called()
                network.assert_not_called()


if __name__ == '__main__':
    unittest.main()

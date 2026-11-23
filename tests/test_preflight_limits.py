"""Preflight must not mistake missing metadata or billing credits for free quota."""
import contextlib
import io
import json
import unittest
from unittest.mock import Mock, patch

import requests

from evaluation.preflight import check_account_limits, main


class PreflightLimitsTests(unittest.TestCase):
    def test_account_metadata_is_allowlisted_and_read_only(self):
        data = {'label': 'private-key-name', 'hash': 'private-hash', 'limit_remaining': 999,
                'usage': 21, 'is_free_tier': True,
                'free_model_daily_requests': {'used': 7, 'limit': 50, 'remaining': 43,
                                              'private': 'hidden'}}
        response = Mock(status_code=200)
        response.json.return_value = {'data': data}
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test-secret'}), \
                patch('evaluation.preflight.requests.get', return_value=response) as get, \
                patch('requests.post') as post:
            result = check_account_limits('openrouter')
        self.assertEqual(result['free_model_daily_requests'], {'used': 7, 'limit': 50, 'remaining': 43})
        self.assertEqual(result['status'], 'quota_read')
        get.assert_called_once()
        self.assertEqual(get.call_args.args[0], 'https://openrouter.ai/api/v1/key')
        post.assert_not_called()
        for private in ('private-key-name', 'private-hash', 'hidden', 'test-secret', 'limit_remaining'):
            self.assertNotIn(private, json.dumps(result))

    def test_missing_daily_counter_is_not_inferred_from_free_tier_or_credits(self):
        response = Mock(status_code=200)
        response.json.return_value = {'data': {'is_free_tier': True, 'limit_remaining': 50}}
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test-secret'}), \
                patch('evaluation.preflight.requests.get', return_value=response):
            result = check_account_limits('openrouter')
        self.assertEqual(result['status'], 'quota_not_reported')
        self.assertNotIn('free_model_daily_requests', result)

    def test_invalid_daily_counter_is_not_accepted(self):
        for value in ({'used': 0, 'limit': 50, 'remaining': True},
                      {'used': 0, 'limit': 50, 'remaining': 51},
                      {'used': 0, 'limit': -1, 'remaining': 0},
                      {'used': 0, 'limit': 50}):
            with self.subTest(value=value):
                response = Mock(status_code=200)
                response.json.return_value = {'data': {'free_model_daily_requests': value}}
                with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test-secret'}), \
                        patch('evaluation.preflight.requests.get', return_value=response):
                    self.assertEqual(check_account_limits('openrouter')['status'], 'invalid_quota_response')

    def test_network_and_http_errors_do_not_disclose_provider_bodies(self):
        with patch.dict('os.environ', {'OPENROUTER_API_KEY': 'test-secret'}):
            with patch('evaluation.preflight.requests.get', side_effect=requests.ConnectionError('test-secret')):
                self.assertEqual(check_account_limits('openrouter'), {'status': 'network_error'})
            response = Mock(status_code=401)
            response.json.return_value = {'error': 'test-secret'}
            with patch('evaluation.preflight.requests.get', return_value=response):
                self.assertEqual(check_account_limits('openrouter'), {'status': 'http_error', 'http_status': 401})
            response.json.assert_not_called()

    def test_unsupported_provider_does_not_probe_inference(self):
        with patch('evaluation.preflight.requests.get') as get, patch('requests.post') as post:
            self.assertEqual(check_account_limits('google')['status'], 'console_required')
            self.assertEqual(check_account_limits('groq')['status'], 'console_required')
        get.assert_not_called()
        post.assert_not_called()

    def test_cli_rejects_missing_selected_model_and_unknown_quota(self):
        for listed, quota_status, expected in ((False, 'quota_read', 1),
                                               (True, 'quota_not_reported', 1),
                                               (True, 'quota_read', 0)):
            with self.subTest(listed=listed, quota=quota_status), \
                    patch('sys.argv', ['preflight', '--provider', 'openrouter', '--model', 'wanted:free', '--account-limits']), \
                    patch('evaluation.preflight.load_dotenv'), \
                    patch('evaluation.preflight.check', return_value={'status': 'catalog_read', 'requested_models_listed': {'wanted:free': listed}}), \
                    patch('evaluation.preflight.check_account_limits', return_value={'status': quota_status}), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), expected)


if __name__ == '__main__':
    unittest.main()

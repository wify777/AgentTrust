"""Main release may carry the typed-review policy field; unknown policies stay rejected."""
import unittest
from unittest import mock

from evaluation import main_document_run as m


class MainReleaseFieldTests(unittest.TestCase):
    def _release(self, **extra):
        base = dict(schema_version=3, scope='main_document', decision='GO', runtime_config_hash='x',
                    analysis_plan_sha256='y', bundle_sha256='z', valid_until='2030-01-01T00:00:00+00:00',
                    reviews={}, limits={}, cost={})
        base.update(extra)
        return base

    def _call(self, release):
        prepared = {'analysis_plan_sha256': 'y'}
        with mock.patch.object(m, 'bind_preparation', return_value=({'repetitions': 1, 'payloads': []}, [], 'x')):
            return m.validate_document_release(prepared, release, None, pilot=False)

    def test_policy_field_is_not_rejected_as_unknown_field(self):
        with self.assertRaises(ValueError) as ctx:
            self._call(self._release(review_policy='terminal_typed_model_review_v1'))
        self.assertNotIn('Fresh explicit main_document GO release required', str(ctx.exception))

    def test_unknown_policy_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Unknown review policy'):
            self._call(self._release(review_policy='anything_else'))

    def test_unexpected_extra_field_still_rejected(self):
        with self.assertRaisesRegex(ValueError, 'Fresh explicit main_document GO release required'):
            self._call(self._release(surprise=1))


if __name__ == '__main__':
    unittest.main()

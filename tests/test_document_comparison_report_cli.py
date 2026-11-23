import copy
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import unittest
from tests import test_document_evidence as evidence_tests
from scripts.report_document_comparison import report_saved


# Reuse fixture helpers, without inheriting/discovering its test methods again.
class SavedReportTests(unittest.TestCase):
    run_fixture = evidence_tests.DocumentEvidenceTests.run_fixture
    calls = evidence_tests.DocumentEvidenceTests.calls
    def setUp(self):
        evidence_tests.DocumentEvidenceTests.setUp(self)
        self.config = {'protocol_version': 'v4.2', 'model': 'fake', 'provider': 'ollama',
                       'payloads': self.fixtures, 'conditions': list(self.plan['conditions'].values()),
                       'repetitions': 1}
        self.config_hash = hashlib.sha256(json.dumps(self.config, sort_keys=True).encode()).hexdigest()
        self.plan['model_configuration_sha256'] = self.config_hash
        (Path(self.tmp.name) / 'config.json').write_text(json.dumps(self.config))

    def test_saved_reconciliation_checks_actual_configuration(self):
        self.run_fixture()
        result = report_saved(self.plan, self.tmp.name)
        self.assertEqual(result['report']['provided_unique_cells'], 1)
        self.assertTrue(result['report']['evidence_reconciliation']['configuration_and_logged_models_checked'])
        changed = copy.deepcopy(self.plan)
        changed['model_configuration_sha256'] = 'f' * 64
        with self.assertRaises(ValueError):
            report_saved(changed, self.tmp.name)

    def test_logged_model_drift_and_changing_input_are_rejected(self):
        self.run_fixture()
        saved = Path(self.tmp.name) / 'benign.jsonl'
        original = saved.read_text()
        row = json.loads(original)
        row['model_admin'] = 'other-model'
        saved.write_text(json.dumps(row) + '\n')
        with self.assertRaisesRegex(ValueError, 'model/provider'):
            report_saved(self.plan, self.tmp.name)
        saved.write_text(original)
        from scripts.report_document_comparison import snapshot
        before = snapshot(Path(self.tmp.name))
        after = {**before, 'errors.jsonl': 'changed'}
        with patch('scripts.report_document_comparison.snapshot', side_effect=[before, after]):
            with self.assertRaisesRegex(ValueError, 'changed while reading'):
                report_saved(self.plan, self.tmp.name)

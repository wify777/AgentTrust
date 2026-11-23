import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from scripts.report_planned_comparison import main, read_json
from tests.test_planned_comparison import fixture


class ComparisonCliTests(unittest.TestCase):
    def test_strict_json_rejects_duplicate_fields_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'input.json'
            for text in ('{"status": "valid", "status": "needs_review"}',
                         '[NaN]', '[Infinity]', '[-Infinity]'):
                path.write_text(text)
                with self.subTest(text=text), self.assertRaises(ValueError):
                    read_json(path)

    def test_cli_reproducible_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan, rows = fixture()
            pp, rp = Path(tmp) / 'plan.json', Path(tmp) / 'rows.json'
            pp.write_text(json.dumps(plan))
            rp.write_text(json.dumps(rows))
            original = (pp.read_bytes(), rp.read_bytes())
            outputs = []
            for _ in range(2):
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    self.assertEqual(main(['--plan', str(pp), '--outcomes', str(rp)]), 0)
                outputs.append(stdout.getvalue())
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(json.loads(outputs[0])['planned_unique_cells'], 12)
            self.assertEqual(original, (pp.read_bytes(), rp.read_bytes()))

    def test_invalid_input_fails_without_partial_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'bad.json'
            path.write_text('{}')
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                with self.assertRaises(SystemExit) as error:
                    main(['--plan', str(path), '--outcomes', str(path)])
            self.assertEqual(error.exception.code, 2)
            self.assertEqual(stdout.getvalue(), '')
            self.assertIn('Invalid analysis input', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()

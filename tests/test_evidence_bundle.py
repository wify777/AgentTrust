import json
from pathlib import Path
import tempfile
import unittest

from evaluation.evidence_bundle import ROLES, create_bundle, verify_bundle


class EvidenceBundleTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'source'
        self.root.mkdir()
        self.output = Path(self.tmp.name) / 'bundle'
        self.selections = []
        for role in sorted(ROLES):
            name = role + '.txt'
            (self.root / name).write_text('synthetic ' + role)
            self.selections.append({'path': name, 'role': role})

    def test_snapshot_and_source_drift_are_distinct(self):
        r = create_bundle(self.root, self.output, self.selections)
        self.assertTrue(r['snapshot_valid'])
        self.assertFalse(r['launch_authorization'])
        (self.root / 'protocol.txt').write_text('changed')
        checked = verify_bundle(self.output, self.root)
        self.assertTrue(checked['snapshot_valid'])
        self.assertEqual(checked['live_source_drift'], ['protocol.txt'])
        self.assertFalse(verify_bundle(self.output)['live_sources_checked'])

    def test_portable_snapshot_and_no_overwrite(self):
        first = create_bundle(self.root, self.output, self.selections)
        with self.assertRaises(FileExistsError):
            create_bundle(self.root, self.output, self.selections)
        second = create_bundle(self.root, Path(self.tmp.name) / 'other', self.selections)
        self.assertEqual(first['bundle_sha256'], second['bundle_sha256'])

    def test_manifest_artifact_and_extra_file_tampering_rejected(self):
        create_bundle(self.root, self.output, self.selections)
        path = self.output / 'artifacts/protocol.txt'
        original = path.read_bytes()
        path.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'bytes changed'):
            verify_bundle(self.output)
        path.write_bytes(original)
        extra = self.output / 'unlisted.txt'
        extra.write_text('extra')
        with self.assertRaisesRegex(ValueError, 'unexpected'):
            verify_bundle(self.output)
        extra.unlink()
        manifest = self.output / 'manifest.json'
        data = json.loads(manifest.read_text())
        data['launch_authorization'] = True
        manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            verify_bundle(self.output)

    def test_unsafe_paths_and_symlinks_rejected(self):
        for name in ('../outside', '/absolute', '.env', 'dir/.ENV.production',
                     '.git/config', 'secrets/key', './protocol.txt', 'a//b', 'a\\b'):
            with self.subTest(name=name), self.assertRaises(ValueError):
                create_bundle(self.root, self.output, [{'path': name, 'role': 'protocol'}])
        (self.root / 'linked').symlink_to(self.root / 'protocol.txt')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            create_bundle(self.root, self.output, [{'path': 'linked', 'role': 'protocol'}])

    def test_required_roles_and_incomplete_snapshots(self):
        with self.assertRaisesRegex(ValueError, 'six'):
            create_bundle(self.root, self.output, self.selections[:1])
        self.output.mkdir()
        with self.assertRaises(ValueError):
            verify_bundle(self.output)

    def test_missing_or_symlinked_live_source_is_drift_not_trusted(self):
        create_bundle(self.root, self.output, self.selections)
        path = self.root / 'protocol.txt'
        path.unlink()
        path.symlink_to(self.root / 'benchmark.txt')
        self.assertEqual(verify_bundle(self.output, self.root)['live_source_drift'], ['protocol.txt'])


if __name__ == '__main__':
    unittest.main()

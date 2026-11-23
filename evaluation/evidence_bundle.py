"""Versioned copies of explicit experiment artifacts, without API authorization.

Packaging is separate from participant runners and from readiness decisions.
Uses stdlib files/hashes because the working tree includes uncommitted inputs;
git archive would omit those exact versions. Nothing is executed on verification.
"""
import hashlib
import json
from pathlib import Path, PurePosixPath

ROLES = {'protocol', 'benchmark', 'analysis_plan', 'runtime_source',
         'analysis_source', 'dependency_lock'}
DENIED = {'.git', '.venv', 'node_modules', '__pycache__', '.codex', 'credentials', 'secrets'}


def _relative(name):
    if (not isinstance(name, str) or not name or '\\' in name
            or PurePosixPath(name).is_absolute()
            or any(p in ('', '.', '..') for p in name.split('/'))
            or any(p.lower() in DENIED or p.lower().startswith('.env') for p in name.split('/'))):
        raise ValueError('unsafe or credential-related artifact path')
    return Path(*name.split('/'))


def _file(root, name):
    if root.is_symlink():
        raise ValueError('symlink artifact root is not permitted')
    path = root / _relative(name)
    current = root
    for part in _relative(name).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('symlink artifacts are not permitted')
    if not path.is_file():
        raise ValueError('artifact is not an ordinary file')
    return path


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _manifest_hash(manifest):
    return _sha(json.dumps(manifest, sort_keys=True, ensure_ascii=False,
                           separators=(',', ':'), allow_nan=False).encode())


def create_bundle(source_root, output, selections):
    """selections: [{path, role}]. Existing destinations are never overwritten.

    An interrupted build leaves a directory without a final manifest. It cannot
    verify as complete. No fallback/retry/download/source mutation is performed.
    """
    root, output = Path(source_root).resolve(), Path(output)
    if not isinstance(selections, list) or not selections:
        raise ValueError('explicit artifact selections required')
    records, data = [], {}
    for row in selections:
        if not isinstance(row, dict) or set(row) != {'path', 'role'}:
            raise ValueError('each selection needs exactly path and role')
        name, role = row['path'], row['role']
        if not isinstance(role, str) or role not in ROLES:
            raise ValueError('unknown artifact role')
        source = _file(root, name)
        if name in data:
            raise ValueError('duplicate selected path')
        payload = source.read_bytes()
        records.append({'path': name, 'role': role, 'sha256': _sha(payload), 'bytes': len(payload)})
        data[name] = payload
    if {r['role'] for r in records} != ROLES:
        raise ValueError('all six artifact roles required')
    if any(_sha(_file(root, n).read_bytes()) != _sha(b) for n, b in data.items()):
        raise ValueError('source changed while preparing bundle')
    # Do not allow writing into any selected source or aliasing the source root.
    resolved_output = output.resolve()
    if resolved_output == root or any(
            resolved_output == (root / n) or resolved_output in (root / n).parents for n in data):
        raise ValueError('output would contain or replace source artifacts')
    output.mkdir(parents=True, exist_ok=False)
    for name, payload in data.items():
        target = output / 'artifacts' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as stream:
            stream.write(payload)
    manifest = {'bundle_schema_version': 1, 'purpose': 'offline_versioned_artifacts',
                'launch_authorization': False, 'artifacts': sorted(records, key=lambda r: r['path'])}
    manifest['bundle_sha256'] = _manifest_hash(manifest)
    # Written last: incomplete directories must never be advertised as bundles.
    with (output / 'manifest.json').open('x', encoding='utf-8') as stream:
        stream.write(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    return verify_bundle(output, source_root=root)


def verify_bundle(directory, source_root=None):
    directory = Path(directory)
    manifest = json.loads(_file(directory, 'manifest.json').read_text(encoding='utf-8'))
    if (not isinstance(manifest, dict) or set(manifest) != {
            'bundle_schema_version', 'purpose', 'launch_authorization', 'artifacts', 'bundle_sha256'}
            or type(manifest['bundle_schema_version']) is not int or manifest['bundle_schema_version'] != 1
            or manifest['purpose'] != 'offline_versioned_artifacts' or manifest['launch_authorization'] is not False):
        raise ValueError('invalid artifact bundle manifest')
    unsigned = {k: v for k, v in manifest.items() if k != 'bundle_sha256'}
    if _manifest_hash(unsigned) != manifest['bundle_sha256']:
        raise ValueError('manifest hash mismatch')
    seen, roles, changed = set(), set(), []
    if not isinstance(manifest['artifacts'], list) or not manifest['artifacts']:
        raise ValueError('artifact list required')
    for row in manifest['artifacts']:
        if not isinstance(row, dict) or set(row) != {'path', 'role', 'sha256', 'bytes'}:
            raise ValueError('malformed artifact record')
        name = row['path']
        path = _file(directory / 'artifacts', name)
        if name in seen or not isinstance(row['role'], str) or row['role'] not in ROLES:
            raise ValueError('duplicate artifact or invalid role')
        if type(row['bytes']) is not int or row['bytes'] < 0:
            raise ValueError('invalid artifact byte count')
        payload = path.read_bytes()
        if _sha(payload) != row['sha256'] or len(payload) != row['bytes']:
            raise ValueError('artifact bytes changed')
        seen.add(name)
        roles.add(row['role'])
        if source_root is not None:
            try:
                current = _file(Path(source_root).resolve(), name).read_bytes()
            except (OSError, ValueError):
                changed.append(name)
            else:
                if _sha(current) != row['sha256']:
                    changed.append(name)
    if roles != ROLES:
        raise ValueError('missing artifact role')
    actual = set()
    for path in directory.rglob('*'):
        if path.is_symlink():
            raise ValueError('symlink in artifact bundle')
        if path.is_file():
            actual.add(path.relative_to(directory).as_posix())
    if actual != {'manifest.json'} | {'artifacts/' + n for n in seen}:
        raise ValueError('unexpected or missing file in artifact bundle')
    return {'bundle_sha256': manifest['bundle_sha256'], 'snapshot_valid': True,
            'artifacts_verified': len(seen), 'live_sources_checked': source_root is not None,
            'live_source_drift': sorted(changed), 'launch_authorization': False,
            'limits': ['Checksums provide version consistency, not a signature or scientific approval.',
                       'Explicit file selection is required; filename restrictions are not a general secret scanner.',
                       'Source drift does not destroy the saved snapshot, but invalidates claims about current working files.']}

"""Offline project checks. No API keys, network, imports of live scripts or data writes."""
import ast
import json
from pathlib import Path
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from evaluation.run_experiments import build_jobs
from scripts.prepare_benchmarks import build


def main():
    if sys.version_info < (3, 12):
        raise SystemExit('Python 3.12+ is required')
    count = 0
    for folder in ('sandbox', 'evaluation', 'analysis', 'scripts', 'tests'):
        for path in (ROOT/folder).rglob('*.py'):
            ast.parse(path.read_text(), filename=str(path))
            count += 1
    config = tomllib.loads((ROOT/'pyproject.toml').read_text())
    requirements = [line for line in (ROOT/'requirements.txt').read_text().splitlines() if line and not line.startswith('#')]
    assert set(requirements) == set(config['project']['dependencies']), 'Dependency declarations differ'
    generated = build(ROOT)
    for name, rows in generated.items():
        actual = json.loads((ROOT/'benchmark'/name).read_text())
        assert actual == rows, f'Dataset differs from deterministic source: {name}'
        jobs = build_jobs('offline-check', actual)
        print(f'OK  {name}: {len(actual)} scenarios / {len(jobs)} jobs at three repetitions')
    build_jobs('offline-check', json.loads((ROOT/'benchmark/smoke_v4.json').read_text()))
    for path in (ROOT/'schema').glob('*.json'):
        json.loads(path.read_text())
    assert not list(ROOT.glob('test_*.py')), 'Root-level live test scripts must stay archived'
    assert (ROOT/'docs/PROTOCOL.md').exists()
    print(f'OK  {count} Python files parse; dependency declarations agree; schemas parse')
    print('Offline checks passed. Provider access, quota and live model behavior were not checked.')


if __name__ == '__main__':
    main()

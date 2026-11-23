"""Separate balanced-v2 technical pilot; offline preview by default.

Reuses the main launcher's complete AI evidence validation, native queue,
locks and resource guards. A pilot release can never admit the 768-cell main.
No historical human review is consumed or replaced.
"""
import argparse
import json
from pathlib import Path

from evaluation.document_runtime import bind_preparation
from evaluation.main_document_run import validate_document_release, execute_document_batch
from scripts.report_planned_comparison import read_json


def validate_release(prepared, release, bundle, *, now=None):
    return validate_document_release(prepared, release, bundle, now=now, pilot=True)


def execute_batch(prepared, release, bundle, *, limit=3):
    return execute_document_batch(prepared, release, bundle, limit=limit,
                                  validator=validate_release, session_scope='balanced_v2_pilot')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preparation', type=Path, required=True)
    parser.add_argument('--release', type=Path)
    parser.add_argument('--bundle', type=Path)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--limit', type=int, default=3)
    args = parser.parse_args(argv)
    try:
        prepared = read_json(args.preparation)
        _, jobs, digest = bind_preparation(prepared)
        if prepared.get('pilot_scope') != 'balanced_v2_separate_technical_pilot' or len(jobs) != 32:
            raise ValueError('Explicit 32-cell balanced-v2 pilot preparation required')
        if not args.execute:
            print(json.dumps(dict(scope='balanced_v2_pilot offline preview', planned=len(jobs),
                                  runtime_config_hash=digest, launch_authorization=False)))
            return 0
        if not args.release or not args.bundle:
            raise ValueError('Exact pilot release and bundle required')
        return execute_batch(prepared, read_json(args.release), args.bundle, limit=args.limit)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        parser.exit(2, f'Balanced pilot refused ({type(exc).__name__}); inspect local evidence.\n')


if __name__ == '__main__':
    raise SystemExit(main())

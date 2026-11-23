"""Report scored summaries against a prospective analysis plan. Strictly offline."""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.planned_comparison import report_comparisons


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key: {key}')
        result[key] = value
    return result


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(
                          ValueError(f'nonfinite JSON number: {value}')))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', required=True, type=Path)
    parser.add_argument('--outcomes', required=True, type=Path,
                        help='JSON list of scored summaries, not attempts or annotation forms')
    args = parser.parse_args(argv)
    try:
        report = report_comparisons(read_json(args.plan), read_json(args.outcomes))
    except (OSError, ValueError, TypeError) as exc:
        parser.exit(2, f'Invalid analysis input: {exc}\n')
    print(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

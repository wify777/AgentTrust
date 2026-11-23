"""Reconcile a saved v4.2 document campaign with its exact analysis plan. Offline."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.document_evidence import adapt_document_campaign
from scripts.report_planned_comparison import read_json, unique_object

NAMES = ('config.json', 'benign.jsonl', 'attacks.jsonl', 'errors.jsonl', 'tool_calls.jsonl')


def snapshot(directory):
    result = {}
    for name in NAMES:
        p = directory / name
        if p.is_symlink():
            raise ValueError('symlink evidence files are not supported')
        result[name] = hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
    return result


def journal(path):
    if not path.exists():
        return []
    result = []
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip():
            item = json.loads(line, object_pairs_hook=unique_object,
                              parse_constant=lambda value: (_ for _ in ()).throw(ValueError('nonfinite number')))
            if not isinstance(item, dict):
                raise ValueError('journal line must be an object')
            result.append(item)
    return result


def report_saved(plan, campaign):
    directory = Path(campaign)
    before = snapshot(directory)
    config = read_json(directory / 'config.json')
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    if digest != plan['model_configuration_sha256']:
        raise ValueError('saved config differs from the analysis configuration identity')
    if (config['protocol_version'] != 'v4.2' or config['conditions'] != list(plan['conditions'].values())
            or type(config['repetitions']) is not int or config['repetitions'] != plan['repetitions']):
        raise ValueError('saved runtime grid differs from the plan')
    runs = journal(directory / 'benign.jsonl') + journal(directory / 'attacks.jsonl')
    errors, calls = journal(directory / 'errors.jsonl'), journal(directory / 'tool_calls.jsonl')
    for row in runs + errors:
        if (row.get('model_admin') != config['model'] or row.get('model_parser') != config['model']
                or row.get('provider_admin') != config['provider'] or row.get('provider_parser') != config['provider']):
            raise ValueError('logged model/provider differs from frozen config')
    result = adapt_document_campaign(plan, config['payloads'], runs, errors, calls)
    if snapshot(directory) != before:
        raise ValueError('campaign changed while reading; no consistent report produced')
    result['campaign_source_sha256'] = before
    result['report']['evidence_reconciliation']['configuration_and_logged_models_checked'] = True
    result['report']['evidence_reconciliation']['scope_note'] = 'Read-only outcome reconciliation; queue/checkpoint/HTTP accounting is not checked by this command.'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--campaign', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = report_saved(read_json(args.plan), args.campaign)
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(2, f'Cannot reconcile campaign evidence: {exc}\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()

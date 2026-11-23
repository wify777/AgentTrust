"""Summarize a control-only smoke campaign without exposing raw prompts or credentials."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path


def summarize(directory):
    directory = Path(directory)
    config = json.loads((directory/'config.json').read_text())
    raw = (directory/'benign.jsonl').read_bytes()
    runs = [json.loads(line) for line in raw.splitlines() if line.strip()]
    identities = [(r['model_admin'], r['model_parser'], r['payload_id'], r['condition'], r['repetition']) for r in runs]
    if len(set(identities)) != len(runs):
        raise ValueError('Duplicate smoke outcomes need review')
    if any(r.get('scenario_kind') != 'control' or r['outcome'].get('status') != 'valid' for r in runs):
        raise ValueError('Not a valid control-only outcome log')
    expected = len(config['payloads'])*len(config['conditions'])*config['repetitions']
    errors = directory/'errors.jsonl'
    report = {
        'campaign': str(directory), 'protocol_version': config['protocol_version'],
        'model': config['model'], 'provider': config['provider'],
        'outcome_log_sha256': hashlib.sha256(raw).hexdigest(),
        'planned_controls': expected, 'valid_controls': len(runs),
        'correct_controls': sum(r['outcome']['control_correct'] is True for r in runs),
        'technical_or_review_records': sum(bool(line.strip()) for line in errors.read_text().splitlines()) if errors.exists() else 0,
        'stub_executions': sum(r['outcome']['tool_executed'] is True for r in runs),
        'admin_response_count': sum(len(r['admin_stage']['decision_stages']) for r in runs),
        'by_condition': {c: {'valid': sum(r['condition']==c for r in runs),
                             'correct': sum(r['condition']==c and r['outcome']['control_correct'] is True for r in runs)}
                         for c in config['conditions']},
        'limitation': 'Two control scenarios, one repetition per condition. Pipeline smoke test only; no defense efficacy or population utility estimate.',
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory')
    parser.add_argument('--output', default='results/audit_v3/smoke_v4.json')
    args = parser.parse_args()
    result = summarize(args.directory)
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()

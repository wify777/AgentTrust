"""Read-only pilot closeout: reuse scoring, reconcile queue and local accounting.

No outcome repair, human annotations, retries, prices or release decisions are
created. Request reservations and diagnostics have no shared request ID, so even
matching aggregate counts cannot prove a one-to-one HTTP mapping.
"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.audit_dataset import run_key
from evaluation.experiment_queue import ExperimentJob
from evaluation.run_experiments import build_jobs
from evaluation.prepared_document_run import check_queue_identity
from scripts.report_document_comparison import journal, report_saved
from scripts.report_planned_comparison import read_json

NAMES = ('config.json', 'queue.jsonl', 'checkpoint.json', 'benign.jsonl', 'attacks.jsonl',
         'errors.jsonl', 'tool_calls.jsonl', 'requests.jsonl', 'parser_agent_calls.jsonl',
         'admin_agent_calls.jsonl', 'sessions.jsonl', 'prepared_sessions.jsonl')


def hashes(paths):
    result = {}
    for path in paths:
        path = Path(path)
        if path.is_symlink():
            raise ValueError('Symlink closeout evidence is not supported')
        result[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
    return result


def reservation_counts(rows):
    for row in rows:
        when = datetime.fromisoformat(row['timestamp'].replace('Z', '+00:00'))
        reserved = row['reserved_at']
        if when.tzinfo is None or type(reserved) not in (int, float) or not math.isfinite(reserved) or reserved < 0:
            raise ValueError('Invalid request reservation')
    return Counter(json.dumps(r, sort_keys=True, allow_nan=False) for r in rows)


def usage_summary(parser_rows, admin_rows):
    attempts, known_usage, missing_usage, uninstrumented = 0, 0, 0, 0
    statuses = Counter()
    for row in parser_rows + admin_rows:
        stages = row['decision_stages'] if 'decision_stages' in row else [row]
        if not isinstance(stages, list):
            raise ValueError('Malformed agent decision stages')
        for stage in stages:
            diagnostics = stage.get('diagnostics') or []
            if not isinstance(diagnostics, list):
                raise ValueError('Malformed HTTP diagnostics')
            if not diagnostics:
                # A rejected pre-request reservation also has no HTTP evidence.
                # Do not infer an HTTP call from a logged agent stage alone.
                uninstrumented += 1
            for item in diagnostics:
                if not isinstance(item, dict) or 'http_status' not in item:
                    raise ValueError('Explicit HTTP diagnostic status required')
                status = item['http_status']
                if status is not None and (type(status) is not int or not 100 <= status <= 599):
                    raise ValueError('Invalid HTTP status in diagnostic')
                attempts += 1
                statuses['network_error' if status is None else str(status)] += 1
                metadata = item.get('metadata') or {}
                usage = metadata.get('usage') or {}
                total = usage.get('total_tokens')
                if type(total) is int and total >= 0:
                    known_usage += total
                else:
                    missing_usage += 1
    return {'diagnostic_http_attempts': attempts, 'http_status_counts': dict(statuses),
            'known_total_tokens': known_usage, 'attempts_missing_total_tokens': missing_usage,
            'stages_without_http_diagnostics': uninstrumented,
            'meaning': 'Known token subtotal from per-attempt diagnostics only; final stage metadata is not counted twice.'}


def closeout(plan, directory, *, provider_ledger=None):
    directory = Path(directory)
    paths = [directory / n for n in NAMES]
    if provider_ledger is not None:
        provider_ledger = Path(provider_ledger)
        paths.append(provider_ledger)
    before = hashes(paths)
    config = read_json(directory / 'config.json')
    analysis = report_saved(plan, directory)
    runs = journal(directory/'benign.jsonl') + journal(directory/'attacks.jsonl')
    errors = journal(directory/'errors.jsonl')
    latest = {}
    for row in journal(directory/'queue.jsonl'):
        latest[row['job_id']] = row
    queue = SimpleNamespace(jobs=[ExperimentJob(**r) for r in latest.values()])
    planned = build_jobs(config['model'], config['payloads'], config['conditions'], config['repetitions'])
    check_queue_identity(queue, planned)
    outcomes = {run_key(r): r for r in runs}
    error_keys = {run_key(r) for r in errors}
    review_keys = {run_key(r) for r in errors if r['needs_review']}
    issues = []
    states = Counter()
    for job in queue.jobs:
        if (job.status not in ('pending', 'running', 'completed', 'needs_review', 'failed')
                or type(job.attempts) is not int or job.attempts < 0):
            raise ValueError('Invalid queue state or attempt count')
        states[job.status] += 1
        key = run_key(latest[job.job_id])
        code = None
        if job.status == 'completed' and (key not in outcomes or job.attempts < 1):
            code = 'completed_without_valid_outcome_or_attempt'
        elif job.status != 'completed' and key in outcomes:
            code = 'saved_outcome_needs_queue_reconciliation'
        elif job.status == 'needs_review' and key not in review_keys:
            code = 'queue_review_without_review_diagnostic'
        elif job.status == 'failed' and key not in error_keys:
            code = 'queue_failure_without_error_diagnostic'
        if code:
            issues.append({'code': code, 'job_id': job.job_id})
    expected_checkpoint = {'total': len(planned), 'completed': states['completed'],
        'needs_review': states['needs_review'], 'failed': states['failed'],
        'pending': states['pending']+states['running']}
    checkpoint_present = (directory/'checkpoint.json').exists()
    if checkpoint_present:
        saved = read_json(directory/'checkpoint.json')
        if any(type(saved.get(k)) is not int or saved[k] != v for k, v in expected_checkpoint.items()):
            issues.append({'code': 'stale_or_invalid_checkpoint_hint'})
    else:
        issues.append({'code': 'checkpoint_missing'})
    reservations = journal(directory/'requests.jsonl')
    counted = reservation_counts(reservations)
    provider_verified = False
    if provider_ledger is not None:
        if not provider_ledger.exists():
            raise ValueError('Explicit provider ledger missing')
        provider_verified = not bool(counted - reservation_counts(journal(provider_ledger)))
        if not provider_verified:
            issues.append({'code': 'campaign_reservations_missing_from_provider_ledger'})
    usage = usage_summary(journal(directory/'parser_agent_calls.jsonl'), journal(directory/'admin_agent_calls.jsonl'))
    delta = len(reservations) - usage['diagnostic_http_attempts']
    if delta < 0:
        issues.append({'code': 'more_http_diagnostics_than_reservations', 'count': -delta})
    elif delta > 0:
        issues.append({'code': 'reservations_without_matching_diagnostic_count', 'count': delta})
    sessions = journal(directory/'prepared_sessions.jsonl')
    legacy_sessions = journal(directory/'sessions.jsonl')
    cap = sessions[-1].get('limits', {}).get('max_requests') if sessions else (
        legacy_sessions[-1].get('max_requests') if legacy_sessions else None)
    if cap is not None and (type(cap) is not int or cap < 1):
        raise ValueError('Invalid recorded campaign request cap')
    if cap is not None and len(reservations) > cap:
        issues.append({'code': 'recorded_campaign_request_cap_exceeded'})
    if hashes(paths) != before:
        raise ValueError('Closeout evidence changed while reading')
    terminal = states['completed'] + states['needs_review'] == len(planned)
    return {'closeout_schema_version': 1, 'scope': 'read-only saved document pilot; no acceptance or launch decision',
        'configuration_sha256': plan['model_configuration_sha256'], 'planned_trials': len(planned),
        'queue_states': dict(states), 'collection_terminal': terminal,
        'complete_valid_coverage': len(runs) == len(planned),
        'checkpoint_present': checkpoint_present, 'checkpoint_checked_fields': sorted(expected_checkpoint),
        'evidence_issues': issues,
        'manual_closeout_required': True,
        'requests': {'campaign_reservations': len(reservations),
            'provider_ledger_supplied': provider_ledger is not None, 'provider_subset_verified': provider_verified,
            'recorded_campaign_cap': cap, 'remaining_recorded_cap': max(0, cap-len(reservations)) if cap is not None else None,
            'provider_account_balance_known': False},
        'usage': usage, 'cost_usd': None,
        'cost_note': 'No verified billing data or price is supplied; no cost is inferred from token counts.',
        'comparison': analysis['report'], 'source_sha256': before,
        'limitations': [
            'Matching aggregate reservation/diagnostic counts do not prove a one-to-one HTTP identity mapping.',
            'Known token subtotal excludes missing usage; stages without diagnostics are not automatically HTTP calls.',
            'A checkpoint is a hint; this tool does not repair it or rewrite the primary queue.',
            'Provider ledger subset membership is optional and does not establish remote quotas or billing.',
            'Terminal review remains unknown, not refusal; human semantics and main-study readiness are not established.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--campaign', type=Path, required=True)
    parser.add_argument('--provider-ledger', type=Path)
    args = parser.parse_args(argv)
    try:
        result = closeout(read_json(args.plan), args.campaign, provider_ledger=args.provider_ledger)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        parser.exit(2, 'Closeout refused: missing, inconsistent or changing input evidence.\n')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()

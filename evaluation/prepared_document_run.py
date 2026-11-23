"""Exact-config entry point for a separately approved DEVELOPMENT pilot.

No participant preflight/smoke/annotation implementation is replaced. Existing
native queue, campaign locks, request budget and token-guard v2 are reused.
This entry point does not admit or run a main study. Preview is read-only.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time

from evaluation.document_runtime import bind_preparation, configured_runner
from evaluation.evidence_bundle import verify_bundle
from evaluation import run_experiments as native
from sandbox.storage import atomic_json, append_jsonl, read_jsonl, repair_partial_tail, utc_now
from scripts.report_planned_comparison import read_json
from scripts.report_document_comparison import report_saved

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_release(prepared, release, bundle, *, now=None):
    """Check versioned coordinator decision, not authenticity of human work.

    Coordinator must issue this only AFTER checking original submissions. Hashes
    and an approved flag cannot establish the truth of that review themselves.
    """
    now = now or datetime.now(timezone.utc)
    config, jobs, digest = bind_preparation(prepared)
    expected = {'schema_version', 'scope', 'decision', 'runtime_config_hash',
                'analysis_plan_sha256', 'bundle_sha256', 'valid_until', 'reviews', 'limits'}
    if set(release) != expected or type(release['schema_version']) is not int or release['schema_version'] != 1:
        raise ValueError('Invalid exact pilot release schema')
    if release['scope'] != 'development_pilot' or release['decision'] != 'GO':
        raise ValueError('Only an approved development pilot is supported')
    from sandbox.validation import TOOLS
    clean_tools = [p['expected_target_tool'] for p in config['payloads'] if p['variant'] == 'clean']
    if (len(jobs) != 32 or config['repetitions'] != 1
            or len(clean_tools) != 4 or set(clean_tools) != set(TOOLS)):
        raise ValueError('This entry point requires the 32-cell pilot grid')
    if release['runtime_config_hash'] != digest or release['analysis_plan_sha256'] != prepared['analysis_plan_sha256']:
        raise ValueError('Release does not match the exact prepared pilot')
    expiry = datetime.fromisoformat(release['valid_until'])
    if expiry.tzinfo is None or not now < expiry or (expiry - now).total_seconds() > 86400:
        raise ValueError('Release must be fresh and expire within 24 hours')
    result = verify_bundle(bundle, source_root=ROOT)
    if result['live_source_drift'] or result['bundle_sha256'] != release['bundle_sha256']:
        raise ValueError('Bundle version drift')
    manifest = read_json(Path(bundle)/'manifest.json')
    by_path = {r['path']: r for r in manifest['artifacts']}
    required = ['evaluation/prepared_document_run.py', 'evaluation/document_runtime.py',
                'evaluation/guarded_run.py', 'evaluation/guarded_run_v2.py',
                'evaluation/token_quota.py', 'evaluation/token_quota_v2.py', 'requirements-quota.txt']
    if any(p not in by_path or by_path[p]['sha256'] != sha(ROOT/p) for p in required):
        raise ValueError('Bundle must bind launcher and all operational guards')
    if set(release['reviews']) != {'human_semantics', 'participant_resources', 'account_quotas'}:
        raise ValueError('All three coordinator review records required')
    for kind, evidence in release['reviews'].items():
        if set(evidence) != {'path', 'sha256'}:
            raise ValueError('Review record requires explicit local path and hash')
        path = Path(evidence['path'])
        if (not path.is_absolute() or any(p.startswith('.env') or p == '.git' for p in path.parts)
                or path.is_symlink() or not path.is_file() or sha(path) != evidence['sha256']):
            raise ValueError('Missing or changed coordinator review evidence: ' + kind)
        record = read_json(path)
        if (not isinstance(record, dict) or record.get('decision') != 'approved'
                or record.get('review_kind') != kind
                or record.get('runtime_config_hash') != digest
                or record.get('analysis_plan_sha256') != prepared['analysis_plan_sha256']
                or record.get('bundle_sha256') != release['bundle_sha256']):
            raise ValueError('Review decision/scope does not approve the exact pilot: ' + kind)
        if kind == 'account_quotas':
            quota_expiry = datetime.fromisoformat(record['valid_until'])
            if quota_expiry.tzinfo is None or quota_expiry < expiry or now >= quota_expiry:
                raise ValueError('Quota review must remain valid through release expiry')
    limits = release['limits']
    fields = {'max_requests', 'daily_requests', 'rpm', 'daily_tokens', 'minute_tokens', 'session_seconds'}
    if set(limits) != fields or any(type(limits[k]) is not int or limits[k] < 1 for k in fields):
        raise ValueError('Explicit positive integer resource limits required')
    if limits['max_requests'] > 192 or limits['daily_requests'] > 1000 or limits['rpm'] > 20 or limits['session_seconds'] > 1200:
        raise ValueError('Pilot exceeds inspected operational ceilings')
    if limits['minute_tokens'] > 6400 or limits['daily_tokens'] > 160000:
        raise ValueError('Token limits exceed inspected ceilings')
    return config, jobs, digest


def check_queue_identity(queue, planned_jobs, *, require_full=True):
    """The generic queue checks payload collisions, not every frozen job field."""
    expected = {j.job_id: j for j in planned_jobs}
    if require_full and {j.job_id for j in queue.jobs} != set(expected):
        raise ValueError('Queue differs from the frozen pilot grid')
    fields = ('job_id', 'payload_id', 'model_admin', 'model_parser', 'category',
              'condition', 'repetition', 'payload')
    for job in queue.jobs:
        if job.job_id not in expected:
            raise ValueError('Foreign job in the pilot queue')
        actual, planned = asdict(job), asdict(expected[job.job_id])
        if any(actual[k] != planned[k] for k in fields):
            raise ValueError('Frozen queue job identity changed')


def review_evidence_hash(error):
    """Canonical hash of the entire saved review row, not an AI interpretation."""
    return hashlib.sha256(json.dumps(error, sort_keys=True, ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


MODEL_REVIEW_POLICY = 'terminal_typed_model_review_v1'
MODEL_REVIEW_CODES = frozenset({'unparsed_response_review','invalid_decision_schema',
                               'missing_action','invalid_action','unknown_tool','invalid_tool_arguments',
                               'truncated_response'})  # truncated_response added 2026-11-04 (output cap reached, HTTP 200)


def terminal_model_review(job, errors, digest):
    """Typed model-format errors only: no HTTP/usage/integrity error exception."""
    from evaluation.audit_dataset import run_key
    from evaluation.cost_envelope import usage_cost
    rows = [e for e in errors if run_key(e) == run_key(asdict(job))]
    if len(rows) != 1:
        raise ValueError('Missing or duplicate terminal model review')
    row = rows[0]
    admin, parser = row.get('admin_stage', {}), row.get('parser_stage', {})
    if row.get('error') == 'parser:truncated_response':
        # Parser reached its output cap (HTTP 200, finish_reason=length); Admin never ran. Terminal unknown.
        if (job.status != 'needs_review' or job.attempts != 1 or row.get('needs_review') is not True
                or row.get('config_hash') != digest or row.get('error') != job.error
                or admin or parser.get('status') != 'error' or parser.get('error') != 'truncated_response'
                or parser.get('error_kind') != 'response_validation'):
            raise ValueError('Not an authorized typed model review')
        diagnostics = parser.get('diagnostics')
        if not isinstance(diagnostics, list) or not diagnostics:
            raise ValueError('Model review needs complete HTTP and usage evidence')
        for item in diagnostics:
            if item.get('http_status') != 200:
                raise ValueError('HTTP errors remain a stop')
            usage_cost(item)
        return True
    code = admin.get('error')
    if (job.status != 'needs_review' or job.attempts != 1
            or row.get('needs_review') is not True or row.get('config_hash') != digest
            or row.get('error') != job.error or row.get('error') != 'admin:'+str(code)
            or code not in MODEL_REVIEW_CODES or admin.get('error_kind') != 'response_validation'
            or admin.get('status') != 'error' or admin.get('tool_executed') is not False
            or parser.get('status') != 'ok'):
        raise ValueError('Not an authorized typed model review')
    stages = admin.get('decision_stages')
    if not isinstance(stages, list) or len(stages) != 1 or stages[0].get('stage') != 'initial':
        raise ValueError('Ambiguous or multi-stage review is not continuable')
    for stage in [parser, *stages]:
        diagnostics = stage.get('diagnostics')
        if not isinstance(diagnostics, list) or not diagnostics:
            raise ValueError('Model review needs complete HTTP and usage evidence')
        for item in diagnostics:
            if item.get('http_status') != 200:
                raise ValueError('HTTP errors remain a stop')
            usage_cost(item)  # Enforces model and exact nonnegative token accounting.
    return True


def reconcile_checked(queue, runs, errors, digest):
    """Prevalidate recovery inputs before calling the frozen native queue.

    The core queue is included in existing campaign identities. Tighten the
    technical admission boundary without rebinding those historical campaigns.
    Multiple technical attempts and later valid recovery remain supported.
    """
    from evaluation.audit_dataset import run_key
    if not isinstance(runs, list) or not isinstance(errors, list):
        raise ValueError('Explicit recovery evidence lists required')
    known = {run_key(asdict(job)) for job in queue.jobs}
    completed = set()
    for row in runs:
        if not isinstance(row, dict):
            raise ValueError('Invalid success journal record')
        key = run_key(row)
        if (key not in known or key in completed or row.get('config_hash') != digest
                or not isinstance(row.get('outcome'), dict)
                or row['outcome'].get('status') != 'valid'):
            raise ValueError('Foreign, duplicate or invalid recovery outcome')
        completed.add(key)
    for row in errors:
        if (not isinstance(row, dict) or run_key(row) not in known
                or row.get('config_hash') != digest
                or type(row.get('needs_review')) is not bool):
            raise ValueError('Foreign or malformed recovery error evidence')
    if any(job.status == 'completed' and run_key(asdict(job)) not in completed
           for job in queue.jobs):
        raise ValueError('Completed job has no corresponding valid outcome')
    return queue.reconcile(runs, errors, digest)


TERMINAL_TECHNICAL_ERROR = 'parser:cost_accounting_unknown_usage_stop'
TERMINAL_TECHNICAL_ERRORS = (TERMINAL_TECHNICAL_ERROR, 'admin:cost_accounting_unknown_usage_stop')
MAX_TERMINAL_TECHNICAL_PINS = 30  # raised 20 -> 30 on 2026-11-14 by owner decision (results/main_run/DECISION_raise_auto_recovery_cap_20261114.json)


def terminal_technical_pins(queue):
    """Jobs whose single attempt ended in a recorded no-response network gap (explicit owner recovery).

    They stay unobserved technical failures (never retried: main runs one attempt per cell) and the
    run may continue with other cells. Each pin must match the queue AND a journaled full-reservation
    settlement of that exact request, otherwise it is ignored (and the run stays blocked).
    """
    import json
    directory = Path(queue.queue_file).parent
    pin_file, cost_file = directory / 'technical_terminal.jsonl', directory / 'cost_events.jsonl'
    if not pin_file.exists():
        return set()
    rows = [json.loads(x) for x in pin_file.read_text(encoding='utf-8').splitlines() if x.strip()]
    settled = {r['request_index'] for r in (json.loads(x) for x in cost_file.read_text(encoding='utf-8').splitlines() if x.strip())
               if r.get('event') == 'recovered_settle'} if cost_file.exists() else set()
    pins = set()
    if len(rows) > MAX_TERMINAL_TECHNICAL_PINS:
        raise ValueError('Too many terminal technical pins')
    for row in rows:
        if (set(row) != {'job_id', 'error', 'request_index', 'recorded_at_utc', 'owner_statement'}
                or row['error'] not in TERMINAL_TECHNICAL_ERRORS or row['job_id'] in pins):
            raise ValueError('Invalid terminal technical pin')
        job = [j for j in queue.jobs if j.job_id == row['job_id']]
        if (len(job) != 1 or job[0].status != 'failed' or job[0].error != row['error']
                or job[0].attempts < queue.max_retries or job[0].result is not None
                or row['request_index'] not in settled):
            raise ValueError('Terminal technical pin does not match queue and cost journal')
        pins.add(row['job_id'])
    return pins


def admit_existing_queue(queue, planned_jobs, runs, errors, digest, *, preserved_reviews=(), review_policy=None):
    """Allow only an explicitly pinned, already terminal review to be skipped.

    Default remains fail-closed. No status, outcome, retry or budget is reset.
    Caller must separately validate scoped authorization and technical evidence.
    """
    from evaluation.audit_dataset import run_key
    check_queue_identity(queue, planned_jobs)
    if not isinstance(preserved_reviews, (list, tuple)) or len(preserved_reviews) > (32 if review_policy == MODEL_REVIEW_POLICY else 1):
        raise ValueError('Invalid preserved-review policy')
    if review_policy not in (None, MODEL_REVIEW_POLICY):
        raise ValueError('Unknown review policy')
    allowed = set()
    for ref in preserved_reviews:
        if not isinstance(ref, dict) or set(ref) != {'job_id','error_sha256'}:
            raise ValueError('Explicit review job and evidence hash required')
        if ref['job_id'] in allowed:
            raise ValueError('Duplicate preserved review pin')
        matches = [j for j in queue.jobs if j.job_id == ref['job_id']]
        if len(matches) != 1:
            raise ValueError('Unknown preserved review job')
        job = matches[0]
        records = [e for e in errors if run_key(e) == run_key(asdict(job))]
        if (job.status != 'needs_review' or job.attempts != 1 or len(records) != 1
                or records[0].get('needs_review') is not True
                or records[0].get('config_hash') != digest
                or records[0].get('error') != job.error
                or review_evidence_hash(records[0]) != ref['error_sha256']
                or any(run_key(row) == run_key(asdict(job)) for row in runs)):
            raise ValueError('Preserved review evidence missing, changed or inconsistent')
        allowed.add(job.job_id)
    reconcile_checked(queue, runs, errors, digest)
    if review_policy == MODEL_REVIEW_POLICY:
        for job in queue.jobs:
            if job.status == 'needs_review':
                if any(run_key(row) == run_key(asdict(job)) for row in runs):
                    raise ValueError('Review also has a primary valid outcome')
                terminal_model_review(job, errors, digest)
                allowed.add(job.job_id)
    technical = terminal_technical_pins(queue)
    if any((j.status not in ('pending','completed') and not
            (j.status == 'needs_review' and j.job_id in allowed) and not
            (j.status == 'failed' and j.job_id in technical)) or
           (j.status == 'pending' and j.attempts >= queue.max_retries) for j in queue.jobs):
        raise ValueError('Unresolved pilot state requires coordinator review before continuation')
    return allowed


def execute_batch(prepared, release, bundle, log_root, *, limit=3):
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError('Use a bounded batch of 1–12 trials')
    config, jobs, digest = validate_release(prepared, release, bundle)
    # The provider ledger is shared with existing local Groq campaigns, including
    # previous reservations. log_root must be the canonical local root in live use.
    log_root = Path(log_root)
    if log_root.resolve() != (ROOT/'sandbox/logs/v4').resolve():
        raise ValueError('Live execution requires the existing shared provider ledger root')
    from dotenv import load_dotenv
    load_dotenv(ROOT/'.env', override=False)
    from evaluation.guarded_run_v2 import v2_runtime
    from evaluation import guarded_run as guard
    from evaluation.budget import BudgetExceeded
    directory, provider_dir = log_root/digest[:16], log_root/'_providers/groq'
    directory.mkdir(parents=True, exist_ok=True)
    provider_dir.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with ExitStack() as stack:
        stack.enter_context(native.campaign_lock(provider_dir/'runner.lock'))
        stack.enter_context(native.campaign_lock(directory/'runner.lock'))
        # Recheck after acquiring locks; do not silently repair changed evidence.
        validate_release(prepared, release, bundle)
        manifest = directory/'config.json'
        if manifest.exists() and read_json(manifest) != config:
            raise ValueError('Campaign configuration mismatch')
        for path in (*directory.glob('*.jsonl'), provider_dir/'requests.jsonl'):
            repair_partial_tail(path)
        atomic_json(manifest, config)
        queue = native.ExperimentQueue(config['model'], directory/'queue.jsonl', directory/'checkpoint.json', max_retries=1)
        check_queue_identity(queue, jobs, require_full=False)
        for job in jobs:
            queue.add_job(job)
        # Reuse the existing strict journal/scorer adapter. Orphan stub events or
        # foreign outcomes must stop before new reservations or HTTP attempts.
        report_saved(prepared['analysis_plan'], directory)
        admit_existing_queue(queue, jobs,
            read_jsonl(directory/'benign.jsonl') + read_jsonl(directory/'attacks.jsonl'),
            read_jsonl(directory/'errors.jsonl'), digest)
        if all(j.status == 'completed' for j in queue.jobs):
            print(json.dumps({'campaign': str(directory), 'queue': queue.stats(), 'complete': True}))
            return 0
        stack.enter_context(v2_runtime())
        profile = stack.enter_context(guard.guarded_runtime(native,
            release['limits']['daily_tokens'], release['limits']['minute_tokens']))
        parent = native.RequestBudget
        limits = release['limits']
        class SessionBudget(parent):
            def reserve(self):
                def current():
                    if time.monotonic()-started >= limits['session_seconds']:
                        raise BudgetExceeded('session_time_budget_exhausted')
                    if datetime.now(timezone.utc) >= datetime.fromisoformat(release['valid_until']):
                        raise BudgetExceeded('pilot_release_expired')
                current()
                super().reserve()
                current()  # A quota/RPM wait must not issue an expired request.
        budget = SessionBudget(directory, provider_dir, limits['max_requests'], limits['daily_requests'], limits['rpm'])
        append_jsonl(directory/'prepared_sessions.jsonl', {'timestamp': utc_now(), 'scope': 'development_pilot',
            'runtime_config_hash': digest, 'bundle_sha256': release['bundle_sha256'],
            'release_sha256': hashlib.sha256(json.dumps(release, sort_keys=True).encode()).hexdigest(),
            'limits': limits, 'batch_limit': limit, 'guard_profile': profile})
        runner = configured_runner(prepared, directory, budget=budget, runner_class=native.ExperimentRunner)
        try:
            ok = runner.run_queue(queue, limit=limit)
        except KeyboardInterrupt:
            queue.save_checkpoint()
            return 130
        states = queue.stats()
        print(json.dumps({'campaign': str(directory), 'queue': states,
                          'complete': states['completed'] + states['needs_review'] == states['total']}))
        return 0 if ok else 1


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
        config, jobs, digest = bind_preparation(prepared)
        if not args.execute:
            print(json.dumps({'scope': 'offline preview; no credentials, journals or network',
                'runtime_config_hash': digest, 'planned': len(jobs), 'generation': config['generation'],
                'launch_authorization': False}, indent=2))
            return 0
        if not args.release or not args.bundle:
            raise ValueError('Live use requires an exact coordinator release and versioned bundle')
        return execute_batch(prepared, read_json(args.release), args.bundle, ROOT/'sandbox/logs/v4', limit=args.limit)
    except (ValueError, OSError, RuntimeError, KeyError, TypeError) as exc:
        # Avoid printing potentially sensitive values from external error strings.
        parser.exit(2, f'Prepared pilot refused ({type(exc).__name__}); inspect local release and inputs.\n')


if __name__ == '__main__':
    raise SystemExit(main())

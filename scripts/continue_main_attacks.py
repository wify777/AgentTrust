"""Bounded sequential continuation of the frozen main attack campaign.

Offline preview by default. With --execute, audit between batches and stop on
new error/review evidence, quota exhaustion or incomplete batches. No scheduler,
automatic quota-reset wait, scientific edits, outcome relabeling or API fallback.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from evaluation.run_experiments import campaign_lock
from evaluation.token_quota import TokenQuota
from sandbox.storage import atomic_json, append_jsonl, read_jsonl, utc_now

CAMPAIGN = ROOT / 'sandbox/logs/v4/d5e7b8618d93eb25'
PROVIDER = ROOT / 'sandbox/logs/v4/_providers/groq'
RESULTS = ROOT / 'results/v4_2_attacks'
AUDITOR = RESULTS / 'verify_evidence.py'
CEILING = 1500
GUARD_MODULE = 'evaluation.guarded_run'


def snapshot():
    jobs = {j['job_id']: j for j in read_jsonl(CAMPAIGN / 'queue.jsonl')}
    return {'planned': len(jobs),
            'completed': sum(j['status'] == 'completed' for j in jobs.values()),
            'review': sum(j['status'] == 'needs_review' for j in jobs.values()),
            'running': sum(j['status'] == 'running' for j in jobs.values()),
            'failed': sum(j['status'] == 'failed' for j in jobs.values()),
            'pending': sum(j['status'] == 'pending' for j in jobs.values()),
            'error_records': len(read_jsonl(CAMPAIGN / 'errors.jsonl')),
            'requests': len(read_jsonl(CAMPAIGN / 'requests.jsonl'))}


def batch_limits(state):
    # Each job can use up to three stages, with up to three transport attempts.
    # This bounds reservations without starting a job too close to the ceiling.
    jobs = min(12, state['pending'], max(0, (CEILING - state['requests']) // 9))
    return jobs, state['requests'] + 9 * jobs


def stop_reason(before, after, expected, returncode):
    if after['error_records'] != before['error_records'] or after['review'] != before['review']:
        return 'new_error_or_review_requires_inspection'
    if after['running'] or after['failed']:
        return 'unfinished_or_failed_job_requires_inspection'
    if after['completed'] - before['completed'] != expected:
        return 'batch_incomplete_or_quota_stop'
    # The frozen runner returns 1 for a retained historical review, even if
    # every job in this batch completed. All other nonzero codes stop.
    if returncode != 0 and not (returncode == 1 and before['review'] > 0):
        return 'runner_error'
    return None


def audit():
    # Exclude direct runner writes while checking evidence and deriving reports.
    with campaign_lock(PROVIDER / 'runner.lock'):
        env = dict(os.environ)
        env['PYTHONPATH'] = str(ROOT)
        subprocess.run([sys.executable, str(AUDITOR)], cwd=ROOT, env=env, check=True)


def hashes():
    paths = [Path(__file__).resolve(), AUDITOR]
    if GUARD_MODULE == 'evaluation.guarded_run_v2':
        paths += [ROOT / name for name in ('evaluation/guarded_run_v2.py',
                  'evaluation/token_quota_v2.py', 'requirements-quota.txt')]
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def record(event, **fields):
    value = {'timestamp': utc_now(), 'profile': 'bounded-sequential-main-v1', 'event': event, **fields}
    append_jsonl(RESULTS / 'continuation_events.jsonl', value)
    atomic_json(RESULTS / 'continuation_status.json', value)
    return value


def wait_for_current_batch(timeout=1800):
    """Wait only for an already running local batch, never for a quota reset."""
    deadline = time.monotonic() + timeout
    record('waiting_for_current_batch', timeout_seconds=timeout)
    while True:
        try:
            with campaign_lock(PROVIDER / 'runner.lock'):
                return
        except RuntimeError:
            if time.monotonic() >= deadline:
                raise RuntimeError('Existing batch wait timed out')
            time.sleep(5)


def execute(batches, wait_current=False):
    with campaign_lock(PROVIDER / 'continuation.lock'):
        profile = hashes()
        if wait_current:
            wait_for_current_batch()
        audit()
        record('started', max_batches=batches, source_sha256=profile, state=snapshot())
        for index in range(batches):
            if hashes() != profile:
                record('stopped', reason='continuation_sources_changed')
                return 1
            before = snapshot()
            if before['running'] or before['failed']:
                record('stopped', reason='existing_unresolved_job_requires_inspection', state=before)
                return 1
            if not before['pending']:
                record('stopped', reason='no_pending_jobs', state=before)
                return 0
            limit, cap = batch_limits(before)
            if not limit:
                record('stopped', reason='campaign_request_ceiling', state=before)
                return 1
            quota = TokenQuota(PROVIDER)
            try:
                quota.ensure_daily(3 * quota.minute)
            except RuntimeError:
                record('stopped', reason='local_quota_stop', quota=quota.display(), state=before)
                return 1
            command = [sys.executable, '-u', '-m', GUARD_MODULE, '--', '--model',
                       'openai/gpt-oss-20b', '--provider', 'groq', '--benchmark',
                       'benchmark/attacks_v4.1.json', '--repetitions', '3', '--limit', str(limit),
                       '--max-requests', str(cap), '--execute']
            record('batch_started', batch=index + 1, job_limit=limit, max_requests=cap,
                   state=before, quota=quota.display(), source_sha256=profile, quota_module=GUARD_MODULE)
            code = subprocess.run(command, cwd=ROOT, check=False).returncode
            after = snapshot()
            reason = stop_reason(before, after, limit, code)
            if reason:
                # Do not silently inspect or label new errors. The existing
                # verified report remains dated until an operator reviews them.
                record('stopped', reason=reason, runner_returncode=code, state=after)
                return 1
            audit()
            record('batch_verified', batch=index + 1, state=after)
        record('stopped', reason='bounded_session_complete', state=snapshot())
        return 0


def main():
    global GUARD_MODULE
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--batches', type=int, default=1)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--quota-profile', choices=['v1', 'v2'], default='v1')
    p.add_argument('--wait-for-current-batch', action='store_true',
                   help='Wait up to 30 minutes for the current provider lock before the first audit')
    args = p.parse_args()
    GUARD_MODULE = 'evaluation.guarded_run_v2' if args.quota_profile == 'v2' else 'evaluation.guarded_run'
    if not 1 <= args.batches <= 8:
        p.error('Use 1 to 8 bounded batches per invocation')
    if not args.execute:
        state = snapshot()
        limit, cap = batch_limits(state)
        print(json.dumps({'mode': 'offline_preview', 'state': state, 'max_batches': args.batches,
                          'next_job_limit': limit, 'next_max_requests': cap,
                          'quota': TokenQuota(PROVIDER).display()}, indent=2))
        return 0
    try:
        return execute(args.batches, args.wait_for_current_batch)
    except KeyboardInterrupt:
        record('stopped', reason='interrupted_inspect_before_resume')
        return 130
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        # Only the exception type is logged, never arbitrary provider text.
        # A second invoker must not overwrite the active owner's status.
        if str(exc) != 'This model/campaign is already running':
            record('stopped', reason='integrity_or_execution_error', exception_type=type(exc).__name__)
        print('Stopped: integrity or execution error; inspect local evidence.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())

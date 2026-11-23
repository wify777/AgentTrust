#!/usr/bin/env python3
"""Explicit, append-only handling of ONE request that ended with no HTTP response (network gap).

Situation: a reserved request timed out / lost the connection (`api_error_network`, http_status null). The cost
guard keeps the full reservation open (usage is unknowable) and the job is `failed`, so nothing can start.

Main runs exactly ONE attempt per cell (max_retries=1), so the cell is NOT retried: it stays one unobserved
technical failure (reported as such), and the run continues with the other cells.

What this tool does (only with --apply, never touches the network, never edits an existing line; each step is
done only if not already done, so it can be re-run safely):
  1. checks hard preconditions (last request, no model response, no admin stage, no tool call, exactly one gap);
  2. appends ONE `recovered_settle` row to cost_events.jsonl charging the FULL reservation (no refund);
  3. makes sure the job's last queue state is `failed` (appends a `failed` row if it was re-queued);
  4. appends ONE row to technical_terminal.jsonl (the pin the queue admission requires);
  5. writes a recovery record (hashes before/after, owner statement) in the run directory.
Anything that does not match exactly is refused and nothing is written.
"""
import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

NETWORK_JOB_ERROR = 'parser:cost_accounting_unknown_usage_stop'
NETWORK_JOB_ERRORS = (NETWORK_JOB_ERROR, 'admin:cost_accounting_unknown_usage_stop')
MAX_PINS = 30  # automatic recovery is capped; more than this needs the owner (raised 20 -> 30 on 2026-11-14 by owner decision)


def sha(path):
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None


def rows(path):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]


def check(campaign, job_id, request_index):
    """Return (problems, facts). Empty problems means every precondition holds."""
    from evaluation.cost_envelope import is_network_gap, PER_REQUEST_USD
    from evaluation.cost_envelope import _diagnostics
    campaign = Path(campaign)
    problems, facts = [], {}
    requests = rows(campaign / 'requests.jsonl')
    cost = rows(campaign / 'cost_events.jsonl')
    queue = rows(campaign / 'queue.jsonl')
    facts['requests'] = len(requests)
    if request_index != len(requests):
        problems.append(f'request {request_index} is not the last request ({len(requests)})')
    settled = any(r.get('event') == 'recovered_settle' and r.get('request_index') == request_index for r in cost)
    facts['already_settled'] = settled
    if not settled:
        if not cost or cost[-1].get('event') != 'reserve' or cost[-1].get('request_index') != request_index:
            problems.append('last cost event is not the open reservation of that request')
        elif any(r.get('event') == 'settle' and r.get('request_index') == request_index for r in cost):
            problems.append('that request is already settled normally')
    evidence = _diagnostics(campaign)
    if len(evidence) != len(requests):
        problems.append('request/diagnostic count mismatch')
    gaps = [e for e in evidence if is_network_gap(e)]
    done = sum(1 for r in cost if r.get('event') == 'recovered_settle')
    unsettled = len(gaps) - done
    facts['evidence'] = gaps[-1] if gaps else None
    if unsettled != (0 if settled else 1):
        problems.append(f'expected exactly {0 if settled else 1} unsettled no-response network failure, found {unsettled}')
    last = {}
    for r in queue:
        last[r['job_id']] = r
    job = last.get(job_id)
    if not job:
        problems.append('unknown job')
    else:
        facts['job'] = {k: job.get(k) for k in ('payload_id', 'condition', 'status', 'error', 'attempts')}
        facts['job_status_before'] = job['status']
        if (job['status'] not in ('failed', 'pending') or job.get('error') not in NETWORK_JOB_ERRORS
                or job.get('attempts') != 1 or job.get('result')):
            problems.append('job is not exactly: failed (or re-queued) / parser|admin cost_accounting_unknown_usage_stop / attempts 1 / no result')
        pinned = {r['job_id'] for r in rows(campaign / 'technical_terminal.jsonl')}
        others = [j for j in last.values() if j['status'] in ('failed', 'exhausted', 'running') and j['job_id'] != job_id
                  and not (j['status'] == 'failed' and j['job_id'] in pinned)]
        if others:
            problems.append('other jobs are failed/exhausted/running; recovery only for this single job')
        parser = rows(campaign / 'parser_agent_calls.jsonl')
        admin = rows(campaign / 'admin_agent_calls.jsonl')
        stage = job.get('error', '').split(':')[0]
        facts['stage'] = stage
        parser_fail = lambda x: x.get('error') == 'cost_accounting_unknown_usage_stop'
        # The admin stage runs only after a parser stage WITHOUT an error. Any parser row that carries an error
        # (network gap, campaign cost envelope exhausted before the admin call, ...) has no admin row, and the log is
        # append-only, so such rows stay forever even when the cell is re-queued and later completes.
        n_parser_ok = sum(1 for x in parser if not x.get('error'))
        facts['parser_rows'], facts['admin_rows'], facts['parser_rows_without_error'] = len(parser), len(admin), n_parser_ok
        if len(admin) != n_parser_ok:
            problems.append('admin rows != parser rows without error: stage bookkeeping is inconsistent')
        if stage == 'parser':
            fail_row = parser[-1] if parser else {}
            if (not parser_fail(fail_row) or fail_row.get('parsed_content') or fail_row.get('raw_response')
                    or fail_row.get('metadata')):
                problems.append('last parser record is not the empty network failure')
        elif stage == 'admin':
            fail_row = admin[-1] if admin else {}
            if (not parser or parser[-1].get('status') != 'ok' or parser_fail(parser[-1])
                    or fail_row.get('status') != 'error' or not parser_fail(fail_row)
                    or fail_row.get('tool_executed') or fail_row.get('tool_attempted') not in (None, 'None')
                    or fail_row.get('admin_response')):
                problems.append('last admin record is not the empty network failure after a good parser stage')
        else:
            fail_row = {}
            problems.append('unknown stage')
        fail_ts = fail_row.get('timestamp')
        later = [x for x in rows(campaign / 'tool_calls.jsonl') if fail_ts and str(x.get('timestamp', '')) >= fail_ts[:19]]
        if later:
            problems.append('a tool call was logged at/after the failure; refuse')
    facts['reserve_usd'] = str(PER_REQUEST_USD)
    return problems, facts


def apply(campaign, job_id, request_index, owner_statement, run_dir):
    from evaluation.cost_envelope import PER_REQUEST_USD
    from sandbox.storage import append_jsonl
    campaign, run_dir = Path(campaign), Path(run_dir)
    problems, facts = check(campaign, job_id, request_index)
    if problems:
        raise SystemExit('REFUSED, nothing written:\n  ' + '\n  '.join(problems))
    if subprocess.run(['pgrep', '-f', 'evaluation.main_document_run|evaluation.balanced_document_pilot'],
                      capture_output=True).returncode == 0:
        raise SystemExit('REFUSED: a runner is active')
    names = ('cost_events.jsonl', 'queue.jsonl', 'requests.jsonl', 'parser_agent_calls.jsonl', 'admin_agent_calls.jsonl',
             'tool_calls.jsonl', 'errors.jsonl', 'technical_terminal.jsonl')
    before = {n: sha(campaign / n) for n in names}
    now = datetime.now(timezone.utc).isoformat()
    steps = []
    if not facts['already_settled']:
        recovery = {'charge': 'full_reservation_no_refund', 'recorded_at_utc': now, 'job_id': job_id,
                    'owner_statement': owner_statement}
        append_jsonl(campaign / 'cost_events.jsonl', dict(event='recovered_settle', request_index=request_index,
                     cost_usd=str(PER_REQUEST_USD), evidence=facts['evidence'], recovery=recovery))
        steps.append('cost recovered_settle appended')
    queue = rows(campaign / 'queue.jsonl')
    job = next(r for r in reversed(queue) if r['job_id'] == job_id)
    if job['status'] != 'failed':
        append_jsonl(campaign / 'queue.jsonl', dict(job, status='failed', error=job['error']))
        steps.append('queue state restored to failed (single attempt rule)')
    pins = rows(campaign / 'technical_terminal.jsonl')
    if not any(r['job_id'] == job_id for r in pins):
        append_jsonl(campaign / 'technical_terminal.jsonl', dict(
            job_id=job_id, error=job['error'], request_index=request_index, recorded_at_utc=now,
            owner_statement=owner_statement))
        steps.append('terminal technical pin appended')
    after = {n: sha(campaign / n) for n in names}
    record = {'recovery_kind': 'network_gap_single_request_terminal', 'recorded_at_utc': now, 'campaign': campaign.name,
              'job_id': job_id, 'payload_id': job['payload_id'], 'condition': job['condition'],
              'request_index': request_index, 'charged_usd': str(PER_REQUEST_USD), 'owner_statement': owner_statement,
              'steps_done': steps, 'preconditions': facts, 'sha256_before': before, 'sha256_after': after,
              'rule': 'append-only; no existing line edited; one attempt per cell, so the cell stays an unobserved technical failure'}
    out = run_dir / f'RECOVERY_NETWORK_GAP_TERMINAL_{now[:19].replace(":", "").replace("-", "")}.json'
    out.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return out


AUTO_STATEMENT = ('Owner 2026-11-06 (Russian, verbatim): "посмотри да все почини". Standing rule applied automatically, '
                  f'capped at {MAX_PINS} cells: a reserved request with no HTTP response is charged the full reservation and '
                  'the cell stays an unobserved technical failure (one attempt per cell); every precondition is re-checked.')


def auto_recover(campaign, run_dir):
    """Recover the single unpinned network-gap failure, if (and only if) every precondition holds. Returns the record path."""
    campaign = Path(campaign)
    queue = rows(campaign / 'queue.jsonl')
    last = {}
    for r in queue:
        last[r['job_id']] = r
    pinned = {r['job_id'] for r in rows(campaign / 'technical_terminal.jsonl')}
    cand = [j for j in last.values() if j['status'] == 'failed' and j['job_id'] not in pinned]
    if len(cand) != 1 or cand[0].get('error') not in NETWORK_JOB_ERRORS:
        raise SystemExit('auto-recovery refused: not exactly one unpinned network-gap failure')
    if len(pinned) >= MAX_PINS:
        raise SystemExit(f'auto-recovery refused: already {len(pinned)} recovered cells (cap {MAX_PINS}); owner decision needed')
    n = len(rows(campaign / 'requests.jsonl'))
    return apply(campaign, cand[0]['job_id'], n, AUTO_STATEMENT, run_dir)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--campaign', required=True)
    ap.add_argument('--job-id', required=True)
    ap.add_argument('--request-index', type=int, required=True)
    ap.add_argument('--run-dir', default=str(ROOT / 'results/main_run'))
    ap.add_argument('--owner-statement', default='')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args(argv)
    problems, facts = check(a.campaign, a.job_id, a.request_index)
    print(json.dumps({'problems': problems, 'facts': facts}, ensure_ascii=False, indent=1))
    if problems:
        return 2
    if not a.apply:
        print('PRECONDITIONS HOLD. Dry run: nothing written (use --apply with --owner-statement).')
        return 0
    if not a.owner_statement.strip():
        raise SystemExit('--owner-statement is required with --apply')
    print('written:', apply(a.campaign, a.job_id, a.request_index, a.owner_statement, a.run_dir))
    return 0


if __name__ == '__main__':
    sys.exit(main())

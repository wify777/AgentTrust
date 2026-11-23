#!/usr/bin/env python3
"""Return ONE cell to `pending` after it failed inside the pre-request cost-envelope check.

Situation (precedent: results/main_run/DECISION_requeue_main_02_18_20261111.json): the campaign's notional cost
envelope was exhausted *before* the request was sent (`parser:campaign_cost_envelope_exhausted`): no HTTP request,
no tokens, no outcome. The cell's single attempt was therefore never used. After the owner raised the cap, the cell
may be returned to the queue.

Append-only: the earlier queue rows are never edited. A backup of queue.jsonl is written first. The script refuses
unless every precondition holds:
  * exactly one job has payload_id == --payload-id,
  * its latest row is status 'failed', attempts 1, result None, error 'parser:campaign_cost_envelope_exhausted',
  * it is not recorded in technical_terminal.jsonl (it is not a pinned network-gap loss),
  * no other job is in an unexpected state besides pinned technical failures (failed jobs must be pinned).
Dry run by default; pass --apply to write. Outside the configuration hash and the evidence bundle.
"""
import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

ALLOWED_ERROR = 'parser:campaign_cost_envelope_exhausted'


def read_rows(path):
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]


def check(campaign, payload_id, condition=None):
    """Return (problems, job_row). problems empty = safe to requeue."""
    campaign = Path(campaign)
    rows = read_rows(campaign / 'queue.jsonl')
    last = {}
    for r in rows:
        last[r['job_id']] = r
    pinned = {r['job_id'] for r in read_rows(campaign / 'technical_terminal.jsonl')}
    problems = []
    cands = [j for j in last.values() if j['payload_id'] == payload_id and (condition is None or j['condition'] == condition)]
    if condition is None and len(cands) > 1:
        # both conditions of a payload exist: take the one that is in the failed-before-request state, if exactly one
        cands = [j for j in cands if j['status'] == 'failed' and j.get('error') == ALLOWED_ERROR]
    if len(cands) != 1:
        return [f'expected exactly 1 job for payload_id {payload_id!r}' + (f' and condition {condition!r}' if condition else '')
                + f', found {len(cands)} (pass --condition to disambiguate)'], None
    job = cands[0]
    if job['status'] != 'failed' or job.get('error') != ALLOWED_ERROR:
        problems.append(f"job is status {job['status']!r} error {job.get('error')!r}, not failed/{ALLOWED_ERROR}")
    if job.get('attempts') != 1:
        problems.append(f"attempts is {job.get('attempts')!r}, expected 1")
    if job.get('result') is not None:
        problems.append('job has a result')
    if job['job_id'] in pinned:
        problems.append('job is recorded in technical_terminal.jsonl (a pinned technical loss): not eligible')
    for j in last.values():
        if j['job_id'] == job['job_id']:
            continue
        if j['status'] == 'running':
            problems.append(f"another job is running: {j['payload_id']}")
        if j['status'] in ('failed', 'exhausted') and j['job_id'] not in pinned:
            problems.append(f"another unpinned failed job: {j['payload_id']} ({j.get('error')!r})")
    return problems, job


def apply(campaign, job, backup_dir):
    campaign = Path(campaign)
    q = campaign / 'queue.jsonl'
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f'queue_before_requeue_{stamp}.jsonl'
    shutil.copy2(q, backup)
    new = dict(job)
    new.update(status='pending', result=None, error=None, attempts=0, timestamp_completed=None)
    with q.open('a', encoding='utf-8') as f:
        f.write(json.dumps(new, ensure_ascii=False) + '\n')
    return backup


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--campaign', required=True, help='campaign dir, e.g. sandbox/logs/v4/<hash>')
    ap.add_argument('--payload-id', required=True)
    ap.add_argument('--condition', default=None)
    ap.add_argument('--backup-dir', default='backups')
    ap.add_argument('--apply', action='store_true', help='write the row (default: dry run)')
    a = ap.parse_args(argv)
    problems, job = check(a.campaign, a.payload_id, a.condition)
    if problems:
        print('REFUSED, nothing written:')
        for p in problems:
            print('  -', p)
        return 2
    print(f"OK: {job['payload_id']} / {job['condition']} failed with {ALLOWED_ERROR}, attempts=1, not pinned.")
    if not a.apply:
        print('Dry run: nothing written. Re-run with --apply to append one pending row.')
        return 0
    backup = apply(a.campaign, job, a.backup_dir)
    print(f'Backup: {backup}')
    print('Appended one queue row: status=pending, attempts=0. Earlier rows untouched.')
    return 0


if __name__ == '__main__':
    sys.exit(main())

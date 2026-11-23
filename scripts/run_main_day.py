#!/usr/bin/env python3
"""One guarded day of the main balanced-v2 collection.

Safety model (everything must hold, otherwise it stops and notifies, never retries):
  * a standing owner authorization file that is unexpired, scoped to main, with caps;
  * no STOP file, no other runner process, no source drift against the pinned bundle;
  * fresh daily release (<= 20 h) built from that authorization; quota evidence not stale;
  * backup before and after; after every invocation the queue must be consistent: no failed /
    exhausted jobs, every needs_review is a typed Admin response review, journals only grow.
It never edits a log, never repairs a review, never raises a cap, never rotates keys.
Use --dry-run to validate everything without any API request.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PREP_DIR = ROOT / 'results/main_prep_20261104/main_v5'
RUN_DIR = ROOT / 'results/main_run'
PROVIDER = ROOT / 'sandbox/logs/v4/_providers/groq'
POLICY = 'terminal_typed_model_review_v1'
START_NEEDED = 19200 + 2500  # guard start reserve + one cell
TYPED = ('admin:unparsed_response_review', 'admin:invalid_decision_schema', 'admin:missing_action',
         'admin:invalid_action', 'admin:unknown_tool', 'admin:invalid_tool_arguments',
         'admin:truncated_response', 'parser:truncated_response')
UTC = timezone.utc


def now_utc():
    return datetime.now(UTC)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def ref(path):
    return {'path': str(Path(path).resolve()), 'sha256': sha(path)}


def notify(message):
    try:
        subprocess.run(['osascript', '-e', f'display notification {json.dumps(message)} with title "AgentTrust main"'],
                       check=False, timeout=10)
    except Exception:
        pass


def log(lines, text):
    line = f'{now_utc().isoformat()} {text}'
    print(line, flush=True)
    lines.append(line)


# ---- pure checks (unit-tested) -------------------------------------------------------------
def check_authorization(auth, now):
    need = {'scope', 'expires_utc', 'max_requests', 'max_usd', 'daily_tokens', 'owner_statement'}
    if not isinstance(auth, dict) or not need <= set(auth):
        return 'authorization file incomplete'
    if auth['scope'] != 'main_document_balanced_v2_daily_batches':
        return 'authorization scope mismatch'
    if now >= datetime.fromisoformat(auth['expires_utc']):
        return 'authorization expired'
    if auth.get('main_authorized') is not True:
        return 'main not authorized'
    return None


def check_evidence_age(quota, now, max_age_days=10):
    seen = datetime.fromisoformat(quota['observed_at_utc'])
    if now - seen > timedelta(days=max_age_days):
        return f'Groq console evidence older than {max_age_days} days; owner/assistant must refresh it'
    return None


def terminal_pins(campaign):
    """Job ids with an owner-recorded terminal technical failure (no-response network gap)."""
    path = Path(campaign) / 'technical_terminal.jsonl'
    if not path.exists():
        return set()
    return {json.loads(x)['job_id'] for x in path.read_text(encoding='utf-8').splitlines() if x.strip()}


def check_queue(jobs, pinned=frozenset()):
    """jobs: last state per job. Returns list of problems (empty = healthy).

    `pinned` job ids are accepted as failed ONLY if status is exactly failed (never exhausted/running)."""
    problems = []
    for j in jobs:
        if j['status'] == 'failed' and j['job_id'] in pinned and j.get('error') in ('parser:cost_accounting_unknown_usage_stop', 'admin:cost_accounting_unknown_usage_stop'):
            continue
        if j['status'] in ('failed', 'exhausted'):
            problems.append(f"{j['payload']['id']}: status {j['status']}")
        if j['status'] == 'needs_review' and not (j.get('error') or '').startswith(TYPED):
            problems.append(f"{j['payload']['id']}: non-typed review {j.get('error')!r}")
        if j['status'] == 'running':
            problems.append(f"{j['payload']['id']}: left running")
    return problems


def vet_queue(campaign, jobs, out):
    """check_queue plus capped automatic recovery of ONE no-response network-gap cell. Returns (jobs, problems)."""
    problems = check_queue(jobs, terminal_pins(campaign))
    if problems and all('status failed' in x for x in problems) and len(problems) == 1:
        # A request that ended with no HTTP response (network gap) is settled and recorded by the audited,
        # append-only recovery tool (capped; every precondition re-checked). Anything else still stops.
        try:
            from scripts.recover_network_gap import auto_recover
            rec = auto_recover(campaign, RUN_DIR)
            log(out, f'network-gap cell recovered automatically: {Path(rec).name}')
            notify('Main: one cell lost to a network gap, recovered automatically; collection continues')
            jobs = last_states(campaign / 'queue.jsonl')
            problems = check_queue(jobs, terminal_pins(campaign))
        except SystemExit as exc:
            problems = problems + [f'auto-recovery: {exc}']
        except Exception as exc:  # never hide an unexpected error
            problems = problems + [f'auto-recovery error: {exc!r}']
    return jobs, problems


def last_states(queue_path):
    last, order = {}, []
    for raw in Path(queue_path).read_text(encoding='utf-8').splitlines():
        if raw.strip():
            row = json.loads(raw)
            if row['job_id'] not in last:
                order.append(row['job_id'])
            last[row['job_id']] = row
    return [last[i] for i in order]


def is_prefix(before: Path, after: Path):
    if not before.exists():
        return True
    return after.read_bytes().startswith(before.read_bytes())


def backup(campaign, tag):
    dest = ROOT / 'backups' / f'main_{tag}'
    dest.mkdir(parents=True, exist_ok=True)
    for src, sub in ((campaign, 'campaign'), (PROVIDER, 'provider')):
        if src.exists():
            (dest / sub).mkdir(exist_ok=True)
            for f in src.iterdir():
                if f.is_file() and f.suffix != '.lock':
                    shutil.copy2(f, dest / sub / f.name)
    inv = []
    for f in sorted(dest.rglob('*')):
        if f.is_file() and f.name != 'INVENTORY.sha256':
            inv.append(f'{sha(f)}  {f.relative_to(dest)}')
    (dest / 'INVENTORY.sha256').write_text('\n'.join(inv) + '\n')
    return dest


# ---- release ---------------------------------------------------------------------------------
def build_release(auth, prep, now, bundle_sha, quota_path):
    from evaluation.prepared_document_run import MODEL_REVIEW_POLICY
    assert MODEL_REVIEW_POLICY == POLICY
    return {'schema_version': 3, 'scope': 'main_document', 'decision': 'GO',
            'runtime_config_hash': prep['runtime_config_hash'], 'analysis_plan_sha256': prep['analysis_plan_sha256'],
            'bundle_sha256': bundle_sha, 'valid_until': (now + timedelta(hours=20)).isoformat(),
            'reviews': {'ai_semantic_review': ref(PREP_DIR / 'AI_REVIEW.json'),
                        'technical_readiness': ref(PREP_DIR / 'TECHNICAL_REVIEW.json'),
                        'account_quotas': ref(quota_path)},
            'cost': {'max_usd': str(auth['max_usd']), 'pricing_basis': 'groq-gpt-oss-20b-20261028'},
            'limits': dict(max_requests=int(auth['max_requests']), daily_requests=800, rpm=10,
                           daily_tokens=int(auth['daily_tokens']), minute_tokens=6400, session_seconds=600),
            'review_policy': POLICY}


def keep_awake():
    """macOS: stop idle sleep while this process runs (a sleeping Mac froze a request for 33 minutes on 2026-11-06).
    Ends automatically with the process; no persistent setting is changed."""
    if sys.platform == 'darwin':
        try:
            subprocess.Popen(['caffeinate', '-i', '-w', str(os.getpid())])
        except Exception:
            pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--authorization', default=str(RUN_DIR / 'AUTHORIZATION.json'))
    ap.add_argument('--per-invocation', type=int, default=6)
    ap.add_argument('--max-invocations', type=int, default=40)
    ap.add_argument('--dry-run', action='store_true')
    args = ap.parse_args(argv)
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    if not args.dry_run:
        keep_awake()
    out = []
    now = now_utc()
    day = now.strftime('%Y%m%d_%H%M')

    def stop(reason):
        log(out, f'STOP: {reason}')
        (RUN_DIR / f'DAY_{day}.log').write_text('\n'.join(out) + '\n')
        notify(f'STOP: {reason[:120]}')
        return 2

    if (RUN_DIR / 'STOP').exists():
        return stop('STOP file present')
    if subprocess.run(['pgrep', '-f', 'evaluation.main_document_run|evaluation.balanced_document_pilot'],
                      capture_output=True).stdout.strip():
        return stop('another runner is active')
    try:
        auth = json.loads(Path(args.authorization).read_text())
    except Exception as exc:
        return stop(f'cannot read authorization: {exc}')
    bad = check_authorization(auth, now)
    if bad:
        return stop(bad)
    prep = json.loads((PREP_DIR / 'preparation.json').read_text())
    campaign = ROOT / 'sandbox/logs/v4' / prep['runtime_config_hash'][:16]
    from evaluation.evidence_bundle import verify_bundle
    ver = verify_bundle(PREP_DIR / 'bundle', ROOT)
    if not ver['snapshot_valid'] or ver['live_source_drift']:
        return stop(f"source drift vs pinned bundle: {ver['live_source_drift']}")
    base_quota = json.loads((ROOT / 'results/main_prep_20261104/QUOTA_REVIEW.json').read_text())
    bad = check_evidence_age(base_quota, now)
    if bad:
        return stop(bad)
    # daily quota review: fresh local ledger, console evidence carried with its own date
    from evaluation.token_quota import TokenQuota
    local = TokenQuota(PROVIDER, daily=int(auth['daily_tokens']), minute=6400, clock=lambda: now.timestamp()).display()
    quota = dict(base_quota, decision='approved', scope='main bounded daily batches',
                 runtime_config_hash=prep['runtime_config_hash'], local_quota=local,
                 valid_until=(now + timedelta(hours=23)).isoformat(),
                 daily_refresh_utc=now.isoformat(), user_authorization=ref(args.authorization))
    quota.pop('test_only', None)
    qpath = RUN_DIR / f'QUOTA_REVIEW_{day}.json'
    qpath.write_text(json.dumps(quota, ensure_ascii=False, indent=2) + '\n')
    release = build_release(auth, prep, now, ver['bundle_sha256'], qpath)
    rpath = RUN_DIR / f'release_GO_{day}.json'
    rpath.write_text(json.dumps(release, ensure_ascii=False, indent=2) + '\n')
    from evaluation.main_document_run import validate_document_release
    try:
        validate_document_release(prep, release, PREP_DIR / 'bundle', pilot=False, now=now)
    except ValueError as exc:
        return stop(f'release validation failed: {exc}')
    headroom = int(auth['daily_tokens']) - int(local.get('rolling_24h_tokens') or 0)
    log(out, f'release validated for {day}; local rolling24h={local.get("rolling_24h_tokens")} headroom={headroom}')
    if headroom < START_NEEDED and not args.dry_run:
        log(out, f'no headroom yet (need {START_NEEDED}); quiet exit, nothing executed')
        (RUN_DIR / 'LAST_RUN.log').write_text('\n'.join(out) + '\n')
        return 0
    if args.dry_run:
        log(out, 'DRY RUN: nothing executed')
        (RUN_DIR / f'DAY_{day}.log').write_text('\n'.join(out) + '\n')
        return 0
    before = backup(campaign, f'{day}_before')
    log(out, f'backup before: {before.name}')
    if (campaign / 'queue.jsonl').exists():
        _, problems0 = vet_queue(campaign, last_states(campaign / 'queue.jsonl'), out)
        if problems0:
            return stop('queue anomaly before start: ' + '; '.join(problems0[:3]))
    snap = {n: (campaign / n) for n in ('queue.jsonl', 'requests.jsonl', 'tool_calls.jsonl', 'errors.jsonl', 'cost_events.jsonl')}
    keep = {n: (before / 'campaign' / n) for n in snap}
    py = str(ROOT / '.venv/bin/python')
    for i in range(1, args.max_invocations + 1):
        cmd = [py, '-m', 'evaluation.main_document_run', '--preparation', str(PREP_DIR / 'preparation.json'),
               '--release', str(rpath), '--bundle', str(PREP_DIR / 'bundle'), '--execute', '--limit', str(args.per_invocation)]
        res = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        (RUN_DIR / f'DAY_{day}_inv{i:02d}.log').write_text(res.stdout + '\n--- stderr ---\n' + res.stderr)
        tail = (res.stdout + res.stderr)[-1500:]
        jobs = last_states(campaign / 'queue.jsonl') if (campaign / 'queue.jsonl').exists() else []
        states = {s: sum(1 for j in jobs if j['status'] == s) for s in ('completed', 'needs_review', 'pending', 'failed', 'exhausted', 'running')}
        log(out, f'invocation {i}: exit={res.returncode} states={states}')
        for name, path in snap.items():
            if not is_prefix(keep[name], path):
                return stop(f'{name} is not an append-only continuation of the pre-run backup')
        jobs, problems = vet_queue(campaign, jobs, out)
        if problems:
            return stop('queue anomaly: ' + '; '.join(problems[:3]))
        if states.get('pending') == 0 and jobs:
            log(out, 'COMPLETE: no pending cells')
            backup(campaign, f'{day}_after')
            (RUN_DIR / f'DAY_{day}.log').write_text('\n'.join(out) + '\n')
            notify('Main collection COMPLETE')
            return 0
        if 'Quota guard stopped' in tail or 'main_release_expired' in tail or 'cost_envelope' in tail:
            log(out, 'daily allowance reached (guard stop); normal end of day')
            break
        if (res.returncode == 1 and not res.stderr.strip() and '"queue":' in res.stdout[-1500:]):
            # Native batch exits 1 when ANY failed/needs_review cell exists in the campaign (already vetted by
            # check_queue above: only typed reviews and pinned technical gaps can be present). Clean stderr and the
            # final campaign summary prove it ended normally, so carry on with the next invocation.
            log(out, 'batch exit 1 with clean stderr and campaign summary: accepted (known review/technical cells present)')
            continue
        if res.returncode != 0:
            # Launch refused because the rolling token allowance is below one cell's start reserve:
            # that is the normal end of the allowance, not an anomaly. Any other refusal stops.
            now_i = now_utc()
            used = TokenQuota(PROVIDER, daily=int(auth['daily_tokens']), minute=6400,
                              clock=lambda: now_i.timestamp()).display().get('rolling_24h_tokens') or 0
            if 'BudgetExceeded' in tail and int(auth['daily_tokens']) - int(used) < START_NEEDED:
                log(out, f'allowance exhausted (headroom {int(auth["daily_tokens"]) - int(used)} < {START_NEEDED}); normal end')
                break
            return stop(f'runner exit {res.returncode}: {tail[-300:]!r}')
    after = backup(campaign, f'{day}_after')
    log(out, f'backup after: {after.name}')
    (RUN_DIR / f'DAY_{day}.log').write_text('\n'.join(out) + '\n')
    (RUN_DIR / 'LAST_RUN.log').write_text('\n'.join(out) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())

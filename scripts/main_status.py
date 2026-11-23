#!/usr/bin/env python3
"""One-screen, read-only status of the main collection. No network, no writes, no outcome analysis.

Shows: progress and ETA, state counts, token headroom and when the next batch can start, technical losses,
the last scheduler/runner lines, battery/power and a short list of things that need a human.
Interim outcome rates are NOT shown on purpose (no peeking at results).
"""
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / 'sandbox/logs/v4/efab848734cdfe18'
LEDGER = ROOT / 'sandbox/logs/v4/_providers/groq/token_quota.json'
RUN_DIR = ROOT / 'results/main_run'
LIMIT, NEED = 160000, 21700  # daily guard and tokens needed to start one cell
TZ = timezone(timedelta(hours=5))  # display time zone only


def rows(path):
    p = Path(path)
    return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()] if p.exists() else []


def last_states(queue):
    last = {}
    for r in queue:
        last[r['job_id']] = r
    return list(last.values())


def headroom_forecast(events, now, limit=LIMIT, need=NEED, horizon_h=30, step=300):
    """events: [(timestamp, tokens)]. Return (rolling_tokens_now, first_time_headroom_is_enough or None)."""
    def used(t):
        return sum(tok for at, tok in events if at > t - 86400)
    now_used = used(now)
    for k in range(0, int(horizon_h * 3600 / step) + 1):
        t = now + k * step
        if limit - used(t) >= need:
            return now_used, t
    return now_used, None


def eta_days(pending, cells_per_day):
    return None if cells_per_day <= 0 else pending / cells_per_day


def fmt(ts):
    return datetime.fromtimestamp(ts, TZ).strftime('%d.%m %H:%M')


def main():
    now = time.time()
    jobs = last_states(rows(CAMPAIGN / 'queue.jsonl'))
    count = {}
    for j in jobs:
        count[j['status']] = count.get(j['status'], 0) + 1
    total = len(jobs)
    done = count.get('completed', 0)
    pins = {r['job_id'] for r in rows(CAMPAIGN / 'technical_terminal.jsonl')}
    print(f'Main collection (768 cells planned, one attempt per cell)  [{datetime.now(TZ):%d.%m %H:%M} GMT+5]')
    print(f'  valid {done}/{total} ({100*done/max(total,1):.1f}%) | needs_review {count.get("needs_review",0)} | '
          f'technical losses {count.get("failed",0)} (recorded: {len(pins)}) | pending {count.get("pending",0)} | running {count.get("running",0)}')

    ledger = json.loads(LEDGER.read_text()) if LEDGER.exists() else {}
    events = [(e['at'], e.get('actual') or e.get('estimate') or 0) for e in ledger.get('reservations', [])]
    used, nxt = headroom_forecast(events, now)
    print(f'  token window: {used} of {LIMIT} used in last 24 h (headroom {LIMIT-used}, need {NEED} to start)')
    print('  next batch can start: ' + ('now' if nxt is not None and nxt <= now + 1 else fmt(nxt) if nxt else 'not within 30 h'))
    per_day = 70  # ~ cells a full daily allowance yields (about 2.2k tokens per cell)
    pend = count.get('pending', 0) + count.get('running', 0)
    d = eta_days(pend, per_day)
    if d is not None:
        print(f'  estimate: about {d:.1f} days of daily allowance left (~{(datetime.now(TZ)+timedelta(days=d)):%d.%m})')

    stop = (RUN_DIR / 'STOP').exists()
    print(f'  STOP file: {"PRESENT (collection halted)" if stop else "no"} | recorded network-gap recoveries: {len(pins)}/30 (auto cap)')
    # newest scheduler log of any kind (LAST_RUN.log is only written when a batch actually ran, so it can be days old)
    logs = [p for p in list(RUN_DIR.glob('DAY_*.log')) + [RUN_DIR / 'LAST_RUN.log'] if p.exists()]
    last_stop = None
    if logs:
        log = max(logs, key=lambda p: p.stat().st_mtime)
        lines = [x for x in log.read_text(encoding='utf-8').splitlines() if x.strip()]
        print(f'  last scheduler line ({log.name}): ' + (lines[-1][:150] if lines else '-'))
        stops = [x for x in lines if ' STOP: ' in x]
        if stops and stops[-1] is lines[-1] or (stops and lines.index(stops[-1]) >= len(lines) - 3):
            last_stop = stops[-1].split(' STOP: ', 1)[1][:200]
    runner = subprocess.run(['pgrep', '-f', 'evaluation.main_document_run|scripts/run_main_day'], capture_output=True).returncode == 0
    print(f'  runner active now: {"yes" if runner else "no"}')
    if sys.platform == 'darwin':
        b = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True).stdout.splitlines()
        print('  power: ' + (b[1].strip()[:90] if len(b) > 1 else '?') + (f'  [{b[0].strip()}]' if b else ''))

    needs = []
    if stop:
        needs.append('STOP file present: find the reason in results/main_run/*.log')
    if last_stop:
        needs.append('RUN STOPPED ITSELF, it will not continue until fixed: ' + last_stop)
    unpinned = count.get('failed', 0) - len(pins)
    if unpinned > 0:
        needs.append(f'{unpinned} failed cell(s) not yet recorded as technical losses (run refuses to start until handled)')
    if len(pins) >= 20:
        needs.append('auto-recovery cap reached: owner decision needed')
    if count.get('exhausted', 0):
        needs.append('exhausted cells present')
    if sys.platform == 'darwin' and 'Battery' in ''.join(subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True).stdout.splitlines()[:1]):
        needs.append('Mac is on battery: it may sleep and pause hourly runs (not a stop by itself)')
    print('  needs a human: ' + ('; '.join(needs) if needs else 'nothing'))


if __name__ == '__main__':
    main()

"""Conservative local Groq token ledger, used only under the provider lock.

This estimates local consumption, not the provider's live account balance.
Historical gaps block collection until they age out. No keys or prompts are stored.
"""
from datetime import datetime, timezone
import math
from pathlib import Path
import time

from evaluation.budget import BudgetExceeded
from sandbox.storage import atomic_json, read_jsonl


DAY = 86400


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Quota history requires timezone-aware timestamps')
    return result.timestamp()


def request_estimate(system, user, max_tokens):
    """Byte-based conservative input estimate + output cap + template allowance.

    This is not an exact model tokenizer. Actual usage is reconciled; unexpected
    overruns stop further dispatch. Cached tokens are deliberately not discounted.
    """
    if type(max_tokens) is not int or max_tokens < 1:
        raise ValueError('Invalid output token cap')
    return len(system.encode('utf-8')) + len(user.encode('utf-8')) + max_tokens + 256


def history(root, provider='groq'):
    """Import previous usage once, without counting diagnostics and metadata twice."""
    import json
    root = Path(root)
    requests = read_jsonl(root/'_providers'/provider/'requests.jsonl')
    events = []
    mapped = 0
    for directory in sorted(root.iterdir()) if root.exists() else []:
        config_path = directory/'config.json'
        if not config_path.exists():
            continue
        config = json.loads(config_path.read_text())
        if config.get('provider') != provider:
            continue
        reservations = read_jsonl(directory/'requests.jsonl')
        if not reservations:
            continue
        mapped += len(reservations)
        observed = 0
        unknown = False
        for name in ('parser_agent_calls.jsonl', 'admin_agent_calls.jsonl'):
            for row in read_jsonl(directory/name):
                stages = [row] if name.startswith('parser') else row.get('decision_stages', [])
                for stage in stages:
                    evidence = stage.get('diagnostics') or [stage]
                    for item in evidence:
                        usage = item.get('metadata', {}).get('usage') or {}
                        tokens = usage.get('total_tokens')
                        if type(tokens) is int and tokens >= 0:
                            events.append({'at': timestamp(row['timestamp']), 'tokens': tokens})
                            observed += 1
                        elif item.get('http_status') == 429:
                            observed += 1  # Rejected request, no generated response usage.
                        elif 'http_status' in item:
                            observed += 1
                            unknown = True
        if observed != len(reservations) or unknown:
            # Exact missing request timestamps may be unavailable in older logs.
            events.append({'at': max(timestamp(r['timestamp']) for r in reservations), 'unknown': True})
    if mapped != len(requests):
        if requests:
            events.append({'at': max(timestamp(r['timestamp']) for r in requests), 'unknown': True})
        else:
            raise ValueError('Campaign and provider request history disagree')
    return {'version': 1, 'origin_requests': len(requests), 'baseline': events,
            'reservations': [], 'blocked_until': 0}


class TokenQuota:
    def __init__(self, provider_dir, daily=160000, minute=6400, clock=time.time, sleep=time.sleep):
        if type(daily) is not int or type(minute) is not int or not (1 <= daily <= 160000 and 1 <= minute <= 6400):
            raise ValueError('Groq planning caps must be <=160000/day and <=6400/minute')
        self.directory = Path(provider_dir)
        if self.directory.name != 'groq':
            raise ValueError('Token guard currently supports only Groq')
        self.path = self.directory/'token_quota.json'
        self.daily, self.minute, self.clock, self.sleep = daily, minute, clock, sleep
        import json
        self.state = json.loads(self.path.read_text()) if self.path.exists() else history(self.directory.parent.parent)
        if self.state.get('version') != 1:
            raise ValueError('Unsupported quota ledger version')
        self.validate_state()
        self.verify_request_count()

    def validate_state(self):
        def nonnegative(value):
            return type(value) in (int, float) and math.isfinite(value) and value >= 0
        if (type(self.state.get('origin_requests')) is not int or self.state['origin_requests'] < 0
                or not nonnegative(self.state.get('blocked_until'))):
            raise ValueError('Invalid quota ledger counters')
        for field in ('baseline', 'reservations'):
            if not isinstance(self.state.get(field), list):
                raise ValueError('Invalid quota ledger events')
            for row in self.state[field]:
                if not isinstance(row, dict) or not nonnegative(row.get('at')):
                    raise ValueError('Invalid quota event time')
                required = ('estimate',) if field == 'reservations' else (() if row.get('unknown') is True else ('tokens',))
                if any(type(row.get(k)) is not int or row[k] < 0 for k in required):
                    raise ValueError('Invalid quota event amount')
                if 'actual' in row and (type(row['actual']) is not int or row['actual'] < 0):
                    raise ValueError('Invalid quota actual usage')
                if 'settled_at' in row and (not nonnegative(row['settled_at']) or row['settled_at'] < row['at']):
                    raise ValueError('Invalid quota settlement time')

    def verify_request_count(self):
        expected = self.state['origin_requests'] + len(self.state['reservations'])
        actual = len(read_jsonl(self.directory/'requests.jsonl'))
        if actual != expected:
            raise BudgetExceeded('untracked_requests_budget_exhausted: inspect quota ledger before resuming')

    def save(self):
        atomic_json(self.path, self.state)

    def status(self):
        now = self.clock()
        events = self.state['baseline']
        unknown_until = max((e['at']+DAY for e in events if e.get('unknown')), default=0)
        daily = sum(e.get('tokens', 0) for e in events if e['at'] > now-DAY)
        minute = sum(e.get('tokens', 0) for e in events if e['at'] > now-60)
        for r in self.state['reservations']:
            # Count from settlement time so an in-flight request cannot age out early.
            at = r.get('settled_at', r['at'])
            if at > now-DAY:
                daily += r.get('actual', r['estimate'])
            if at > now-60:
                minute += max(r['estimate'], r.get('actual', 0))
        return {'rolling_24h_tokens': daily, 'rolling_minute_tokens': minute,
                'daily_limit': self.daily, 'minute_limit': self.minute,
                'unknown_history_until': unknown_until if unknown_until > now else None,
                'provider_pause_until': self.state['blocked_until'] if self.state['blocked_until'] > now else None}

    def ensure_daily(self, amount):
        self.verify_request_count()
        state = self.status()
        if state['unknown_history_until'] or state['provider_pause_until']:
            raise BudgetExceeded('provider_token_budget_exhausted: quota pause or incomplete recent history')
        if state['rolling_24h_tokens'] + amount > self.daily:
            raise BudgetExceeded('provider_token_budget_exhausted: rolling 24h planning cap')

    def reserve(self, estimate, request_reserve):
        if type(estimate) is not int or estimate < 1 or estimate > self.minute:
            raise BudgetExceeded('request_token_budget_exhausted: request estimate exceeds minute planning cap')
        self.ensure_daily(estimate)
        while self.status()['rolling_minute_tokens'] + estimate > self.minute:
            # Bounded waits, with a progress line before each; no busy polling.
            print('Quota guard: waiting up to 60 seconds for minute token allowance.', flush=True)
            self.sleep(60)
            self.ensure_daily(estimate)
        request_reserve()  # Existing campaign/RPD/RPM reservations remain authoritative.
        record = {'at': self.clock(), 'estimate': estimate}
        self.state['reservations'].append(record)
        self.save()  # Durable before HTTP; a crash leaves the full reservation charged.
        return len(self.state['reservations'])-1

    def settle(self, ticket, evidence):
        if ticket is None:
            return
        record = self.state['reservations'][ticket]
        if 'settled_at' in record:
            return
        usage = evidence.get('metadata', {}).get('usage') or {}
        actual = usage.get('total_tokens')
        now = self.clock()
        if type(actual) is int and actual >= 0:
            record['actual'] = actual
            if actual > record['estimate']:
                self.state['blocked_until'] = max(self.state['blocked_until'], now+DAY)
        record['http_status'] = evidence.get('http_status')
        record['settled_at'] = now
        if evidence.get('http_status') == 429:
            # Frozen diagnostics lack retry headers. A 24h hold is intentionally
            # conservative; do not guess a reset or keep probing the provider.
            self.state['blocked_until'] = max(self.state['blocked_until'], now+DAY)
        self.save()

    def display(self):
        state = self.status()
        for field in ('unknown_history_until', 'provider_pause_until'):
            if state[field]:
                state[field] = datetime.fromtimestamp(state[field], timezone.utc).isoformat()
        return state

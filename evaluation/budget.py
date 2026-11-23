"""Persistent request reservations. Provider lock must be held by the caller."""
from datetime import datetime, timezone
from pathlib import Path
import time

from sandbox.storage import append_jsonl, read_jsonl, utc_now


class BudgetExceeded(RuntimeError):
    pass


class RequestBudget:
    def __init__(self, campaign_dir, provider_dir, maximum=60, daily_limit=1000, rpm=20):
        if min(maximum, daily_limit, rpm) < 1:
            raise ValueError('Positive request limits required')
        self.path = Path(campaign_dir)/'requests.jsonl'
        self.provider_path = Path(provider_dir)/'requests.jsonl'
        self.maximum, self.daily_limit, self.rpm = maximum, daily_limit, rpm
        self.used = len(read_jsonl(self.path))

    def reserve(self):
        if self.used >= self.maximum:
            raise BudgetExceeded('request_budget_exhausted')
        today = datetime.now(timezone.utc).date().isoformat()
        records = read_jsonl(self.provider_path)
        if sum(r['timestamp'].startswith(today) for r in records) >= self.daily_limit:
            raise BudgetExceeded('provider_daily_budget_exhausted')
        recent = [r['reserved_at'] for r in records if time.time()-r['reserved_at'] < 60]
        if len(recent) >= self.rpm:
            time.sleep(max(0, min(60, 60-(time.time()-recent[-self.rpm]))))
        record = {'timestamp': utc_now(), 'reserved_at': time.time()}
        # A crash can consume an unused reservation; never silently exceed a budget.
        append_jsonl(self.provider_path, record)
        append_jsonl(self.path, record)
        self.used += 1

"""Tokenizer-based reservations with precise waits; compatible with the v1 ledger.

Existing usage, full output reservations, daily ceilings and 429 holds remain.
No provider tokenizer/template equivalence is assumed: input gets 20% + 256
tokens of headroom, checked against retained provider usage before adoption.
"""
from functools import lru_cache
import hashlib
from importlib.metadata import version
import math
import os
from pathlib import Path

from evaluation.budget import BudgetExceeded
from evaluation.token_quota import TokenQuota as LegacyQuota

ROOT = Path(__file__).resolve().parents[1]
VERSION = '0.14.0'
ENCODING = 'o200k_harmony'
VOCAB_URL = 'https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken'
VOCAB_SHA256 = '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d'
CACHE = ROOT / 'backups/tokenizer_cache'
CACHE_FILE = CACHE / hashlib.sha1(VOCAB_URL.encode()).hexdigest()


@lru_cache(maxsize=1)
def tokenizer():
    # Explicit setup must populate this verified cache. Preview/tests never
    # silently download data, and prompt text never leaves this process.
    if version('tiktoken') != VERSION:
        raise ValueError('Install the pinned optional requirements-quota.txt')
    if not CACHE_FILE.exists() or hashlib.sha256(CACHE_FILE.read_bytes()).hexdigest() != VOCAB_SHA256:
        raise ValueError('Verified local tokenizer cache required; see QUOTA_GUARD_V2.md')
    import tiktoken
    previous = os.environ.get('TIKTOKEN_CACHE_DIR')
    os.environ['TIKTOKEN_CACHE_DIR'] = str(CACHE)
    try:
        return tiktoken.get_encoding(ENCODING)
    finally:
        if previous is None:
            os.environ.pop('TIKTOKEN_CACHE_DIR', None)
        else:
            os.environ['TIKTOKEN_CACHE_DIR'] = previous


def tokenizer_profile():
    tokenizer()
    return {'package': 'tiktoken', 'version': VERSION, 'encoding': ENCODING,
            'vocab_sha256': VOCAB_SHA256, 'input_margin_ratio': 1.2,
            'template_allowance': 256, 'output_reserve': 'full unchanged output cap',
            'minute_settlement': 'max(reservation, actual); unchanged from v1'}


def input_estimate(system, user):
    enc = tokenizer()
    count = len(enc.encode_ordinary(system)) + len(enc.encode_ordinary(user))
    return math.ceil(count * 1.2) + 256


def request_estimate(system, user, max_tokens):
    if type(max_tokens) is not int or max_tokens < 1:
        raise ValueError('Invalid output token cap')
    return input_estimate(system, user) + max_tokens


class TokenQuota(LegacyQuota):
    def reserve(self, estimate, request_reserve):
        if type(estimate) is not int or not 1 <= estimate <= self.minute:
            raise BudgetExceeded('request_token_budget_exhausted: token estimate exceeds minute planning cap')
        self.ensure_daily(estimate)
        while self.status()['rolling_minute_tokens'] + estimate > self.minute:
            now = self.clock()
            expiries = [e['at'] + 60 for e in self.state['baseline']
                        if e.get('tokens', 0) > 0 and e['at'] + 60 > now]
            expiries += [r.get('settled_at', r['at']) + 60 for r in self.state['reservations']
                         if max(r['estimate'], r.get('actual', 0)) > 0
                         and r.get('settled_at', r['at']) + 60 > now]
            if not expiries:
                raise ValueError('Minute usage has no corresponding expiry')
            delay = min(60, max(.01, min(expiries) - now + .01))
            print(f'Quota guard v2: waiting {delay:.2f}s for minute token allowance.', flush=True)
            self.sleep(delay)
            self.ensure_daily(estimate)
        # Delegate durable accounting unchanged. The old wait branch cannot be
        # reached under the provider lock after the check above with a stable clock.
        return super().reserve(estimate, request_reserve)

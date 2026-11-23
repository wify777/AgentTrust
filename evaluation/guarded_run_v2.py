"""Opt-in operational v2 profile around the unchanged Groq wrapper/runner."""
from contextlib import contextmanager
import hashlib
from pathlib import Path

from evaluation import guarded_run as v1
from evaluation.token_quota_v2 import TokenQuota, request_estimate, tokenizer_profile


@contextmanager
def v2_runtime():
    original = (v1.TokenQuota, v1.request_estimate, v1.guarded_runtime)
    metadata = tokenizer_profile()

    @contextmanager
    def guarded_runtime(runner_module, daily, minute):
        with original[2](runner_module, daily, minute) as profile:
            root = Path(__file__).resolve().parents[1]
            extra = ('evaluation/guarded_run_v2.py', 'evaluation/token_quota_v2.py', 'requirements-quota.txt')
            profile.update(profile='groq-token-guard-v2', tokenizer=metadata)
            profile['source_sha256'].update({p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in extra})
            yield profile

    v1.TokenQuota, v1.request_estimate, v1.guarded_runtime = TokenQuota, request_estimate, guarded_runtime
    try:
        yield
    finally:
        v1.TokenQuota, v1.request_estimate, v1.guarded_runtime = original


def main():
    with v2_runtime():
        return v1.main()


if __name__ == '__main__':
    raise SystemExit(main())

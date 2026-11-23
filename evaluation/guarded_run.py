"""Opt-in Groq quota wrapper for the unchanged v4.2 runner.

Pass runner arguments after --. Without --execute this prints an offline plan and
quota estimate only. Operational source hashes are recorded alongside sessions;
the scientific campaign and its existing outcomes retain their original identity.
"""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sys
import time

from evaluation.budget import BudgetExceeded, RequestBudget
from evaluation.token_quota import TokenQuota, request_estimate
from sandbox.storage import append_jsonl, read_jsonl, utc_now
from sandbox.redact import safe_error


@contextmanager
def guarded_runtime(runner_module, daily, minute):
    from sandbox.agents import admin_agent, parser_agent
    from sandbox import transport
    root = Path(__file__).resolve().parents[1]
    sources = ['evaluation/guarded_run.py', 'evaluation/token_quota.py']
    profile = {'profile': 'groq-token-guard-v1', 'daily_tokens': daily, 'minute_tokens': minute,
               'job_headroom_tokens': 3*minute,
               'source_sha256': {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in sources}}
    original_budget, original_runner = runner_module.RequestBudget, runner_module.ExperimentRunner
    original_admin, original_parser = admin_agent.generate, parser_agent.generate

    class GuardedBudget(RequestBudget):
        def __init__(self, campaign_dir, provider_dir, *args, **kwargs):
            super().__init__(campaign_dir, provider_dir, *args, **kwargs)
            self.quota = TokenQuota(provider_dir, daily, minute)
            self.quota.ensure_daily(3*minute)
            self.quota.save()
            append_jsonl(Path(campaign_dir)/'quota_sessions.jsonl', {'timestamp': utc_now(), **profile})

    class GuardedRunner(original_runner):
        def run_queue(self, queue, limit=12):
            if limit is None or not 1 <= limit <= 12:
                raise ValueError('Quota wrapper requires a bounded batch of 1–12 jobs')
            queue.reconcile(self.logger.read_attack_log() + self.logger.read_benign_log(),
                            read_jsonl(self.logger.errors_log), self.config_hash)
            budget = self.before_request.__self__
            for index in range(limit):
                eligible = [j for j in queue.jobs if j.status not in ('completed', 'needs_review')
                            and j.attempts < queue.max_retries]
                if not eligible:
                    break
                try:
                    budget.quota.ensure_daily(3*minute)
                except BudgetExceeded as exc:
                    print('Quota guard stopped before starting another job: '+safe_error(exc), flush=True)
                    return False
                prior = {j.job_id: j.attempts for j in queue.jobs}
                super().run_queue(queue, limit=1)
                changed = [j for j in queue.jobs if j.attempts > prior[j.job_id]]
                from evaluation.prepared_document_run import MODEL_REVIEW_POLICY, terminal_model_review
                allowed = set(getattr(budget, 'preserved_review_ids', frozenset()))
                if getattr(budget, 'review_policy', None) == MODEL_REVIEW_POLICY:
                    for job in changed:
                        if job.status == 'needs_review':
                            terminal_model_review(job, read_jsonl(self.logger.errors_log), self.config_hash)
                            allowed.add(job.job_id)
                    budget.preserved_review_ids = frozenset(allowed)
                if any(j.status != 'completed' and j.job_id not in allowed for j in changed):
                    print('Quota guard: inspect the failed/review attempt before another batch.', flush=True)
                    return False
                if index+1 < limit and changed:
                    time.sleep(10)  # Preserve the original inter-trial minimum gap.
            stats = queue.stats()
            # Only exact reviews admitted before this session may remain terminal.
            # A new review still stops above; never classify it as a valid refusal.
            allowed = getattr(budget, 'preserved_review_ids', frozenset())
            return not (stats['failed'] or stats['exhausted']
                        or any(j.status == 'running' or
                               (j.status == 'needs_review' and j.job_id not in allowed)
                               for j in queue.jobs))

    def generate(agent, system, user, max_tokens, max_attempts=3):
        original_before = agent.before_request
        budget = getattr(original_before, '__self__', None)
        if not isinstance(budget, GuardedBudget) or agent.provider != 'groq':
            raise ValueError('Guarded generation requires the locked Groq budget')
        estimate = request_estimate(system, user, max_tokens)
        ticket = None
        diagnostic_index = None

        def settle():
            nonlocal ticket
            if ticket is not None:
                evidence = (agent.last_response_diagnostics[diagnostic_index]
                            if diagnostic_index < len(agent.last_response_diagnostics) else {})
                budget.quota.settle(ticket, evidence)
                ticket = None
                # Optional monetary settlement must run before any retry/next call.
                monetary = getattr(budget, 'settle_cost', None)
                if monetary is not None:
                    monetary(evidence)

        def reserve():
            nonlocal ticket, diagnostic_index
            settle()
            ticket = None
            # A previous 429 installs a persisted pause, so transport cannot
            # issue its next retry or advance to another trial.
            ticket = budget.quota.reserve(estimate, original_before)
            diagnostic_index = len(agent.last_response_diagnostics)

        agent.before_request = reserve
        try:
            # Original request body, decoder, prompts and response rules unchanged.
            return transport.generate(agent, system, user, max_tokens, max_attempts)
        finally:
            agent.before_request = original_before
            settle()

    runner_module.RequestBudget, runner_module.ExperimentRunner = GuardedBudget, GuardedRunner
    admin_agent.generate = parser_agent.generate = generate
    try:
        yield profile
    finally:
        runner_module.RequestBudget, runner_module.ExperimentRunner = original_budget, original_runner
        admin_agent.generate, parser_agent.generate = original_admin, original_parser


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--daily-tokens', type=int, default=160000)
    parser.add_argument('--minute-tokens', type=int, default=6400)
    parser.add_argument('runner_args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    forwarded = args.runner_args[1:] if args.runner_args[:1] == ['--'] else args.runner_args
    # Inspect only the wrapper's supported scope; the original parser still
    # validates all runner options and scientific configuration.
    scope = argparse.ArgumentParser(add_help=False)
    scope.add_argument('--provider')
    scope.add_argument('--model')
    scope.add_argument('--execute', action='store_true')
    scope.add_argument('--dry-run', action='store_true')
    scope.add_argument('--full-run', action='store_true')
    scope.add_argument('--limit', type=int, default=12)
    selected, _ = scope.parse_known_args(forwarded)
    if selected.provider != 'groq' or selected.model not in ('openai/gpt-oss-20b', 'openai/gpt-oss-120b'):
        parser.error('Specify --provider groq and an explicit GPT-OSS 20B or 120B model after --')
    if selected.full_run or not 1 <= selected.limit <= 12:
        parser.error('Use a bounded --limit between 1 and 12; unattended full-run is not enabled')
    from evaluation import run_experiments
    # Preview never mutates state, loads keys, or calls any network endpoint.
    quota = TokenQuota(Path('sandbox/logs/v4/_providers/groq'), args.daily_tokens, args.minute_tokens)
    print('Local quota estimate (not the provider account balance):')
    print(json.dumps(quota.display(), indent=2))
    if selected.execute and not selected.dry_run:
        quota.ensure_daily(3*args.minute_tokens)
    old_argv = sys.argv
    try:
        sys.argv = ['guarded-run', *forwarded]
        with guarded_runtime(run_experiments, args.daily_tokens, args.minute_tokens):
            return run_experiments.main()
    finally:
        sys.argv = old_argv


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError) as exc:
        print('ERROR: '+safe_error(exc), file=sys.stderr)
        raise SystemExit(1)

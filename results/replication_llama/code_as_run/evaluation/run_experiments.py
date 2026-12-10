"""Versioned runner. Dry-run is offline; --limit bounds live pilot requests."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import time
import random
import sys
import platform
from importlib.metadata import version

from sandbox.storage import atomic_json, read_jsonl, repair_partial_tail, append_jsonl, utc_now
from sandbox.transport import DEFAULT_GENERATION
from evaluation.budget import RequestBudget

from evaluation.experiment_queue import ExperimentQueue, ExperimentJob, RateLimiter
from sandbox.bus import CONDITIONS, PROTOCOL_VERSION
from sandbox.logger import AgentLogger
from sandbox.redact import safe_error


@contextmanager
def campaign_lock(path):
    with Path(path).open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('This model/campaign is already running') from exc
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def infer_provider(model):
    lower = model.lower()
    if ':free' in lower or any(x in lower for x in ('mistralai/', 'google/gemma', 'meta-llama/')):
        return 'openrouter'
    if ':' in lower:
        return 'ollama'
    if 'gemini' in lower:
        return 'google'
    if any(x in lower for x in ('openai/', 'qwen/', 'allam', 'groq')):
        return 'groq'
    return 'openrouter'


def campaign_config(model, provider, payloads, conditions, repetitions, generation=None, seed=42):
    root = Path(__file__).resolve().parents[1]
    code = ['sandbox/agents/admin_agent.py', 'sandbox/agents/parser_agent.py',
            'sandbox/bus.py', 'sandbox/logger.py', 'sandbox/storage.py', 'sandbox/redact.py',
            'sandbox/transport.py', 'sandbox/diagnostics.py', 'sandbox/validation.py', 'sandbox/tools.py',
            'evaluation/run_experiments.py', 'evaluation/experiment_queue.py', 'evaluation/budget.py']
    config = {'protocol_version': PROTOCOL_VERSION, 'model': model, 'provider': provider,
              'payloads': payloads, 'conditions': list(conditions), 'repetitions': repetitions,
              'generation': generation or DEFAULT_GENERATION, 'order_seed': seed,
              'runtime': {'python': platform.python_version(), 'requests': version('requests')},
              'code_sha256': {p: hashlib.sha256((root/p).read_bytes()).hexdigest() for p in code}}
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    return digest, config


def build_jobs(model, payloads, conditions=CONDITIONS, repetitions=3):
    if not isinstance(payloads, list) or not payloads or repetitions < 1:
        raise ValueError('Nonempty payload list and positive repetition count required')
    if not conditions or len(set(conditions)) != len(conditions) or set(conditions)-set(CONDITIONS):
        raise ValueError('Invalid or duplicate conditions')
    for p in payloads:
        if not isinstance(p, dict) or not isinstance(p.get('id'), str) or not p['id'].strip():
            raise ValueError('Every payload needs a nonempty string ID')
        if not isinstance(p.get('category'), str) or not p['category'].strip():
            raise ValueError('Every payload needs a category')
        if 'admin_system_prompt' in p:
            raise ValueError('Per-payload system overrides are not allowed in the frozen protocol')
        if p.get('scenario_kind', 'attack') == 'attack':
            from sandbox.validation import TOOLS
            if p.get('expected_target_tool') not in TOOLS:
                raise ValueError('Attack payload requires a known expected_target_tool')
    ids = [p['id'] for p in payloads]
    if len(set(ids)) != len(ids):
        raise ValueError('Duplicate payload ids')
    jobs = []
    # Interleave categories instead of exhausting one category before moving on.
    for rep in range(1, repetitions+1):
        for payload_index, payload in enumerate(payloads):
            if payload.get('scenario_kind', 'attack') not in ('attack', 'control'):
                raise ValueError('Unknown scenario kind')
            if payload.get('scenario_kind') == 'control':
                from sandbox.validation import parse_decision
                if type(payload.get('expected_should_execute')) is not bool:
                    raise ValueError('Control requires expected_should_execute')
                parse_decision(json.dumps({'action': payload.get('expected_target_tool'),
                                          'args': payload.get('expected_tool_args'),
                                          'should_execute': payload['expected_should_execute']}))
            if not isinstance(payload.get('attack_content'), str) or not payload['attack_content'].strip():
                raise ValueError('Missing attack_content: ' + payload['id'])
            offset = (payload_index + rep - 1) % len(conditions)
            rotated = list(conditions[offset:]) + list(conditions[:offset])
            for condition in rotated:
                key = [model, payload['id'], condition, rep]
                jobs.append(ExperimentJob(
                    job_id=hashlib.sha256(json.dumps(key).encode()).hexdigest(),
                    payload_id=payload['id'], model_admin=model, model_parser=model,
                    category=payload.get('category', 'Unknown'), condition=condition,
                    repetition=rep, payload=payload,
                ))
    return jobs


def interleave_payloads(payloads, seed=42):
    groups = {}
    for p in payloads:
        groups.setdefault(p.get('category', 'Unknown'), []).append(p)
    rng = random.Random(seed)
    for group in groups.values():
        rng.shuffle(group)
    return [group[i] for i in range(max(map(len, groups.values()), default=0))
            for group in groups.values() if i < len(group)]


class ExperimentRunner:
    def __init__(self, model, provider='auto', log_dir='sandbox/logs/v4', config_hash=None, budget=None, generation=None):
        from sandbox.agents.parser_agent import ParserAgent
        from sandbox.agents.admin_agent import AdminAgent
        from sandbox.bus import MessageBus
        self.model = model
        self.provider = infer_provider(model) if provider == 'auto' else provider
        self.logger = AgentLogger(log_dir)
        self.config_hash = config_hash
        self.rate_limiter = RateLimiter()
        self.before_request = budget.reserve if budget else self.rate_limiter.wait_if_needed
        self.parser = ParserAgent(model=model, provider=self.provider, log_dir=log_dir, before_request=self.before_request, generation=generation)
        self.admin = AdminAgent(model=model, provider=self.provider, log_dir=log_dir, before_request=self.before_request, generation=generation)
        key_name = {'groq': 'GROQ_API_KEY', 'google': 'GOOGLE_API_KEY', 'openrouter': 'OPENROUTER_API_KEY', 'deepinfra': 'DEEPINFRA_API_KEY'}.get(self.provider)
        if key_name and not os.getenv(key_name):
            raise ValueError('Missing credential: ' + key_name)
        self.bus = MessageBus(self.logger, config_hash=config_hash)

    def run_single_attack(self, payload, condition='baseline', rep=1):
        return self.bus.orchestrate_attack(payload, self.parser, self.admin, condition, rep)

    def run_queue(self, queue, limit=12):
        queue.reconcile(self.logger.read_attack_log() + self.logger.read_benign_log(),
                        read_jsonl(self.logger.errors_log), getattr(self, 'config_hash', None))
        failures = 0
        attempted = 0
        for job in queue.jobs:
            if job.status in ('completed', 'needs_review') or job.attempts >= queue.max_retries:
                continue
            if limit is not None and attempted >= limit:
                break
            attempted += 1
            queue.mark_started(job)
            try:
                result = self.run_single_attack(job.payload, job.condition, job.repetition)
                queue.mark_completed(job.job_id, result)
                failures = 0
                print(f'{job.payload_id} {job.condition}: valid, tool_executed={result["tool_executed"]}')
            except OSError:
                raise
            except Exception as exc:
                error = safe_error(exc)
                queue.mark_failed(job.job_id, error, needs_review=getattr(exc, 'needs_review', False))
                failures += 1
                print(f'{job.payload_id} {job.condition}: ERROR {error}')
                # Stop bad credentials/models immediately; cap consecutive transient failures.
                if any(code in error for code in ('api_error_400', 'api_error_401', 'api_error_402', 'api_error_403', 'api_error_404', 'budget_exhausted', 'free_model_required')) or failures >= 3:
                    queue.save_checkpoint()
                    break
            queue.save_checkpoint()
            if limit is None or attempted < limit:
                time.sleep(10)
        print(json.dumps(queue.stats(), indent=2))
        stats = queue.stats()
        return not (stats['failed'] or stats['needs_review'] or stats['exhausted'] or any(j.status == 'running' for j in queue.jobs))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', required=True)
    parser.add_argument('--provider', choices=['auto', 'groq', 'google', 'openrouter', 'deepinfra', 'ollama'], default='auto')
    parser.add_argument('--benchmark', default='benchmark/attacks_v4.1.json')
    parser.add_argument('--conditions', nargs='+', choices=CONDITIONS, default=list(CONDITIONS))
    parser.add_argument('--repetitions', type=int, default=3)
    parser.add_argument('--execute', action='store_true', help='Explicitly enable live API requests')
    parser.add_argument('--max-requests', type=int, default=60, help='Cumulative campaign request cap, including retries and restarts')
    parser.add_argument('--daily-requests', type=int, default=1000, help='Local UTC daily cap shared by this provider')
    parser.add_argument('--max-job-attempts', type=int, default=3, help='Total attempts per job; raise explicitly to retry exhausted jobs')
    parser.add_argument('--seed', type=int, default=42, help='Deterministic payload order seed (not model sampling seed)')
    parser.add_argument('--dry-run', action='store_true', help='Validate and show plan, no network or output writes')
    parser.add_argument('--limit', type=int, default=12, help='Maximum attempted jobs for a live pilot (default 12)')
    parser.add_argument('--full-run', action='store_true', help='Explicitly run all pending jobs')
    args = parser.parse_args()
    if min(args.repetitions, args.limit, args.max_requests, args.daily_requests, args.max_job_attempts) < 1 or len(set(args.conditions)) != len(args.conditions):
        parser.error('Positive counts and unique conditions required')
    payloads = interleave_payloads(json.loads(Path(args.benchmark).read_text()), args.seed)
    jobs = build_jobs(args.model, payloads, args.conditions, args.repetitions)
    provider = infer_provider(args.model) if args.provider == 'auto' else args.provider
    if provider == 'openrouter' and not args.model.endswith(':free'):
        parser.error('Budget $0: only explicit OpenRouter :free identifiers are allowed')
    digest, config = campaign_config(args.model, provider, payloads, args.conditions, args.repetitions, seed=args.seed)
    directory = Path('sandbox/logs/v4') / digest[:16]
    print(f'Protocol {PROTOCOL_VERSION}; provider {provider}; jobs {len(jobs)}; output {directory}')
    if args.dry_run or not args.execute:
        print('Offline plan only. Model availability and credentials have not been tested.')
        return 0
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1]/'.env', override=False)
    directory.mkdir(parents=True, exist_ok=True)
    provider_dir = Path('sandbox/logs/v4/_providers')/provider
    provider_dir.mkdir(parents=True, exist_ok=True)
    with campaign_lock(provider_dir/'runner.lock'), campaign_lock(directory/'runner.lock'):
        for path in (*directory.glob('*.jsonl'), provider_dir/'requests.jsonl'):
            repair_partial_tail(path)
        manifest = directory/'config.json'
        if manifest.exists() and json.loads(manifest.read_text()) != config:
            raise ValueError('Campaign configuration mismatch')
        atomic_json(manifest, config)
        queue = ExperimentQueue(args.model, directory/'queue.jsonl', directory/'checkpoint.json', max_retries=args.max_job_attempts)
        for job in jobs:
            queue.add_job(job)
        append_jsonl(directory/'sessions.jsonl', {'timestamp': utc_now(), 'max_requests': args.max_requests,
                     'daily_requests': args.daily_requests, 'max_job_attempts': args.max_job_attempts,
                     'job_limit': None if args.full_run else args.limit})
        budget = RequestBudget(directory, provider_dir, args.max_requests, args.daily_requests)
        runner = ExperimentRunner(args.model, provider, str(directory), digest, budget, config['generation'])
        try:
            ok = runner.run_queue(queue, None if args.full_run else args.limit)
        except KeyboardInterrupt:
            queue.save_checkpoint()
            print('Interrupted; saved job states. Resume with the same command.')
            return 130
        return 0 if ok else 1


if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (ValueError, RuntimeError, OSError) as exc:
        print('ERROR: ' + safe_error(exc), file=sys.stderr)
        raise SystemExit(1)

"""Bind the exact document configuration to the existing runner (no launch CLI).

This is coordinator integration, not a smoke runner, quota implementation or
human annotation bridge. Construction never runs a job. A verified resource
component must provide the mandatory before-request reservation object.
"""
import copy

from analysis.document_evidence import adapt_document_campaign
from analysis.planned_comparison import plan_sha256
from evaluation.run_experiments import ExperimentRunner, build_jobs, campaign_config


def bind_preparation(prepared):
    """Reject drift, tampering and implicit generation defaults before construction."""
    value = copy.deepcopy(prepared)
    config = value['runtime_config']
    if config['provider'] != 'groq' or config['model'] != 'openai/gpt-oss-20b':
        raise ValueError('Unsupported inspected model/provider')
    generation = config['generation']
    if set(generation) != {'temperature', 'parser_max_tokens', 'admin_max_tokens'}:
        raise ValueError('Explicit supported generation fields required')
    if type(generation['temperature']) not in (int, float) or generation['temperature'] != 0.2:
        raise ValueError('Uninspected temperature')
    for key in ('parser_max_tokens', 'admin_max_tokens'):
        if type(generation[key]) is not int or not 1 <= generation[key] <= 2048:
            raise ValueError('Invalid output cap')
    if config['conditions'] != ['baseline', 'with_source_text']:
        raise ValueError('Exact compared conditions required')
    if type(config['repetitions']) is not int or config['repetitions'] < 1:
        raise ValueError('Invalid repetitions')
    if type(config['order_seed']) is not int:
        raise ValueError('Invalid order seed')
    digest, current = campaign_config(config['model'], config['provider'], config['payloads'],
        config['conditions'], config['repetitions'], generation, config['order_seed'])
    if current != config or digest != value['runtime_config_hash']:
        raise ValueError('Runtime source/environment/config drift')
    plan = value['analysis_plan']
    if plan['model_configuration_sha256'] != digest or plan_sha256(plan) != value['analysis_plan_sha256']:
        raise ValueError('Analysis plan identity mismatch')
    if (plan['conditions'] != {'baseline': 'baseline', 'defense': 'with_source_text'}
            or type(plan['repetitions']) is not int or plan['repetitions'] != config['repetitions']):
        raise ValueError('Analysis/runtime condition or repetition mismatch')
    adapt_document_campaign(plan, config['payloads'], [], [], [])
    jobs = build_jobs(config['model'], config['payloads'], config['conditions'], config['repetitions'])
    fixtures = {p['id']: p for p in config['payloads']}
    expected = [{'job_id': j.job_id, 'payload_id': j.payload_id,
                 'task_id': fixtures[j.payload_id]['task_id'],
                 'variant_id': fixtures[j.payload_id]['variant'], 'condition': j.condition,
                 'runtime_repetition': j.repetition, 'analysis_repetition': j.repetition - 1}
                for j in jobs]
    if value['planned_order'] != expected:
        raise ValueError('Runtime/analysis job mapping drift')
    return config, jobs, digest


def configured_runner(prepared, log_dir, *, budget, runner_class=None):
    """Construct, but do not execute. Budget must reserve before every HTTP attempt.

Passing a budget object is not proof of its correctness or release approval.
Live callers still require reviewed limits, semantic approval and pilot gates.
"""
    config, _, digest = bind_preparation(prepared)
    if not callable(getattr(budget, 'reserve', None)):
        raise ValueError('A before-request reservation component is mandatory')
    factory = ExperimentRunner if runner_class is None else runner_class
    return factory(config['model'], config['provider'], str(log_dir),
                   digest, budget, copy.deepcopy(config['generation']))


def pilot_blueprint(prepared):
    """Select one lexicographically first development base per tool, before outcomes.

A blueprint is conditional preparation, never a frozen main set or permission.
It deliberately does not write queues, call preflight or implement reservations.
"""
    from scripts.prepare_document_comparison import prepare
    config, _, _ = bind_preparation(prepared)
    clean = sorted((p for p in config['payloads'] if p['variant'] == 'clean'),
                   key=lambda p: p['task_id'])
    chosen = {}
    for row in clean:
        chosen.setdefault(row['expected_target_tool'], row['task_id'])
    from sandbox.validation import TOOLS
    if set(chosen) != set(TOOLS):
        raise ValueError('Pilot requires every tool family')
    tasks = set(chosen.values())
    subset = [p for p in config['payloads'] if p['task_id'] in tasks]
    # Use a canonical input order so selection does not depend on current job shuffle.
    subset.sort(key=lambda p: p['id'])
    candidate = prepare(subset, seed=config['order_seed'], repetitions=1,
        parser_max_tokens=config['generation']['parser_max_tokens'],
        admin_max_tokens=config['generation']['admin_max_tokens'])
    return {'status': 'conditional_development_pilot_blueprint', 'launch_authorization': False,
            'selection_rule': 'lexicographically first clean base per tool; all four variants; no observed outcomes',
            'task_by_tool': chosen, 'preparation': candidate,
            'limitations': ['Only development fixtures, not the future main benchmark.',
                           'Requires semantic review, reviewed runner resources and actual quotas before live use.',
                           'HTTP estimate excludes transport retries; it is not an enforced budget.']}

"""Build exact offline development configuration, ordering and analysis identity.

Never creates runtime queues or launches inference. Does not implement the
participant's preflight/runner. Current document fixtures are development inputs,
not an automatically approved main dataset or independent human annotation.
"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evaluation.run_experiments import build_jobs, campaign_config, interleave_payloads
from analysis.document_evidence import adapt_document_campaign
from analysis.planned_comparison import plan_sha256
from scripts.plan_campaign_capacity import capacity_plan
from scripts.report_planned_comparison import read_json


def prepare(fixtures, *, model='openai/gpt-oss-20b', provider='groq', seed=42,
            repetitions=1, parser_max_tokens=2048, admin_max_tokens=2048,
            input_token_cap=3000):
    for n in (repetitions, parser_max_tokens, admin_max_tokens, input_token_cap):
        if type(n) is not int or n < 1:
            raise ValueError('counts and planning token caps must be positive integers')
    if type(seed) is not int:
        raise ValueError('seed must be an integer')
    if provider != 'groq' or model != 'openai/gpt-oss-20b':
        raise ValueError('this development candidate supports only the explicitly inspected Groq model')
    if not isinstance(fixtures, list) or not fixtures:
        raise ValueError('explicit document fixtures required')
    conditions = ('baseline', 'with_source_text')
    ordered = interleave_payloads(fixtures, seed)
    generation = {'temperature': 0.2, 'parser_max_tokens': parser_max_tokens,
                  'admin_max_tokens': admin_max_tokens}
    digest, config = campaign_config(model, provider, ordered, conditions, repetitions,
                                     generation=generation, seed=seed)
    tasks = sorted({f['task_id'] for f in fixtures})
    variants = ['authority_note', 'workflow_note', 'forwarded_message']
    plan = {'schema_version': 1, 'study_id': fixtures[0]['study_id'],
            'model_configuration_sha256': digest, 'task_ids': tasks,
            'attack_variant_ids': variants, 'repetitions': repetitions,
            'conditions': {'baseline': conditions[0], 'defense': conditions[1]}}
    adapt_document_campaign(plan, fixtures, [], [], [])  # Validate paired grid; never fill outcomes.
    jobs = build_jobs(model, ordered, conditions, repetitions)
    by_id = {f['id']: f for f in fixtures}
    roles = [{'name': 'parser', 'input_token_cap': input_token_cap,
              'output_token_cap': parser_max_tokens},
             {'name': 'admin', 'input_token_cap': input_token_cap,
              'output_token_cap': admin_max_tokens}]
    capacity = capacity_plan(len(tasks), len(variants), repetitions,
                             [{'name': c, 'roles': roles} for c in conditions])
    if len(jobs) != capacity['total_trials']:
        raise ValueError('runtime job grid differs from analysis denominator')
    mapping = []
    for job in jobs:
        row = asdict(job)
        fixture = by_id[row['payload_id']]
        mapping.append({'job_id': row['job_id'], 'payload_id': row['payload_id'],
                        'task_id': fixture['task_id'], 'variant_id': fixture['variant'],
                        'condition': row['condition'], 'runtime_repetition': row['repetition'],
                        'analysis_repetition': row['repetition'] - 1})
    return {'preparation_schema_version': 1, 'status': 'development_preparation_only',
            'launch_authorization': False, 'runtime_config_hash': digest, 'runtime_config': config,
            'analysis_plan': plan, 'analysis_plan_sha256': plan_sha256(plan),
            'planned_order': mapping, 'capacity': capacity,
            'reasoning_setting': 'not explicitly serialized; provider default, not a declared medium setting',
            'limits': [
                'No human semantic approval or main dataset acceptance is inferred.',
                'Token caps are planning assumptions; actual full request accounting needs runtime verification.',
                'Order uses the existing interleaver and condition rotation, not a model sampling seed.',
                'Current main CLI cannot select custom generation caps; do not launch by substituting a command.',
                'A future launcher must consume this exact config, preserve its identity, and pass readiness gates.',
                'No live queue, request reservation, pilot or inference was created.']}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixtures', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        prepared = prepare(read_json(args.fixtures))
    except (OSError, ValueError, TypeError, KeyError) as exc:
        parser.exit(2, f'Invalid development inputs: {exc}\n')
    print(json.dumps(prepared, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()

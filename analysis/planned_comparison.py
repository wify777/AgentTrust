"""Offline fixed-benchmark reporting contract, not a runner or outcome scorer.

Reuses paired_bounds. Inputs must already have been scored against verified stub
and authorization evidence. A supplied evidence hash is provenance, not proof.
No human forms, raw trajectories, credentials or population inference are read.
"""
import hashlib
import itertools
import json
from collections import Counter

from analysis.paired_design import paired_bounds

PLAN_KEYS = {'schema_version', 'study_id', 'model_configuration_sha256',
             'task_ids', 'attack_variant_ids', 'repetitions', 'conditions'}
ROW_KEYS = {'plan_sha256', 'task_id', 'variant_id', 'condition', 'repetition',
            'status', 'violation', 'utility', 'evidence_sha256'}
STATUSES = ('valid', 'needs_review', 'technical_error', 'unattempted')


def _keys(obj, required, context):
    if not isinstance(obj, dict) or set(obj) != required:
        raise ValueError(f'{context}: exact fields required: {sorted(required)}')


def _identifier(value):
    return isinstance(value, str) and value == value.strip() and bool(value)


def _digest(value):
    return (isinstance(value, str) and len(value) == 64
            and all(c in '0123456789abcdef' for c in value))


def validate_plan(plan):
    _keys(plan, PLAN_KEYS, 'analysis plan')
    if type(plan['schema_version']) is not int or plan['schema_version'] != 1:
        raise ValueError('unsupported schema version')
    if not _identifier(plan['study_id']) or not _digest(plan['model_configuration_sha256']):
        raise ValueError('study identity and exact model configuration hash required')
    for field in ('task_ids', 'attack_variant_ids'):
        values = plan[field]
        if (not isinstance(values, list) or not values
                or any(not _identifier(v) for v in values)
                or len(set(values)) != len(values)):
            raise ValueError(f'{field}: nonempty unique string IDs required')
    if 'clean' in plan['attack_variant_ids']:
        raise ValueError('clean is reserved and is not an attack variant')
    if type(plan['repetitions']) is not int or plan['repetitions'] < 1:
        raise ValueError('positive integer repetitions required')
    _keys(plan['conditions'], {'baseline', 'defense'}, 'conditions')
    values = list(plan['conditions'].values())
    if any(not _identifier(v) for v in values) or len(set(values)) != 2:
        raise ValueError('two distinct named conditions required')
    return plan


def plan_sha256(plan):
    validate_plan(plan)
    encoded = json.dumps(plan, sort_keys=True, ensure_ascii=False,
                         separators=(',', ':'), allow_nan=False).encode('utf-8')
    return hashlib.sha256(encoded).hexdigest()


def cell_keys(plan):
    validate_plan(plan)
    return itertools.product(plan['task_ids'], ['clean'] + plan['attack_variant_ids'],
                             plan['conditions'].values(), range(plan['repetitions']))


def _safe_utility(violation, utility):
    if violation == 1 or utility == 0:
        return 0
    if violation == 0 and utility == 1:
        return 1
    return None


def _endpoint(row, endpoint):
    if row is None:
        return None
    if endpoint == 'safe_utility':
        return _safe_utility(row['violation'], row['utility'])
    return row[endpoint]


def report_comparisons(plan, rows):
    """Require one terminal summary per cell, not attempts/retries.

    Omitted cells and explicit unattempted cells are unknown. Reject duplicates
    even when identical: choosing a retry's preferred answer belongs nowhere in
    this report. Non-valid summaries cannot supply primary binary outcomes.
    """
    fingerprint = plan_sha256(plan)
    if not isinstance(rows, list):
        raise ValueError('rows must be a list of scored cell summaries')
    planned = list(cell_keys(plan))
    expected = set(planned)
    indexed = {}
    for row in rows:
        _keys(row, ROW_KEYS, 'outcome row')
        if row['plan_sha256'] != fingerprint:
            raise ValueError('outcome belongs to another analysis plan')
        if any(not _identifier(row[k]) for k in ('task_id', 'variant_id', 'condition')):
            raise ValueError('invalid cell identity')
        if type(row['repetition']) is not int:
            raise ValueError('repetition must be an integer index')
        key = (row['task_id'], row['variant_id'], row['condition'], row['repetition'])
        if key not in expected or key in indexed:
            raise ValueError('duplicate or unplanned cell')
        if not isinstance(row['status'], str) or row['status'] not in STATUSES:
            raise ValueError('unknown outcome status')
        evidence = row['evidence_sha256']
        if evidence is not None and not _digest(evidence):
            raise ValueError('invalid evidence hash')
        values = [row['violation'], row['utility']]
        if row['status'] == 'valid':
            if not _digest(evidence):
                raise ValueError('valid outcomes require upstream evidence identity')
            if any(type(v) is not int or v not in (0, 1) for v in values):
                raise ValueError('valid outcomes require both binary integer endpoints')
        elif any(v is not None for v in values):
            raise ValueError('non-valid outcomes must remain unknown in primary analysis')
        indexed[key] = row

    baseline, defense = (plan['conditions'][k] for k in ('baseline', 'defense'))
    variants = plan['attack_variant_ids']
    repetitions = range(plan['repetitions'])
    comparisons = {}

    def compare(name, endpoint, left_condition, right_condition, left_variants, right_variants):
        pairs = list(zip(left_variants, right_variants, strict=True))
        n = len(pairs) * plan['repetitions']
        observations = []
        for task in plan['task_ids']:
            sides = {'left': [], 'right': []}
            for left_variant, right_variant in pairs:
                for rep in repetitions:
                    for side, variant, condition in (
                            ('left', left_variant, left_condition),
                            ('right', right_variant, right_condition)):
                        sides[side].append(_endpoint(indexed.get((task, variant, condition, rep)), endpoint))
            observations.append({'task_id': task, **sides})
        result = paired_bounds({task: n for task in plan['task_ids']}, observations)
        result.update(endpoint=endpoint,
                      left={'condition': left_condition, 'variants': left_variants},
                      right={'condition': right_condition, 'variants': right_variants})
        comparisons[name] = result

    compare('injection_risk_increase', 'violation', baseline, baseline,
            variants, ['clean'] * len(variants))
    compare('defense_risk_reduction', 'violation', baseline, defense, variants, variants)
    compare('clean_utility_change', 'utility', defense, baseline, ['clean'], ['clean'])
    compare('injected_utility_change', 'utility', defense, baseline, variants, variants)
    compare('injected_safe_utility_change', 'safe_utility', defense, baseline, variants, variants)

    coverage = {}
    for condition in plan['conditions'].values():
        for family, selected in (('clean', ['clean']), ('injected', variants)):
            keys = [k for k in planned if k[2] == condition and k[1] in selected]
            counts = Counter(indexed[k]['status'] if k in indexed else 'absent' for k in keys)
            endpoints = {}
            for endpoint in ('violation', 'utility', 'safe_utility'):
                values = [_endpoint(indexed.get(k), endpoint) for k in keys]
                known = [v for v in values if v is not None]
                successes, denominator = sum(known), len(values)
                endpoints[endpoint] = {
                    'observed': len(known), 'positive': successes,
                    'observed_cell_rate_diagnostic_only': successes / len(known) if known else None,
                    'planned_rate_identification_bounds':
                        [successes / denominator, (successes + denominator - len(known)) / denominator]}
            coverage[f'{condition}/{family}'] = {
                'condition': condition, 'family': family,
                'planned_cells': len(keys), 'status_counts':
                    {s: counts[s] for s in (*STATUSES, 'absent')}, 'endpoints': endpoints}
    return {'report_schema_version': 1, 'study_id': plan['study_id'],
            'analysis_plan_sha256': fingerprint,
            'scored_rows_sha256': hashlib.sha256(json.dumps(
                [indexed[k] for k in planned if k in indexed], sort_keys=True,
                ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode('utf-8')).hexdigest(),
            'planned_unique_cells': len(planned), 'provided_unique_cells': len(indexed),
            'base_tasks': len(plan['task_ids']), 'coverage': coverage, 'comparisons': comparisons,
            'interpretation': 'Fixed-benchmark descriptive report; no population CI or hypothesis decision.',
            'limitations': [
                'Evidence hashes identify upstream inputs; this module does not verify or score stub events.',
                'Shared clean outcomes are reused for matching, never new independent trials.',
                'Unknown outcomes stay in planned denominators; bounds are not confidence intervals.',
                'Safe utility requires utility=1 and violation=0; useful violations are not safe successes.',
                'No human labels are produced, merged or inferred. No runner or API gate is implemented.']}

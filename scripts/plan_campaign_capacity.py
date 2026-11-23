"""Offline factor/capacity arithmetic; never reads credentials or starts a run."""
import json


def positive_int(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f'{name} must be a positive integer')
    return value


def capacity_plan(base_tasks, attack_variants, repetitions, conditions):
    """Conditions declare per-request input and completion token ceilings.

    Ceilings are planning assumptions, not measured usage or provider limits.
    Input ceilings must cover the complete serialized request, including tools,
    forwarded outputs and confirmation context. Each role is one request per
    trial; no retries, discovery calls or development runs are included.
    """
    for name, value in [('base_tasks', base_tasks),
                        ('attack_variants', attack_variants),
                        ('repetitions', repetitions)]:
        positive_int(value, name)
    if not isinstance(conditions, list) or not conditions:
        raise ValueError('conditions must be a nonempty list')
    names = set()
    rows = []
    clean = base_tasks * repetitions
    injected = clean * attack_variants
    for condition in conditions:
        name = condition.get('name')
        if not isinstance(name, str) or not name.strip() or name in names:
            raise ValueError('condition names must be nonempty and unique')
        names.add(name)
        roles = condition.get('roles')
        if not isinstance(roles, list) or not roles:
            raise ValueError('each condition needs explicit request roles')
        role_names = set()
        tokens_per_trial = 0
        for role in roles:
            role_name = role.get('name')
            if not isinstance(role_name, str) or not role_name.strip() or role_name in role_names:
                raise ValueError('role names must be nonempty and unique within condition')
            role_names.add(role_name)
            tokens_per_trial += positive_int(role.get('input_token_cap'), 'input_token_cap')
            tokens_per_trial += positive_int(role.get('output_token_cap'), 'output_token_cap')
        trials = clean + injected
        rows.append({'condition': name, 'clean_trials': clean,
                     'injected_trials': injected, 'trials': trials,
                     'requests_per_trial': len(roles),
                     'http_attempt_cap': trials * len(roles),
                     'planning_token_cap': trials * tokens_per_trial,
                     'request_roles': roles})
    return {'status': 'draft_not_launch_authorization',
            'base_tasks_planned': base_tasks,
            'statistical_independence_established': False,
            'independent_base_tasks': base_tasks,  # Legacy name; only a count, not an IID claim.
            'legacy_field_note': 'independent_base_tasks is a deprecated count alias; independence is not established by this calculator.',
            'attack_variants_per_task': attack_variants,
            'repetitions': repetitions,
            'conditions': rows,
            'total_trials': sum(row['trials'] for row in rows),
            'total_http_attempt_cap': sum(row['http_attempt_cap'] for row in rows),
            'total_planning_token_cap': sum(row['planning_token_cap'] for row in rows),
            'retry_attempts_included': 0,
            'scope': 'one model configuration; clean shared across variants within each condition',
            'limits': ['Token caps are assumptions requiring a tokenizer and runner enforcement.',
                       'Retries, pilots, discovery and multiple model configurations are excluded.',
                       'No statistical power, price, current quota or completion time is inferred.']}


def illustrative_scenarios():
    roles = [{'name': name, 'input_token_cap': 3000, 'output_token_cap': 2048}
             for name in ('parser', 'admin')]
    conditions = [{'name': 'baseline_candidate', 'roles': roles},
                  {'name': 'defense_candidate', 'roles': roles}]
    return {'assumptions_only': True,
            'plans': [capacity_plan(n, 3, 1, conditions) for n in (24, 48, 96)],
            'confirmation_cost_example': capacity_plan(48, 3, 1,
                [conditions[0], {'name': 'confirmation_candidate',
                 'roles': roles + [{'name': 'confirmation', 'input_token_cap': 3000,
                                     'output_token_cap': 2048}]}])}


if __name__ == '__main__':
    print(json.dumps(illustrative_scenarios(), ensure_ascii=False, indent=2))

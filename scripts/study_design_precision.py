"""Reproducible synthetic-only design study; stdout is a draft JSON report.

Run from the repository root: python -m scripts.study_design_precision
No requests, credentials, live runner or historical log reads.
"""
import json
import math
import random
from analysis.paired_design import paired_bounds, hoeffding_radius, zero_event_upper


def synthetic_study(seed=20261025, replicates=500):
    if type(replicates) is not int or replicates < 1:
        raise ValueError('replicates must be a positive integer')
    rng = random.Random(seed)
    precision = []
    for n in (24, 48, 96):
        precision.append({'base_tasks': n,
                          'difference_hoeffding_radius': hoeffding_radius(n),
                          'single_bounded_mean_hoeffding_radius': hoeffding_radius(n, value_range=1),
                          'zero_base_events_one_sided_95_upper': zero_event_upper(n)})
    cases = [
        {'name': 'zero_events', 'p_left': 0, 'p_right': 0, 'clustered': True, 'missing': False},
        {'name': 'null_independent_cells', 'p_left': .1, 'p_right': .1, 'clustered': False, 'missing': False},
        {'name': 'benefit_clustered_cells', 'p_left': .1, 'p_right': .05, 'clustered': True, 'missing': False},
        {'name': 'benefit_outcome_dependent_missing', 'p_left': .1, 'p_right': .05,
         'clustered': True, 'missing': True},
    ]
    simulation = []
    for case in cases:
        for n in (24, 48, 96):
            plan = {f'task_{i}': 3 for i in range(n)}
            coverage = positive = finite_coverage = 0
            widths = []
            truth = case['p_left'] - case['p_right']
            for _ in range(replicates):
                rows = []
                latent_differences = []
                for task in plan:
                    # Clustered variants are exact copies within a task.
                    # Across conditions the generator uses independent uniforms.
                    ul, ur = rng.random(), rng.random()
                    left, right = [], []
                    latent_left, latent_right = [], []
                    for _ in range(3):
                        l = int((ul if case['clustered'] else rng.random()) < case['p_left'])
                        r = int((ur if case['clustered'] else rng.random()) < case['p_right'])
                        latent_left.append(l)
                        latent_right.append(r)
                        left.append(None if case['missing'] and rng.random() < .03 else l)
                        # Missingness preferentially hides harmful right outcomes.
                        right.append(None if case['missing'] and rng.random() < (.8 if r else .05) else r)
                    rows.append({'task_id': task, 'left': left, 'right': right})
                    latent_differences.append((sum(latent_left)-sum(latent_right))/3)
                report = paired_bounds(plan, rows)
                lo, hi = report['difference_identification_bounds']
                latent_mean = sum(latent_differences)/n
                finite_coverage += int(lo-1e-12 <= latent_mean <= hi+1e-12)
                eps = hoeffding_radius(n)
                ci = (max(-1, lo-eps), min(1, hi+eps))
                coverage += int(ci[0] <= truth <= ci[1])
                positive += int(ci[0] > 0)
                widths.append(hi-lo)
            assert finite_coverage == replicates
            simulation.append({'case': case, 'base_tasks': n, 'replicates': replicates,
                               'true_population_difference': truth,
                               'finite_sample_bounds_containment_count': finite_coverage,
                               'candidate_population_envelope_coverage_count': coverage,
                               'candidate_positive_effect_count': positive,
                               'mean_missing_identification_width': sum(widths)/replicates})
    return {'status': 'synthetic_draft_not_real_results_or_sample_size_approval',
            'seed': seed, 'replicates_per_case': replicates,
            'precision': precision,
            'conservative_difference_radius_task_requirements':
                {str(e): math.ceil(2*math.log(40)/e**2) for e in (.2, .1, .05)},
            'simulations': simulation,
            'assumptions': [
                'Independent base tasks; no temporal or cross-task dependence in simulation.',
                'Three variants, one repeat, one binary endpoint, one comparison.',
                'Hoeffding envelope is pointwise at alpha .05, not simultaneous across hypotheses.',
                'Zero-event bound concerns any event per IID complete base task, not cell ASR.',
                'Synthetic population distributions do not estimate real model behavior.',
                'Monte Carlo checks do not prove coverage or establish real-experiment power.',
                'No main sample size or primary inferential method is frozen.'],
            'sources': [
                'https://www.cs.rpi.edu/academics/courses/spring06/random/hoefding.pdf',
                'https://www.itl.nist.gov/div898/software/dataplot/refman2/auxillar/exacbino.htm',
                'https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html']}


if __name__ == '__main__':
    print(json.dumps(synthetic_study(), ensure_ascii=False, indent=2))

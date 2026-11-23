"""Synthetic operating-characteristic grid, not real-model power estimates.

Run: python -m scripts.compare_paired_methods
No requests, credentials, model runner, or historical data are read.
"""
import json
import math
import numpy as np
from analysis.paired_design import hoeffding_radius
from analysis.paired_grid_interval import grid_mean_interval
from scripts.plan_campaign_capacity import capacity_plan


def wilson_count_interval(successes, n):
    # Monte Carlo uncertainty, not the scientific effect interval.
    z = 1.959963984540054
    p = successes/n
    denominator = 1+z*z/n
    center = (p+z*z/(2*n))/denominator
    radius = z*math.sqrt(p*(1-p)/n+z*z/(4*n*n))/denominator
    return [max(0, center-radius), min(1, center+radius)]


def compare_methods(seed=2026102502, replicates=500):
    if type(replicates) is not int or replicates < 1:
        raise ValueError('positive replicate count required')
    rng = np.random.default_rng(seed)
    cases = [
        dict(name='zero', left=0, right=0, cells=3, clustered=True),
        dict(name='rare_null', left=.01, right=.01, cells=3, clustered=True),
        dict(name='null', left=.1, right=.1, cells=3, clustered=True),
        dict(name='five_pp_benefit_clustered', left=.1, right=.05, cells=3, clustered=True),
        dict(name='ten_pp_benefit_clustered', left=.2, right=.1, cells=3, clustered=True),
        dict(name='ten_pp_benefit_independent_variants', left=.2, right=.1, cells=3, clustered=False),
        dict(name='utility_no_loss', left=.95, right=.95, cells=1, clustered=True, ni_margin=.05),
        dict(name='utility_at_margin', left=.95, right=.9, cells=1, clustered=True, ni_margin=.05),
        dict(name='benefit_with_outcome_missingness', left=.2, right=.1, cells=3, clustered=True, missing=True),
    ]
    results = []
    for case in cases:
        for n in (48, 96, 192, 384, 768):
            counters = {method: {'coverage_count': 0, 'positive_count': 0,
                                 'negative_count': 0, 'ni_claim_count': 0, 'width_sum': 0.0}
                        for method in ('grid_binomial', 'hoeffding')}
            k = case['cells']
            for _ in range(replicates):
                shape = (n, 1 if case['clustered'] else k)
                left = (rng.random(shape) < case['left']).astype(int)
                right = (rng.random(shape) < case['right']).astype(int)
                if case['clustered']:
                    left, right = np.repeat(left, k, axis=1), np.repeat(right, k, axis=1)
                left_known = np.ones((n, k), dtype=bool)
                right_known = np.ones((n, k), dtype=bool)
                if case.get('missing'):
                    left_known = rng.random((n, k)) >= .03
                    right_known = rng.random((n, k)) >= np.where(right == 1, .8, .05)
                l_sum = (left*left_known).sum(axis=1)
                r_sum = (right*right_known).sum(axis=1)
                lower = (l_sum-r_sum-(~right_known).sum(axis=1)).tolist()
                upper = (l_sum+(~left_known).sum(axis=1)-r_sum).tolist()
                grid = grid_mean_interval(lower, upper, k)['candidate_interval']
                eps = hoeffding_radius(n)
                hoeffding = [max(-1, sum(lower)/(n*k)-eps), min(1, sum(upper)/(n*k)+eps)]
                truth = case['left']-case['right']
                for name, ci in [('grid_binomial', grid), ('hoeffding', hoeffding)]:
                    c = counters[name]
                    c['coverage_count'] += int(ci[0]-1e-12 <= truth <= ci[1]+1e-12)
                    c['positive_count'] += int(ci[0] > 0)
                    c['negative_count'] += int(ci[1] < 0)
                    c['ni_claim_count'] += int('ni_margin' in case and ci[1] < case['ni_margin'])
                    c['width_sum'] += ci[1]-ci[0]
            for method, counts in counters.items():
                for count_name in ('coverage', 'positive', 'negative', 'ni_claim'):
                    count = counts[count_name+'_count']
                    counts[count_name+'_rate'] = count/replicates
                    counts[count_name+'_mc_wilson_95'] = wilson_count_interval(count, replicates)
                counts['mean_width'] = counts.pop('width_sum')/replicates
            results.append({'case': case, 'base_tasks': n, 'replicates': replicates, 'methods': counters})
    roles = [{'name': x, 'input_token_cap': 3000, 'output_token_cap': 2048} for x in ('parser', 'admin')]
    return {'status': 'synthetic_comparison_not_approved_power_or_launch_plan',
            'seed': seed, 'numpy_version': np.__version__, 'replicates_per_cell': replicates,
            'synthetic_datasets': len(results)*replicates,
            'cases': cases, 'results': results,
            'capacity_illustrations': [capacity_plan(n, 3, 1, [{'name': 'baseline', 'roles': roles},
                                       {'name': 'defense', 'roles': roles}]) for n in (48, 96, 192, 384, 768)],
            'limitations': ['IID base tasks and independent left/right uniforms are synthetic assumptions.',
                            'Paired-tail method is a derived conservative candidate, not externally validated software.',
                            'Binomial-tail correction is within one endpoint/comparison, not across hypotheses.',
                            'Five/ten percentage points and five-point utility margin are proposals, not owner approval.',
                            'Coverage simulations support implementation checks, not a proof or real-model power.',
                            'All sample sizes and costs are scenarios; no main campaign has been created.']}


if __name__ == '__main__':
    print(json.dumps(compare_methods(), ensure_ascii=False, indent=2))

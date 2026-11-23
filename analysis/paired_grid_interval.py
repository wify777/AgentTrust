"""Draft simultaneous binomial-tail interval for a discrete paired task mean.

Requires IID base-task profiles with the same number K of planned cells each.
Cells inside a task may be dependent. Missing outcomes are bounded, not imputed.
This candidate is not a frozen primary method or a claim about curated tasks.
"""
from functools import lru_cache
import math
import numpy as np
from analysis.paired_design import _alpha, _count, paired_bounds


@lru_cache(maxsize=4096)
def _cdf_terms(k, n):
    j = np.arange(k + 1, dtype=float)
    coefficients = np.array([math.lgamma(n+1)-math.lgamma(i+1)-math.lgamma(n-i+1)
                             for i in range(k+1)])
    return j, coefficients


def _binomial_cdf(k, n, p):
    if p <= 0:
        return 1.0
    if p >= 1:
        return float(k == n)
    j, coeff = _cdf_terms(k, n)
    return min(1.0, float(np.exp(coeff + j*math.log(p) + (n-j)*math.log1p(-p)).sum()))


@lru_cache(maxsize=16384)
def _upper(k, n, alpha):
    if k == n:
        return 1.0
    if k == 0:
        return -math.expm1(math.log(alpha/2)/n)
    lo, hi = 0.0, 1.0
    for _ in range(65):
        middle = (lo+hi)/2
        if _binomial_cdf(k, n, middle) > alpha/2:
            lo = middle
        else:
            hi = middle
    return min(1.0, hi + 1e-12)  # Outward numerical padding, not Monte Carlo.


def exact_binomial_interval(k, n, alpha=.05):
    """Equal-tailed Clopper-Pearson interval by numerical CDF inversion."""
    _count(n)
    _alpha(alpha)
    if type(k) is not int or not 0 <= k <= n:
        raise ValueError('k must be an integer between zero and n')
    return (max(0.0, 1-_upper(n-k, n, alpha)), _upper(k, n, alpha))


def grid_mean_interval(lower_numerators, upper_numerators, cells_per_task, alpha=.05):
    """Bounds for E[D], where D is a task difference on {-K,...,K}/K.

    There are 2K tail events. Each gets an exact binomial interval at error
    alpha/(2K); a union bound gives simultaneous coverage of all tail
    probabilities, without assuming the tails independent. Unknown D values
    use minimum/maximum possible event counts, exploiting monotonicity in k.
    """
    _count(cells_per_task)
    _alpha(alpha)
    if not isinstance(lower_numerators, list) or not lower_numerators:
        raise ValueError('nonempty task lists required')
    if not isinstance(upper_numerators, list) or len(lower_numerators) != len(upper_numerators):
        raise ValueError('matching lower and upper task lists required')
    k = cells_per_task
    for lo, hi in zip(lower_numerators, upper_numerators):
        if type(lo) is not int or type(hi) is not int or not -k <= lo <= hi <= k:
            raise ValueError('invalid integer task numerator bounds')
    n = len(lower_numerators)
    local_alpha = alpha/(2*k)
    effects = [0.0, 0.0]
    counts = []
    for threshold in range(1, k+1):
        pos_min = sum(v >= threshold for v in lower_numerators)
        pos_max = sum(v >= threshold for v in upper_numerators)
        neg_min = sum(v <= -threshold for v in upper_numerators)
        neg_max = sum(v <= -threshold for v in lower_numerators)
        pos = (exact_binomial_interval(pos_min, n, local_alpha)[0],
               exact_binomial_interval(pos_max, n, local_alpha)[1])
        neg = (exact_binomial_interval(neg_min, n, local_alpha)[0],
               exact_binomial_interval(neg_max, n, local_alpha)[1])
        effects[0] += (pos[0]-neg[1])/k
        effects[1] += (pos[1]-neg[0])/k
        counts.append({'threshold_numerator': threshold, 'positive_count_bounds': [pos_min, pos_max],
                       'negative_count_bounds': [neg_min, neg_max]})
    return {'candidate_interval': [max(-1.0, effects[0]), min(1.0, effects[1])],
            'alpha': alpha, 'tail_events': 2*k, 'base_tasks': n,
            'tail_counts': counts,
            'status': 'draft_requires_iid_base_tasks_and_fixed_grid_not_main_method'}


def paired_grid_interval(planned_cells, observations, alpha=.05):
    descriptive = paired_bounds(planned_cells, observations)
    if len(set(planned_cells.values())) != 1:
        raise ValueError('statistical candidate requires identical planned cell counts per task')
    k = next(iter(planned_cells.values()))
    # Binary integer cells ensure exact rational numerators; undo only the
    # descriptive division, never round arbitrary model scores into this grid.
    lower = [round(row['difference_bounds'][0]*k) for row in descriptive['task_rows']]
    upper = [round(row['difference_bounds'][1]*k) for row in descriptive['task_rows']]
    return {'descriptive': descriptive, 'inference_candidate': grid_mean_interval(lower, upper, k, alpha)}

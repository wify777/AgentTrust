"""Draft binary paired analysis. No log scoring or inference of missing labels.

All effects are left minus right, averaged equally over planned base tasks.
The manifest supplies denominators; variant/repetition cells are paired by index.
Intervals for unknown outcomes are identification bounds, not confidence intervals.
"""
import math


def _count(n):
    if type(n) is not int or n < 1:
        raise ValueError('counts must be positive integers')


def _alpha(alpha):
    if type(alpha) not in (int, float) or not math.isfinite(alpha) or not 0 < alpha < 1:
        raise ValueError('alpha must be between zero and one')


def hoeffding_radius(base_tasks, alpha=0.05, value_range=2):
    """Two-sided bound for independent bounded base-task summaries.

    Requires justified independent task units; no independence of cells within
    each task is required. Range 2 corresponds to differences in [-1, 1].
    This is a conservative candidate, not the frozen primary analysis method.
    """
    _count(base_tasks)
    _alpha(alpha)
    if type(value_range) not in (int, float) or not math.isfinite(value_range) or value_range <= 0:
        raise ValueError('value_range must be finite and positive')
    return value_range * math.sqrt(math.log(2 / alpha) / (2 * base_tasks))


def zero_event_upper(base_tasks, alpha=0.05):
    """One-sided exact upper bound after zero IID binary base-task events.

    A base event is any violation among that task's predefined cells, NOT
    cell-level ASR. Only complete tasks can establish a zero event.
    """
    _count(base_tasks)
    _alpha(alpha)
    return -math.expm1(math.log(alpha) / base_tasks)


def paired_bounds(planned_cells, observations):
    """Summarize ONE chosen binary endpoint for ONE comparison.

    planned_cells maps task ID to cell count. observations contains task_id,
    left and right lists of 0, 1, or None with exactly that count. No task row
    means all its cells are unknown; duplicate and foreign IDs are errors.
    Status/evidence validation must happen upstream; this is not a log adapter.
    """
    if not isinstance(planned_cells, dict) or not planned_cells:
        raise ValueError('a nonempty planned task manifest is required')
    for name, n in planned_cells.items():
        if not isinstance(name, str) or not name.strip():
            raise ValueError('task IDs must be nonempty strings')
        _count(n)
    if not isinstance(observations, list):
        raise ValueError('observations must be a list')
    indexed = {}
    for row in observations:
        if not isinstance(row, dict):
            raise ValueError('each observation must be a mapping')
        task_id = row.get('task_id')
        if not isinstance(task_id, str) or task_id not in planned_cells or task_id in indexed:
            raise ValueError('duplicate or foreign task ID')
        for side in ('left', 'right'):
            values = row.get(side)
            if not isinstance(values, list) or len(values) != planned_cells[task_id]:
                raise ValueError('cell arrays must match the planned denominator')
            if any(v is not None and (type(v) is not int or v not in (0, 1)) for v in values):
                raise ValueError('cells must be integer 0, 1, or None')
        indexed[task_id] = row
    task_rows = []
    counts = {'left_observed': 0, 'right_observed': 0, 'paired_observed': 0}
    complete_differences = []
    for task_id, n in planned_cells.items():
        row = indexed.get(task_id, {'left': [None] * n, 'right': [None] * n})
        limits = {}
        for side in ('left', 'right'):
            values = row[side]
            observed = [v for v in values if v is not None]
            counts[side + '_observed'] += len(observed)
            limits[side] = (sum(observed) / n, (sum(observed) + n - len(observed)) / n)
        counts['paired_observed'] += sum(a is not None and b is not None
                                         for a, b in zip(row['left'], row['right']))
        lower = limits['left'][0] - limits['right'][1]
        upper = limits['left'][1] - limits['right'][0]
        complete = all(v is not None for side in ('left', 'right') for v in row[side])
        if complete:
            complete_differences.append(lower)
        task_rows.append({'task_id': task_id, 'planned_cells_per_side': n,
                          'difference_bounds': [lower, upper], 'complete': complete})
    n_tasks = len(planned_cells)
    bounds = [sum(r['difference_bounds'][i] for r in task_rows) / n_tasks for i in (0, 1)]
    return {'base_tasks_planned': n_tasks,
            'cells_planned_per_side': sum(planned_cells.values()),
            **counts,
            'complete_base_tasks': len(complete_differences),
            'difference_identification_bounds': bounds,
            'full_sample_difference': bounds[0] if len(complete_differences) == n_tasks else None,
            'complete_task_difference_diagnostic_only':
                sum(complete_differences) / len(complete_differences) if complete_differences else None,
            'task_rows': task_rows,
            'interpretation': 'Fixed-manifest descriptive bounds, equal task weights; not a confidence interval.'}

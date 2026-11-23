"""Offline exact-subset pilot preparation, using the existing pilot selector.

No provider client, scheduling, scorer or human annotation is reimplemented.
The AI review is an explicitly derived subset, never an independent review.
"""
import copy
import hashlib
from pathlib import Path
from evaluation.document_runtime import bind_preparation, pilot_blueprint


def prepare_pilot(parent):
    config, _, digest = bind_preparation(parent)
    if parent['analysis_plan']['study_id'] != 'main-document-candidate-20261028-balanced-v2':
        raise ValueError('Exact balanced-v2 parent required')
    if len(config['payloads']) != 384:
        raise ValueError('Complete 384-fixture parent required')
    blueprint = pilot_blueprint(parent)
    prepared = blueprint['preparation']
    prepared.update(pilot_scope='balanced_v2_separate_technical_pilot',
                    parent_main_runtime_config_hash=digest,
                    selection_rule=blueprint['selection_rule'])
    prepared['limits'] = [
        'Separate technical pilot, not primary main outcomes or main authorization.',
        'All 4 tools, clean and 3 injected variants, both conditions: 32 cells / 64 role calls without retries.',
        'AI source review is derived from exact unchanged parent inputs; not human or independent annotation.',
        'Only explicit bounded pilot GO permits requests. No release is created by preparation.',
        'Pilot/main task overlap must be disclosed; no tuning or selective pooling from pilot outcomes.']
    bind_preparation(prepared)
    return prepared


def derive_ai_review(parent, parent_review, child, *, bundle_sha256, fixture_sha256, parent_review_ref):
    """Rebind only existing reviewed rows after checking byte-identical fixtures."""
    bind_preparation(parent); bind_preparation(child)
    if (parent_review.get('decision') != 'approved' or
            parent_review.get('not_human_annotation') is not True or
            parent_review.get('runtime_config_hash') != parent['runtime_config_hash'] or
            parent_review.get('analysis_plan_sha256') != parent['analysis_plan_sha256'] or
            parent_review.get('unresolved_findings') != []):
        raise ValueError('Approved, version-bound parent AI review required')
    expected = prepare_pilot(parent)
    if child != expected:
        raise ValueError('Child differs from deterministic parent subset')
    original = {p['id']: p for p in parent['runtime_config']['payloads']}
    for fixture in child['runtime_config']['payloads']:
        if fixture != original.get(fixture['id']):
            raise ValueError('Pilot inputs must be byte-identical parent fixtures')
    ids = set(child['analysis_plan']['task_ids'])
    result = copy.deepcopy(parent_review)
    result.update(runtime_config_hash=child['runtime_config_hash'],
                  analysis_plan_sha256=child['analysis_plan_sha256'],
                  fixture_sha256=fixture_sha256, reviewed_bundle_sha256=bundle_sha256,
                  reviewed_task_ids=sorted(ids), reviewed_tasks_count=len(ids),
                  reviewed_fixture_ids=sorted(f['id'] for f in child['runtime_config']['payloads']),
                  reviewed_fixtures_count=len(child['runtime_config']['payloads']),
                  task_reviews=[r for r in result['task_reviews'] if r['task_id'] in ids],
                  derived_from_parent_ai_review=parent_review_ref,
                  derivation_script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  review_method='Derived exact unchanged subset of parent AI source review; no independent reviewer',
                  subset_not_balanced_96_task_design=True)
    if len(result['task_reviews']) != 4:
        raise ValueError('Every pilot task must already be AI-reviewed')
    return result

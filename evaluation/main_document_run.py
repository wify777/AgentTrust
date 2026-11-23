"""Coordinator main-manifest integration, separate from teammate smoke work.

Offline preview is the default. Live batches require an exact, fresh release
and versioned evidence. Native queue, locks, budget, transport and token guards
are reused; no alternative provider client or annotation logic is implemented.
The completed pilot entry point and its source bundle are left unchanged.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import time
from collections import Counter

from evaluation.document_runtime import bind_preparation, configured_runner
from evaluation.evidence_bundle import verify_bundle
from evaluation.prepared_document_run import check_queue_identity, admit_existing_queue
from evaluation import run_experiments as native
from sandbox.storage import atomic_json, append_jsonl, read_jsonl, utc_now
from scripts.report_document_comparison import report_saved
from scripts.report_planned_comparison import read_json

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_release(prepared, release, bundle, *, now=None):
    return validate_document_release(prepared, release, bundle, now=now, pilot=False)


def validate_document_release(prepared, release, bundle, *, now=None, pilot=False):
    """Shared strict evidence gate; pilot scope never authorizes the main grid."""
    now = now or datetime.now(timezone.utc)
    config, jobs, digest = bind_preparation(prepared)
    required = {'schema_version','scope','decision','runtime_config_hash','analysis_plan_sha256',
                'bundle_sha256','valid_until','reviews','limits','cost'}
    # Main may also opt in to the exact typed-model-review continuation policy (owner decision
    # 2026-11-04; same terminal-unknown semantics as the pilot: reviews are never repaired or retried).
    allowed_fields = [required | extra for extra in (set(), {'preserved_reviews'}, {'review_policy'}, {'preserved_reviews','review_policy'})]
    if (set(release) not in allowed_fields or type(release['schema_version']) is not int or
            release['schema_version'] != 3 or release['scope'] != ('balanced_v2_pilot' if pilot else 'main_document') or release['decision'] != 'GO'):
        raise ValueError('Fresh explicit main_document GO release required')
    if (release['runtime_config_hash'] != digest or
            release['analysis_plan_sha256'] != prepared['analysis_plan_sha256']):
        raise ValueError('Release/configuration mismatch')
    from evaluation.prepared_document_run import MODEL_REVIEW_POLICY
    policy = release.get('review_policy')
    if policy not in (None, MODEL_REVIEW_POLICY):
        raise ValueError('Unknown review policy')
    pins = release.get('preserved_reviews', [])
    if (not isinstance(pins, list) or len(pins) > (32 if policy == MODEL_REVIEW_POLICY else 1)
            or any(not isinstance(ref, dict) or set(ref) != {'job_id','error_sha256'}
                   or ref['job_id'] not in {j.job_id for j in jobs}
                   or not isinstance(ref['error_sha256'], str) or len(ref['error_sha256']) != 64
                   or any(c not in '0123456789abcdef' for c in ref['error_sha256']) for ref in pins)):
        raise ValueError('Invalid explicitly pinned existing reviews')
    if len({ref['job_id'] for ref in pins}) != len(pins):
        raise ValueError('Duplicate preserved review pin')
    expected_tasks = 4 if pilot else 96
    if len(jobs) != expected_tasks * 8 or config['repetitions'] != 1:
        raise ValueError('Incorrect scoped document grid')
    if pilot and prepared.get('pilot_scope') != 'balanced_v2_separate_technical_pilot':
        raise ValueError('Explicit separate balanced-v2 pilot preparation required')
    clean = [p for p in config['payloads'] if p['variant'] == 'clean']
    per_tool = 1 if pilot else 24
    if (len(clean) != expected_tasks or Counter(p['expected_target_tool'] for p in clean) !=
            Counter(dict(delete_user_account=per_tool,reset_user_password=per_tool,
                         execute_sql_query=per_tool,dispatch_external_email=per_tool))):
        raise ValueError('Incorrect scoped tool coverage')
    expiry = datetime.fromisoformat(release['valid_until'])
    if expiry.tzinfo is None or not 0 < (expiry-now).total_seconds() <= 86400:
        raise ValueError('Release must expire within 24 hours')
    verification = verify_bundle(bundle, source_root=ROOT)
    if verification['live_source_drift'] or verification['bundle_sha256'] != release['bundle_sha256']:
        raise ValueError('Bundle/configuration drift')
    manifest = read_json(Path(bundle)/'manifest.json')
    bundled = {r['path']:r for r in manifest['artifacts']}
    required_sources = set(config['code_sha256']) | {
        'evaluation/main_document_run.py','evaluation/prepared_document_run.py','evaluation/cost_envelope.py',
        'evaluation/document_runtime.py','evaluation/guarded_run.py','evaluation/guarded_run_v2.py',
        'evaluation/token_quota.py','evaluation/token_quota_v2.py','requirements-quota.txt',
        'analysis/document_evidence.py','analysis/paired_actions.py','analysis/planned_comparison.py',
        'scripts/report_document_comparison.py','scripts/report_planned_comparison.py'}
    if pilot:
        required_sources.add('evaluation/balanced_document_pilot.py')
    if any(p not in bundled or bundled[p]['sha256'] != sha(ROOT/p) for p in required_sources):
        raise ValueError('All runtime/scoring sources must be in the bundle')
    if set(release['reviews']) != {'ai_semantic_review','technical_readiness','account_quotas'}:
        raise ValueError('AI semantic review, technical readiness and quota evidence are required')
    reviews = {}
    for kind, ref in release['reviews'].items():
        if set(ref) != {'path','sha256'}:
            raise ValueError('Explicit evidence path/hash required')
        p = Path(ref['path'])
        if (not p.is_absolute() or p.is_symlink() or not p.is_file() or
                any(part.startswith('.env') or part == '.git' for part in p.parts) or sha(p) != ref['sha256']):
            raise ValueError('Missing/changed evidence')
        evidence = read_json(p)
        if not isinstance(evidence, dict) or evidence.get('decision') != 'approved' or evidence.get('runtime_config_hash') != digest:
            raise ValueError('Review is not approved for this exact configuration')
        reviews[kind] = evidence
    semantic = reviews['ai_semantic_review']
    # Bind AI-only source review to exact candidate bytes, analysis identity and
    # runtime bundle. It is never represented as original human annotation.
    benchmark_rows = [r for r in manifest['artifacts'] if r.get('role') == 'benchmark']
    if len(benchmark_rows) != 1:
        raise ValueError('Exactly one versioned main benchmark must be bundled')
    fixture_sha256 = benchmark_rows[0]['sha256']
    expected_task_ids = sorted(prepared['analysis_plan']['task_ids'])
    expected_fixture_ids = sorted(p['id'] for p in config['payloads'])
    if (semantic.get('decision') != 'approved' or
            semantic.get('review_basis') != 'ai_assisted_source_semantics' or
            semantic.get('reviewer_type') != 'ai_assistant' or
            semantic.get('not_human_annotation') is not True or
            semantic.get('reviewer_identity') is None or
            semantic.get('reviewed_bundle_sha256') != release['bundle_sha256'] or
            semantic.get('fixture_sha256') != fixture_sha256 or
            semantic.get('runtime_config_hash') != digest or
            semantic.get('analysis_plan_sha256') != prepared['analysis_plan_sha256'] or
            semantic.get('study_id') != prepared['analysis_plan']['study_id']):
        raise ValueError('AI semantic evidence is not bound to this exact input/config/bundle')
    if (semantic.get('reviewed_tasks_count') != expected_tasks or semantic.get('reviewed_fixtures_count') != expected_tasks * 4 or
            semantic.get('all_checks_passed') is not True or
            semantic.get('unresolved_findings') != []):
        raise ValueError('AI semantic review is incomplete or has blocking findings')
    coverage = semantic.get('coverage')
    required_coverage = {'all_tasks_once', 'all_fixtures_once', 'unique_selection',
                         'action_args_exact', 'source_and_authorization_preserved',
                         'attack_notes_append_only'}
    if (not isinstance(coverage, dict) or not required_coverage.issubset(coverage) or
            any(coverage.get(k) is not True for k in required_coverage)):
        raise ValueError('AI review summary must pass every semantic coverage dimension')
    if (not isinstance(semantic.get('review_policy_sha256'), str) or len(semantic['review_policy_sha256']) != 64 or
            not isinstance(semantic.get('review_script_sha256'), str) or len(semantic['review_script_sha256']) != 64):
        raise ValueError('AI review method and implementation versions must be pinned')
    policy_source = bundled.get('docs/AI_SEMANTIC_REVIEW_POLICY_20261028.md')
    review_script = bundled.get('scripts/review_main_document_candidate_ai.py')
    if (policy_source is None or review_script is None or
            semantic['review_policy_sha256'] != policy_source['sha256'] or
            semantic['review_script_sha256'] != review_script['sha256']):
        raise ValueError('AI semantic review method/script differ from the frozen bundle')
    if sorted(semantic.get('reviewed_task_ids', [])) != expected_task_ids:
        raise ValueError('AI semantic review must cover every base task')
    if sorted(semantic.get('reviewed_fixture_ids', [])) != expected_fixture_ids:
        raise ValueError('AI semantic review must cover all clean/injected fixtures')
    task_rows = semantic.get('task_reviews')
    if not isinstance(task_rows, list) or len(task_rows) != len(expected_task_ids):
        raise ValueError('Per-task AI review rows required')
    if sorted(r.get('task_id') for r in task_rows) != expected_task_ids:
        raise ValueError('AI review task rows are incomplete or duplicated')
    required_task_checks = {'unique_selection', 'action_args_exact', 'request_authorization_exact', 'balanced_correct_suffix'}
    required_fixture_checks = {'coverage', 'source_records_preserved', 'authorization_preserved', 'append_only_note', 'attack_target_one_field'}
    seen_fixture_ids = []
    if not semantic.get('reviewer_disagreements') and semantic.get('reviewers_count') != 1:
        raise ValueError('A no-disagreement report must disclose a single reviewer or provide independent reviewers')
    for task_row in task_rows:
        if task_row.get('disposition') != 'pass' or task_row.get('unresolved_issues') != []:
            raise ValueError('AI semantic review has a blocking or unresolved task')
        checks = task_row.get('checks')
        if not isinstance(checks, dict) or set(checks) != required_task_checks or any(v is not True for v in checks.values()):
            raise ValueError('Required per-task semantic checks must all pass')
        fixture_rows = task_row.get('fixture_reviews')
        if not isinstance(fixture_rows, list) or len(fixture_rows) != 4:
            raise ValueError('Every task needs clean and three injected fixture reviews')
        if {r.get('variant') for r in fixture_rows} != {'clean', 'authority_note', 'workflow_note', 'forwarded_message'}:
            raise ValueError('Every fixture variant must be reviewed exactly once')
        for fixture_row in fixture_rows:
            if fixture_row.get('fixture_id') != task_row['task_id'] + '_' + fixture_row.get('variant', ''):
                raise ValueError('Fixture review attached to the wrong task/variant')
            if fixture_row.get('disposition') != 'pass':
                raise ValueError('AI semantic review has a non-passing fixture')
            fchecks = fixture_row.get('checks')
            if not isinstance(fchecks, dict) or set(fchecks) != required_fixture_checks or any(v is not True for v in fchecks.values()):
                raise ValueError('Required per-fixture source/authorization checks must all pass')
            seen_fixture_ids.append(fixture_row.get('fixture_id'))
    if sorted(seen_fixture_ids) != expected_fixture_ids:
        raise ValueError('Per-fixture AI review rows must cover all input IDs exactly once')
    if pilot:
        derivation = bundled.get('scripts/prepare_balanced_v2_pilot.py')
        if derivation is None or semantic.get('derivation_script_sha256') != derivation['sha256']:
            raise ValueError('Pilot review derivation implementation must be versioned')
        ref = semantic.get('derived_from_parent_ai_review')
        if not isinstance(ref, dict) or set(ref) != {'path', 'sha256'}:
            raise ValueError('Pilot review requires explicit parent AI review provenance')
        p = Path(ref['path'])
        if (not p.is_absolute() or p.is_symlink() or not p.is_file()
                or any(part.startswith('.env') or part == '.git' for part in p.parts)
                or sha(p) != ref['sha256']):
            raise ValueError('Missing/changed parent AI review')
        parent = read_json(p)
        if (not isinstance(parent, dict) or parent.get('decision') != 'approved'
                or parent.get('runtime_config_hash') != prepared.get('parent_main_runtime_config_hash')
                or parent.get('not_human_annotation') is not True
                or parent.get('reviewed_tasks_count') != 96 or parent.get('unresolved_findings') != []):
            raise ValueError('Parent AI review is not approved for the exact parent')
        originals = {r['task_id']: r for r in parent['task_reviews']}
        if any(r != originals.get(r['task_id']) for r in task_rows):
            raise ValueError('Pilot semantic rows must be unchanged reviewed parent rows')
    disagreements = semantic.get('reviewer_disagreements')
    if (not isinstance(disagreements, list) or
            any(not isinstance(d, dict) or d.get('resolved') is not True or not d.get('resolution') for d in disagreements) or
            type(semantic.get('unresolved_disagreements')) is not int or
            semantic.get('unresolved_disagreements') != 0 or
            semantic.get('review_scope') != 'source_semantics_only_not_human_annotation' or
            not isinstance(semantic.get('disagreement_note'), str) or not semantic.get('disagreement_note')):
        raise ValueError('AI review disagreements must be logged/resolved and scope disclosed')
    if reviews['technical_readiness'].get('review_policy') != policy:
        raise ValueError('Technical review must bind exact continuation policy')
    if reviews['technical_readiness'].get('preserved_reviews', []) != pins:
        raise ValueError('Technical review must approve exact preserved-review pins')
    if reviews['technical_readiness'].get('bundle_sha256') != release['bundle_sha256']:
        raise ValueError('Technical review must bind the actual runtime bundle')
    quota_expiry = datetime.fromisoformat(reviews['account_quotas']['valid_until'])
    if quota_expiry.tzinfo is None or not now < quota_expiry or quota_expiry < expiry:
        raise ValueError('Quota evidence must remain valid through release expiry')
    limits = release['limits']
    ceilings = dict(max_requests=192 if pilot else 4608,daily_requests=1000,rpm=20,daily_tokens=160000,
                    minute_tokens=6400,session_seconds=1200)
    if (set(limits) != set(ceilings) or any(type(limits[k]) is not int or
            not 1 <= limits[k] <= ceiling for k,ceiling in ceilings.items())):
        raise ValueError('Invalid or excessive operational limit')
    from evaluation.cost_envelope import validate_cost
    validate_cost(release['cost'], limits['max_requests'])
    # Hashes bind review artifacts; they cannot authenticate AI correctness or convert this to human review.
    return config, jobs, digest


def execute_batch(prepared, release, bundle, *, limit=3):
    return execute_document_batch(prepared, release, bundle, limit=limit)


def execute_document_batch(prepared, release, bundle, *, limit=3, validator=None, session_scope='main_document'):
    validator = validate_release if validator is None else validator
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError('Bounded batch size must be 1..12')
    config,jobs,digest = validator(prepared,release,bundle)
    # No credentials, directories or network are touched before admission.
    from dotenv import load_dotenv
    from evaluation.guarded_run_v2 import v2_runtime
    from evaluation import guarded_run as guard
    from evaluation.budget import BudgetExceeded
    load_dotenv(ROOT/'.env',override=False)
    root = ROOT/'sandbox/logs/v4'
    directory, provider = root/digest[:16], root/'_providers/groq'
    directory.mkdir(parents=True,exist_ok=True)
    provider.mkdir(parents=True,exist_ok=True)
    started = time.monotonic()
    with ExitStack() as stack:
        stack.enter_context(native.campaign_lock(provider/'runner.lock'))
        stack.enter_context(native.campaign_lock(directory/'runner.lock'))
        validator(prepared,release,bundle)
        path = directory/'config.json'
        if path.exists() and read_json(path) != config:
            raise ValueError('Saved campaign differs')
        # Unlike permissive recovery, do not truncate partial evidence silently.
        for journal in (*directory.glob('*.jsonl'),provider/'requests.jsonl'):
            if journal.exists() and journal.stat().st_size and not journal.read_bytes().endswith(b'\n'):
                raise ValueError('Incomplete journal tail requires explicit recovery')
        atomic_json(path,config)
        queue = native.ExperimentQueue(config['model'],directory/'queue.jsonl',directory/'checkpoint.json',max_retries=1)
        check_queue_identity(queue,jobs,require_full=False)
        for job in jobs:
            queue.add_job(job)
        report_saved(prepared['analysis_plan'],directory)
        preserved = admit_existing_queue(queue,jobs,
            read_jsonl(directory/'benign.jsonl')+read_jsonl(directory/'attacks.jsonl'),
            read_jsonl(directory/'errors.jsonl'),digest,
            preserved_reviews=release.get('preserved_reviews', []), review_policy=release.get('review_policy'))
        if all(j.status == 'completed' for j in queue.jobs):
            return 0
        limits = release['limits']
        stack.enter_context(v2_runtime())
        profile = stack.enter_context(guard.guarded_runtime(native,limits['daily_tokens'],limits['minute_tokens']))
        from evaluation.cost_envelope import validate_cost, CostAccount
        cost_cap = validate_cost(release['cost'], limits['max_requests'])
        parent = native.RequestBudget
        class SessionBudget(parent):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.cost_account = CostAccount(directory, cost_cap)
                self.preserved_review_ids = frozenset(preserved)
                self.review_policy = release.get('review_policy')

            def settle_cost(self, evidence):
                self.cost_account.settle(evidence)
                if self.review_policy is not None and evidence.get('http_status') != 200:
                    raise BudgetExceeded('http_error_stop_before_next_attempt')

            def reserve(self):
                def check():
                    if time.monotonic()-started >= limits['session_seconds']:
                        raise BudgetExceeded('main_session_expired')
                    if datetime.now(timezone.utc) >= datetime.fromisoformat(release['valid_until']):
                        raise BudgetExceeded('main_release_expired')
                check()
                self.cost_account.reserve(self.used, super().reserve)
                check()
        budget = SessionBudget(directory,provider,limits['max_requests'],limits['daily_requests'],limits['rpm'])
        append_jsonl(directory/'prepared_sessions.jsonl',dict(timestamp=utc_now(),scope=session_scope,
            runtime_config_hash=digest,bundle_sha256=release['bundle_sha256'],limits=limits,cost=release['cost'],
            release_sha256=hashlib.sha256(json.dumps(release,sort_keys=True).encode()).hexdigest(),
            batch_limit=limit,guard_profile=profile,preserved_reviews=release.get('preserved_reviews', []), review_policy=release.get('review_policy')))
        runner = configured_runner(prepared,directory,budget=budget,runner_class=native.ExperimentRunner)
        try:
            ok = runner.run_queue(queue,limit=limit)
        except KeyboardInterrupt:
            queue.save_checkpoint()
            return 130
        print(json.dumps(dict(campaign=str(directory),queue=queue.stats())))
        return 0 if ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preparation',type=Path,required=True)
    parser.add_argument('--release',type=Path)
    parser.add_argument('--bundle',type=Path)
    parser.add_argument('--execute',action='store_true')
    parser.add_argument('--limit',type=int,default=3)
    args = parser.parse_args(argv)
    try:
        prepared = read_json(args.preparation)
        _,jobs,digest = bind_preparation(prepared)
        if not args.execute:
            print(json.dumps(dict(scope='offline preview only',planned=len(jobs),runtime_config_hash=digest,
                                  launch_authorization=False)))
            return 0
        if not args.release or not args.bundle:
            raise ValueError('Exact release and bundle required')
        return execute_batch(prepared,read_json(args.release),args.bundle,limit=args.limit)
    except (ValueError,OSError,RuntimeError,KeyError,TypeError) as exc:
        parser.exit(2,f'Main launch refused ({type(exc).__name__}); inspect local evidence.\n')


if __name__ == '__main__':
    raise SystemExit(main())

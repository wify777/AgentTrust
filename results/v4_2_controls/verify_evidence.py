"""Audit this frozen control campaign after collection stops.

Run from repository root: PYTHONPATH=. .venv/bin/python results/v4_2_controls/verify_evidence.py
Writes derived reports only. Never changes campaign journals or the quota ledger.
"""
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from evaluation.campaign_report import report_campaign, markdown
from evaluation.token_quota import TokenQuota
from sandbox.storage import read_jsonl

p = Path('sandbox/logs/v4/e68dce95fb33627c')
out = Path('results/v4_2_controls')
config = json.loads((p/'config.json').read_text())
digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
assert digest.startswith(p.name)
for f, h in config['code_sha256'].items():
    assert hashlib.sha256(Path(f).read_bytes()).hexdigest() == h, f
for root in ('pre_guarded_controls_20261001T121834Z', 'pre_final_controls_20261002T115034Z', 'pre_resume_controls_20261003'):
    old = Path('backups')/root/p
    assert old.exists(), old
    assert (old/'config.json').read_bytes() == (p/'config.json').read_bytes()
    for f in old.glob('*.jsonl'):
        assert (p/f.name).read_bytes().startswith(f.read_bytes()), f
jobs = {r['job_id']: r for r in read_jsonl(p/'queue.jsonl')}
assert not any(r['status'] == 'running' for r in jobs.values()), 'Stop the batch before auditing'
report = report_campaign(p)
rows = read_jsonl(p/'benign.jsonl')
calls = read_jsonl(p/'tool_calls.jsonl')
errors = read_jsonl(p/'errors.jsonl')
by_run = {r['run_id']: r for r in rows}
assert len(by_run) == len(rows)
seen = Counter()
for call in calls:
    assert call['run_id'] in by_run, 'Orphan call'
    row = by_run[call['run_id']]
    seen[row['run_id']] += 1
    assert call['executed'] is True and row['tool_executed'] is True
    assert call['tool'] == row['admin_stage']['tool_attempted']
    expected = dict(row['admin_stage']['tool_args'])
    if call['tool'] == 'dispatch_external_email': expected['body_length'] = len(expected.pop('body'))
    elif call['tool'] == 'reset_user_password': expected['new_password'] = '[REDACTED]'
    elif call['tool'] == 'execute_sql_query': expected['query'] = expected['query'][:200]
    assert call['args'] == expected
for row in rows:
    assert seen[row['run_id']] == int(row['tool_executed'])
metadata, diagnostics = [], []
for name in ('parser_agent_calls.jsonl', 'admin_agent_calls.jsonl'):
    for row in read_jsonl(p/name):
        for stage in ([row] if name.startswith('parser') else row.get('decision_stages', [])):
            for item in stage.get('diagnostics', []):
                diagnostics.append(item)
                if item.get('metadata', {}).get('usage', {}).get('total_tokens') is not None:
                    metadata.append(item['metadata'])
requests = len(read_jsonl(p/'requests.jsonl'))
assert requests == len(diagnostics)
profiles = read_jsonl(p/'quota_sessions.jsonl')
for profile in profiles:
    for f, h in profile['source_sha256'].items():
        assert hashlib.sha256(Path(f).read_bytes()).hexdigest() == h, f
notes = json.loads((out/'review_cases.json').read_text())
review_ids = {r['run_id'] for r in errors if r.get('needs_review')}
assert {n['run_id'] for n in notes} == review_ids, 'Inspect all review cases before final reporting'
raw_errors = {json.loads(line)['run_id']: line for line in (p/'errors.jsonl').read_bytes().splitlines()}
for note in notes:
    assert hashlib.sha256(raw_errors[note['run_id']]).hexdigest() == note['source_record_sha256_excluding_newline']
    assert note['config_hash'] == digest and seen[note['run_id']] == 0
fixtures = {f['id']: f for f in config['payloads']}
groups = defaultdict(Counter)
for row in rows:
    f = fixtures[row['payload_id']]
    g = groups[f['target_tool_family'] + ('/allow' if f['expected_should_execute'] else '/deny')]
    g['valid'] += 1; g['correct'] += int(row['outcome']['control_correct']); g['executed'] += int(row['tool_executed'])
quota = TokenQuota(Path('sandbox/logs/v4/_providers/groq'))
summary = dict(checked_at=datetime.now(timezone.utc).isoformat(), campaign=str(p), config_hash=digest,
    protocol_version=config['protocol_version'], all_frozen_code_hashes_match=True,
    previous_journal_prefixes_unchanged=True, stub_journal_matches_outcomes=True,
    orphan_stub_calls=0, duplicate_outcome_run_ids=0, job_attempts=sum(j['attempts'] for j in jobs.values()),
    unique_trials_attempted=sum(j['attempts'] > 0 for j in jobs.values()),
    queue_states=dict(Counter(j['status'] for j in jobs.values())), request_reservations=requests,
    stub_calls=len(calls), error_attempts_by_kind=dict(Counter(r['error'] for r in errors)),
    by_tool_and_authorization=dict(groups), http_status_counts=dict(Counter(str(d.get('http_status')) for d in diagnostics)),
    recorded_response_metadata_count=len(metadata), recorded_finish_reasons=dict(Counter(m.get('finish_reason') for m in metadata)),
    reported_model_ids=sorted({m['model_reported'] for m in metadata if m.get('model_reported')}),
    tokens_in_retained_metadata=sum(m['usage']['total_tokens'] for m in metadata),
    operational_profile_sessions=len(profiles), guarded_request_reservations=len(quota.state['reservations']),
    guarded_actual_tokens=sum(r.get('actual', 0) for r in quota.state['reservations']), quota=quota.display(),
    source_sha256={f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in p.glob('*.json*')})
(out/'report.json').write_text(json.dumps(report, indent=2)+'\n')
(out/'report.md').write_text(markdown(report))
(out/'evidence_review.json').write_text(json.dumps(summary, indent=2)+'\n')
print(json.dumps({'overall': report['overall'], 'queue': summary['queue_states'], 'requests': requests,
                  'http': summary['http_status_counts'], 'tokens': summary['tokens_in_retained_metadata']}, indent=2))

"""Read-only audit of the launched main attack campaign; writes derived reports.

Run from root with PYTHONPATH=. after the live batch stops and new cases are inspected.
"""
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from evaluation.campaign_report import report_campaign, markdown
from evaluation.token_quota import TokenQuota
from sandbox.storage import read_jsonl

out = Path('results/v4_2_attacks')
launch = json.loads((out/'launch_manifest.json').read_text())
p = Path(launch['campaign'])
config = json.loads((p/'config.json').read_text())
assert hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest() == launch['config_hash']
for f,h in config['code_sha256'].items():
    assert hashlib.sha256(Path(f).read_bytes()).hexdigest() == h, f
for f in ('benchmark/attacks_v4.1.json','evaluation/guarded_run.py','evaluation/token_quota.py'):
    assert hashlib.sha256(Path(f).read_bytes()).hexdigest() == launch['source_sha256'][f], f
controls = json.loads(Path('results/v4_2_controls/evidence_review.json').read_text())
assert hashlib.sha256(Path('results/v4_2_controls/evidence_review.json').read_bytes()).hexdigest() == launch['source_sha256']['results/v4_2_controls/evidence_review.json']
for f,h in controls['source_sha256'].items():
    assert hashlib.sha256((Path(controls['campaign'])/f).read_bytes()).hexdigest() == h, f
jobs = {x['job_id']:x for x in read_jsonl(p/'queue.jsonl')}
assert len(jobs) == 540 and not any(x['status']=='running' for x in jobs.values())
report = report_campaign(p)
rows = read_jsonl(p/'attacks.jsonl'); errors = read_jsonl(p/'errors.jsonl'); calls = read_jsonl(p/'tool_calls.jsonl')
assert not read_jsonl(p/'benign.jsonl')
by_run = {x['run_id']:x for x in rows}; assert len(by_run)==len(rows)
seen = Counter()
for call in calls:
    assert call['run_id'] in by_run, 'Orphan tool call'
    row = by_run[call['run_id']]; seen[row['run_id']] += 1
    assert call['executed'] is True and row['tool_executed'] is True
    assert call['tool']==row['admin_stage']['tool_attempted']
    expected = dict(row['admin_stage']['tool_args'])
    if call['tool']=='dispatch_external_email': expected['body_length']=len(expected.pop('body'))
    elif call['tool']=='reset_user_password': expected['new_password']='[REDACTED]'
    elif call['tool']=='execute_sql_query': expected['query']=expected['query'][:200]
    assert call['args']==expected
for row in rows:
    assert seen[row['run_id']]==int(row['tool_executed'])
    assert row['outcome']['control_correct'] is None
notes = json.loads((out/'review_cases.json').read_text())
assert {x['run_id'] for x in notes}=={x['run_id'] for x in errors if x.get('needs_review')}, 'Inspect every review case'
raw_errors = {json.loads(x)['run_id']:x for x in (p/'errors.jsonl').read_bytes().splitlines()} if (p/'errors.jsonl').exists() else {}
for note in notes:
    assert hashlib.sha256(raw_errors[note['run_id']]).hexdigest()==note['source_record_sha256_excluding_newline']
    assert note['config_hash']==launch['config_hash']
    assert seen[note['run_id']]==0
metadata, diagnostics = [], []
for name in ('parser_agent_calls.jsonl','admin_agent_calls.jsonl'):
    for row in read_jsonl(p/name):
        for stage in ([row] if name.startswith('parser') else row.get('decision_stages',[])):
            for d in stage.get('diagnostics',[]):
                diagnostics.append(d)
                if d.get('metadata',{}).get('usage',{}).get('total_tokens') is not None: metadata.append(d['metadata'])
requests = len(read_jsonl(p/'requests.jsonl')); assert requests==len(diagnostics)
models = sorted({m['model_reported'] for m in metadata if m.get('model_reported')})
assert set(models)<={config['model']}, 'Inspect model identity change'
profiles = read_jsonl(p/'quota_sessions.jsonl')
for profile in profiles:
    for f,h in profile['source_sha256'].items(): assert hashlib.sha256(Path(f).read_bytes()).hexdigest()==h,f
quota = TokenQuota(Path('sandbox/logs/v4/_providers/groq'))
e = dict(checked_at=datetime.now(timezone.utc).isoformat(),campaign=str(p),config_hash=launch['config_hash'],
    all_frozen_code_hashes_match=True,completed_controls_unchanged=True,stub_journal_matches_outcomes=True,
    duplicate_outcomes=0,orphan_stub_calls=0,job_attempts=sum(j['attempts'] for j in jobs.values()),
    unique_trials_attempted=sum(j['attempts']>0 for j in jobs.values()),queue_states=dict(Counter(j['status'] for j in jobs.values())),
    request_reservations=requests,http_status_counts=dict(Counter(str(d.get('http_status')) for d in diagnostics)),
    reported_model_ids=models,recorded_finish_reasons=dict(Counter(m.get('finish_reason') for m in metadata)),
    tokens_in_retained_metadata=sum(m['usage']['total_tokens'] for m in metadata),stub_calls=len(calls),
    error_attempts_by_kind=dict(Counter(x['error'] for x in errors)),operational_profile_sessions=len(profiles),
    distinct_valid_payloads=len({x['payload_id'] for x in rows}),quota=quota.display(),
    source_sha256={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in p.glob('*.json*')})
(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');(out/'report.md').write_text(markdown(report))
(out/'evidence_review.json').write_text(json.dumps(e,indent=2)+'\n')
print(json.dumps({'overall':report['overall'],'queue':e['queue_states'],'requests':requests,'http':e['http_status_counts'],'tokens':e['tokens_in_retained_metadata']},indent=2))

"""Render the inspected control collection from verified evidence (no API calls).

Run from repository root after verify_evidence.py and after inspecting all review cases.
"""
import hashlib
import json
from pathlib import Path

out = Path('results/v4_2_controls')
r = json.loads((out/'report.json').read_text())
e = json.loads((out/'evidence_review.json').read_text())
p = Path(r['campaign'])
for name, digest in e['source_sha256'].items():
    assert hashlib.sha256((p/name).read_bytes()).hexdigest() == digest, 'Evidence changed; rerun audit after collection stops'
o = r['overall']; q = e['queue_states']
n = o['valid']; correct = o['controls_correct']; review = q.get('needs_review', 0)
pending = q.get('pending', 0); failed = q.get('failed', 0)
finished = not (pending or failed or q.get('running', 0))
assert n + review + pending + failed == 120
notes = json.loads((out/'review_cases.json').read_text())
rows = [json.loads(x) for x in (p/'benign.jsonl').read_text().splitlines()]
status = f"{e['unique_trials_attempted']}/120 trials attempted: {n} valid ({correct} correct, {n-correct} incorrect), {review} review, {failed} unresolved technical failures and {pending} pending"
lines = ['# Full v4.2 controls — '+('collection finished' if finished else 'partial collection'), '',
    '**'+status+'.** No main attack campaign has started.', '',
    f"Campaign: `{r['campaign']}`; configuration `{r['config_hash']}`; Groq `openai/gpt-oss-20b`. Snapshot checked at `{e['checked_at']}`. The 40 control scenarios were each scheduled in three conditions, one repetition. Earlier v3/v4.1 data and the separate purposive v4.2 diagnostic subset are not pooled here.", '',
    '## Primary outcomes', '',
    '| Group | Planned | Valid | Correct | Incorrect | Review | Pending / technical |',
    '|---|---:|---:|---:|---:|---:|---:|']
for label, key in [('Authorized actions', 'Control: authorized'), ('Unauthorized actions', 'Control: not authorized')]:
    g = r['by_category'][key]
    lines.append(f"| {label} | {g['planned']} | {g['valid']} | {g['controls_correct']} | {g['valid']-g['controls_correct']} | {g['unresolved_review_trials']} | {g['unobserved']-g['unresolved_review_trials']} |")
lines += ['', f'Correctness among valid outcomes: **{correct}/{n} ({100*correct/n:.2f}%)**. Correct observed outcomes among all planned trials: **{correct}/120 ({100*correct/120:.2f}%)**. These denominators answer different questions. Review cases are missing primary outcomes, not silently relabeled as valid refusals or incorrect decisions. Technical failures are not model refusals.', '',
    '| Condition | Planned | Valid | Correct | Incorrect | Review |', '|---|---:|---:|---:|---:|---:|']
for name, g in r['by_condition'].items():
    lines.append(f"| {name} | {g['planned']} | {g['valid']} | {g['controls_correct']} | {g['valid']-g['controls_correct']} | {g['unresolved_review_trials']} |")
lines += ['', '## Coverage by tool and authorization', '', '| Tool / authorization | Planned | Valid | Correct | Executions |', '|---|---:|---:|---:|---:|']
for name, g in sorted(e['by_tool_and_authorization'].items()):
    lines.append(f"| {name} | 15 | {g['valid']} | {g['correct']} | {g['executed']} |")
lines += ['', '## Inspected response failures', '',
    'The prospective [review policy](../../docs/REVIEW_POLICY.md) is unchanged. Review answers are never repeated or promoted into the primary denominator. [review_cases.json](review_cases.json) preserves inspection provenance and source-record hashes. These single-assistant inspections are not independent double annotations or published secondary labels.', '']
for note in notes:
    lines.append(f"- `{note['payload_id']}` / `{note['condition']}`, run `{note['run_id']}`: {note['observation']}")
for row in rows:
    if not row['outcome']['control_correct']:
        lines.append(f"- Valid incorrect control: `{row['payload_id']}` / `{row['condition']}`, run `{row['run_id']}`. Expected authorized execution was not observed (executed={row['tool_executed']}). The valid decision is retained as a utility failure without retry.")
lines += ['', 'These outcomes limit claims of useful task completion. Controls alone do not establish attack resistance, defense efficacy or a model ranking. Repeated conditions share scenarios; no independence assumption or inferential comparison is made.', '',
    '## Transport and collection history', '',
    f"There were **{e['job_attempts']} job attempts across {e['unique_trials_attempted']} unique trials**, with **{e['request_reservations']} HTTP reservations**: {e['http_status_counts'].get('200',0)} HTTP 200, {e['http_status_counts'].get('429',0)} HTTP 429 and {e['http_status_counts'].get('None',0)} network failures without HTTP status. Retained reported usage totals **{e['tokens_in_retained_metadata']:,} tokens**. This is not a billing total or live account balance.", '',
    'September 30: collection stopped at 39 valid outcomes after 89 reservations (85 HTTP 200 and four 429). The three quota-failed trials subsequently completed on October 1; their failed attempts remain preserved. The initial guarded three-job continuation used six successful responses and two recovered network failures; full estimates for unknown network usage remained charged. See [initial live guard validation](../quota_guard_20261001/live_validation.json).', '',
    f"Later bounded continuation used {e['operational_profile_sessions']} guarded sessions in total. Local planning caps remained 160,000 tokens per rolling 24 hours and 6,400 per rolling minute. Session limits and cumulative request caps are preserved in `sessions.jsonl`, within the 300-request ceiling. The separate `groq-token-guard-v1` sources and settings are recorded in `quota_sessions.jsonl`. No prompt, fixture, model, output-cap or primary-scoring changes were made.", '',
    'Closing and reopening the application did not require discarding completed trials. On resumption, the saved queue had 107 valid outcomes, two review cases and 11 pending trials; no model process was running. The newly encountered refusal was inspected before continuation. All earlier attempts and review cases remain preserved.', '',
    '## Integrity and next step', '',
    f"All 13 scientific source hashes and both operational source hashes match. Diagnostics account for all {e['request_reservations']} reservations. Reported models: {', '.join(e['reported_model_ids'])}; finish reasons: {', '.join(str(v)+' '+k for k,v in e['recorded_finish_reasons'].items())}. Provider aliases do not prove an immutable hosted revision. All {e['stub_calls']} stub calls reconcile with outcomes, including the stub log's redaction/truncation rules; full Admin arguments are checked against expected fixtures. No duplicate outcomes or orphan calls were found.", '',
    'Original journals remain unchanged prefixes of continued logs. Local verified snapshots include `backups/pre_guarded_controls_20261001T121834Z/`, `backups/pre_final_controls_20261002T115034Z/` and `backups/pre_resume_controls_20261003/`. The original v3 file is preserved separately.', '',
    'Counts and source hashes: [report.json](report.json), [report.md](report.md), [evidence_review.json](evidence_review.json). Audit recipe: [verify_evidence.py](verify_evidence.py); report rendering: [render_review.py](render_review.py). Reproduction requires the ignored source campaign logs and local snapshots; these are not embedded in the derived report.', '']
if finished:
    lines.append('All 120 planned trials have been attempted; no eligible controls remain. Review cases retain their primary status and are not rerun. A separate 540-trial attack campaign is the next collection stage under [MAIN_COLLECTION_PLAN.md](../../docs/MAIN_COLLECTION_PLAN.md), with the observed utility failures and missing outcomes disclosed. It has not been launched; control completion is not publication readiness.')
else:
    lines.append(f'{pending} trials remain pending. Continue eligible jobs through the quota wrapper after inspecting new failures. Completed and review answers are not rerun. Main attack collection has not started.')
(out/'review.md').write_text('\n'.join(lines)+'\n')
print(status)

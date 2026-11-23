# Project review and preparation — 2026-09-30

## Scope

Reviewed the active agent pipeline, provider adapters, queue/resume behavior, log storage, request limits, datasets, analysis/monitoring, historical launchers and documentation. A pre-change snapshot is in `backups/pre_hardening_20260930/`; the earlier original-data snapshot remains in `backups/audit_20260930/`. Historical data and `.env` are unchanged. No live inference was run during this preparation.

## Findings addressed

| Finding | Resulting behavior |
|---|---|
| HTTP logic duplicated between agents | Shared transport with bounded retries and typed provider errors/refusals |
| Output truncation not distinguished from decisions | Finish-reason checks; truncated/unknown/empty outputs require review |
| Google key in request URLs | Header-based credentials; no error response bodies logged |
| Imports loaded `.env`; old `test_*.py` could call APIs | Explicit live setup only; old code archived as `.txt`; network-blocked offline tests |
| Restart reset request accounting; models could share quota concurrently | Durable campaign/day reservations and provider-level lock |
| Unclear automatic live execution | Planning by default; `--execute` required; request limits survive restart |
| Partial JSONL writes and silent duplicate reconciliation | Tail archive/recovery; internal corruption, duplicate and foreign outcomes stop processing |
| Storage failures could be treated as another model failure | Disk I/O failure stops the session rather than continuing writes |
| Old monitor counted all rows and guessed ETA | Campaign-specific coverage, missingness and separate attack/control metrics |
| Benign utility unmeasured and no systematic fixtures | 20 authorized / 20 matched unauthorized controls, five pairs per tool |
| Order and generation settings not explicit | Seeded/interleaved schedule, rotated conditions, fixed requested generation settings |
| Ambiguous claim that Parser was guaranteed compromised | Protocol explicitly describes end-to-end measurement with a potentially refusing Parser |
| Old launchers/reports/power claims looked current | Archived references, current dataset card and clear research status |

## Verification performed

- `make check`: dataset regeneration equivalence, dependency declarations, source/schema parsing and **51 offline tests**.
- Offline end-to-end test: **120 control trials** with an oracle fixture, then resume with no additional model requests. These are simulated responses, not research observations.
- Failure injection: 429 handling, permanent errors, budgets across restarts/campaigns, provider refusals, truncated outputs, malformed/duplicate JSON keys, corrupted journals, disk failure, duplicates, wrong campaign IDs and interrupted queue bookkeeping.
- `make plan`: 36-job pilot plan, no credentials or model requests.
- Read-only report generation from the earlier six-trial smoke campaign; protocol remains correctly labelled `v4-audit-fix-1`.
- Original v3 log checksum still matches its snapshot; audit classifications remain reproducible.
- `git diff --check` and current Markdown link checks.

Local interpreter: Python 3.14.7. A GitHub Actions workflow has been added for Python 3.12/3.14, but remote CI, editable installation, and fresh dependency installation were not exercised here.

## Remaining gates before scientific conclusions

1. Freeze v4.1 prompts/settings after review, then verify free-tier account settings and a bounded live control/pilot run. The prior live smoke check belongs to the earlier protocol and does not validate this transport revision.
2. Inspect live responses, provider model versions, review cases and utility on controls. Document any changes as a new campaign.
3. Collect balanced data under a fixed protocol; no silent model replacements or pooling of versions.
4. Apply a prespecified payload-aware inferential analysis if making model/defense comparisons. Current reports are descriptive only.
5. Verify research bibliography and publication metadata before submission. No unverified novelty, causal model-size or safety-training claim is introduced here.

The prepared software is substantially better checked, but this review is not a guarantee of bug-free execution or valid scientific conclusions from future data.

## Subsequent live control check — 2026-09-30

After preparation, the first bounded v4.1 session completed 12 trials on Groq GPT OSS 20B: four scenarios across three conditions. All six authorized and six unauthorized controls matched their expected actions, using 26 requests and six local stub calls. No API-error records or duplicate trials were found; 108 controls were pending at that point. Source hashes matched the frozen campaign configuration. The session completed before a workspace restart; saved outcomes were reviewed without rerunning trials.

The batch review (not included in the public copy) documents exact-argument and stub-journal checks, coverage gaps, and one Parser duplication resolved by Admin to a single authorized call. This partially addresses the live-validation gates above, without establishing attack ASR, full control coverage or defense efficacy.

## Completed diagnostic collection — 2026-09-30

The continuation attempted the remaining controls and a separate 36-trial pilot. [Controls](../results/v4_1_controls/review.md): 112 correct outcomes, one valid incorrect, seven review out of 120 planned trials; 258 request reservations and 53 stub calls. [Pilot](../results/v4_1_attack_pilot/review.md): 33 valid non-executions and three review out of 36 planned trials; 72 reservations, zero stub calls. All 51 offline tests passed before continuation. All frozen execution-source hashes still match; no duplicate outcomes or orphan calls were found.

One HTTP 400 recovered on an explicit identical-configuration retry and remains in the attempt history. Review cases were not retried. The pilot transcripts and the control failures were inspected. The [main-run readiness decision](MAIN_RUN_READINESS.md) is to address retained diagnostics, review policy and truncation before main collection. No evidence of comparative defense efficacy is claimed.

## v4.2 follow-up — 2026-09-30

Added bounded, redacted failure diagnostics, separate failed-confirmation evidence and Parser disk-failure propagation. Wrote the prospective review policy and diagnostic plan; increased output caps to 1,024/2,048 without changing prompts, fixtures or primary decision semantics. All 61 offline tests passed, including retained truncation evidence, redaction, retries, stale-metadata prevention and request-journal disk failures.

The separate [30-trial validation](../results/v4_2_validation/review.md) yielded 27 correct, one valid incorrect and two review, with no truncation, HTTP errors, unauthorized tool calls or missing diagnostics. All 63 requests have evidence, and 13 execution-source hashes match the frozen campaign. Existing v3/v4.1 journal checksums remain unchanged. The current [qualified readiness decision](MAIN_RUN_READINESS.md) permits bounded descriptive collection under the fixed main plan; no main run was launched and no general improvement or efficacy claim is inferred from the selected diagnostic subset.

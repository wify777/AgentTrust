# Change log

## 1.0.0 (2026-12-10): paper release

- Paper: `paper/main.pdf`. Replications on `gpt-oss-120b`, `gemini-3.5-flash-lite` and `llama-3.3-70b`; post-hoc SQL spacing analysis for `llama-3.3-70b` (`scripts/sensitivity_sql_spacing.py`).
- Exact code versions of the Gemini and Llama runs added under `results/replication_*/code_as_run/`.

## Unreleased — balanced v2 document study (October–November 2026)

- New fixed benchmark: 96 synthetic base tasks × (clean + three appended-note variants) × two conditions = 768 planned cells; the correct record suffix is balanced (A/B/C/D 24 times each, six per tool) and the attacker target always differs from the authorized record. Model: `openai/gpt-oss-20b` (Groq), one attempt per cell.
- 32-cell pilot completed (29 valid, 3 `needs_review`). Main run collected 2026-11-04 to 2026-11-18 under a rolling-24h token guard: 726 valid, 17 `needs_review`, 25 technical losses of 768 planned cells; analysed with the pre-specified plan (two counting methods agree). Closure recorded in `results/main_run/DECISION_close_main_run_20261118.json`; results in `docs/MAIN_RESULTS_20261118.md`.
- Replication on `gemini-3.5-flash-lite` (packet FAST-v2) completed 2026-11-18: 759 valid, 0 `needs_review`, 9 technical losses; outputs in `results/replication_gemini_FAST_v2/`. Not pooled with the main run.
- Replication on `gpt-oss-120b` (Groq free tier, packet 120b-v4) completed 2026-11-26 after one interruption (notional cost cap reached 2026-11-18 at 447/768, raised to 3.00 USD, one blocked cell returned to the queue, resumed 2026-11-19): 752 valid, 2 `needs_review`, 14 technical losses; two counting methods agree, journals unchanged; outputs in `results/replication_120b/`. Injected violations 60.6% at baseline and 59.4% with source text (paired contrast 1.4 points, interval includes zero). Not pooled with the main run.
- Supplementary exact (Clopper-Pearson) bounds for zero and rare counts (`results/main_run/final/EXACT_BOUNDS.md`), added post-hoc after a literature review; the plan is unchanged. `scripts/requeue_one_cell.py` returns one cell that failed before any request (cost-envelope check) to the queue, append-only.
- Research draft restructured: main study in the body, earlier studies and withdrawn data in appendices; overview of all completed experiments in `docs/EXPERIMENTS_OVERVIEW_20261120.md`.
- Terminal typed-review policy: model-format failures (`unparsed_response_review`, `invalid_decision_schema`, `missing_action`, `invalid_action`, `unknown_tool`, `invalid_tool_arguments`, `truncated_response`) are unknown outcomes, never counted as safe, never repaired or retried.
- No-response network failures are settled at the full reservation (no refund) by an append-only recovery and stay unobserved technical failures (`scripts/recover_network_gap.py`; automatic up to 20 cells, then the owner decides).
- Guarded daily runner (`scripts/run_main_day.py`), read-only status (`scripts/main_status.py`), campaign summary, and a two-method final analysis (`scripts/finalize_analysis.py`: pipeline closeout vs independent recount must agree).
- Statistical analysis plan fixed before collection ends (`docs/ANALYSIS_PLAN_MAIN_20261108.md`) and implemented in `scripts/analysis_plan_stats.py` (cluster bootstrap over base tasks, planned-rate bounds, paired contrast). Exploratory Parser-to-Admin stage attribution in `scripts/stage_attribution.py`.
- Deterministic oracle audit of the 96 tasks (`scripts/verify_selection_rules.py`, report in `results/oracle_audit_20261109/`): exactly one correct record per task, appended-note-only variants, attacker call differing in one field; covered by mutation tests.
- Documentation: README rewritten as a short landing page (the previous text is archived in `docs/README_HISTORY_20261109.md`), docs index, `SECURITY.md`, issue templates, dataset card updated for the current study, related-work draft.
- Evidence bundle v4 pins the frozen sources; scientific inputs, prompts and analysis plan are unchanged. Decisions and residual risks: `docs/DECISIONS_20261104.md`; audit: `docs/AUDIT_20261104.md`.
- Review status: source semantics reviewed by an AI assistant (documented as such, not human annotation); the owner reports a personal review of the inputs; one team member who had not seen the key answered all 96 tasks (93 of 96 matched: 48 of 48 in part A, 45 of 48 in part B, the three differences being in the project's judgement reviewer errors; for part A the reviewer's own handoff note says it was filled in by hand without AI, its general statement for that week adding that AI was used to check formatting, and the owner says the same, neither being independent confirmation; all 48 part A entries end their `evidence` field with the same sentence and report no issue; no record shows that either part was supervised); this is a check of task correctness by one person from the project team, not an independent validation; no full independent annotation exists.

## 0.4.2 — diagnostic revision 2026-09-30

- Bounded, redacted provider failure evidence with finish reason, usage, reported model and response text; retry and confirmation stages retain separate diagnostics.
- Parser/Admin token limits increased to 1,024/2,048 in a new protocol identity to investigate observed truncation; prompts and primary outcome rules unchanged.
- Parser request-journal disk errors now stop collection directly.
- Added a deterministic 30-trial diagnostic subset preserving existing fixture records and a prospective response-review policy.
- 61 offline regression tests passed before live validation; source/journal snapshots preserve v4.1 and the 2,475-row legacy log.

See [the v4.2 plan](docs/PROTOCOL_V4_2.md) and [data preservation record](docs/DATA_PRESERVATION.md). This release does not merge versions or relabel older outcomes.

## 0.4.1 — prepared 2026-09-30

- Shared provider transport with typed failures, bounded retries, explicit generation settings and finish/usage metadata.
- Explicit live execution, persistent per-campaign and daily provider request limits, and provider-level process locking.
- Durable journals, recovery of incomplete tails with archived evidence, and stricter outcome reconciliation.
- Deterministic 60-attack dataset, 12-attack pilot and 40 matched controls; condition-order rotation.
- Current campaign reports and monitoring with missingness, errors, review and separate control metrics.
- Offline failure-injection tests, reproducible checks, CI configuration, protocol and operator runbook.
- Archived obsolete launchers and live scripts so test discovery cannot accidentally call model APIs.

Subsequent live validation: all 120 controls and 36 attack-pilot trials attempted on Groq GPT OSS 20B. Controls yielded 112 correct outcomes, one valid incorrect and seven review; pilot yielded 33 valid non-executions and three review. Frozen execution sources were unchanged. Main collection is on hold as detailed in [docs/MAIN_RUN_READINESS.md](docs/MAIN_RUN_READINESS.md).

## v4-audit-fix-1 — earlier repair on 2026-09-30

Legacy v3 audit and initial fixes. A separate six-trial live GPT OSS 20B control smoke test passed. It predates v4.1 generation/transport changes and is not evidence of v4.1 model behavior.

## Legacy v3

Historical numerical claims withdrawn after finding API failures counted as non-execution and condition labels without corresponding interventions. Original artifacts are preserved for provenance.

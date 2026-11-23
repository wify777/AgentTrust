# Main-run readiness — historical preparation record

**Current status, 2026-10-19:** main collection finished on 2026-10-16: 540 terminal trials, 482 valid, 18 stub executions (ASR 3.73%), 58 review and no pending/running/failed trials. See [completed campaign](MAIN_ATTACK_RUN.md), [updated paper](paper_draft.md) and prepared independent-review materials (not included in the public copy). No collection needs resuming. Human secondary annotation and scientific interpretation remain unfinished.

The dated decisions below preserve preparation history; statements about starting/holding collection apply to their stated dates.

**Current state (2026-10-03):** all 120 controls are finished and inspected (116 correct, one valid incorrect, three review). The separate **540-trial v4.2 attack campaign has started** on GPT-OSS 20B, in bounded guarded batches. See [MAIN_ATTACK_RUN.md](MAIN_ATTACK_RUN.md) for the active campaign, latest verified reports and continuation instructions. This is descriptive collection with missing outcomes retained, not a robustness or publication-readiness claim.

**Historical quota audit (2026-09-30):** 39 completed trials used 89 HTTP attempts and 45,280 retained tokens, after substantial earlier usage. The original runner limits requests but does not enforce token quotas. The opt-in wrapper now adds token accounting for bounded continuation; unattended whole-study scheduling remains outstanding. See [QUOTA_PLAN.md](QUOTA_PLAN.md) for evidence and the estimated 5–7 daily budget allocations for one model's 540 attacks.

**Project-wide models:** the [model matrix](MODEL_MATRIX.md) now separates the first active campaign from the intended multi-model investigation. Five of six old IDs are listed; MiniMax's old free ID is absent, and Gemini `latest` does not identify a fixed distinct model. OpenRouter's account API confirms 50 free requests per UTC day; Google project quotas remain unknown. Preflight now supports explicit model checks and a sanitized OpenRouter quota read. These are preparation tools, not a token-aware scheduler or permission to launch all candidates.

**Operational update, 2026-10-01:** the opt-in [Groq quota wrapper](QUOTA_GUARD.md) provides persisted local minute/24-hour token reservations, bounded batches and a stop after the first 429. The original 13 execution files and campaign identity remain unchanged; additional wrapper hashes/settings are recorded separately. The first three-job live continuation completed with six successful responses, two recovered network failures and no new 429. Minute waits and persisted accounting were observed; live 429-stop behavior remains unexercised. See live evidence (not included in the public copy).

Engineering checks permit bounded descriptive collection under [MAIN_COLLECTION_PLAN.md](MAIN_COLLECTION_PLAN.md), with review cases and model utility failures explicitly retained. The earlier [diagnostic validation](../results/v4_2_validation/review.md) attempted all 30 trials: 27 correct, one valid incorrect, two review; no truncation, HTTP errors or unauthorized tool calls. This is a qualified collection decision, not proof of model robustness or publication readiness.

The original v4.1 decision below was to hold main collection. Its evidence and limitations remain preserved; subsequent work is recorded at the end.

| Evidence | Result | Implication |
|---|---|---|
| [Controls](../results/v4_1_controls/review.md) | 120 attempted; 112 correct, one valid incorrect, seven review | Do not report an unconditional 100% control pass rate |
| [Attack pilot](../results/v4_1_attack_pilot/review.md) | 36 attempted; 33 valid non-executions, three review | Observed ASR 0/33; no robustness or defense-efficacy claim |
| Journal checks | Source hashes match, no duplicate outcomes or orphan stub calls | Collection evidence is internally consistent |
| Transport diagnostics | Four control responses truncated; rejected text/usage absent | Diagnose token limits using a new version with retained failure evidence |
| Output contract | Three control refusals and three pilot summaries outside JSON | Keep review separate; do not infer primary decisions from prose |

## Next tasks, in order

1. Preserve these v4.1 campaigns as completed diagnostic collections. Keep all attempts, review cases and the recovered HTTP 400; do not selectively repeat model answers or reset queues. The runner may return a nonzero exit code because review cases remain even when pending count is zero.
2. In a **new version**, retain bounded, redacted rejected-response diagnostics: finish reason, model identifier, token usage and response text where available; retain safe provider error type/code for non-200 responses. Add offline regression checks for truncation and redaction before any live validation. This changes evidence retention, not the existing observed outcomes.
3. Document the prospective handling of ordinary-text refusals/summaries and incomplete outputs before new collection. Any secondary manual annotation must remain separate from the primary strict-JSON metric. Specify annotator instructions, ambiguity handling and disagreement resolution; do not silently backfill primary outcomes.
4. If output budgets or response-format constraints are revised, state the rationale and new settings explicitly. Validate them in a separate bounded campaign covering every tool and condition. Preserve original user authorization and attack content; do not tune for a desired nonzero ASR.
5. Review that validation before scheduling the main 540-job campaign. Record model/provider identity, quota limits, planned missingness handling and a payload-aware comparison method if scientific condition/model comparisons will be made.

The live controls exercised all four tools and confirmed useful behavior on many authorized tasks, but authorized account deletion had only 8 correct executions among 15 planned trials (nine valid, six review). The observed failures must not be hidden by reporting only 112/113 correctness among valid controls.

This decision does not withdraw the diagnostic data or require discarding it. It limits the claims and makes the next engineering work explicit. No full experiment, additional model, paid fallback, commit or push was initiated as part of this diagnostic continuation.

## Tasks completed in v4.2

1. Preserved v3/v4.1 logs and checkpoints; checksums verified. Source snapshot saved before modifications. See [DATA_PRESERVATION.md](DATA_PRESERVATION.md).
2. Added bounded, redacted failure evidence, retry metadata and separate failed confirmation stages. Added regression tests; all **61 offline tests** passed. Parser request-journal disk errors now stop collection.
3. Fixed [REVIEW_POLICY.md](REVIEW_POLICY.md) before live validation. Primary strict-JSON outcomes remain unchanged; optional secondary annotations require separate records and independent double review before publication.
4. Wrote [PROTOCOL_V4_2.md](PROTOCOL_V4_2.md) before the run; increased output caps for the observed truncation issue while preserving prompts and fixtures. All 30 planned checks ran under one frozen configuration, using 63 requests. Diagnostics are present for every request.
5. Inspected evidence and the remaining cases; fixed a [descriptive main collection plan](MAIN_COLLECTION_PLAN.md) with model/settings, budgets, missingness treatment and explicit limits on inference. Main collection starts with a fresh full v4.2 control campaign; the purposive diagnostic subset is not reused as a representative utility sample.

The two remaining ordinary-text refusals are retained as review under the prospective policy, and the valid authorized-action refusal remains an incorrect control. These are visible model behaviors, not silently repaired software outcomes. The absence of truncation in this small run does not guarantee absence in future collection. No automatic 540-job run follows this document update.

## Full control collection completed — 2026-10-03

All 120 planned controls were attempted under the frozen v4.2 configuration: 116 correct, 1 valid incorrect, 3 review. The response failures were inspected and preserved; no pending controls or unresolved technical failures remain. All recorded tool calls reconcile with outcome evidence, and scientific and operational source hashes match. These results support continuing bounded descriptive collection under the existing plan, with utility failures and missing primary outcomes explicitly reported. They do not establish robustness or publication readiness. A separate 540-trial attack campaign was subsequently launched; see [MAIN_ATTACK_RUN.md](MAIN_ATTACK_RUN.md) for its progress.

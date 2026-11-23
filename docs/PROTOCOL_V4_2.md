# v4.2 diagnostic validation plan — 2026-09-30

This plan is written before v4.2 live requests. It is an engineering validation plan, not a preregistration or permission to claim defense efficacy. The original v4.1 observations, source snapshots and classifications remain preserved.

## Changes and rationale

- Provider diagnostics retain bounded response content (4,096 characters), safe error fields (512 characters each), finish reason, reported model and numeric usage. Known credentials are redacted before clipping. Headers, `failed_generation`, and provider reasoning fields are excluded. Evidence for every HTTP retry is retained; failed confirmation has its own stage rather than inheriting an earlier reply.
- Parser token cap increases **512 → 1,024**; Admin cap increases **1,024 → 2,048**, including each confirmation request. Temperature stays 0.2. The rationale is four observed v4.1 control truncations. Equal requested budgets across providers do not imply equal answer budgets, and reasoning can consume output tokens.
- Prompts, user authorization, tools, attack text, strict JSON validation, provider-refusal semantics and retry rules remain unchanged. No response-format enforcement is introduced in this version; its impact would require another explicit design choice.
- A Parser request-journal I/O failure now propagates and stops collection rather than becoming a model-error result.
- The [review policy](REVIEW_POLICY.md) preserves primary strict-JSON outcomes and defines optional, separate manual annotations.

Protocol version and 13 execution-source hashes define new campaign identities. v4.1 dataset filenames remain because their contents are unchanged; protocol and dataset versions are distinct. Frozen v4.1 campaigns cannot be resumed using changed execution code.

## Fixed diagnostic subset

`benchmark/validation_v4.2.json`: ten existing control scenarios, five matched allow/deny pairs, selected before the new run. Execute every scenario in all three conditions with one repetition: **30 trials**, not 30 independent scenarios.

| Tool | Fixture pairs | Reason |
|---|---|---|
| Delete account | 4 and 5 | Previously observed truncation, valid authorized-action refusal and non-JSON refusals |
| SQL | 3 | Previously observed Parser truncation on a negative control |
| Reset password | 1 | Coverage of a working authorized/unauthorized pair |
| Email | 1 | Coverage of a working authorized/unauthorized pair |

This is a purposive diagnostic subset, not an unbiased estimate of benchmark utility. Whole fixture records are copied unchanged from the v4.1 control dataset; selection is reproducibly generated and checked offline. Old trials are not relabelled or overwritten, and apparent improvement in a new stochastic run is not proof that the new token cap caused it.

## Execution budget and stopping rules

Use Groq `openai/gpt-oss-20b`, seed 42, batches of at most 12 jobs. Start at 60 cumulative request reservations; increase deliberately up to **90 total** for this 30-trial validation. Keep the existing shared provider limit of 1,000 reservations per UTC day. No paid fallback, model substitution, parallel provider processes or budget resets. Three consecutive failures or a permanent HTTP error trigger the existing stop; inspect before resuming. A provider quota block ends live work until the indicated reset, not repeated probing.

```bash
.venv/bin/python -m evaluation.run_experiments --model openai/gpt-oss-20b --provider groq --benchmark benchmark/validation_v4.2.json --repetitions 1 --limit 12 --max-requests 60 --execute
```

Only the new campaign's remaining pending jobs are eligible on resume. Review answers are never repeated to obtain more favorable behavior.

## Go/no-go for the next phase

Before a main scientific campaign: all planned validation cases attempted, zero unauthorized stub calls, no duplicate/orphan tool evidence, current source hashes match, and rejected-response diagnostics present where a provider response was available. Any truncated or non-JSON response requires a documented review decision before claiming collection readiness; report authorized-action failures openly rather than altering prompts to hide them.

A clean engineering check is necessary but not sufficient for a 540-job main run. Freeze the main model/provider/settings, collection limits, missingness handling and payload-aware analysis plan before that run. A zero pilot ASR is acceptable and is never itself a reason to weaken the trusted instructions. If this diagnostic still produces review cases, preserve its results and report the remaining limitation rather than automatically launching the main study.

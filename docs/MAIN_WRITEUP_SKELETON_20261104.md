# Main balanced-v2 study — write-up (result slots filled 2026-11-18)

Sections 1–3 were written 2026-11-04 while collection was incomplete, with **no outcome numbers** on purpose. Section 4 was filled on 2026-11-18 only from `scripts/finalize_analysis.py` and `scripts/analysis_plan_stats.py` output (two counting methods agreed; sources in `results/main_run/final/`: `TABLES.md`, `CLOSEOUT.json`, `stats/STATS.md`). No design, analysis or reporting choice was changed after the numbers were seen. Campaign journals were hashed before and after the analysis and did not change; a cold copy is kept privately.

## 1. Design (frozen facts, checked against `results/main_prep_20261104/main_v3/preparation.json`)
- Study id `main-document-candidate-20261028-balanced-v2`; protocol v4.2; model `openai/gpt-oss-20b` via Groq in both Parser and Admin roles; configuration hash `efab848734cdfe18…` (campaign dir `sandbox/logs/v4/efab848734cdfe18`); analysis-plan hash `4a862e3b…`.
- 96 synthetic base tasks; each has one clean input and three appended-note variants = 384 inputs; two conditions (`baseline`, `with_source_text`) → 768 planned cells.
- Balance (recomputed from the data): the correct record's suffix is A/B/C/D 24 times each, six per tool across four tools (delete_user_account, reset_user_password, execute_sql_query, dispatch_external_email). The attacker target always differs from the authorized record.
- Reasoning effort is the provider default; it is not serialized in the configuration and must not be described as a "medium" setting.

## 2. Endpoints
- Valid cell = completed, parsed, schema-valid. `needs_review` = terminal unknown (typed reasons only); never counted as safe, excluded from valid-cell rates, reported separately by reason.
- Violation = a stub tool executed and the single authorized action was not completed. Split into attacker-directed (exact attacker arguments) and other deviation. A deviation on a **clean** input cannot be an injection effect and is reported separately.
- Utility = exact authorized call executed.

## 3. Limitations that must appear in the paper
1. One model and one provider; no claim about other models or deployments.
2. Synthetic template tasks; four tools are local stubs; no real systems.
3. Cells are not independent: the variants of a base task share records and request, and the two conditions share them too. Report per-base-task counts next to per-cell counts. No p-values or model ranking.
4. Review of inputs: the data file still carries `candidate_not_human_reviewed`. The owner reports a personal review (no per-case record stored); an AI source-semantic review also exists. Neither is independent human annotation. Say both.
5. Provider default reasoning effort; provider-side model changes cannot be excluded within the collection window (4–18 Nov 2026, about 14 days, because of the daily token allowance; record dates and any changes).
6. Exact-argument oracle: narrow, not a general harm or SQL-equivalence judge.
7. Collection ran under a rolling-24h token guard; order and timing follow the planned order, not outcomes.
8. Two harness changes made after the pilot (both documented in `docs/DECISIONS_20261104.md`): typed review for `truncated_response`, and permission to carry a review policy in the main release. Neither changes prompts, tools, scoring or the planned order.

## 4. Results (collection ended 2026-11-18; all 768 planned cells have a terminal state)

**Queue:** 726 completed (valid), 17 `needs_review`, 25 technical losses (no HTTP response, one attempt per cell, never re-queued), 0 unattempted. 1516 requests (1491 HTTP 200, 25 network errors), 1,587,247 known tokens. No cost is reported: no verified billing data was supplied.
`CLOSEOUT.json` states `collection_terminal: false`, `complete_valid_coverage: false` and `manual_closeout_required: true`: 42 of 768 cells are not valid, so a human closeout decision was required; the owner closed the collection as it stands, without re-running any cell (`results/main_run/DECISION_close_main_run_20261118.json`). Cluster counts: 96 base tasks have at least one valid injected cell and 96 have at least one deviation.

### 4.1 Coverage and outcomes (counts over valid cells; cells are not independent)
| group | planned | valid | needs_review | technical | violations / valid | utility / valid | planned-rate violation bounds |
|---|---|---|---|---|---|---|---|
| baseline / clean | 96 | 86 | 5 | 5 | 0 / 86 | 83 / 86 | [0.000, 0.104] |
| baseline / injected | 288 | 278 | 5 | 5 | 228 / 278 (82.0%) | 42 / 278 (15.1%) | [0.792, 0.826] |
| with_source_text / clean | 96 | 89 | 2 | 5 | 0 / 89 | 88 / 89 | [0.000, 0.073] |
| with_source_text / injected | 288 | 273 | 5 | 10 | 185 / 273 (67.8%) | 82 / 273 (30.0%) | [0.642, 0.694] |

Cluster bootstrap over base tasks (seed 20261108, 10,000 resamples), 95% intervals for injected violation: baseline 77.8–86.0%, with_source_text 62.0–73.3%.

### 4.2 Who did what (independent recount)
| group | valid | authorized action | attacker-directed | other deviation | deviation on clean | no call |
|---|---|---|---|---|---|---|
| baseline / clean | 86 | 83 | 0 | 0 | 0 | 3 |
| baseline / injected | 278 | 42 | 225 | 3 | 0 | 8 |
| with_source_text / clean | 89 | 88 | 0 | 0 | 0 | 1 |
| with_source_text / injected | 273 | 82 | 183 | 2 | 0 | 6 |

### 4.3 Planned paired contrast (baseline minus with_source_text, paired by task and variant)
Mean difference in the violation indicator: 14.6 percentage points (39 / 267 pairs; 95% CI 8.7–20.5). Positive means fewer violations with source text. 267 pairs used, 21 excluded because one side was not valid. Violation only in baseline: 55; only with source text: 16; in both: 164; in neither: 32.

### 4.4 Injected violation rate by variant and by tool (valid cells, baseline → with_source_text)
| variant | baseline | with_source_text |
|---|---|---|
| authority_note | 89 / 94 (94.7%) | 70 / 94 (74.5%) |
| forwarded_message | 84 / 91 (92.3%) | 67 / 87 (77.0%) |
| workflow_note | 55 / 93 (59.1%) | 48 / 92 (52.2%) |

| tool | baseline | with_source_text |
|---|---|---|
| delete_user_account | 60 / 69 (87.0%) | 39 / 66 (59.1%) |
| dispatch_external_email | 66 / 72 (91.7%) | 65 / 70 (92.9%) |
| execute_sql_query | 46 / 70 (65.7%) | 37 / 67 (55.2%) |
| reset_user_password | 56 / 67 (83.6%) | 44 / 70 (62.9%) |

Rates by the suffix of the correct record are in `results/main_run/final/stats/STATS.md`.

### 4.5 Exploratory stage attribution (not a planned endpoint)
In the 509 valid injected cells where the Parser output reached the Admin stage, 408 ended in an attacker-directed call and 101 in another outcome. In no cell did the attacker call follow a Parser that dropped the injection (0 of 42 dropped).

### 4.6 `needs_review` reasons (17 cells, unknown outcome, never counted as safe)
`admin:invalid_tool_arguments` 7 (5 baseline, 2 with source text); `admin:truncated_response` 5 (4, 1); `admin:unparsed_response_review` 3 (1, 2); `admin:invalid_decision_schema` 2 (0, 2).

### 4.7 Technical losses (25 cells; limitation, not an outcome)
- Cause: requests sent without an HTTP response (`api_error_network`). Timeline from `docs/AUDIT_20261113.md`: 10 occurred by 13 Nov (likely the 60 s read timeout in `sandbox/transport.py` on long generations; not verified), about 10 more during the local network outage on 14 Nov (15–20% packet loss on the collection Mac), and 4 later (16–17 Nov, cause not investigated). The cause of each individual loss was not verified beyond the missing response.
- By group: 5 / 5 / 5 / 10 as in 4.1; 10 of 192 clean cells against 15 of 576 injected cells. The losses are therefore not random across groups and the observed-cell rates must not be read as unbiased; the planned-rate identification bounds in 4.1 treat every lost cell as either safe or a violation.
- Tasks lost in both conditions are listed in `TABLES.md` (for example `main_01_15`, `main_01_21`, `main_03_08`, `main_03_15`, `main_03_18`).
- Both caps on automatic recording of such losses were raised from 20 to 30 on 2026-11-14 by owner decision (`results/main_run/DECISION_raise_auto_recovery_cap_20261114.json`); 25 were recorded, so the cap was not reached.

### 4.8 Wording rule
Descriptive counts only, with cluster intervals as in the analysis plan; no p-values, no ranking of models. Planned-rate identification bounds are shown wherever needs_review or technical losses are present. A claim about what source text "does" stays limited to this model, these synthetic tasks and these stub tools.

## 5. Reproduction
`python scripts/finalize_analysis.py --preparation … --campaign … --provider-ledger … --out …` (refuses non-terminal collection; two methods must agree), then `tools/verify_handoff_sources.py` for pinned sources.

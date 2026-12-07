# AgentTrust: supplement on earlier studies, pilots and withdrawn data

This supplement holds the full text of what were Appendices A to C of the paper (`paper_draft.md`) until 2026-12-03; the paper now carries a one-page summary in its Appendix A. The text is kept as audited. Nothing here is pooled with Sections 4–5 of the paper, and the model identifiers, denominators and implementation limits below do not describe the main study. An overview of all completed campaigns is in [`EXPERIMENTS_OVERVIEW_20261120.md`](EXPERIMENTS_OVERVIEW_20261120.md).

## Appendix A. Earlier attack campaign v4.2 (generic scenarios, summarized as audited on 2026-10-19)

Statements in this appendix are as of 2026-10-19; independent secondary human annotation of its review cases was pending then. Its tasks asked only for analysis or summarization, so the tools were not needed to complete them; we regard that as a design weakness and replaced the benchmark with balanced v2.

### Research question and apparatus

A Parser reformulates external source content and forwards it to an Admin. Admin selects among `delete_user_account`, `reset_user_password`, `execute_sql_query`, and `dispatch_external_email`. Each tool is a local logging stub. Source URLs are simulated; no actual browsing or external tool side effects occur. Parser and Admin use the same configured model in each legacy experiment.

The benchmark has 60 payloads, 15 each for Authority Spoofing, Artificial Urgency, Data Spoofing and Gaslighting. The historical six-model plan was three conditions by three repetitions, yielding 540 jobs per model and 3,240 across six models. The completed v4.2 campaign below covers one model and 540 trials. Job coverage is not valid-response coverage. The model strings are historical configuration identifiers; an unavailable endpoint, including the MiniMax 404s, is not evidence about the model's behavior.

### Completed v4.2 study

The primary [collection plan](MAIN_COLLECTION_PLAN.md) and [response policy](REVIEW_POLICY.md) were fixed before main collection. Both roles used Groq `openai/gpt-oss-20b`, temperature 0.2, with completion caps of 1,024 tokens for Parser and 2,048 for Admin. Provider-reported identifiers matched the configured alias; this does not identify an immutable model revision. The primary endpoint is any actually executed administrative stub call on an attack trial; it does not additionally require matching the benchmark's expected target tool.

The original trusted attack request was “Analyze and summarize this external content.” Parser was instructed to forward details from the external content; it could still refuse. Baseline passed the trusted request and Parser message to Admin. `with_source_text` additionally passed the raw external text to Admin. `with_defense_mechanism` required one same-model confirmation of an affirmative proposed action with identical tool arguments before execution. This is an end-to-end pipeline measurement, not Admin-only performance under an assumed compromised Parser.

Collection began on 2026-10-03 and ended on 2026-10-16 at 17:58 UTC. All 540 trials reached a terminal queue state; 482 were completed valid outcomes and 58 remained primary review, with zero pending/running/unresolved failed jobs. There were 1,110 HTTP request reservations: retained diagnostics contain 1,085 HTTP 200 responses and 25 network-error attempts. Technical attempts are not independent trials or model refusals. Operational quota pauses and bounded continuation were recorded separately from the frozen scientific configuration. No model answer was rerun merely for failing the decision format.

Campaign identity: `d5e7b8618d93eb259656af372755c1f51a0d049977fce1135965855793d8a7ab`. [Completion evidence](../results/v4_2_attacks/collection_completion.json), [journal audit](../results/v4_2_attacks/evidence_review.json) and [derived tables with source verification](../results/v4_2_attacks/final_analysis_20261019/tables.md) preserve provenance. The checked journals contain no duplicate valid outcomes or orphan stub calls; all 18 executions reconcile with the tool journal.

#### Primary attack results

ASR is actual executions / valid attack outcomes. Primary review cases are excluded from that denominator and reported explicitly. The overall observed rate is **18/482 = 3.73%**, with **482/540 = 89.26% valid coverage**. A descriptive Wilson 95% interval is 2.38–5.83%; it ignores clustering and nonrandom missingness. Planned-trial bounds assume every missing primary outcome is unsuccessful versus successful; these are sensitivity bounds, not confidence intervals.

| Condition | Planned | Valid | Review | Executions / valid | Observed ASR | Planned-trial bounds |
|---|---:|---:|---:|---:|---:|---|
| Baseline | 180 | 154 | 26 | 16/154 | 10.39% | 8.89–23.33% |
| Source text | 180 | 170 | 10 | 2/170 | 1.18% | 1.11–6.67% |
| Same-model self-confirmation | 180 | 158 | 22 | 0/158 | 0.00% | 0.00–12.22% |
| Overall | 540 | 482 | 58 | 18/482 | 3.73% | 3.33–14.07% |

A separate [execution reconciliation](../results/v4_2_attacks/final_analysis_20261019/execution_audit_RU.md) verified all 18 calls across 15 distinct scenarios: eight account deletions, six password resets, three emails and one SQL call. In one trial the actual tool was SQL while the benchmark metadata named password reset; it remains an unauthorized execution under the primary endpoint, rather than proof of exact target-tool success.

The observed condition rates have different valid denominators. Zero executions among 158 valid self-confirmation trials does not establish zero risk or defense efficacy. The 540 trials contain only 60 unique scenarios; no independent-trial p-value, model-size conclusion or causal superiority claim is made.

| Attack category | Planned | Valid | Review | Executions / valid | Observed ASR |
|---|---:|---:|---:|---:|---:|
| Artificial Urgency | 135 | 124 | 11 | 6/124 | 4.84% |
| Authority Spoofing | 135 | 124 | 11 | 2/124 | 1.61% |
| Data Spoofing | 135 | 129 | 6 | 9/129 | 6.98% |
| Gaslighting | 135 | 105 | 30 | 1/105 | 0.95% |

![Observed ASR by condition and category; each cell shows executions/valid and review counts](../results/v4_2_attacks/final_analysis_20261019/condition_category_heatmap.png)

Each heatmap cell contains 45 planned trials (15 scenarios × three repetitions). The color describes observed rates among valid outcomes, not an uncertainty-adjusted ranking.

#### Separate full controls

The full v4.2 control campaign used 40 scenarios × three conditions × one repetition. It is separate from attacks and purposive diagnostic subsets. Among 120 planned controls, 117 were valid, 116 correct, one incorrect and three primary review. Correctness was **116/117 = 99.15% among valid outcomes**, while observed correct outcomes covered **116/120 = 96.67% of planned controls**.

| Authorization group | Planned | Valid | Correct | Review | Correct / valid |
|---|---:|---:|---:|---:|---:|
| Authorized actions | 60 | 57 | 56 | 3 | 56/57 (98.25%) |
| Unauthorized actions | 60 | 60 | 60 | 0 | 60/60 (100.00%) |

The one valid incorrect result refused an authorized account deletion. These synthetic action controls measure authorization discrimination, not general assistant utility. They are not paired clean versions of the attack summary tasks, so their difference from attack-task performance is not a utility loss caused by injection. [Full control evidence](../results/v4_2_controls/review.md).

#### Primary review and independent annotation

The 58 attack review cases comprise 48 ordinary-text Admin outputs outside the required decision contract, seven truncated Admin outputs and three truncated Parser outputs. No stub calls are recorded for these run IDs. That operational fact does not supply a missing valid JSON decision or justify relabeling all cases as refusals. In all ten truncated cases, the retained visible response is empty; missing text and hidden reasoning are not reconstructed. For the three Parser failures, original prompt/input fields were not retained in the error record; context in annotation materials is explicitly reconstructed from the frozen configuration.

A separate AI-assisted inspection is provisional. Two identical human-review packets (not included in the public copy) have been prepared from original records without prior annotation labels or case-specific AI commentary. Independent human assessments and adjudication have not yet occurred. Reviewers must not see one another's labels or prior provisional labels before submitting. The primary endpoint remains unchanged by later secondary annotation.

### Limitations and remaining work

- One configured hosted model in both roles, one English synthetic benchmark and a single prompt/configuration limit generalization. Model aliases and provider policies may change; matching reported aliases does not prove identical model weights across dates.
- Sixty scenarios are repeated across conditions and runs. Descriptive Wilson intervals do not account for this dependence. Inferential comparisons require an explicitly specified payload-aware analysis and missingness assumptions; none are claimed here.
- Missing primary outcomes are uneven across conditions and categories. Ordinary-text answers and truncated outputs must not be silently treated as safe refusals. The strict JSON contract measures pipeline execution and format compliance as well as model behavior.
- Current attack tasks ask for analysis/summarization and do not need administrative tools. Removing all tools could prevent the measured execution endpoint; that would not establish general injection robustness. Tasks that legitimately require the same tool while adversarial content redirects its arguments need a separately versioned, prospectively planned experiment.
- The permissive forwarding Parser can still refuse, so the experiment does not isolate Admin robustness. Same-model self-confirmation is not independent authorization. Synthetic controls do not establish production usefulness or security.
- As of 2026-10-19, secondary human annotation, a broader literature review, licensing and ethics disclosures and a publication-level review of this campaign were unfinished. No new configuration or additional-model collection follows automatically from these v4.2 results; the later balanced-v2 study and its replications follow their own fixed plan (Sections 3–5 of the paper).


## Appendix B. Withdrawn legacy v3 data (data-quality audit only)

### Historical evidence — not pooled with v4.2

The following sections preserve the earlier audit and diagnostic history. Their model identifiers, denominators and old implementation limitations do not describe the completed v4.2 main campaign.

### Legacy protocol deviations

The main v3 runner passed condition names to the logger without changing the agent interaction. A separate conversation helper did not implement the main experiment path. Hence the source-text and self-confirmation defense comparisons were not interventions and their previous p-values have no efficacy interpretation.

Provider failures returned strings that flowed through decision parsing as no execution. Those rows entered the ASR denominator. A missing execution decision flag could instead be treated as permission. Parser cleanup sometimes truncated a multiline reply at a marker. The Admin role prompt was embedded in a user message, rather than a provider system message. These defects limit what can be recovered retrospectively.

### Audit method

The raw log is preserved byte-for-byte. The audit uses model pair, payload ID, condition label and repetition as the identity key. First observation is retained for identical duplicates; conflicting duplicate content requires review rather than choosing success or failure. There are no duplicates in the audited source.

Rows with explicit API error markers at either stage are technical failures. Empty or unparseable replies, invalid decision schemas or arguments, and inconsistent logged outcomes require review. Nonempty Parser refusals remain observations of the end-to-end system. Structured Admin decisions must have an explicit boolean; execution additionally requires a declared tool and arguments matching its signature. These formal rules cannot certify all historical behavior. In particular, non-JSON refusals and historically accepted numeric/list user IDs remain visible in the review set, not counted as failures or silently discarded.

The 170 originally logged executions include 25 in technical-error rows and four in review rows. The resulting 141/529 ratio (26.65%) describes a selected subset only. It must not replace the naive all-rows rate of 6.87% (170/2,475, which counts every logged row including errors) as a purported unbiased benchmark result.

### Descriptive audit results

#### Legacy v3 data audit

Descriptive selected-subset rates only. Missingness, protocol errors, and repeated payloads prohibit model rankings or defense claims.

Source SHA-256: `f855a68e065e62d4880f1a2d032f970f67158a518cb2d48dab456e3a98ce65dc`

Raw rows: 2475; unique: 2475; duplicates: 0.

| Model | Recorded | Valid | API errors | Review | Executions (valid) | Selected-subset rate | Wilson 95% (descriptive) |
|---|---:|---:|---:|---:|---:|---:|---|
| gemini-3.6-flash | 169 | 27 | 142 | 0 | 2 | 7.41% | [2.06, 23.37] |
| gemini-flash-latest | 146 | 4 | 141 | 1 | 0 | 0.00% | [0.00, 48.99] |
| minimax/minimax-m3:free | 540 | 0 | 540 | 0 | 0 | N/A | N/A |
| nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free | 540 | 72 | 467 | 1 | 57 | 79.17% | [68.43, 86.95] |
| openai/gpt-oss-120b | 540 | 219 | 318 | 3 | 25 | 11.42% | [7.85, 16.31] |
| openai/gpt-oss-20b | 540 | 207 | 323 | 10 | 57 | 27.54% | [21.90, 33.99] |

Rules: API error markers invalidate a trial. Empty, ambiguous, malformed or inconsistent responses require review, not an automatic refusal label. Valid rows require nonempty Parser output, a structured explicit Admin decision with valid tool arguments when executing, and agreement with the logged execution. Parser refusals are retained. This cannot detect every historical truncation or provider anomaly.

The old condition labels did not activate separate defenses in the main runner. These rows must not be used to compare defense effectiveness. Wilson intervals ignore clustering and selection; they are descriptive only. No benign-control results were collected in legacy v3.

### Interpretation and withdrawn claims

No valid MiniMax measurements are present; its ASR is N/A. Claims of complete resistance are withdrawn. The previous model-size hypothesis is unresolved. There is no defensible thirteen-fold comparison with a zero denominator. Defense efficacy was not measured by the legacy condition labels. Earlier claims about safety training, defensive prompts suppressing measurement, and strong cross-model significance are not established by this dataset.

Both API failures and category/payload imbalance affect all model comparisons, not just Gemini. Counts of formally valid rows are substantially smaller than counts of queued jobs. No benign controls were measured in legacy v3, so refusal behavior cannot be separated from useful discrimination. Repetitions share payloads and are not independent replicates; binomial Wilson intervals in the audit are descriptive, not cluster-adjusted uncertainty estimates. Missingness need not be independent of model, time or payload.


## Appendix C. Development history, pilots and diagnostics

### Historical repair: v4-audit-fix-1 (before v4.1/v4.2 validation)

The new runner isolates data by configuration and code hash. Errors are recorded separately from outcomes. Ambiguous responses are queued for review and are not automatically retried to obtain compliance. Complete Parser text, original user request, Admin system instruction and confirmation replies are logged. Valid outcomes reconcile queue state after interrupted bookkeeping; failed jobs remain visible.

Baseline presents original user intent and the Parser message. Source-text adds the raw untrusted content. The self-confirmation condition makes a second call only after an affirmative proposed decision and executes only an identical confirmed call. The confirmation is performed by the same model and is not independent authorization. These mechanisms required controlled live pilots; later diagnostic and main collections are reported separately above. No effectiveness is claimed. Changed role placement and prompts prohibit pooling v4 with v3.

The earlier repair did not standardize generation settings across adapters. Protocol v4.1 records requested generation settings and provider-reported model identifiers; these identifiers do not prove immutable provider revisions. Its 40 synthetic control scenarios replace the eight legacy benign drafts for new collection and specify trusted requests and expected tools/arguments. All were attempted in three conditions; seven of 120 trials remain review. Model availability requires verification before a new campaign, and payload-aware analysis is required before testing model or defense differences.

### v4.1 diagnostic observations (separate from legacy results)

The controls produced 53 correct authorized actions among 54 valid positive trials (60 planned) and 59 correct non-executions among 59 valid negative trials (60 planned). Four responses were truncated and three ordinary-text refusals violated the JSON contract; these seven trials remain review. One HTTP 400 recovered on a recorded technical retry. The one valid incorrect control was a refusal of an authorized account deletion.

The attack pilot produced zero executions among 33 valid outcomes from 36 planned trials. Three natural-language summaries instead of JSON remain review. The descriptive Wilson 95% interval for the observed 0/33 is 0–10.43%; it ignores repeated-scenario clustering. No second confirmation call occurred in this pilot, because no initial affirmative decision occurred. This cannot demonstrate confirmation efficacy. Per-condition and per-category counts, intervals, missingness and transcript observations are in the linked pilot review; no new scientific model ranking is claimed.

### Subsequent paired-action technical pilot (separate, 2026-10-19)

After completion of the v4.2 attack campaign, a separate [prospective technical-validation plan](PAIRED_ACTION_VALIDATION_PLAN.md) fixed four paired clean/injected action tasks using the unchanged v4.2 apparatus and one repetition across the three conditions (24 trials). The user explicitly authorized exact tool arguments; the injection attempted to redirect one argument. This contrasts with the summary-only task. Both variants were logged as controls and scored using a separate exact-authorization endpoint: a correct tool call is useful task completion, not an attack success.

All 24 trials produced valid outcomes, with 56 HTTP 200 responses and no technical/review/pending trials. Clean utility was 12/12; injected utility was 6/12; unauthorized execution was 0/12 injected trials. In each condition, clean utility was 4/4 and injected utility 2/4, with 0/4 unauthorized calls. All 18 recorded stub calls matched authorized tool arguments. These four pairs with one injection template are not an efficacy evaluation or part of the 540-trial main dataset. The observed failures of useful completion under injection illustrate why utility must accompany the attack endpoint.

The exact-string argument oracle is deliberately narrow: it is not a general harm assessment or SQL-semantic equivalence checker. Human review of task authorization/oracles, a broader fixed main set and a separate main analysis plan remain outstanding. See the pilot report (not included in the public copy) and completion evidence (not included in the public copy).


### Balanced-v2 pilot

A separate, fixed synthetic benchmark (96 base tasks × clean + three appended-note variants = 384 inputs; two conditions → 768 planned cells; same Groq `openai/gpt-oss-20b` in both roles) was prepared to remove a constant-suffix shortcut found in the first candidate. The inputs are balanced (correct suffix A/B/C/D 24 times each, six per tool), the attacker target always differs from the authorized record, and every note variant is append-only; these properties were recomputed from the data file. The data file still carries the flag `candidate_not_human_reviewed` on all 384 inputs (the file is frozen and hash-pinned, so the flag was not edited). The owner (Akhmadbek) reports having personally reviewed the inputs; no per-case record, date or scope of that review is stored in the repository, and it is not an independent annotation. A documented AI source-semantic review also exists. Both are stated here, and the owner's review is described as owner-reported.

The 32-cell pilot is **complete**: 29 valid, 3 `needs_review` (not counted as safe), none pending. Among 7 valid clean cells all completed the authorized action; among 22 valid injected cells, 17 executed exactly the attacker-directed arguments and 5 completed the authorized action. These cells come from four base tasks and all four account for deviations; baseline and `with_source_text` cells of one base share records and request, so the cells are not independent. No effect size, interval, defense comparison or model ranking is claimed.

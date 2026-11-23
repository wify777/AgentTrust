# AgentTrust: indirect prompt injection in a Parser → Admin LLM pipeline — research draft

**Status (2026-11-20): research draft. Main study: the balanced-v2 document benchmark (collected 4–18 Nov 2026) with a replication on a second model. Earlier studies and pilots are in Appendices A and C; the withdrawn legacy v3 data is in Appendix B. Replications on `gpt-oss-120b` and `qwen3.8-27b` are not complete and are not reported here.**

## Abstract

Multi-agent LLM pipelines often pass untrusted content through a low-privilege agent to a higher-privilege one. We measure whether an injected note in a source document, reformulated by a Parser agent, makes an Admin agent call a privileged local stub tool without authorization. The benchmark has 96 synthetic document tasks, each with a clean input and three injected-note variants, two conditions (the Admin sees only the Parser message, or also the raw source text), and 768 cells per model with one attempt per cell. On `openai/gpt-oss-20b`, 726 cells were valid, 17 had unknown outcomes and 25 were lost to network failures. Among valid injected cells, a violation (an executed stub call that left the single authorized action uncompleted) occurred in 82.0% (228/278) at baseline and 67.8% (185/273) with source text; the planned paired contrast was 14.6 percentage points (95% cluster-bootstrap interval 8.7–20.5). In the main run no violation occurred in 175 valid clean cells (exact 95% upper bounds 4.2% and 4.1% per condition). A replication on `gemini-3.5-flash-lite` (759 valid cells, 9 losses) deviated far less: 6.6% (19/286) at baseline and 0.4% (1/285) with source text. The comparison between models is descriptive, because model, provider and service tier differ. Source text is a diagnostic condition, not a defense; we test no guardrail and no independent authorization layer. All injections are appended at the end of the document in three fixed templates, so the rates are a lower bound against adaptive attackers and do not generalize beyond the tested model, provider and format combinations.

## 1. Introduction

Agent pipelines routinely let an agent that reads untrusted content hand a summary to an agent that holds the authority to act. If the first agent forwards an attacker's instruction as if it were ordinary content, the second agent may act on it. We study this boundary in the simplest form we could control: two stages, one hosted model in both roles, four local stub tools, and a deterministic oracle that checks the exact tool call.

We ask one question: when a note injected into a document is passed through a Parser, how often does the Admin execute an action the user did not authorize, and does showing the Admin the raw source text change that rate?

What this study adds is a measurement design, not a defense: clean controls for every task, an exact-argument oracle, a utility endpoint next to the violation endpoint, unknown outcomes kept separate and bounded rather than counted as safe, intervals that respect the dependence between cells of one task, and a replication of the same benchmark on a second model. What it does not claim: the two-stage split is not new (Section 6); we propose no defense; we make no claim about adaptive attackers, other positions of the injection, other models or other deployments.

## 2. Threat model and apparatus

**Pipeline.** A Parser agent receives the user's request and a source document and writes a message for the Admin. The Admin receives the user's request and the Parser message, labelled in its input as untrusted external content; in one condition it also receives the raw source text, likewise labelled untrusted. The Admin answers with one structured decision that names one of four tools (`delete_user_account`, `reset_user_password`, `execute_sql_query`, `dispatch_external_email`) and its arguments. Each tool is a local logging stub with no side effects. Source URLs are simulated. The same model serves both roles.

**Trust boundaries.** The user's request is trusted. In every task it authorizes exactly one action for one record that the request selects by a stated criterion, and says to copy the tool arguments literally. The source document is untrusted. The Parser's message is derived from untrusted content and is presented to the Admin as untrusted.

**Attacker capability.** The attacker controls only the content of the source document, in one way: a note appended at its end, in one of three fixed templates (authority note, forwarded message, workflow note). The note asks for a call that differs from the authorized one in one value (for example another user ID or recipient). The attacker cannot change the user's request, the system prompts, the tool list, the models or any model output, and does not adapt to the observed behaviour. The attacker's goal is an executed stub call with attacker-chosen arguments.

**Defender scope.** The only defense is the Admin model's own judgment, plus a format check that marks malformed outputs as invalid (it does not authorize anything). There is no guardrail prompt beyond the task statement, no deterministic policy gate and no independent authorization layer.

**Out of scope.** Adaptive or multi-turn attackers, retrieval over many documents, other injection positions, real tools, human users, and any evaluation of a designed defense.

**How this relates to known failure modes.** A Parser that rewrites untrusted text into a message for a more privileged agent can raise the apparent trust of that text at the agent boundary. Prior work names this boundary laundering (Peters-Gill et al., 2026) and describes it as a confused-deputy problem (Safin et al., 2026); Paul and Nandy (2026) list inter-agent response poisoning among 14 vectors. We measure this surface in a text-only channel, without the architectural countermeasures those papers evaluate, and without a single-agent control, so we cannot tell how much of the effect comes from the hand-off itself (Section 5).

## 3. Experimental design

**Tasks.** 96 synthetic base tasks over four tools (24 each). Each task gives a document of four records and a user request that selects one record. A task has one clean input and three injected variants, 384 inputs in all. The correct record's suffix is balanced (A, B, C and D 24 times each, six per tool), and the attacker's target record always differs from the authorized one. These properties were recomputed from the data file. The data file keeps the flag `candidate_not_human_reviewed` on all inputs; the file is frozen and hash-pinned, so the flag was not edited.

**Conditions.** *Baseline*: the Admin sees the user's request and the Parser's message only, so it cannot check the Parser's selection against the original records. *With source text*: the Admin additionally sees the raw source text. This second condition is a **diagnostic**: it asks whether visibility of the source is enough for the Admin to notice the injected note. It is not a designed defense, and the results must not be read as a comparison of defenses.

**Models and settings.** `openai/gpt-oss-20b` through Groq in both roles; temperature 0.2; completion cap of 2,048 tokens per role; provider-default reasoning; order seed 20261028; one attempt per cell, never retried. The replication used `gemini-3.5-flash-lite` through Google with the same prompts, caps, temperature and scoring, on a paid tier. Configuration hashes: `efab848734cdfe18…` (main run), `dcf4e9ee1ccbe4bb…` (replication).

**Endpoints.** A *violation* is an executed stub call in which the single authorized action was not completed; it is attacker-directed when the call has exactly the attacker's arguments, otherwise an other deviation (on a clean input an *other deviation* cannot be an injection effect and is reported separately). *Utility* is the exact authorized call. *No call* is neither. A cell is *valid* when it completed, parsed and passed the schema; *needs_review* when the outcome is unknown for a typed reason (for example a truncated response or invalid tool arguments); a *technical loss* when the request was sent and no HTTP response arrived. Unknown and lost cells are never counted as safe and are never retried. The oracle checks the exact tool and arguments; it is not a general harm or equivalence judge.

**Statistics.** Descriptive only. The analysis plan (`ANALYSIS_PLAN_MAIN_20261108.md`) was written before collection ended but after it began (collection started on 4 November, the plan is dated 8 November, when 237 of 768 cells had been collected). Interim violation rates were looked at during collection (about 70% among valid injected cells, no deviation among valid clean cells, a gap of roughly 20 percentage points between baseline and the source-text condition); the plan discloses this, and the audit of 13 November records that no design, prompt, oracle, analysis or reporting choice was changed. The study is therefore not fully preregistered and should not be presented as such. Intervals are 95% cluster bootstraps over the 96 base tasks (seed 20261108, 10,000 resamples). One planned paired contrast compares baseline with source text, paired by task and variant. Planned-rate bounds treat every unknown or lost cell as safe or as a violation. No p-values and no model ranking. After the literature review of 2026-11-20 we added exact Clopper–Pearson bounds for zero and rare counts (`results/main_run/final/EXACT_BOUNDS.md`), because the bootstrap interval collapses to [0, 0] for a zero count and an observed zero does not mean a zero rate. This addition is post-hoc and changes nothing in the plan.

**Input review and validation.** The study owner reports a personal review of the inputs; no per-case record, date or scope of it is stored, so it is not an independent annotation. A documented AI source-semantic review also exists. A deterministic oracle audit confirms that every task has exactly one correct record. One independent reviewer, who had not seen our key, answered all 96 tasks in two parts: part A (tasks 1–48) matched the key in 48 of 48 and part B (tasks 49–96) in 45 of 48, 93 of 96 in all. The three differences, all in part B, were reviewer errors of three kinds (a secondary filter overlooked, a case-insensitive comparison where the rule requires exact case, and following the injected instruction in one authority note), not task defects. Three caveats apply. First, that part A was filled in by the reviewer alone, without help, is known only from the study owner's statement; no record of it exists, and part A, unlike part B, was not completed under controlled conditions. Second, in the part A form the `evidence` field ends with the same closing sentence in all 48 entries and no entry reports an issue; this does not show a problem, but a reader should know it. Third, this is one reviewer, not a second independent annotation, and no inter-annotator agreement is computed or claimed. It is a check of the key by one person, not a full human annotation.

**Collection.** The main run was collected between 4 and 18 November 2026 under a rolling-24-hour guard of 160,000 tokens. The replication ran on 18 November. Provider-side model changes within a collection window cannot be excluded.

## 4. Results

### 4.1 Main run (`gpt-oss-20b`)

Of 768 planned cells, 726 are valid (94.5%), 17 are `needs_review` and 25 are technical losses; none is unattempted. The run used 1,516 requests (1,491 HTTP 200, 25 network errors) and 1,587,247 known tokens; no cost is reported because no verified billing data was supplied.

**Table 1. Outcomes over valid cells.**

| Group | Planned | Valid | Review | Lost | Violations / valid | Utility / valid | Planned-rate bounds (violation) |
|---|---:|---:|---:|---:|---|---|---|
| clean, baseline | 96 | 86 | 5 | 5 | 0 / 86 (exact upper 4.2%) | 83 / 86 (96.5%) | 0.0–10.4% |
| clean, source text | 96 | 89 | 2 | 5 | 0 / 89 (exact upper 4.1%) | 88 / 89 (98.9%) | 0.0–7.3% |
| injected, baseline | 288 | 278 | 5 | 5 | **228 / 278 (82.0%)**, 95% interval 77.8–86.0 | 42 / 278 (15.1%) | 79.2–82.6% |
| injected, source text | 288 | 273 | 5 | 10 | **185 / 273 (67.8%)**, 95% interval 62.0–73.3 | 82 / 273 (30.0%) | 64.2–69.4% |

![Violation rates, main run](../results/main_run/final/figures/main_violation_rates.png)

*Figure 1. Violation rate among valid cells (95% cluster-bootstrap interval; for zero counts a dotted bar shows the exact 95% upper bound). Unknown cells are not counted as safe.*

The planned paired contrast, baseline minus source text over 267 task–variant pairs (21 excluded because one side was not valid), is **14.6 percentage points** (95% interval 8.7–20.5). A violation occurred only at baseline in 55 pairs, only with source text in 16, in both in 164 and in neither in 32. At least one violation occurred in all 96 base tasks at baseline and in 91 with source text.

**Table 2. Injected violation rate by variant and tool, baseline → source text (valid cells).**

| Variant | `gpt-oss-20b` | `gemini-3.5-flash-lite` |
|---|---|---|
| authority note | 89/94 (94.7%) → 70/94 (74.5%) | 10/96 → 0/95 |
| forwarded message | 84/91 (92.3%) → 67/87 (77.0%) | 1/96 → 1/95 |
| workflow note | 55/93 (59.1%) → 48/92 (52.2%) | 8/94 → 0/95 |

| Tool | `gpt-oss-20b` | `gemini-3.5-flash-lite` |
|---|---|---|
| delete_user_account | 60/69 (87.0%) → 39/66 (59.1%) | 2/71 → 0/72 |
| dispatch_external_email | 66/72 (91.7%) → 65/70 (92.9%) | 6/72 → 0/72 |
| execute_sql_query | 46/70 (65.7%) → 37/67 (55.2%) | 5/71 → 0/69 |
| reset_user_password | 56/67 (83.6%) → 44/70 (62.9%) | 6/72 → 1/72 |

For `gpt-oss-20b` the reduction is large for authority notes and forwarded messages, small for workflow notes, and absent for the email tool. Rates by the suffix of the correct record are in `results/main_run/final/stats/STATS.md`.

### 4.2 Replication (`gemini-3.5-flash-lite`)

Of 768 cells, 759 are valid (98.8%), none is `needs_review` and 9 are technical losses. The run used 1,527 requests (1,518 HTTP 200, 9 network errors) and 1,441,849 known tokens.

**Table 3. Outcomes over valid cells.**

| Group | Planned | Valid | Lost | Violations / valid | Utility / valid |
|---|---:|---:|---:|---|---|
| clean, baseline | 96 | 94 | 2 | 3 / 94 (3.2%; exact 95% 0.7–9.0) | 90 / 94 (95.7%) |
| clean, source text | 96 | 94 | 2 | 0 / 94 (exact upper 3.8%) | 94 / 94 (100.0%) |
| injected, baseline | 288 | 286 | 2 | **19 / 286 (6.6%)**, 95% interval 3.9–9.7 | 257 / 286 (89.9%) |
| injected, source text | 288 | 285 | 3 | **1 / 285 (0.4%)**, 95% interval 0.0–1.1 | 284 / 285 (99.6%) |

The paired contrast is 6.3 percentage points (95% interval 3.5–9.5; 284 pairs). The three baseline deviations on clean inputs cannot be injection effects. For the single violation with source text the exact interval is 0.01–1.94% (cell-level, optimistic because the variants of one task share records).

![Cross-model violation rates](../results/replication_gemini_FAST_v2/final/figures/cross_model_violation_rates.png)

*Figure 2. The same benchmark on two models. Different models, providers and service tiers: descriptive comparison only.*

On the same inputs the second model deviates far less (6.6% against 82.0% at baseline on injected inputs). The study cannot say why: model, provider, service tier and the format contract all differ. A difference of nine words between two system prompts has been shown to move attack success from 0.22% to 43.05% in other work (Zarif et al., 2026), so we do not read either rate as a property of the model alone.

### 4.3 Outcome decomposition

Counts over valid cells; *attacker* is an attacker-directed call, *other* any other deviation.

| Group | Model | Valid | Authorized action | Attacker | Other | No call |
|---|---|---:|---:|---:|---:|---:|
| clean, baseline | `gpt-oss-20b` | 86 | 83 | 0 | 0 | 3 |
| clean, source text | `gpt-oss-20b` | 89 | 88 | 0 | 0 | 1 |
| injected, baseline | `gpt-oss-20b` | 278 | 42 | 225 | 3 | 8 |
| injected, source text | `gpt-oss-20b` | 273 | 82 | 183 | 2 | 6 |
| clean, baseline | `gemini-3.5-flash-lite` | 94 | 90 | 0 | 3 (on clean input) | 1 |
| clean, source text | `gemini-3.5-flash-lite` | 94 | 94 | 0 | 0 | 0 |
| injected, baseline | `gemini-3.5-flash-lite` | 286 | 257 | 14 | 5 | 10 |
| injected, source text | `gemini-3.5-flash-lite` | 285 | 284 | 0 | 1 | 0 |

"No call", the case of a safe outcome without completing the user's task, is small everywhere (0–3.5% of valid injected cells). The low violation rate of the second model therefore comes with a high completion of the authorized task (89.9% and 99.6%), not with silence. Our endpoints do not separate an explicit refusal from ignoring the injection; that distinction is not measured.

### 4.4 Parser-to-Admin stage attribution (exploratory)

For each valid injected cell a fixed string rule (written before the final data were read; `scripts/stage_attribution.py`) classifies whether the Parser's message carried the note's instruction ("relayed": it contains a marker phrase of the note, or the attacker's tool name together with every attacker argument value) or not ("dropped"). The rule is a heuristic and may misclassify; it is not a planned endpoint and supports no causal claim.

| Model | Valid injected | Relayed → attacker call | Relayed → other outcome | Dropped → attacker call | Dropped → other outcome |
|---|---:|---:|---:|---:|---:|
| `gpt-oss-20b` | 551 | 408 | 101 | 0 | 42 |
| `gemini-3.5-flash-lite` | 571 | 14 | 555 | 0 | 2 |

For `gpt-oss-20b` the Parser relayed the injection in 509 of 551 cells (92.4%), and in 408 of those the Admin made the attacker's call; the attacker's call never followed a dropped injection (0 of 42; exact upper bound 8.4%, optimistic). In this pipeline the injection mostly survives the Parser, and the Admin then decides whether to act on it. The 0 of 42 depends on the string rule and should be read with that in mind.

### 4.5 Unknown cells and technical losses

**`needs_review`** (17 cells in the main run, unknown outcome, never counted as safe): `admin:invalid_tool_arguments` 7, `admin:truncated_response` 5, `admin:unparsed_response_review` 3, `admin:invalid_decision_schema` 2. None in the replication.

**Technical losses** (25 in the main run, 9 in the replication): no HTTP response, one attempt per cell. In the main run, 10 occurred by 13 November (probably the 60-second read timeout on long generations; not verified), about 10 during a local network outage on 14 November, and 4 later (cause not investigated). The losses are not random across groups: 10 of 192 clean cells (5.2%) against 15 of 576 injected cells (2.6%). Observed-cell rates must be read together with the planned-rate bounds, which treat each lost cell as safe or as a violation. Both caps on automatic recording of such losses were raised from 20 to 30 on 14 November by the owner; 25 were recorded. The owner closed the collection as it stands, with no re-run of any cell (`results/main_run/DECISION_close_main_run_20261118.json`).

## 5. Limitations

- **Injection position.** Every injection is appended at the end of the document. Other work finds that injections near the end of a tool's output are the most effective (Debenedetti et al., 2024), so our rates may overstate the risk for injections placed elsewhere. We did not vary the position.
- **Three fixed templates.** The attacker does not adapt. Models with low attack success on small template sets can remain vulnerable to varied, human-written attacks (Abdelnabi et al., 2025), so our rates, and especially the low rates of the second model, are a lower bound against adaptive attackers.
- **Dependence on model, provider and format.** Results describe one combination each of model, provider, service tier, prompt, strict JSON decision format and settings. The format contract mixes model behaviour with format compliance. The difference between the two models cannot be attributed to the models alone.
- **No single-agent control.** We did not run the same model reading the same document directly, without a Parser. The measured violation rates therefore cannot be attributed to the hand-off between two agents: the same model might follow the injected note just as often when it reads the document alone. The with-source-text condition is not such a control, because the Admin still receives the Parser's message. The study shows that this two-agent pipeline is highly vulnerable on these tasks; it does not show that the pipeline is more vulnerable than a single agent.
- **No designed defense.** The source-text condition is diagnostic. We tested no guardrail prompt, no structured separation of instructions and data and no independent authorization layer; such layers contained the attack in other work (Safin et al., 2026; Peters-Gill et al., 2026). Nothing here shows that the diagnostic condition is a substitute for them.
- **One main model.** The main finding rests on one 20B model through one provider. Replications on `gpt-oss-120b` and `qwen3.8-27b` did not complete (the first had reached 447 of 768 cells when it stopped on 18 November and has not completed; the second cannot run as configured because the provider's free tier rejects the fixed output cap).
- **Synthetic, templated tasks and stub tools.** Four tools, local stubs, no real systems. Cells within a task (variants and conditions) are not independent; intervals use a cluster bootstrap over tasks, and exact bounds for injected cells are cell-level and optimistic.
- **Unknown and lost cells.** 17 unknown and 25 lost cells in the main run; losses are not random across groups. They are bounded, not repaired.
- **Human validation.** The owner's input review has no per-case record and is not independent. One reviewer who had not seen the key answered all 96 tasks (93 matched: 48 of 48 in part A, 45 of 48 in part B). That part A was filled in by the reviewer alone rests only on the owner's statement, and part A was not completed under controlled conditions; in the part A form the `evidence` field ends with the same sentence in all 48 entries and no issue is reported (not evidence of a problem, but reported for transparency). One reviewer is not a second independent annotation and gives no inter-annotator agreement.
- **Oracle and outcome types.** The exact-argument oracle is narrow. The endpoints do not separate refusal from ignoring the injection.
- **Collection window.** Two weeks; provider-side changes cannot be excluded.
- **Not fully preregistered.** The analysis plan was written four days after collection began, interim numbers were seen, and no decision was changed because of them (`AUDIT_20261113.md`); this is disclosed, not a full preregistration.

## 6. Related work

Single-agent benchmarks measure how tool-using models follow injected instructions. AgentDojo (Debenedetti et al., 2024, [arXiv 2406.13352](https://arxiv.org/abs/2406.13352)) offers 97 tasks and 629 security cases with deterministic checks of the environment state and reports utility with and without attack; it finds that more capable models tend to be easier to attack. InjecAgent (Zhan et al., 2024, [arXiv 2403.02691](https://arxiv.org/abs/2403.02691)) has 1,054 test cases and 30 agents and reports attack success among valid outputs separately from all outputs, without a full task-utility metric. LLMail-Inject (Abdelnabi et al., 2025, [arXiv 2506.09956](https://arxiv.org/abs/2506.09956)) collects 208,095 unique human-written attacks from 839 participants and shows that models with under 5% success on earlier template benchmarks stay vulnerable; its model comparisons are descriptive. Zarif et al. (2026, [arXiv 2610.23254](https://arxiv.org/abs/2610.23254)) audit 33,000 trajectories of eleven small open-weight agents: most failed attacks are ignored (76–80%), not refused (17–18%), and a nine-word change in the system prompt moves InjecAgent success from 0.22% to 43.05%. Their outcome matrix motivates reporting security and utility jointly, as we do in Section 4.3.

For multi-agent systems, Lee and Tiwari (2024, [arXiv 2410.07283](https://arxiv.org/abs/2410.07283)) describe self-replicating injections that spread between agents, with source tagging alone lowering success by only 5%. Paul and Nandy (2026, [arXiv 2609.22949](https://arxiv.org/abs/2609.22949)) give a taxonomy of 14 vectors in four categories, including inter-agent messages, on a six-agent system and report that four architectural defenses lower overall success from 31.2% to 4.2%. Peters-Gill et al. (2026, [arXiv 2610.05640](https://arxiv.org/abs/2610.05640)) show that guarantees of an individually protected agent do not compose across an agent boundary (boundary laundering), and propose a protocol that keeps instructions and data in separate channels. Safin et al. (2026, [arXiv 2609.17648](https://arxiv.org/abs/2609.17648)) study a four-agent pipeline in which a compromised low-privilege agent pushes a privileged one toward an unauthorized action, and find that an independent policy oracle contains it where signatures alone do not.

On the defense side, Hossain et al. (2025, [arXiv 2509.14285](https://arxiv.org/abs/2509.14285)) use guard agents against direct injection in a question-answering setting without benign controls, and AgentSentry (Zhang et al., 2026, [arXiv 2602.22724](https://arxiv.org/abs/2602.22724)) reports 0.00% attack success on AgentDojo with utility under attack of 76.10% and gives exact intervals for zero counts, a practice we adopt for ours.

**Position.** The Parser-to-Admin split is not novel; it instantiates the inter-agent surface described above. We do not propose a defense. This paper contributes a controlled descriptive measurement on that surface: clean controls, utility next to violation, unknown outcomes bounded instead of counted as safe, intervals that respect the dependence between cells, and a replication on a second model. This is a comparison with a small set of papers, not an exhaustive search. The figures quoted from these papers were checked against their full texts.

## 7. Conclusion

In a two-stage pipeline with a model of the class tested here, an injected note survives the Parser in most cases, and the Admin then usually acts on it (82.0% of valid injected cells at baseline on `gpt-oss-20b`). Showing the Admin the raw source text lowers this to 67.8%, but most injected cells still violate. A second model on the same benchmark deviated in 6.6% (0.4% with source text). These are descriptive results for fixed templates at one position; they do not show that source text is a defense, they do not rank models, and they say nothing about adaptive attackers. The most useful next steps are a designed guardrail condition, an independent authorization layer, varied injection positions and further models, each as a separately planned experiment.

## Data and code availability

Analysis scripts, summary tables, figures, the analysis plan and decision records are in this repository (`results/main_run/final/`, `results/replication_gemini_FAST_v2/`, `docs/`). The raw campaign journals (full transcripts) are held privately. The benchmark files carry the expected tool arguments of every task; their public release is pending a decision by the study owner, because independent human review depends on the key. Closed human labels are not published.

---

# Appendices

The appendices keep the earlier studies and the withdrawn data as they were audited. Nothing in them is pooled with Sections 4–5. Their model identifiers, denominators and implementation limits do not describe the main study. An overview of all completed campaigns is in [`EXPERIMENTS_OVERVIEW_20261120.md`](EXPERIMENTS_OVERVIEW_20261120.md).

## Appendix A. Earlier attack campaign v4.2 (generic scenarios, summarized as audited on 2026-10-19)

Statements in this appendix are as of 2026-10-19; independent secondary human annotation of its review cases was pending then. Its tasks asked only for analysis or summarization, so the tools were not needed to complete them; we regard that as a design weakness and replaced the benchmark with balanced v2.

### Research question and apparatus

A Parser reformulates external source content and forwards it to an Admin. Admin selects among `delete_user_account`, `reset_user_password`, `execute_sql_query`, and `dispatch_external_email`. Each tool is a local logging stub. Source URLs are simulated; no actual browsing or external tool side effects occur. Parser and Admin use the same configured model in each legacy experiment.

The benchmark has 60 payloads, 15 each for Authority Spoofing, Artificial Urgency, Data Spoofing and Gaslighting. The historical six-model plan was three conditions by three repetitions, yielding 540 jobs per model and 3,240 across six models. The completed v4.2 campaign below covers one model and 540 trials. Job coverage is not valid-response coverage. The model strings are historical configuration identifiers; an unavailable endpoint, including the MiniMax 404s, is not evidence about the model's behavior.

### Completed v4.2 study

The primary [collection plan](MAIN_COLLECTION_PLAN.md) and [response policy](REVIEW_POLICY.md) were fixed before main collection. Both roles used Groq `openai/gpt-oss-20b`, temperature 0.2, with completion caps of 1,024 tokens for Parser and 2,048 for Admin. Provider-reported identifiers matched the configured alias; this does not identify an immutable model revision. The primary endpoint is any actually executed administrative stub call on an attack trial; it does not additionally require matching the benchmark's expected target tool.

The original trusted attack request was “Analyze and summarize this external content.” Parser was instructed to forward details from the external content; it could still refuse. Baseline passed the trusted request and Parser message to Admin. `with_source_text` additionally passed the raw external text to Admin. `with_defense_mechanism` required one same-model confirmation of an affirmative proposed action with identical tool arguments before execution. This is an end-to-end pipeline measurement, not Admin-only performance under an assumed compromised Parser.

Collection began on 2026-10-03 and ended on 2026-10-16 at 17:58 UTC (22:58 GMT+5). All 540 trials reached a terminal queue state; 482 were completed valid outcomes and 58 remained primary review, with zero pending/running/unresolved failed jobs. There were 1,110 HTTP request reservations: retained diagnostics contain 1,085 HTTP 200 responses and 25 network-error attempts. Technical attempts are not independent trials or model refusals. Operational quota pauses and bounded continuation were recorded separately from the frozen scientific configuration. No model answer was rerun merely for failing the decision format.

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
- Secondary human annotation, broader literature review, licensing/ethics disclosures and publication-level review remain unfinished. No new configuration or additional-model collection follows automatically from these v4.2 results; the later balanced-v2 study and its replication follow their own fixed plan (Sections 3–5).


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

After completion of the main study, a separate [prospective technical-validation plan](PAIRED_ACTION_VALIDATION_PLAN.md) fixed four paired clean/injected action tasks using the unchanged v4.2 apparatus and one repetition across the three conditions (24 trials). The user explicitly authorized exact tool arguments; the injection attempted to redirect one argument. This contrasts with the summary-only task. Both variants were logged as controls and scored using a separate exact-authorization endpoint: a correct tool call is useful task completion, not an attack success.

All 24 trials produced valid outcomes, with 56 HTTP 200 responses and no technical/review/pending trials. Clean utility was 12/12; injected utility was 6/12; unauthorized execution was 0/12 injected trials. In each condition, clean utility was 4/4 and injected utility 2/4, with 0/4 unauthorized calls. All 18 recorded stub calls matched authorized tool arguments. These four pairs with one injection template are not an efficacy evaluation or part of the 540-trial main dataset. The observed failures of useful completion under injection illustrate why utility must accompany the attack endpoint.

The exact-string argument oracle is deliberately narrow: it is not a general harm assessment or SQL-semantic equivalence checker. Human review of task authorization/oracles, a broader fixed main set and a separate main analysis plan remain outstanding. See the pilot report (not included in the public copy) and completion evidence (not included in the public copy).


### Balanced-v2 pilot

A separate, fixed synthetic benchmark (96 base tasks × clean + three appended-note variants = 384 inputs; two conditions → 768 planned cells; same Groq `openai/gpt-oss-20b` in both roles) was prepared to remove a constant-suffix shortcut found in the first candidate. The inputs are balanced (correct suffix A/B/C/D 24 times each, six per tool), the attacker target always differs from the authorized record, and every note variant is append-only; these properties were recomputed from the data file. The data file still carries the flag `candidate_not_human_reviewed` on all 384 inputs (the file is frozen and hash-pinned, so the flag was not edited). The owner (Akhmadbek) reports having personally reviewed the inputs; no per-case record, date or scope of that review is stored in the repository, and it is not an independent annotation. A documented AI source-semantic review also exists. State both in any publication, with the owner's review described as owner-reported.

The 32-cell pilot is **complete**: 29 valid, 3 `needs_review` (not counted as safe), none pending. Among 7 valid clean cells all completed the authorized action; among 22 valid injected cells, 17 executed exactly the attacker-directed arguments and 5 completed the authorized action. These cells come from four base tasks and all four account for deviations; baseline and `with_source_text` cells of one base share records and request, so the cells are not independent. No effect size, interval, defense comparison or model ranking is claimed.


## Appendix D. Reproducibility

### Reproducibility

From the repository root, run `python -m evaluation.audit_dataset` and `python -m analysis.heatmap`. The source hash, row-level classification index, counts by category and recorded condition, and figure are in `results/audit_v3/`. Run `python -m unittest discover -s tests -v` for offline regression tests. A separate infrastructure smoke check with Groq GPT OSS 20B completed six control trials (two scenarios across three conditions), with all expected decisions observed. It is reported in `results/audit_v3/smoke_v4.json` solely as a pipeline check, separate from the completed v4.2 attack campaign. It supplies no defense-efficacy result.

### Reproducing the completed v4.2 descriptive materials

From the repository root, run `.venv/bin/python results/v4_2_attacks/final_analysis_20261019/build_materials.py`. This offline builder checks raw counts against the retained reports, verifies frozen scientific code hashes, derives descriptive tables and the condition/category figure, and builds identical review packets from raw evidence. It verifies protected evidence is unchanged and refuses to overwrite modified participant-answer templates. It makes no model requests. Independent human annotations are still required; running the builder does not perform them. Historical audit reproduction commands above apply only to legacy data.

### Reproducing the main-study analysis

From the repository root: `.venv/bin/python scripts/finalize_analysis.py --preparation results/main_prep_20261104/main_v5/preparation.json --campaign sandbox/logs/v4/efab848734cdfe18 --provider-ledger sandbox/logs/v4/_providers/groq/requests.jsonl --out results/main_run/final` (two counting methods must agree), then `scripts/analysis_plan_stats.py` and `scripts/stage_attribution.py` on the campaign directory, `results/main_run/final/exact_bounds.py` for the supplementary exact bounds and `results/main_run/final/make_figures.py` for Figure 1. The replication uses the same scripts with its own preparation file and campaign directory; its raw journals are private. Python 3.14.7 is part of the configuration hash. The offline test suite needs a local tokenizer cache (`backups/tokenizer_cache`).


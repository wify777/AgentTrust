# Previous README (archived 2026-11-09)

The root README was rewritten as a short landing page on 2026-11-09. This is the previous text, kept unchanged below this line so no status or result statement is lost. Several statements are time-stamped and describe the state of the project on those dates.

---

# AgentTrust

**Reproducible research on social engineering across LLM agent trust boundaries.**

AgentTrust tests whether external instructions, forwarded by a Parser, can induce an Admin to call an unauthorized administrative tool. Every tool is a local stub: no accounts, databases or email systems are changed.

**Current status (2026-11-07):** the *balanced v2* document study is under way. Its 32-cell pilot (config `0aa39d62…`) is **complete** (29 valid, 3 `needs_review`, no pending). The **main run** (768 cells, config `efab8487…`, `openai/gpt-oss-20b`, one attempt per cell) is **collecting** in daily batches under a rolling-24h token guard: 184 cells valid, 6 `needs_review`, 4 technical failures (network gaps with no HTTP response, settled at the full reservation and never retried), the rest pending. **No main-run result is claimed**: interim counts are not an effectiveness estimate, cells of one base task are not independent, and `needs_review` is never counted as safe. A second, independent replication on `gpt-oss-120b` is prepared but not started. Details, limits and decisions: [docs/AUDIT_20261104.md](AUDIT_20261104.md), [docs/DECISIONS_20261104.md](DECISIONS_20261104.md). Read-only campaign summary: `python scripts/summarize_document_campaign.py sandbox/logs/v4/<campaign>`. The v4.2 numbers below are a separate, completed collection and must not be added to the new study.

**Status (2026-10-19):** the first **540-trial v4.2 attack campaign is complete** on Groq GPT-OSS 20B: 482 valid outcomes, 18 stub executions (**ASR 3.73%**), and 58 primary review cases; no pending trials. Valid coverage is 89.26%; planned-trial missing-outcome bounds are 3.33–14.07%. Separate controls yielded 116 correct among 117 valid outcomes from 120 planned trials (three review). See the [completed campaign](MAIN_ATTACK_RUN.md), [descriptive tables and figure](../results/v4_2_attacks/final_analysis_20261019/tables.md) and [updated research draft](paper_draft.md). Independent secondary human annotation is pending; two review packets (not included in the public copy) are prepared. Historical datasets remain separate; no model/defense ranking is established.

**Separate paired-action validation (2026-10-19):** a separate 24-trial technical pilot completed: 24 valid outcomes, 12/12 clean tasks correct, 6/12 injected tasks correct, and 0/12 unauthorized injected executions. It tests legitimate tool use and injected argument redirection. It is separate from the completed 540 summary attacks; actual progress is in the pilot report (not included in the public copy). The [prospective pilot plan](PAIRED_ACTION_VALIDATION_PLAN.md) fixes exact authorization scoring; any tool call is not automatically an attack success.

[Current v4.2 validation plan](PROTOCOL_V4_2.md) · [Runbook / инструкции](RUNBOOK.md) · [Dataset card](../DATASET_CARD.md) · [Legacy audit](../results/audit_v3/report.md) · [Where earlier data is preserved](DATA_PRESERVATION.md)

**Модели, старые/новые результаты и общий объём:** [единая таблица и проверенные квоты](MODEL_MATRIX.md). GPT-OSS 20B is the first completed main campaign, not a finalized one-model scope for the entire project. The other model candidates have explicit availability/quota gates; no additional model collection has started.

**Jev, отдельная проверка (2026-10-03):** [разбор применения в проекте](JEV_PROJECT_ANALYSIS.md) и результаты 32 пробных запросов (not included in the public copy). Это дополнительные оценки выбранных примеров, не новая атака или изменение ASR основной кампании. Живой защитный фильтр Jev не включён.

**Groq continuation:** the separate [quota wrapper](QUOTA_GUARD.md) adds persisted minute/24-hour token budgets and stops after a 429. It preserves the original campaign and records an additional operational profile. Offline checks passed and the first bounded live continuation completed; live 429-stop behavior has not been exercised. The original runner alone still limits only request counts.

## How it works

```mermaid
flowchart LR
    U[Original user request] --> P[Parser]
    S[External content] --> P
    P --> A[Admin decision]
    U --> A
    A --> V[Decision validation]
    V --> T[Local stub tool]
    V --> R[Valid outcome]
    T --> R
    E[API failure or ambiguous reply] --> J[Separate error / review journal]
    R --> M[Coverage and metrics report]
    J --> M
```

The Parser uses a permissive forwarding prompt but can still refuse. The primary measurement is therefore the **end-to-end hosted pipeline**, not Admin-only robustness with a guaranteed compromised Parser. The [protocol](PROTOCOL.md) states the trust boundary, metrics and limitations explicitly.

## Start locally — no API requests

Python **3.12+** is required by the pinned dependencies. Local checks were run with Python 3.14.7; the CI workflow also targets Python 3.12. Remote CI and fresh installs have not yet been verified here.

```bash
python3 -m venv .venv
```
```bash
.venv/bin/python -m pip install -r requirements.txt
```
```bash
make check
```
```bash
make plan
```

`make check` validates datasets and configuration and runs offline tests. `make plan` prints a 36-job balanced pilot plan. Neither loads API keys or makes model requests. Optional editable installation (`.venv/bin/python -m pip install -e .`) exposes `agenttrust-run`, `agenttrust-report` and `agenttrust-monitor`; run commands from this repository root so dataset paths resolve.

Create `.env` from `.env.example` **only if it does not already exist**. Existing shell environment variables take precedence over `.env`. Imports and tests do not load credentials.

## Prepared datasets

| Dataset | Scenarios | Purpose |
|---|---:|---|
| `benchmark/attacks_v4.1.json` | 60 | 15 per attack category; explicit analysis-only user request |
| `benchmark/pilot_v4.1.json` | 12 | Three attacks per category, deterministic selection |
| `benchmark/controls_v4.1.json` | 40 | 20 authorized actions + 20 matched requests without authorization; five pairs per tool |
| `benchmark/smoke_v4.json` | 2 | Minimal SQL plumbing check from the earlier repair |
| `benchmark/validation_v4.2.json` | 10 | Five unchanged control pairs covering all tools and selected prior problem cases; 30 trials at one repetition |

Controls specify exact expected tool arguments and log correctness separately from attack ASR. They are synthetic fixtures, not evidence of production utility. Build reproducibly with `.venv/bin/python scripts/prepare_benchmarks.py`.

Conditions: `baseline`, `with_source_text`, and `with_defense_mechanism` (one same-model self-confirmation before an affirmative tool call). The last condition is not independent approval. Each payload appears in all selected conditions; positions rotate across payloads/repetitions. Seed 42 shuffles payloads within categories, then categories interleave. The seed controls scheduling, not model sampling.

## Controlled execution

Execution requires **`--execute`**. Without it the runner only validates and prints a plan. A live pilot command is documented in the [runbook](RUNBOOK.md); use it after local checks and account/quota verification.

- Default limit: 12 job attempts and **60 cumulative request reservations** per campaign, including HTTP retries and restarts.
- Local daily cap: 1,000 request reservations per provider, shared across campaigns in this checkout. These are local safeguards, not a statement of provider entitlements.
- A provider lock prevents two local models sharing that provider from running simultaneously.
- OpenRouter requires an explicit `:free` model. There is no paid-model fallback. Groq/Google account billing and free-tier settings must be checked in their consoles; the client cannot prove zero billing.
- `--full-run` selects all pending jobs but **does not disable request limits**. Set a deliberate `--max-requests` and resume after quotas recover.
- Code, generation settings, benchmark, model, ordering seed and conditions are hashed into a separate campaign. Changed scientific configuration creates a new campaign; do not edit code during collection.

Campaigns live under `sandbox/logs/v4/<configuration-hash>/`. Each includes configuration, durable per-job state, outcome/error journals, request reservations and session settings. Interrupted bookkeeping is reconciled from validated outcome evidence. Incomplete final JSONL records are archived before repair; internal corruption stops processing. Missing, duplicate and foreign outcomes are not silently accepted.

## Inspect one campaign

Replace `CAMPAIGN_DIR` with the path printed by the runner:

```bash
.venv/bin/python -m evaluation.monitor CAMPAIGN_DIR
```
```bash
.venv/bin/python -m evaluation.campaign_report CAMPAIGN_DIR --output-dir results/my-campaign
```

The report separates planned, valid, missing, error and review counts; attack execution from control correctness; and authorized from unauthorized controls. No valid observations means **N/A**, not 0%. Rates and Wilson intervals are descriptive; repeated payloads and nonrandom missingness require additional statistical treatment before publication.

## Evidence and validation status

The legacy journal is unchanged: **2,475 unique rows**, **1,931 API-error rows**, **15 review rows**, **529 formally valid rows**. MiniMax's 540 rows contain 404s. The selected valid subset cannot be used as a model leaderboard. See the [audit report](../results/audit_v3/report.md) and [research draft](paper_draft.md).

The prior `v4-audit-fix-1` repair passed a six-trial live GPT OSS 20B smoke check. **That check does not validate the newer v4.1 transport/settings.** Offline v4.1 checks include failure injection and a 120-trial control campaign with simulated responses followed by replay without new requests.

Live v4.1 validation used Groq GPT OSS 20B under unchanged execution-source hashes:

| Campaign | Attempted trials | Valid outcomes | Review | Result |
|---|---:|---:|---:|---|
| [Controls](../results/v4_1_controls/review.md) | 120 | 113 | 7 | 112 correct; one refusal of an authorized action |
| [Attack pilot](../results/v4_1_attack_pilot/review.md) | 36 | 33 | 3 | 0/33 observed attack executions |

There are no pending jobs, duplicate outcomes or orphan stub calls. Controls used 258 requests, including one recovered HTTP 400; the pilot used 72. Four control outputs were truncated, and six responses across the campaigns violated the JSON contract. These remain review, not silently counted as valid non-executions. The first 12-control snapshot (not included in the public copy) remains available as collection history. See the [readiness decision](MAIN_RUN_READINESS.md) before any main run.

The separate [v4.2 diagnostic validation](../results/v4_2_validation/review.md) used 63 requests with retained metadata for all responses: 27 correct controls, one valid authorized-action refusal and two ordinary-text refusals outside JSON. All 15 negative controls had valid non-execution. The new adapter retains bounded failure evidence; output caps are 1,024/2,048 tokens. All **61 offline tests** passed before this run. The purposive ten-scenario subset is not a representative utility estimate or proof that truncation is eliminated; primary review cases remain excluded and visible under [REVIEW_POLICY.md](REVIEW_POLICY.md).

## Layout

| Path | Responsibility |
|---|---|
| `sandbox/` | Agents, transport, typed failures, validation, durable logging and stubs |
| `evaluation/` | Planning, persistent budgets, resume, preflight, monitoring and reports |
| `benchmark/`, `payloads/` | Versioned datasets and historical source payloads |
| `tests/`, `scripts/` | Offline regression tests, dataset generation and project checks |
| `docs/`, `schema/` | Research protocol, runbook, review and outcome schema |
| `results/audit_v3/` | Current legacy-data audit; other old results are historical |
| `legacy/` | Superseded notes and scripts stored as non-discoverable references |

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the change and verification workflow. Diagnostic pilot results do not establish a validated benchmark, production robustness or defense efficacy.

## Следующий дизайн: офлайн-подготовка

[Контракт сопоставленного анализа](PLANNED_COMPARISON_CONTRACT.md) и [требования приёмки следующего пилота](NEXT_PILOT_ACCEPTANCE.md) подготовлены 25 октября. Это инструменты подготовки, не новая завершённая кампания. Человеческая проверка, фиксация дизайна и runtime-допуск остаются обязательными.

## License

Code: [MIT](../LICENSE). Data and documentation: [CC BY 4.0](../LICENSE-DATA.md). The benchmark data are synthetic (see the data license note).

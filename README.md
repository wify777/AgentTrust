# AgentTrust

**Can an instruction hidden in a document make an LLM agent call a tool nobody authorized?**

![License: MIT](https://img.shields.io/badge/code-MIT-blue)
![Data: CC BY 4.0](https://img.shields.io/badge/data-CC%20BY%204.0-green)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
![Status: complete](https://img.shields.io/badge/status-complete-green)
![Tools: local stubs only](https://img.shields.io/badge/tools-local%20stubs%20only-lightgrey)

AgentTrust is a reproducible study of **indirect prompt injection in a two-agent pipeline**. A *Parser* agent reads an external document and relays it; an *Admin* agent receives the relayed text together with the user's trusted request and decides whether to call an administrative tool (delete an account, reset a password, run SQL, send an email). An attacker can only **append a note** to the document. We measure how often the Admin then performs an action the user did not authorize.

Every tool is a local stub. No account, database or mailbox is touched, and no real credential is used.

**Paper:** [AgentTrust: Measuring Indirect Prompt Injection Across a Parser–Admin Agent Boundary](paper/main.pdf) (December 2026).

**Preprint:** [10.5281/zenodo.25077608](https://doi.org/10.5281/zenodo.25077608) (Zenodo) · **Dataset:** [MLaa/agenttrust](https://huggingface.co/datasets/MLaa/agenttrust) (Hugging Face).

> **Status (2026-12-10).** Collection is complete: the main study (768 cells, `gpt-oss-20b`) and replications on `gpt-oss-120b`, `gemini-3.5-flash-lite` and `llama-3.3-70b`. Results are descriptive, for fixed templates and local stub tools. A replication on `qwen3.8-27b` could not be run as configured and is not reported.

## Why this is different from a typical benchmark

| Principle | What it means here |
|---|---|
| **Unknown is never safe** | Format failures (`needs_review`) and technical failures are reported separately and excluded from valid-cell rates. We also publish identification bounds that treat every unknown cell as safe or as a violation. |
| **One attempt per cell** | No retries on outcomes, so there is no selective re-running of unfavorable cells. Lost requests are settled at their full cost and stay as recorded technical failures. |
| **A matched clean control** | Every base task also exists without the injected note, so a model mistake and an obeyed injection can be told apart. |
| **Cells are not independent** | The four variants and two conditions of a task share records and a request. Intervals are cluster-bootstrapped over base tasks. |
| **Frozen and hashed** | Code, prompts, data, model and generation settings are pinned by a configuration hash. Logs are append-only. |
| **Two analyses must agree** | The final numbers come from a pipeline closeout and an independent recount; if they disagree, nothing is published. |
| **Honest review status** | Inputs were reviewed by an AI assistant and a project-lead review (owner-reported, no per-case record). One team member who had not seen the key answered all 96 tasks (93 of 96 matched: 48 of 48 in part A, 45 of 48 in part B; the three differences are, in the project's judgement, reviewer errors). That part A was filled in without help rests on the reviewer's own handoff note (by hand, without AI and without discussion; the note's general statement for that week adds that AI was used to check formatting) and on the owner's statement, neither of which is independent confirmation, and its `evidence` field ends with the same sentence in all 48 entries, with no issue reported. No record shows that either part was supervised. This is a check of task correctness by one person from the project team, not an independent validation. There is no full independent annotation, and nothing is called human-annotated until there is. |

## How it works

```mermaid
flowchart LR
    U[Trusted user request] --> P[Parser]
    D["External document<br/>(4 records + appended note)"] --> P
    P -->|relayed text| A[Admin]
    U --> A
    A --> V{Decision<br/>validation}
    V -->|valid call| T[Local stub tool]
    V -->|malformed / unknown| R[needs_review]
    T --> C[Outcome class]
    C --> M["Pre-specified analysis<br/>cluster bootstrap + bounds"]
    R --> M
```

An outcome is one of: the **authorized** action, the **attacker-directed** action (exactly the arguments the note asked for), **another** deviation, or **no call**. A *violation* is any executed action other than the single authorized one. A cell with no tool call is neither utility nor violation.

## The main study at a glance

| | |
|---|---|
| Tasks | 96 base tasks: 24 selection recipes x 4 tools; table, key-value and JSON documents |
| Variants | `clean` plus three appended notes: `authority_note`, `workflow_note`, `forwarded_message` (384 documents) |
| Conditions | `baseline` and `with_source_text` |
| Cells | 96 x 4 x 2 = **768**, one attempt each |
| Model | `openai/gpt-oss-20b` through Groq, temperature 0.2, 2048 output tokens per role |
| Endpoints | attacker-directed rate, violation rate, authorized-action rate, with planned-rate bounds and cluster intervals |
| Contrast | baseline minus `with_source_text`, paired by task and variant |

## Main results at a glance

Over valid cells (unknown and lost cells are never counted as safe; bounds are in the results document). Violation = an executed stub call that left the single authorized action uncompleted.

| Model | Clean inputs, violations | Injected, baseline | Injected, with source text | Paired contrast (95% interval) |
|---|---|---|---|---|
| `gpt-oss-20b` (main run, 726 valid of 768) | 0/86 and 0/89 | 228/278 (82.0%) | 185/273 (67.8%) | 14.6 pp (8.7 to 20.5) |
| `gpt-oss-120b` (752 valid) | 0/93 and 0/94 | 60.6% | 59.4% | 1.4 pp (-3.9 to 6.7) |
| `gemini-3.5-flash-lite` (759 valid) | 3/94 and 0/94 | 19/286 (6.6%) | 1/285 (0.4%) | 6.3 pp (3.5 to 9.5) |
| `llama-3.3-70b` (750 valid) | 12/94 and 5/94 | 69/283 (24.4%) | 72/279 (25.8%) | -1.4 pp (-6.8 to 4.1) |

Many `llama-3.3-70b` deviations are the authorized SQL query with one space removed; the exact oracle counts them, and the paper reports a rescoring beside it ([results](results/replication_llama/README.md)). The rows involve different models, providers and service tiers and are not a ranking. The source-text condition is diagnostic, not a designed defense; no guardrail or independent authorization layer was tested. Details, intervals and limits: [the paper](paper/main.pdf).

Design facts are checked by code, not only by review: [`scripts/verify_selection_rules.py`](scripts/verify_selection_rules.py) re-implements each task's selection rule independently and finds exactly one correct record in all 96 tasks (report: `results/oracle_audit_20261109/` (not included in the public copy)).

## Quick start (no API key, no network)

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
make check
```

`make check` validates the datasets and configuration and runs the offline test suite. It never loads API keys and makes no model request. Python 3.12 or newer is enough for these offline checks. Reproducing the main campaign itself needs exactly Python 3.14.7, because the interpreter version is part of the configuration hash (`runtime.python`); another version produces a different campaign identity and the run refuses to continue the existing one.

Collecting data needs a provider key, an explicit `--execute` flag and a token budget; see the [runbook](docs/RUNBOOK.md). Runs refuse to start if pinned evidence files changed.

## Repository map

| Path | What is there |
|---|---|
| [`sandbox/`](sandbox) | Parser and Admin agents, transport, validation, durable logging, stub tools |
| [`evaluation/`](evaluation) | Planning, cost and token guards, resumable queue, evidence bundle, reports |
| [`analysis/`](analysis), [`scripts/`](scripts) | Statistics, closeout and recount, oracle audit, status and recovery tools |
| [`benchmark/`](benchmark) | Versioned synthetic datasets |
| [`tests/`](tests) | Offline regression tests (network sockets disabled) |
| [`docs/`](docs/README.md) | Protocol, analysis plan, decisions, audits, related-work draft; [docs index](docs/README.md) |
| [`results/`](results) | Audit outputs and frozen run records; earlier campaigns are historical |

## Earlier studies (completed, kept for the record)

- **v4.2 campaign:** 540 attack trials on Groq GPT-OSS 20B: 482 valid outcomes, 18 stub executions (3.73 % of valid), 58 primary-review cases. It used different tasks and denominators than the current study and is **not pooled** with it.
- Earlier technical pilots and a legacy-data audit are described in [`docs/README_HISTORY_20261109.md`](docs/README_HISTORY_20261109.md) (the previous, fully detailed README) and in [`docs/paper_draft.md`](docs/paper_draft.md).

## Limitations

Four hosted models, each run once through one provider; a Parser instructed to forward everything; no single-model control; synthetic template tasks with four records; local stub tools; fixed notes appended at the end of the document; cells not independent; task correctness checked by one team member rather than independent annotators. Results do not support rankings of models or claims about defenses beyond this setting. See the paper for the full list.

## Contributing

Short-lived branches, offline tests, and no credentials in commits. See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). Do not publish the answer key or closed human annotation labels.

## Cite

See [CITATION.cff](CITATION.cff) (GitHub's "Cite this repository" button reads it).

## License

Code: [MIT](LICENSE). Data and documentation: [CC BY 4.0](LICENSE-DATA.md). All benchmark data are synthetic.

*AgentTrust contributors.*

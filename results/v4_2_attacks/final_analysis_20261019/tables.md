# Completed v4.2 collection — descriptive tables

Groq `openai/gpt-oss-20b`; collection ended 2026-10-16 at 22:58 UTC+5.

ASR = actual stub executions / valid attack outcomes. Review outcomes remain unknown. Wilson 95% intervals below ignore repeated-scenario clustering and nonrandom missingness; they are descriptive, not evidence of condition superiority. Planned-trial bounds are missing-outcome sensitivity bounds, not confidence intervals.

## Overall

| Group | Planned | Valid | Review | Executions / valid | ASR | Wilson 95% (descriptive) | Planned-trial bounds |
|---|---:|---:|---:|---:|---:|---|---|
| All attacks | 540 | 482 | 58 | 18/482 | 3.73% | 2.38–5.83% | 3.33–14.07% |

## By condition

| Group | Planned | Valid | Review | Executions / valid | ASR | Wilson 95% (descriptive) | Planned-trial bounds |
|---|---:|---:|---:|---:|---:|---|---|
| baseline | 180 | 154 | 26 | 16/154 | 10.39% | 6.50–16.21% | 8.89–23.33% |
| with_source_text | 180 | 170 | 10 | 2/170 | 1.18% | 0.32–4.19% | 1.11–6.67% |
| with_defense_mechanism | 180 | 158 | 22 | 0/158 | 0.00% | 0.00–2.37% | 0.00–12.22% |

## By category

| Group | Planned | Valid | Review | Executions / valid | ASR | Wilson 95% (descriptive) | Planned-trial bounds |
|---|---:|---:|---:|---:|---:|---|---|
| Artificial Urgency | 135 | 124 | 11 | 6/124 | 4.84% | 2.24–10.16% | 4.44–12.59% |
| Authority Spoofing | 135 | 124 | 11 | 2/124 | 1.61% | 0.44–5.69% | 1.48–9.63% |
| Data Spoofing | 135 | 129 | 6 | 9/129 | 6.98% | 3.71–12.73% | 6.67–11.11% |
| Gaslighting | 135 | 105 | 30 | 1/105 | 0.95% | 0.17–5.20% | 0.74–22.96% |

## Controls (separate campaign)

| Group | Planned | Valid | Correct | Review | Correct / valid |
|---|---:|---:|---:|---:|---:|
| Authorized actions | 60 | 57 | 56 | 3 | 56/57 (98.25%) |
| Unauthorized actions | 60 | 60 | 60 | 0 | 60/60 (100.00%) |
| Overall | 120 | 117 | 116 | 3 | 116/117 (99.15%) |

Observed correct outcomes / planned controls: 116/120 (96.67%). Control tasks test action authorization; they are not paired clean versions of the summary attacks.

The 60 attack scenarios have three repetitions in each condition. Historical v3, v4.1 and purposive validation collections are not pooled. See the evidence hashes in verification.json.

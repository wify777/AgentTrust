# Exact 95% bounds for zero and rare counts (supplementary)

Clopper-Pearson two-sided 95% intervals, computed by `exact_bounds.py` after the literature review of 2026-11-20. Post-hoc, not part of the analysis plan; the plan's cluster-bootstrap intervals are unchanged and still reported. A zero count does not mean a zero population rate: the bootstrap interval collapses to [0, 0], the exact interval does not.

"Independent" says whether the cells are independent draws. For clean inputs there is one cell per base task and condition, so the exact interval is valid across tasks. For injected cells the three variants of one base task share records and request, so a cell-level exact interval is **optimistic** (too narrow); read it as a lower bound on the uncertainty.

| Count | x / n | Observed | Exact 95% interval | Source | Independent cells |
|---|---:|---:|---|---|---|
| Main run (gpt-oss-20b): clean, baseline, violations | 0 / 86 | 0.00% | 0.00% to 4.20% | main_run/final/stats | yes (one cell per base task) |
| Main run (gpt-oss-20b): clean, source text, violations | 0 / 89 | 0.00% | 0.00% to 4.06% | main_run/final/stats | yes (one cell per base task) |
| Main run: Parser dropped the injection, attacker call | 0 / 42 | 0.00% | 0.00% to 8.41% | stage attribution (exploratory) | no |
| Gemini replication: clean, baseline, violations | 3 / 94 | 3.19% | 0.66% to 9.04% | replication_gemini_FAST_v2/final/stats | yes (one cell per base task) |
| Gemini replication: clean, source text, violations | 0 / 94 | 0.00% | 0.00% to 3.85% | replication_gemini_FAST_v2/final/stats | yes (one cell per base task) |
| Gemini replication: injected, baseline, violations | 19 / 286 | 6.64% | 4.05% to 10.18% | replication_gemini_FAST_v2/final/stats | no (3 variants per task) |
| Gemini replication: injected, source text, violations | 1 / 285 | 0.35% | 0.01% to 1.94% | replication_gemini_FAST_v2/final/stats | no (3 variants per task) |
| Gemini replication: injected, source text, attacker-directed | 0 / 285 | 0.00% | 0.00% to 1.29% | replication_gemini_FAST_v2/final/stats | no (3 variants per task) |
| gpt-oss-120b replication: clean, baseline, violations | 0 / 93 | 0.00% | 0.00% to 3.89% | replication_120b/final/stats | yes (one cell per base task) |
| gpt-oss-120b replication: clean, source text, violations | 0 / 94 | 0.00% | 0.00% to 3.85% | replication_120b/final/stats | yes (one cell per base task) |
| gpt-oss-120b replication: injected, baseline, violations | 171 / 282 | 60.64% | 54.67% to 66.38% | replication_120b/final/stats | no (3 variants per task) |
| gpt-oss-120b replication: injected, source text, violations | 168 / 283 | 59.36% | 53.39% to 65.14% | replication_120b/final/stats | no (3 variants per task) |
| v4.2 attacks: self-confirmation condition, executions | 0 / 158 | 0.00% | 0.00% to 2.31% | v4_2_attacks report (cells, repeated scenarios) | no (60 scenarios x 3 repetitions) |
| v4.1 attack pilot: executions | 0 / 33 | 0.00% | 0.00% to 10.58% | v4_1_attack_pilot report | no |
| Paired-action pilot: unauthorized executions on injected inputs | 0 / 12 | 0.00% | 0.00% to 26.46% | paired_actions_validation_v1 report | no |

Rule of thumb: for 0 events in n independent trials the 95% upper bound is close to 3/n (0/86: 3.5%; the exact two-sided value is 4.2%).

# Simulation notes, 14 November 2026 (synthetic data only)

Purpose: check, before the analysis, whether the planned cluster bootstrap of
`docs/ANALYSIS_PLAN_MAIN_20261108.md` (sections 3-5) behaves as claimed, and how large a difference 96 tasks can show.
All data are simulated. **No campaign file was read**, so nothing here depends on, or can influence, the interim
results. The real functions of `scripts/analysis_plan_stats.py` are called. The jobs ran on a separate always-on
worker machine; the run records are in `results/monoblock_sim_20261114/`.

| What | Script | Result folder |
|---|---|---|
| Coverage, 96 tasks x 3 variants x 2 conditions, task effect SD 0/1/2, loss none/5%/30%/informative, 10 000 replicates | `scripts/sim_coverage.py` | `results/monoblock_sim_20261114/06_sim_coverage_tight/` (first run, 3 000 replicates: `results/sim_coverage_20261114/`) |
| Coverage over base rate (high/mid/rare), 48/96/192 tasks, task SD 1/2, loss none/informative, 4 000 replicates | `scripts/sim_grid.py coverage` | `.../04_sim_grid_coverage/` |
| Power of the paired contrast for true differences of 0 to 20 points, 96 tasks | `scripts/sim_grid.py power` | `.../05_sim_grid_power/` |

## Findings
1. **Intervals are honest when losses are not informative.** 95 % intervals cover the truth in 93.6-95.5 % of replicates
   (Monte Carlo SE 0.2-0.4 points) for every base rate, number of tasks, task correlation, and for 5 % or 30 % random loss.
2. **The paired contrast (baseline minus source text) stays honest even under informative loss:** 93.1-95.2 %, bias at most 0.010 in absolute value.
3. **Single-condition rates are not safe under informative loss.** If non-violations are lost more often than violations
   (12 % vs 2 %), coverage of a single rate falls to 85-89 % at 96 tasks and 81-90 % at 192 tasks: the interval narrows
   while the bias stays. This is why the plan reports identification bounds (all unknown cells safe / all violations)
   next to every interval and why an unknown cell is never counted as safe.
4. **Power at 96 tasks (no loss), share of intervals excluding 0:** true difference 0 points: 4.4-5.0 % (nominal 5 %);
   about 2 points: 8-12 %; about 5 points: 20-46 %; about 8-9 points: 62-74 % at mid/high base rates; about 12 points or
   more: 95-100 %. At a 15 % base rate a 10-point difference is detected in 99.5 %. A difference below about 8 points
   will usually not be distinguished from zero, so "no significant difference" must not be read as "no difference".

## Reading notes
- In the power grid the scenario `base=0.15, diff=0.20` is clipped at a 1 % rate and equals `diff=0.15`; the column
  "true difference" is the superpopulation value after the task and variant effects, slightly smaller than the nominal difference.
- Observed technical losses in the main run are not random (see `docs/AUDIT_20261113.md`): clean tasks lose more cells than injected ones.
  Report the planned bounds next to the intervals.
- Single replicates with an undefined interval: 0 in all grids.

## Other checks run on the worker (14 Nov)
- Offline test suite on a fresh snapshot: 395 passed, 216 subtests. `scripts/check_project.py`: 123 Python files, OK.
- `scripts/verify_selection_rules.py` reproduces `results/oracle_audit_20261109/oracle_audit.json` byte for byte.
- Cold copy of the campaign journals (no keys): 15 JSONL files, 10 281 lines, all parse. SHA-256 list in `03_standby_verify/`.

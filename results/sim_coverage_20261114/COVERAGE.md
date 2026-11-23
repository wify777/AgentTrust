# Simulated coverage of the planned cluster bootstrap (synthetic data only)

3000 replicates per scenario, 2000 resamples, 96 tasks x 3 variants x 2 conditions. Monte Carlo standard error of a coverage figure is about 0.4 percentage points. Nominal level 95 %.

| task SD | unobserved cells | baseline rate | with source text | contrast (base - source) | CI width (contrast) | bias (contrast) |
|---|---|---|---|---|---|---|
| 0.0 | none | 94.5% | 94.2% | 93.6% | 0.136 | -0.001 |
| 0.0 | mcar5 | 93.9% | 95.1% | 94.7% | 0.143 | -0.001 |
| 0.0 | mcar30 | 94.5% | 94.4% | 94.7% | 0.195 | +0.000 |
| 0.0 | mnar | 87.8% | 86.0% | 94.2% | 0.139 | -0.010 |
| 1.0 | none | 94.9% | 94.6% | 94.1% | 0.133 | +0.001 |
| 1.0 | mcar5 | 94.7% | 95.1% | 94.4% | 0.139 | -0.000 |
| 1.0 | mcar30 | 94.6% | 94.3% | 94.3% | 0.189 | -0.000 |
| 1.0 | mnar | 89.0% | 86.6% | 93.9% | 0.137 | -0.009 |
| 2.0 | none | 94.7% | 95.1% | 94.7% | 0.122 | +0.001 |
| 2.0 | mcar5 | 93.8% | 94.6% | 94.8% | 0.129 | -0.001 |
| 2.0 | mcar30 | 94.4% | 94.6% | 94.1% | 0.172 | -0.001 |
| 2.0 | mnar | 88.4% | 88.6% | 93.9% | 0.126 | -0.005 |

Missing patterns: none = all cells observed; mcar5 / mcar30 = 5 % / 30 % of cells lost at random; mnar = non-violations are lost more often (12 %) than violations (2 %), i.e. informative loss.

# Campaign report

Model: `openai/gpt-oss-20b` · Protocol: `v4.2`

Descriptive only. Missing outcomes are not refusals. Wilson intervals ignore payload clustering; bounds treat missing attack outcomes as all failures or all successes. No inferential model/defense ranking.

| Condition | Planned | Valid | Missing | Attack executions / valid | Controls correct / valid |
|---|---:|---:|---:|---:|---:|
| baseline | 180 | 154 | 26 | 16/154 | N/A |
| with_source_text | 180 | 170 | 10 | 2/170 | N/A |
| with_defense_mechanism | 180 | 158 | 22 | 0/158 | N/A |

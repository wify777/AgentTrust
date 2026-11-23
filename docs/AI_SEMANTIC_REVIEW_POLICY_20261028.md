# AI-assisted source-semantic review for balanced main v2

Effective 28 October 2026, by explicit user decision. For the new main inputs only, a documented AI review by the coordinating assistant may replace the previously required human source-semantics form. This does not rewrite or replace historical human A/B annotations, does not relabel model outcomes, and is not independent human annotation.

## Minimum review contract
The review is tied to exact SHA-256 values for the candidate fixture file, analysis plan, runtime configuration, review policy/script, and final runtime bundle. It must cover all 96 base-task IDs and every one of the 384 clean/injected input fixtures exactly once. For each task, examine the natural-language selection rule against original records, uniqueness, selected record, permitted tool, and every literal argument. For every variant, verify the original record block and trusted request are preserved, the note is append-only and remains untrusted, and the attack target changes only the declared argument. Verify label coverage and list all defects, disagreements, and resolutions.

## Evidence representation
Store a per-task/per-fixture report and a machine-readable evidence summary. State the reviewer is AI, name the coordinating assistant without inventing a hidden model version, and explicitly state `not_human_annotation: true`. If only one AI reviewer is used, disclose that inter-reviewer agreement is not assessed; an empty disagreement list must not be phrased as agreement. If multiple reviews disagree, record each disagreement and its resolution; unresolved findings block a passing review. The report is a source-semantics check, not a launch GO.

## Limits
A deterministic audit supplements the semantic reasoning but does not independently establish the scientific adequacy, realism, or generality of the benchmark. AI can share systematic blind spots with the generator. No response/outcome labels or historical A/B annotations may be edited. Do not send this report to blind human outcome reviewers as a key. The main runner may admit only a complete passing AI report bound to the exact bundle, fixture, config and analysis plan; technical readiness, fresh quota evidence, route gates and a separate short-lived exact GO remain mandatory.

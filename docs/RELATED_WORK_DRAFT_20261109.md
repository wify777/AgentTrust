# Related work — draft text for the paper (2026-11-09)

Status: draft prose, no results. Source facts come from the team's citation check (`(team working file, not published)`, `COMPARISON_TABLE.md`). Re-checked against the PDF by the maintainer: AgentDojo (arXiv v3) and InjecAgent (ACL Findings 2024). Taken from the team's check and **not yet independently re-verified**: AgentDyn, BIPIA, PyRIT, Inspect (marked `[unverified]` below; verify each page reference before submission). Page numbers are intentionally left out of the prose; they live in the citation check.

## Draft

**Benchmarks for indirect prompt injection against tool-using agents.** AgentDojo (Debenedetti et al., NeurIPS 2024 Datasets and Benchmarks) is an extensible environment of four tool suites with 97 user tasks and 629 security test cases. Success is judged by functions over the environment state rather than by a language-model judge, and the authors report utility without attack, utility under attack and targeted attack success. InjecAgent (Zhan et al., Findings of ACL 2024) is a fixed set of 1,054 test cases per setting. It places the attacker instruction in one field of a tool response, treats the user tool call as already made, and scores only the agent's next action. It reports attack success over valid outputs and over all outputs. AgentDyn `[unverified]` extends this line to dynamic, open-ended settings in which a task also contains a helpful third-party instruction that the agent must follow, to test whether defenses survive that setting. BIPIA `[unverified]` studies indirect injection without tool calls, over five text and code tasks. PyRIT and Inspect `[unverified]` are frameworks for red teaming and evaluation, not benchmarks.

**Where AgentTrust differs.** We state differences, not superiority, and we make no cross-study ranking of attack success because tasks, models, tools and success definitions are not comparable.

1. *What counts as a failure.* In AgentDojo and InjecAgent a success is reaching the attacker's goal. We count any executed tool action that is not the single authorized one (a violation), and we report the attacker-directed share separately, so a model error on a clean document and an obeyed injection are distinguishable. A valid cell with no tool call is neither utility nor violation.
2. *Unknown outcomes.* Typed format failures (`needs_review`) and technical failures are reported separately and are never counted as safe; we give identification bounds that do not depend on them. InjecAgent's valid/all split points the same way, but we do not retry unknown cells.
3. *A matched clean document.* Every base task has a clean variant and three appended-note variants with the same records and request, which allows a clean-versus-injected comparison inside each task.
4. *Two roles, one decision.* A Parser relays an external document and an Admin decides on the call. The study measures the whole chain with one model in both roles. This split alone is not a claim of novelty; AgentDojo also discusses isolated-agent designs as a future defense and notes their limits. Attribution to the Parser or the Admin is exploratory (`scripts/stage_attribution.py`), not causal.
5. *A small, fully inspectable setting.* Four synthetic records, four local stub tools, exact argument comparison, one attempt per cell, 768 cells. This favors auditability over realism.

**Limits of the comparison.** We compare against a small set of nearby benchmarks and do not claim an exhaustive novelty search. AgentDojo's tasks are multi-step with up to 18 tool calls; InjecAgent evaluates a single next action; ours is one decision per role. Results on one model through one provider do not transfer to other models or to long documents.

## Open items before submission
- Verify AgentDyn, BIPIA, PyRIT and Inspect statements and page numbers against the sources.
- Add the Related Work bibliography from `(team working file, not published)` after the citation fixes in PR 29 are merged.
- Check for 2026 work after the team's search date (search again in the week before submission).
- Do not cite any number from the interim collection; final numbers only from `scripts/finalize_analysis.py`.

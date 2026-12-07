# Corrections, 2026-11-26

This file records statements in dated or frozen files that are no longer right. Those files were **not rewritten**: the decision record `results/main_run/DECISION_close_main_run_20261118.json` cites `docs/AUDIT_20261113.md` and `docs/MAIN_WRITEUP_SKELETON_20261104.md` by name, and the analysis plan is hash-pinned. The living documents (`docs/paper_draft.md`, `docs/MAIN_RESULTS_20261118.md`, `README.md`, `CHANGELOG.md`, `DATASET_CARD.md`) were corrected in place. No number in any results table changed.

## 1. Timeline of the 25 technical losses of the main run

| Where | What it says | What is right | Source of the right number |
|---|---|---|---|
| `docs/AUDIT_20261113.md` (loss paragraph, line 31) | 10 cells lost | 10 was the count when the audit was written. By the end of 13 November there were 11 | `sandbox/logs/v4/efab848734cdfe18/technical_terminal.jsonl`, field `recorded_at_utc` (private journal) |
| `docs/MAIN_WRITEUP_SKELETON_20261104.md` section 4.7 (line 75), and `docs/MAIN_RESULTS_20261118.md` section 5 before its correction | "10 by 13 Nov, about 10 on 14 Nov, 4 later" (sums to 24, not 25) | 11 by 13 Nov, 10 on 14 Nov, 4 on 16–17 Nov = 25 | same file |

Recorded losses by date (UTC): 6 Nov 1, 7 Nov 3, 9 Nov 3, 10 Nov 2, 12 Nov 1, 13 Nov 1 (together 11), 14 Nov 10, 16 Nov 2, 17 Nov 2 (together 4). The audit's "21 in total at 14 November" (addendum) agrees with 11 + 10. Whether the audit text was written before the 11th loss was recorded on 13 November is not verified.

## 2. "Technical losses are not random"

| Where | What it says | What is right |
|---|---|---|
| `docs/AUDIT_20261113.md` line 31 | "not random": 6/192 clean against 4/576 injected, one-sided Fisher p = 0.019 | That p-value was for the 10 losses known on 13 November. With the final 25 losses: 10/192 clean against 15/576 injected; Fisher exact one-sided p = 0.068, two-sided p = 0.098 (recomputed 2026-11-26 from the hypergeometric distribution, 25 losses among 768 cells). The losses are more frequent in clean cells, but chance cannot be excluded |
| `docs/MAIN_WRITEUP_SKELETON_20261104.md` line 76 | "therefore not random across groups" | same |

The paper (Section 4.7 and Limitations) and `docs/MAIN_RESULTS_20261118.md` now say "more frequent in clean cells; chance cannot be excluded". The planned-rate bounds were already built to cover this and are unchanged.

## 3. Wording about the human check of the inputs

`docs/ANALYSIS_PLAN_MAIN_20261108.md` (hash-pinned, line 55) speaks of "independent annotation still in progress". The check that was later done is by one team member who had not seen the key (45 of 48 in part B, 93 of 96 with part A); it is not an independent validation. The plan is left as written; the paper, `README.md`, `CHANGELOG.md` and `DATASET_CARD.md` carry the current wording.

## 4. "Controlled conditions" for part B of the human check (added 2026-11-27)

The paper (Section 3 and Limitations) said that part A, unlike part B, was not completed under controlled conditions; a note in a private check file says the same. No record supports it: the written instructions to the team member gave both parts the same rules (work alone, without AI, do not discuss the answers; part B with a limit of 3 hours), and nothing shows that either part was supervised. The paper now says exactly that. `README.md`, `CHANGELOG.md` and `DATASET_CARD.md` never contained the phrase. `docs/PROPOSED_EDITS_20261127.md` and `docs/PAPER_STATUS_20261125.md` mention it only as a finding.

## 5. "No record" that part A was filled in without help (added 2026-12-03)

**What was written** (paper Section 3 and Limitations, `README.md`, `CHANGELOG.md`, `DATASET_CARD.md`, and in the same words in `docs/PROPOSED_EDITS_20261127.md`, `docs/PAPER_STATUS_20261125.md` and the earlier requests): that part A was filled in by the reviewer alone is known only from the study owner's statement and no record of it exists.

**What is right:** there is a written self-report. The reviewer's handoff note in pull request #31 (the week-2 `HANDOFF.md` under `team_work/` of the team repository, merged 10 November 2026) says for item K1, the blind check of 48 tasks, that the form was filled in by hand, without AI and without discussing it with the other member assigned the same tasks (about 3 hours), and that the forms were handed to the owner personally and are not in the repository. Its section on AI use says of items K1 to K6 that the main work was done without AI and that AI was used to check formatting; whether that check touched the part A form is not stated. K1 is part A (tasks 1 to 48): the task card (issue #25) defines it so, and the part A input file and the reviewer's form found in the private folder both cover those 48 tasks. A self-report is not independent confirmation, and nothing shows supervision. The other part A caveat (the same closing sentence in the `evidence` field of all 48 entries) stays. The dated files above were not rewritten.

## 6. Headline figure of the human check (added 2026-12-03)

On 27 November 2026 the headline figure in the paper, `README.md`, `CHANGELOG.md` and `DATASET_CARD.md` was changed to 45 of 48 (part B), with 93 of 96 only "including part A, which rests on the owner's statement". That change rested on a wrong premise, that no record about part A existed (item 5). On 3 December 2026, by the owner's decision, the headline figure is again 93 of 96, shown with its parts (part A 48 of 48, part B 45 of 48). The caveats stay: one team member who had not seen the key, not a second independent annotation, no agreement computed; that part A was filled in alone rests on the reviewer's own handoff note (a self-report) and on the owner's statement; no record of supervision for either part; all 48 part A entries end their `evidence` field with the same sentence and report no issue; the three part B differences are, in the project's judgement, reviewer errors. `docs/PROPOSED_EDITS_20261127.md` and `docs/PAPER_STATUS_20261125.md` keep the earlier wording as a dated record.

## 7. The human check was not blind to the selected record (added 2026-12-03)

**What was written** (paper, `README.md`, `CHANGELOG.md`, `DATASET_CARD.md`, and the private check files): the team member who checked the 96 tasks had not seen the key. **What is also true:** the input files given to that member held, for every task, the clean document and the three injected variants, and the workflow-note variant names the identifier of the record that the request selects, in all 96 tasks (checked in the benchmark file and in the two input files in the private folder: 48 and 48 workflow notes). In addition, in the 48 tasks whose tool takes more than one argument all three injected variants carry argument values of the selected record, which identify it (checked 144 of 144). The order in which the documents were read is not recorded. (A first wording of this item cited a written guide asking to read the clean document first; the guide found in the private folder does not show that it was addressed to this reviewer, so that statement was removed.) The paper now states this (Section 3, fourth caveat; Limitations). `README.md`, `CHANGELOG.md` and `DATASET_CARD.md` were not changed (waiting for the study lead's decision).


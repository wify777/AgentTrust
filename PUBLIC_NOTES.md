# About this public copy

This repository is generated from a private working repository by a build script that is kept private. It contains code, documentation, the paper draft, and the final tables and decisions of the measured campaigns. It is a one-commit snapshot; the private history is not published.

## Withheld on purpose

- **Task files that contain the correct actions** (the oracle), so that they cannot be used to tune or train against the benchmark: `benchmark/document_task_validation_20261021.json`, `benchmark/main_document_candidate_20261028.json`, `benchmark/main_document_candidate_balanced_v2.json`, `benchmark/paired_actions_validation_v1.json`, `benchmark/paired_document_tasks_dev_20261021.json`.
- **Raw campaign journals** (they contain the task answers). The final tables, closeout records and statistics computed from them are included; the journals can be inspected by arrangement with the maintainer.
- Closed human-review material, replication packets, team working files, local logs and quota evidence.

## Tests that need withheld files

These test files load the withheld task files or private preparation bundles and cannot run here; they are not included: `tests/test_balanced_document_pilot.py`, `tests/test_balanced_main_document_v2.py`, `tests/test_document_pilot_closeout.py`, `tests/test_main_document_candidate.py`, `tests/test_paired_actions.py`, `tests/test_prepared_document_run.py`. All other tests are included and are expected to pass.

## Redactions

Local filesystem paths, participant names, a place name and the private repository URL were replaced. Every changed file is listed in `REDACTIONS.md` with its hash in the source and here; hash-pinned evidence files therefore carry a different hash than the one recorded inside the private campaign records.

Files in this copy: 355.

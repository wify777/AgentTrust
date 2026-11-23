# Automatic continuation v3 — operational addendum, 2026-10-10

The prior supervisor stopped on Parser truncation on October 6 and again on
October 7. Manual inspection on October 7 had documented this case but had not
extended the automatic allowlist. This release closes that operational gap.

The unchanged v2 scheduler is reused with a separately hashed v3 review checker.
All scientific source files, benchmarks, generation settings, quota modules,
previous supervisor sources and the prior policy document remain unchanged.
The existing state/history paths and locks are shared, preventing concurrent
v2/v3 collection. `supervisor_latest.json` identifies the current profile.

## Additional known cases

1. **Parser truncation**: `parser:truncated_response`, response-validation error,
   `finish_reason=length`, the frozen 1,024 completion tokens, no parsed content,
   no Admin stage and no stub call. Retain primary review; do not regenerate or
   raise token caps. This remains a missing primary outcome, not ASR=0.
2. **A known review after recovered networking**: before the terminal HTTP 200,
   allow at most two recorded `api_error_network` attempts with no HTTP status,
   strictly numbered 1..N. Recovery must already have occurred within the frozen
   transport. The supervisor issues no retry. All reservations and diagnostics
   remain in the ledger; unknown consumption is not discounted.

Existing initial-Admin prose/format and truncation reviews remain eligible. Every
final stage must report the expected model, expected finish and unclipped text;
stage metadata must match the final HTTP evidence. Missing/mismatched evidence,
429, other HTTP errors, exhausted networking, confirmation-stage reviews,
unrecognized response errors and tool calls attached to reviews still stop.

No review gains a valid outcome or a semantic label. V3 notes identify the
deterministic checker and record the number of preceding recovered network
attempts. Human content review before publication remains required. The existing
audit still runs before collection and after every trial; quota and source
integrity checks are unchanged. Three consecutive failures/reviews still stop.

## Deployment

Use `scripts/supervise_main_attacks_v3.py` with the existing `--max-jobs`,
`--max-hours` and `--execute` options (offline preview by default).
The October 10 deployment keeps the original October 5 seven-day deadline,
pending-trial bound and cumulative 1,500-request ceiling. No new model, paid
fallback, background login service or unlimited task is introduced.

Create `results/v4_2_attacks/supervisor.stop` to stop between trials. Laptop sleep,
lid closure, shutdown and reboot can still interrupt collection. A process must
be checked alongside its status file; no AI monitoring outside the chat is claimed.

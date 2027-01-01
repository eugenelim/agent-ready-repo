# Session resumption

For session work, inspect the spec, plan, working tree and existing verification
ledger, then follow [Session loop](session-loop.md#commits-signing-and-recovery).
Check for existing supervisor ownership before choosing that route. Missing or
corrupt records are not evidence of a new session run. Resolve ambiguous
ownership and uncertain external effects before continuing.

The remaining procedure governs supervised runs. A supervised run needs no
checkpoint file of its own: `work-supervisor.py` derives
the current action from Git history and the committed records on every call, so a
lost session, a deleted `run.json`, or a rebased branch loses nothing. Resume as
follows.

## Resuming a full-mode run

1. **Find the run.** When `<spec-dir>/delivery/approvals.jsonl` exists, a run was
   admitted. Run `python '<skill-dir>/scripts/work-supervisor.py' status <spec-dir> --json`
   and read `run.run_id`, `run.stage`, `terminal`, `retry_count`, `tasks`, `request`,
   and `refusal`. What to do next is the first matching row of the routing table in
   step 3; the answer's `route` field carries that row's string.
2. **Read the artifact statuses before acting on the stage.** If `spec.md` is
   `Draft` or `plan.md` is `Drafting`, no run exists yet; resume PLAN and the
   approvals. If both are `Approved` and no `approvals.jsonl` exists, the humans
   approved and `start` did not run: check that the plan's Changelog carries both
   approval entries, then write `Implementing` and `Executing`, and run `start` with both digests from the approvers' own answers. An `Approved`
   status with no Changelog entry is **Surface and stop**: the approver's handle
   cannot be inferred. `Archived` is terminal, so **Surface and stop**.
   When a gate was parked and no answer is recorded, run
   `python '<skill-dir>/scripts/work-supervisor.py' gates` and show the human the
   entry for this spec. A `pending` entry still waits: it is not an approval. A
   `stale` entry is re-reviewed and parked again, and an `invalid` one is parked
   again too. Never run `start` from a listing.
3. **Route by what `status` or `next` shows.** The first match wins, top to bottom.
   A refusal is a non-empty top-level `refusal`; `<code>` and `<owner>` are its own
   fields. `report <spec-dir> <result.json> --next` carries the `next` row under `next`.

   | Order | Verb | Shape | `route` string |
   | --- | --- | --- | --- |
   | 1 | status | published record with `publication.status` `stale` | `Published completion is stale: bound content changed after it; nothing resumes this run.` |
   | 2 | status, next | cap: `status` on a non-terminal run with no publication record and `retry_count` at or above the retry cap; `next` with the `retry-cap` human decision | `Retry cap reached: stop and surface it; no replan or approval resets it.` |
   | 3 | status, next | refusal with code `recovery-leftovers` | `Remove or restore the paths the refusal detail names, then run next.` |
   | 4 | status, next | any other refusal | `Refused (<code>, owner: <owner>): see supervisor.md, Refusals and their owners.` |
   | 5 | status | pending regenerate step | `Run next: it commits the pending regenerate step.` |
   | 6 | status, next | terminal, including a current published record | `Run status --check, then the Finish checklist and PR.` |
   | 7 | status, next | any other `human-decision` request | `Read this request's reason under Human decisions in supervisor.md: a named human answers some; for the rest fix the cause, then run next.` |
   | 8 | status | any other request | `Run next and answer the request it issues.` |
   | 8 | next | any other request | `Do what supervisor.md, Request kinds says for this kind, then report the result with report <spec-dir> <result.json> --next.` |
   | 9 | status | none of the above | `Run next.` |

4. **Do not re-run completed steps.** Every admitted step is a Git commit; `next`
   never reissues a task whose commits and receipts show it complete for its
   current revision. `start` on an admitted run answers `current` and changes
   nothing. A `report` for a request that was already reported is refused
   `not-current-attempt`: run `next` instead.
5. **Check an interrupted effect.** After a crash between performing an external
   effect and reporting it, `next` issues `effect-query` instead of the effect:
   ask the effect's source and report what it says. Never repeat an effect by
   hand.

## A run left by an earlier release

A run begun under an earlier release is not resumed in place. The supervisor
derives its tasks from the spec, the plan, Git history, and the committed
records; a task counts as incomplete until the loop re-runs or replans it. Files
an earlier release left in the spec directory are inert: nothing reads them, and
they need no reset. Start the run again with `start`.

## Legacy light mode

Legacy light-mode resumption applies only to a persisted spec that carries
`Mode: light (no risk trigger fired)` and has no `<spec-dir>/delivery/approvals.jsonl`.
These existing specs remain readable, valid, and resumable; direct-light itself
does not create or resume one:

| spec `Status` | Resume at |
|---|---|
| `Draft` | resume PLAN. |
| `Approved` | Resume at Step 2 EXECUTE. Write `Status: Implementing` before any code change. |
| `Implementing` | Reconstruct progress from the task list and working tree. |
| `Shipped` / `Archived` | Terminal. No further work needed. |

**If `delivery/approvals.jsonl` is present**: use the full-mode protocol even if spec Status is `Approved`. Never infer light mode from spec Status alone when a run's records exist.

**Ambiguous** (no `Mode: light` line AND no `delivery/approvals.jsonl`): surface to the human rather than guessing.

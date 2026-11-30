# Plan: Supervisor migration with gate records

- **Status:** Done
- **Spec:** [spec.md](spec.md)

## Approach

Keep one bounded fix in the run enumerator. Allow only `gates` in addition to
run names, validate its directory before skipping run identity reads, and retain
the existing snapshot implementation.

## Constraints

The user's requested safeguards and core pack release/projection rules apply.
Use session execution with full independent review because file validation changes.

## Design (LLD)

`_runs()` counts every immediate child before classification. Its existing
directory validator applies to both runs and `gates`. Only runs read a `spec`
identity. `_snapshot()` continues to call `_tree()` on the entire store.
No new abstraction or persisted format is needed.

## Tasks

### T1: Gate-aware migrations preserve metadata and refusal boundaries

**Depends on:** none

**Tests:** TDD; extend the existing migration suite for AC-0001, AC-0002, AC-0003, AC-0004, AC-0005. Emit real gate
records before starting the fixture run. Test stale previews and byte retention.
Use a narrow enumerator test for the 1,000/1,001 boundary without starting
1,000 runs. Run the existing suite for unchanged migration behavior.

**Done when:** all accepted cases pass, required repository gates pass, and
adversarial, security, and quality reviews are clean.

## Durable-output map

T1 updates the behavior, regression suite, eval, patch manifests, generated
adapters, and release note. Evidence lives in `notes/verification-ledger.md`.

## Rollout

Ship a core patch through normal installation. The owner still commits replacement
tools, previews, and applies with an exact digest and authority reference. This
task does not apply migration to the workspace's retained runs.

## Risks

Skipping validation or excluding gate bytes from the snapshot would weaken the
migration boundary. The tests target both errors. Unknown entries still refuse.

## Changelog

The user's bug-fix request authorizes this bounded implementation and its tests.

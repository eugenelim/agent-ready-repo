# Plan: Supervisor candidate preservation and tool migration

- **Spec:** [spec.md](spec.md)
- **Status:** Done
- **Repository anchors:** docs/architecture/work-loop-product-ref.md; work-loop execution,
  attempt and admission modules; supervisor execution, TDD and pinning tests

## Approach

Use the session loop at full review depth. Keep candidate selection and migration as
separate bounded changes sharing preservation tests. No live run is modified.

## Constraints

Use standard-library runtime code, existing confined readers/writers and private Git
indexes. Preserve pre-import pin checks and protected-ref history adoption.

## Design (LLD)

### Candidate selection

Owned by: T1

Approved task Writes entries already have a parser and task-revision binding. Reuse
that grammar for exact file and subtree selection. Before publishing the run's first
worker, concurrent-dispatch or automatic red-proof issuance, capture its dirty entries in a create-once run baseline. Without Writes,
omit unchanged baseline paths and refuse edits overlapping them. This same run baseline
survives task failures, stale reissue and replans, so the task's newly created edits never
become unrelated baseline files. Legacy open attempts without a baseline may use valid
Writes; otherwise refuse rather than invent ownership. Stub admission filters unchanged
baseline entries before its exact-stub check. Final dirty checks omit only unchanged
baseline entries outside all declared Writes; new/changed unadmitted work still blocks.
Run-wide gates freeze HEAD. Use the same filtered entries for boolean admission.
Concurrent ingestion refuses any actual changed path outside valid approved Writes
before holding or integration. Preserve full attestation and interference evidence;
never trim it to make a result appear authorized. A valid conflict fixture holds an
authorized concurrent result across a sequential task writing the same path, retaining
the same-plan/run-id/product/verdict equivalence oracle.

### Installed-tool migration

Owned by: T2

Add a standalone skill-shipped script invoked from the reviewed replacement installation.
It is explicitly authorized host maintenance, not an ordinary supervisor verb. Require
its complete installed tree to match its committed tracked skill home. Obtain the run
from committed approvals and existing pins; reject all standing attempts and incomplete
execution/regeneration/concurrency state before writing. Use the existing lock directly,
without run_lock recovery or derive checkpointing. Preview binds the full old pin record,
HEAD/product state, replacement manifest and bounded store snapshot. Apply requires an
exact digest and authority reference. Governing policy and review-rule digests must not
change across this migration; it cannot raise caps or switch result authority. Save the immutable receipt first, atomically change
only pins.digests, and permit exact interrupted retries against old/new pins. Ordinary
next then checks the new pins and independently requests foreign-history adoption.

### Preservation consumers

Owned by: T1, T2

Issuance readers select numbered JSON records; candidate baselines use distinct sidecars.
Pins keep their existing schema and fields. New transition receipts are outside numbered
issuance and execution namespaces. Ordinary preflight and regenerate continue unchanged.
Tests cover selection, serialization, retry, and the next/status consumers.

## Tasks

### T1: Task candidates preserve unrelated work

**Depends on:** none
**Tests:** TDD; actual freeze and report paths with unrelated additions/edits/deletions,
valid and invalid Writes, absent legacy baseline, overlapping edits and frozen proof.
**Touches:** execution, attempt and concurrent ingestion modules, TDD admission, related tests.
**Done when:** AC-0001, AC-0002 and AC-0003 pass with unchanged unrelated bytes and index.

### T2: Reviewed installed tools can replace idle run pins

**Depends on:** none
**Tests:** TDD; no-pack-source adopter, stale digest, open attempts, unsafe/malformed
state, receipt interruption, exact retry, unchanged counters and ordinary preflight.
**Touches:** new migration script and tests; reuse existing pin/lock/file helpers.
**Done when:** AC-0004, AC-0005 and AC-0006 pass through preview/apply and ordinary next.

### T3: Recovery procedure and release are complete

**Depends on:** T1, T2
**Tests:** actual built CLI smoke, targeted supervisor regressions, lint/typecheck,
precheck, spec/graph/priority checks and independent review.
**Touches:** supervisor reference, architecture, evals, core metadata and projections.
**Done when:** AC-0007 passes and all current reviews are clean.

## Construction tests

Exercise an installed tracked skill without pack source, preserve a pre-existing file,
close an attempt, replace tools, migrate pins and reach normal history-adoption.

## Durable-output map

T3 owns the reference, architecture and release outputs listed in the spec.

## Rollout

Ship a core patch release. Old runs retain old pins until explicitly migrated while idle.
No automatic live installation or migration. Preserve old pins in the receipt for audit;
reverting the install alone is insufficient after migration and must not silently reset it.

## Risks

Fail closed on unsupported or ambiguous legacy state. A multi-run or concurrent state
that cannot be proven idle remains a named refusal, never a permission to reset it.

## Changelog

Session implementation requested by the repository owner on 2026-11-29.

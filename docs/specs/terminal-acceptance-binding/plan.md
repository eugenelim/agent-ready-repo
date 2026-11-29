# Plan: Terminal acceptance binding

- **Status:** Done
- **Spec:** [spec.md](spec.md)
- **Repository anchors:** `packs/core/.apm/skills/work-loop/scripts/_supervisor_loop.py`, `packs/core/.apm/skills/work-loop/scripts/_supervisor_readiness.py`, `packs/core/tests/skills/work-loop/test_supervisor_product_ref.py`.

## Approach

Keep terminal receipt creation and lookup on one identity helper. Extend code-run identity with the current acceptance fingerprint, using the existing delivery subject projection. Preserve spec-plan identity, which has no code acceptance gates.

## Constraints

Edit pack sources and regenerate self-hosted projections. Bump matching core pack and plugin patch versions. No new dependencies.

## Construction tests

Real Git-backed CLI lifecycle: completion, spec-only commit, supported adoption, gates requested consistently, reviews rerun, completion, and idempotent next. Verify the tree and correction count do not change at adoption.

## Durable-output map

| Output | Task | Evidence |
| --- | --- | --- |
| Acceptance behavior and regression | T1 | Supervisor suites |
| User guidance and release history | T1 | Supervisor reference and core fragment |

## Design (LLD)

### State and control flow

The acceptance fingerprint already incorporates adopted product or spec changes and corrections. Append it to the terminal step key for code runs. Both is_terminal and commit_terminal use that key, so stale completion neither bypasses readiness nor suppresses a replacement terminal receipt. Spec-plan runs retain their existing path.

## Tasks

### T1: Completion follows the current acceptance state

**Depends on:** none

**Tests:** TDD for AC-0001 and AC-0002 through the supported real CLI harness. Existing spec-plan, correction and review tests cover AC-0003. The adoption regression also checks the owner-confirmed strict behavior after squashing adopted history (AC-0004). Run lint, typecheck, and precheck.

**Approach:** Extend the shared terminal identity helper; do not add a second readiness evaluator or invalidate task records.

**Done when:** The regression fails before the fix, passes after it, gates pass, and review findings are resolved.

## Rollout

Ship as a core patch. Existing runs remain pinned to their admitted supervisor. New runs bind receipt identity to acceptance; historical unmatched receipts require normal readiness evaluation. No state migration or external operation.

## Risks

Acceptance identity must remain stable across supervisor-only evidence commits. Repeated next calls and a second completion exercise this condition.

## Dispositions

- Snapshot batching and admission binding are excluded by the accepted request.
- Provider lookup: knowledge provider unavailable.
- No supervisor admission records were fabricated for this repair. The authorized local implementation is complete; verification and review evidence are in `verification.md`.
- The owner confirmed strict acceptance binding after squashing adopted history. Losing that history may change the fingerprint; terminal trailers alone do not prove current completion.
- Adversarial and quality reviews are clean. No unresolved findings remain.

## Changelog


# Spec: Terminal acceptance binding

- **Status:** Shipped
- **Owner:** Core maintainers
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** none
- **Contract:** none
- **Risk triggers:** persistent-representation

## Outcome

Supervisors report completion only for the current acceptance state. A documentation-only adoption requires fresh evidence without reopening completed tasks.

## What Changes

- Terminal receipt identity includes the current acceptance fingerprint for code runs.
- Regression coverage drives completion, spec-only adoption, renewed gates and reviews, and completion again.

## Durable Outputs

| Semantic role | Destination | Owner | Evidence | Closeout condition |
| --- | --- | --- | --- | --- |
| Behavior contract | This spec | Core maintainers | Regression tests | Criteria pass |
| User guidance | Work-loop supervisor reference | Core maintainers | Reference describes receipt scope | Matches code |
| Release history | Core changelog fragment | Core maintainers | Patch version and outcome | Included in release |

## Agent Rules

### Always do

- Use the supported history-adoption route in the regression test.
- Keep correction epochs and product-tree binding.

### Ask first

- Destructive changes or publishing a release.

### Never do

- Patch supervisor state or weaken readiness checks to recover a run.
- Change snapshot batching, admission binding, or task completion semantics.

## Testing Strategy

TDD: reproduce the stale completion signal before the fix using a real disposable Git run. Assert the product tree and correction epoch stay unchanged while the acceptance fingerprint changes. Check that both status and next request gates, then require fresh reviews and repeatable completion. Cover spec-plan intent and existing supervisor receipt behavior through the nearby suites. Run lint, type checking, repository precheck, and independent review.

## Acceptance Criteria

- [x] **AC-0001.** After a completed code run adopts a spec-only commit, status and next agree that fresh gates are required.
- [x] **AC-0002.** The run completes again after fresh gates and reviews, without a task correction; repeated next calls do not append another terminal receipt.
- [x] **AC-0003.** Spec-plan completion and correction-epoch invalidation remain supported.
- [x] **AC-0004.** A squash that removes adopted history and changes the derived acceptance fingerprint cannot reuse the old terminal receipt, even when terminal trailers survive.

## Follow-ons

none

## Terminal Intent

`code` — bind terminal receipts to the current acceptance state.

## Accepted Risk

none

## Assumptions

The existing delivery-subject projection owns acceptance identity; the fix reuses it. No external knowledge provider is available.

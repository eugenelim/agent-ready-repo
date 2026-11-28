# Snapshot batch blob reads: completion evidence handoff

## Accepted outcome and authority

Delivery: `run-754b0afda88ab8d9`, review identity `1c7bfe1d-d524-4e2b-9af1-99cc9a686df9`.

The accepted outcome is faster frozen-candidate preparation through bounded Git blob batches, with existing content, mode, confinement and admission guarantees preserved. The owner approved spec digest `d3ff8581c1bdeb47f1b95d4320999369d3d827955894a21837d78611976863ef`; the plan reviewer approved plan digest `defe29bacdf77f94e57ca9f3b4910ff857268f0e0be80a3ab1c7761dbe77f71f`. The actual approvals are retained in [delivery approvals](../delivery/approvals.jsonl).

## Implemented scope and proof

The existing Git port validates bounded metadata and byte-budgeted payload chunks through its hardened runner. The existing materializer consumes them while retaining exclusive fresh files, modes, deferred confined links, frozen admission binding and separate disposable directories. No production module, dependency, persistent payload cache or public schema was added.

The [verification ledger](verification-ledger.md) records the exact red/green and mutation evidence, accepted measurements, failed runs, repairs, source hashes and review limits. The final observed whole-change gate passed 338 tests with no failures, errors or skips in 314.705 seconds; Ruff/mypy passed, no command timed out and cleanup completed. Normal regeneration produced zero tracked diff; precheck passed, including its actual Bandit floor. Final current review and terminal evidence: all three mandatory roles were independently clean for subject `review-subject-sha256:a8d041e3998909508f4b3f6965b0dc3198d4253dd268c411b5dd2e4f5066a7c3`; the supervisor returned terminal at `c72ebfdd67db48d256da730d496f8fba0617fc0e`, and `status --check` exited 0 with every criterion supported and no open findings.

Across five alternating full-tree samples per variant, materialization medians were 202.805477 seconds scalar and 3.828101 seconds batched, with identical path/mode/link/content digests over 9,119 entries and 149,042,978 bytes. Git launches fell from 18,239 to 73. This host observation is not a general whole-workflow promise. Batched Python peak RSS was 123.891–125.266 MiB versus 44.484–46.406 MiB scalar; child and aggregate job memory were not measured. The ledger separates transport, full materialization, lifecycle attribution and byte budgets.

## Durable outputs

| Output | Status and stable reference | Owner |
| --- | --- | --- |
| Current architecture | Implemented: [snapshot architecture](../../../architecture/work-loop-product-ref.md) describes batched transport and preserved boundaries. | Core maintainer |
| Maintainer verification | Implemented and exercised: [verification entry](../../../VERIFICATION.md) provides the executable recipe and proof interpretation. | Core maintainer |
| Release history | Implemented: [Core release fragment](../../../product/changelog.d/39f971ba-b08e-4831-b3e2-da275b10bed3.md), matching Core/plugin 5.0.6 and generated copies. This is not a publication receipt. | Core maintainer |
| Delivery evidence | This handoff and [ledger](verification-ledger.md), backed by supervisor-owned [evidence](../delivery/evidence.jsonl) and [review anchors](../delivery/review-anchors.jsonl). Documentation-history adoption remains required below. | Delivery owner |

The approved retention class is repository-durable. Exact locators remain `docs/specs/snapshot-batch-blob-reads/spec.md` and `docs/specs/snapshot-batch-blob-reads/plan.md`, with the approved gate fingerprints above. Implementers, reviewers, the supervisor and resuming sessions are required readers. The delivery owner maintains the committed delivery evidence after closeout. Raw review and measurement records remain in ignored session storage while this delivery is active; the ledger retains durable commands, subjects, counts and observed outcomes. No retention or disposal decision has changed.

## Remaining obligations and completion event

The controller's aggregate documentation commit requires the owner's genuine `history-adoption` answer, followed by refreshed supervisor gates and reviews. The completion-event candidate is a new terminal readiness result after that adoption; subsequent supervisor records carry that proof without rewriting this handoff. This handoff does not assert that a pending owner answer has occurred.

Remote base freshness remains unverified after the prescribed helper returned `skipped`. The actual GitHub capability probe recorded `probe-unavailable`; no pull request was opened. No merge or publication is claimed.

Non-goals remain sparse or changed-only copies, persistent caches, legacy snapshot removal, record consolidation, pending pack adaptations and a new sandbox or hermetic execution environment. No independently scoped follow-on was requested.

## Authority boundaries

Source authority is the explicit user request and recorded spec/plan approvals. Write authority covers the feature branch's admitted implementation and this controller documentation commit; it does not supply the owner's history-adoption or merge decision. No authority was given to delete legacy records or choose a close-work disposition. Cleanup evidence concerns only owned disposable test resources. This is completion evidence for a later close-work decision, not closeout or deletion authorization.

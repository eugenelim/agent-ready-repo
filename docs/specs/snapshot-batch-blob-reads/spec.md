# Spec: Snapshot batch blob reads

- **Status:** Implementing
- **Owner:** repository maintainer
- **Plan:** [plan.md](plan.md)
- **Constrained by:** none
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** integration
- **Risk triggers:** security-boundary

## Outcome

Maintainers run observed gates with fewer Git processes spent preparing the frozen candidate. Gate inputs and admission retain the same content and isolation guarantees.

## What Changes

- The supervisor Git port reads blob metadata and content in bounded batches.
- The gate materializer consumes those batches through its existing file and link checks.
- Focused tests and measurements cover the transport and the full scratch copy separately.

## Durable Outputs

| Role | Destination | Owner | Evidence and closeout |
| --- | --- | --- | --- |
| Current architecture | `docs/architecture/work-loop-product-ref.md`, snapshot subsection | Core maintainer | Describes the shipped transport and the unchanged guarantee; obsolete optimization proposal removed |
| Maintainer verification | `docs/VERIFICATION.md`, snapshot transport entry | Core maintainer | Executable recipe, baseline/after measurements and failing mutation proof |
| Release history | New Core fragment under `docs/product/changelog.d/` | Core maintainer | Matching pack/plugin release, generated projections, observed outcome |
| Delivery evidence | This directory's verification ledger and completion handoff | Delivery owner | Gate results, reviewed subject, measurement summaries, remaining limitations |

The spec and plan are repository-durable at their current paths. Their approved fingerprints are the supervisor's parked digests. Implementers, reviewers, the supervisor and resuming sessions read them. Committed delivery evidence remains the post-closeout owner; close-work controls later retention. Raw review reports and measurement transcripts stay in ignored session storage while this delivery is active; durable summaries retain commands, subjects, counts and observed results.

No public command, record schema or approval authority changes. The existing guide's invocation remains current; the architecture page owns the transport explanation.

## Agent Rules

### Always do

- Use the hardened Git runner and the existing confined materializer.
- Preserve the snapshot boundary documented in `docs/architecture/work-loop-product-ref.md`, including its limits. The gate directory is neither an OS sandbox nor a hermetic environment.
- Pack authoring and release: [pack guidance](../../../packs/AGENTS.md).

```gate-declaration
[{"argv":["make","lint-ruff","lint-mypy"],"cwd":".","expected_exit":0},{"argv":["env","WORK_SUPERVISOR_INTEGRATION=1","PYTHONPATH=packages/agentbundle:packages/credbroker","python3","-m","pytest","packs/core/tests/skills/work-loop/test_supervisor_execution.py","packs/core/tests/skills/work-loop/test_supervisor_git.py","packs/core/tests/skills/work-loop/test_supervisor_commit.py","packs/core/tests/skills/work-loop/test_supervisor_tdd.py","-q"],"cwd":".","expected_exit":0}]
```

### Ask first

- Obtain an explicit scope change before weakening frozen-input binding, changing record formats, or adding an external dependency.

### Never do

- Add a module, abstraction layer, dependency, persistent payload cache or new top-level directory for this change.
- Reuse dirty scratch, link writable files to shared inodes, copy only changed paths, use archive/checkout transforms, or replace the warm private index with an unconditional cold scan.
- Infer approval from a digest, a timeout or a review result; push `main`; install this repository's packages.

## Testing Strategy

- **Transport — TDD (AC-0004, AC-0005, AC-0008):** exercise the Git port with real objects and bounded malformed-response fixtures; test process scaling independently of wall time.
- **Preservation — TDD and behavior pin (AC-0001, AC-0002, AC-0003, AC-0007):** compare the materialized filesystem against an independently described frozen tree, then exercise observed execution and admission through their existing real-Git fixtures. Preserve warm/cold capture regressions. A deliberate content or mode mutation must fail the preservation oracle.
- **Failure lifecycle — TDD (AC-0006, AC-0010):** drive deadline, output overflow, interruption and cleanup failures through the production execution boundary and inspect child lifetime and execution records.
- **Performance — measurement (AC-0009):** use the same frozen current tree for both transports, with at least five runs per variant in alternating order. Report medians, ranges, counts and failures; distinguish transport cost from full materialization.

## Acceptance Criteria

- [ ] **AC-0001.** For the same frozen candidate, the materialized path-to-entry map equals the baseline map of raw file bytes, executable bits and symlink targets, including empty, binary and repeated-content entries and the absence of deleted paths.
- [ ] **AC-0002.** Admission retains the passing execution's frozen candidate when checkout contents change afterward; mode-only candidates and distinct execution manifests cannot substitute for one another.
- [ ] **AC-0003.** Snapshot capture and materialization leave the public index bytes and public refs unchanged.
- [ ] **AC-0004.** A batch with a missing object, non-blob type, wrong object ID, malformed header, invalid size, truncated payload, wrong separator or extra trailing response is refused before any passing execution record is written.
- [ ] **AC-0005.** Each payload request carries at most 64 MiB of declared blob content, measured as the sum of its metadata sizes before retrieval. Two individually valid blobs whose sum crosses that cap split into separate requests; a single blob of 64 MiB plus one byte is refused from metadata without a payload request. This limits requested content, not process memory or temporary copies inside the runner.
- [ ] **AC-0006.** Batch preparation cannot turn deadline expiry, child output overflow, interruption or scratch cleanup failure into a passing execution.
- [ ] **AC-0007.** The existing unsafe-path, link-graph, fresh-inode, hardened-config/environment, Git-control-state and warm/cold-index regression cases retain their expected outcomes on the batch path.
- [ ] **AC-0008.** For 1,024 entries of one byte each, blob transport uses at most eight Git calls after fixed port setup; an empty entry set uses zero blob-transport calls. Request batches contain at most 256 IDs, with the 257th ID starting another metadata request.
- [ ] **AC-0009.** A reproducible before/after report identifies the frozen tree, path count, content bytes, transport Git-call counts and explicit buffer budgets, with separate transport and full-materialization timings from five alternating runs per variant on the same inputs.
- [ ] **AC-0010.** A refused batch call leaves no live Git child after timeout, output overflow or interruption.

## Follow-ons

None. Sparse inputs, persistent caches, legacy snapshot removal and record consolidation are outside this delivery.

## Assumptions

- Technical: remote base freshness is unverified because origin could not resolve; the freshness helper permits continuation without retrying.
- Defaulted: product: this is an internal integration change with no new public interface — default: `Shape: integration`; if wrong: revise the design sections before approval (settled by: delivery owner).
- Technical: knowledge provider unavailable; repository source and the supplied read-only assessment ground the design.

## Terminal Intent

code

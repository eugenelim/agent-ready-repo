# Plan: Snapshot batch blob reads

- **Spec:** [spec.md](spec.md)
- **Status:** Done
- **Repository anchors:** `docs/architecture/work-loop-product-ref.md`; `GitPort.blob`, `HardenedGit.run` and `_launch_bounded`; `_materialize` and `test_supervisor_execution.py`; `test_supervisor_git.py`. No new module, dependency or abstraction layer. The security-boundary trigger fires because the change parses Git responses and controls resource use.

## Approach

Add a bounded batch iterator to the existing Git port, then consume it in the existing materializer. Keep the scalar blob reader for its other consumers. Separate transport tests from filesystem/admission tests, then measure both costs and ship one Core patch release.

## Constraints

The request preserves frozen Git trees, execution-specific manifests, warm private indexes and disposable gate directories. There is no new published schema. The standard library and the existing bounded runner cover the transport; a new process protocol layer and persistent cache are declined under the repository's reuse rule.

Expected review shape: DEEP, with three dependency-ordered implementation tasks and bounded verification repairs. Transport, materialization and measurement retain independent proof. One release joins them; generated projections are mechanical. Inspect final behavior/test line counts before completion.

## Construction tests

Each task owns its tests below. `WORK_SUPERVISOR_INTEGRATION=1` enables the real-Git integration cases; an unintended skip is an evidence gap. The focused suite is the four files named in the spec's gate declaration. `make precheck` runs in the primary checkout because a gate scratch directory deliberately has no `.git`.

## Durable-output map

| Output | Task | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Architecture snapshot subsection | T2 | Current transport description | Matches code and guarantee |
| Snapshot verify entry | T1, T3 | Executed recipe and deliberate failing proof | Commands, subjects, limits retained |
| Core release | T3 | Version bump, fragment, projections | Precheck and zero-diff rebuild |
| Delivery evidence | T1–T3 | Verification ledger and completion handoff | Every accepted criterion has current evidence |

## Design (LLD)

### Interfaces and data flow

Owned by: T1, T2

`GitPort.iter_blobs(oids, *, check_budget, limit=64 * 1024 * 1024)` consumes object IDs in entry order and yields each blob for immediate use through `GitPort.run`. T1 grounded this implementation-discovered seam in `_supervisor_commit.py`. The required callback checks the materializer's existing deadline; `limit` can only lower the content cap. The caller exhausts and closes the iterator and releases each consumed blob before fetching another chunk. Repeated IDs are requested in order and must not share file inodes.

Use `cat-file --batch-check` for metadata in groups of at most 256 IDs. Check that each input is a full lowercase 40- or 64-digit hexadecimal object ID before sending it. Parse exactly one response per request: matching ID, `blob` type and a canonical nonnegative decimal size. Refuse oversized blobs before issuing their payload request. Limit each header to 128 bytes including its newline.

Partition that metadata group in order into payload chunks whose declared sizes total at most 64 MiB. Fetch each with `cat-file --batch` through the hardened bounded runner. Its stdout cap is the sum of declared content bytes plus 129 bytes per requested object (header plus payload newline). Parse by declared length, never by scanning payload delimiters. Validate the returned ID, type, size, exact content length, trailing newline, response count and final consumed offset. Release the previous payload before fetching another chunk.

Metadata buffering is at most 32,768 response bytes and 16,640 request bytes for 256 SHA-256 IDs. A framed payload response is at most 67,141,888 bytes. Runner chunks, its joined response and the yielded content can temporarily coexist, so this is a byte-buffer bound, not a 64 MiB process-RSS claim; report the observed peak separately. Do not accumulate yielded blob copies.

The existing materializer's preflight, exclusive file creation, executable bits, delayed symlink creation and final complete-link-graph validation stay in place. Each duplicate-content regular file is written separately. The Git port does not interpret paths.

### Failure and deadlines

Owned by: T1, T2

Reuse `HardenedGit.run` and `_launch_bounded` for config/environment neutralization, pinned control checks, simultaneous pipe draining, byte caps, per-call timeout, child kill and wait. Keep the existing timeout ceiling and lock cleanup reserve. Check the shared materialization deadline before and after each batch call and during consumption; expiry aborts through the existing execution cleanup path. Do not add a raw subprocess path or silently retry malformed output.

The existing execution record and mode-sensitive, execution-specific candidate manifests remain untouched. `_supervisor_tdd.py` is a preservation consumer, not an intended production edit.

### Measurement and evidence

Owned by: T3

The baseline is the original materializer and scalar reader from `d3bf9833e3addf31614dcc5525c36d9fe499a2b7`, applied to the same frozen tree as the new implementation. Capture that implementation in disposable evidence tooling before source changes. Use an isolated Git fixture for capture and execution lifecycle measurement; use the frozen current repository tree for transport and full-materialization comparison. Record capture, transport, directory creation/write/link checks, approved gate time and cleanup separately without adding production telemetry.

Alternate old/new then new/old order until each variant has five observations for each measured surface. Report median, range, path/content counts, output bytes, process counts and refusal/error counts. Distinguish modeled buffer ceilings from measured Python allocation/RSS values. Do not multiply the historical 100-blob microbenchmark into a full-run speed claim. Report overlapping timing ranges as no measurable difference.

### Review-required verification repairs

Owned by: T4

Extend the existing work-loop behavior/output eval corpus with one snapshot-performance scenario. It must require frozen-tree and execution identity, fresh files in separate disposable directories, bounded blob transport through the hardened runner, and measured evidence with stated limits. Keep the existing eval schema and activation scope.

The six new mocked protocol/budget test families construct a Git port against their owned temporary directory and replace its runner before use. They need no Git repository or commit because their assertions concern supplied response bytes and budget callbacks. Preserve their 56 cases and all real-Git integration checks. These changes repair verification obligations without changing the production transport or materializer.

### Orphan fixture startup allowance

Owned by: T5

The real-process orphan test must reach its gate command before testing supervisor death. Give command startup a fixture-only allowance that survives a controlled startup delay, while retaining the independent four-second watchdog termination assertion. Keep production budgets, process identity checks, signal paths, execution-proof checks and scratch recovery unchanged. The recovery variant retains its distinct long budget so explicit recovery remains the exercised cause.

## Tasks

### T1: Bounded transport rejects invalid responses and reduces Git calls

**Depends on:** none

**Touches:** packs/core/.apm/skills/work-loop/scripts/_supervisor_commit.py, packs/core/tests/skills/work-loop/test_supervisor_git.py, docs/VERIFICATION.md

**Verification mode:** TDD; measurement preparation.

**Tests:**
- AC-0004, AC-0005: use the existing hardened-runner seam for malformed-response fixtures, and actual Git objects for empty/binary/repeated objects and size-boundary acceptance. Cover negative sizes, overlong/invalid headers, missing/wrong objects, truncated data, separators and extra responses; assert oversize metadata sends no payload request. Run the declared parser rules against recorded output from this checkout, counting accepted and rejected records before locking the refusal matrix.
- AC-0008: instrument actual Git-port calls for zero, one, 256, 257 and 1,024 small objects. Force payload splitting with a small test cap, including exact-cap, cap-plus-one, duplicate and zero-byte objects. Assert output bytes independently from the generated expectations.
- AC-0006, AC-0007, AC-0010: run the existing runner timeout, slow-drip, silent-child, stderr/stdout flood, stdin-close and config/control tests; add batch-call refusal cases at the runner boundary if the existing cases do not reach it.
- Create the snapshot verify entry and retain the baseline driver before production changes. The entry covers both the materializer and the public `execute-gates`/`report` journey in a disposable repository. It records the exact commands, evidence check, cleanup handles and proof limits. Its success and deliberate-failure runs belong to T2/T3 before their modes can be claimed.

**Done when:** the T1 Tests pass, `make lint-ruff lint-mypy` passes, and `make precheck` reports no new failure after the required release/projection stage. No repository package is installed.

### T2: Batch materialization retains frozen-input admission and safe files

**Depends on:** T1

**Touches:** packs/core/.apm/skills/work-loop/scripts/_supervisor_execution.py, packs/core/tests/skills/work-loop/test_supervisor_execution.py, packs/core/tests/skills/work-loop/test_supervisor_tdd.py, docs/architecture/work-loop-product-ref.md

**Verification mode:** TDD; behavior pin; manual QA.

**Tests:**
- AC-0001, AC-0003: compare both materializers over one frozen fixture with executable, binary, empty, duplicate-content, deletion and confined-link entries; compare public index bytes and refs before/after. Assert distinct regular-file inode identities. Pin the expected map independently and show a deliberate wrong-content or wrong-mode mutation fails it.
- AC-0002: retain `test_execute_gates_observes_frozen_candidate`, mode-manifest tests and `test_report_admits_observed_tree_after_working_tree_mutation`; drive the installed public commands in the verify entry and observe the admitted file bytes and mode after a checkout edit.
- AC-0004, AC-0006, AC-0010: inject batch protocol and timing failures into observed execution, assert no passing record and inspect process termination and scratch cleanup. Preserve interrupted-execution and cleanup-failure behavior.
- AC-0007: retain path spelling, `.git`, depth, unsupported mode, link graph, preexisting hardlink/symlink and large-blob cases; adapt test doubles only where the transport interface changes. Run warm/cold-index equivalence and forged-index protections unchanged.

**Done when:** the T2 Tests and the focused four-suite gate pass, `make lint-ruff lint-mypy` passes, and the real invocation plus failing mutation proof is recorded. The architecture subsection reflects the resulting behavior.

### T3: Measured transport and the Core release are reviewable

**Depends on:** T2

**Touches:** packs/core/pack.toml, packs/core/.claude-plugin/plugin.json, packs/core/tests/skills/work-loop/, docs/product/changelog.d/, docs/VERIFICATION.md, generated adapter projections

**Verification mode:** Measurement; goal-based check; manual QA.

**Tests:**
- AC-0009: run the saved driver against the fixed current tree using the design's alternating schedule. Record five samples per side for transport and full materialization, plus separate lifecycle-stage measurements and explicit budgets. Do not treat a changed tree, partial copy, failed command or leftover child as a timing sample.
- AC-0001 through AC-0008: rerun the focused suites after integration and the supervisor's projection regeneration. Update the pack eval coverage for the added transport behavior without introducing a second test harness.
- Run `make lint-ruff lint-mypy`, `make precheck`, the documented agentbundle CLI verification, and `make build-self` followed by a zero-diff repeat when the supervisor requests regeneration. Keep the installed supervisor pinned during earlier tasks. Run contract alignment, spec status, graph pointer and priority checks before completion.

**Done when:** the T3 Tests pass; the Core patch versions match, release evidence and changelog agree, and the supervisor's mandatory adversarial, quality and security reports leave no unresolved Blocker or Concern. The final completion handoff states measured results and proof limits.

### T4: Required eval coverage and bounded parser-test setup are complete

**Depends on:** T3

**Touches:** packs/core/.apm/skills/work-loop/evals/evals.json, packs/core/tests/skills/work-loop/test_supervisor_git.py

**Verification mode:** Goal-based check; behavior pin.

**Tests:**
- Repair supported finding F1: add one meaningful existing-harness behavior/output scenario for snapshot performance work. Cover the frozen candidate and execution binding, bounded hardened transport, fresh regular-file inodes and separate disposable directories, and honest measurement limits. Validate the eval schema and existing neighboring eval contracts; distinguish structural checks from an agent runtime evaluation.
- Repair supported finding QF-0001: remove real-repository creation from the six new test families that mock the hardened runner. Keep all 56 response-validation and budget cases, their assertions, and all real-Git integration, size, scaling, child and control tests. Confirm by bounded source inspection that these cases no longer call the real-repository setup helper.
- Run the affected targeted tests and the declared four-suite gate with integration enabled, plus `make lint-ruff lint-mypy`. Confirm the two production script hashes are unchanged so the fixed-tree measurements still apply. Submit both repairs to fresh adversarial, quality and security review; run final precheck after the supervisor requests projection regeneration.

**Done when:** the eval corpus includes the required scenario, all parser/budget cases preserve their assertions without unrelated Git setup, the shared checks pass, and independent review closes F1 and QF-0001 without a scope or risk waiver.

### T5: The orphan fixture reaches its intended failure path reliably

**Depends on:** T4

**Touches:** packs/core/tests/skills/work-loop/test_supervisor_execution.py

**Verification mode:** TDD; behavior pin.

**Tests:**
- AC-0006, AC-0010: retain the actual failed outer JUnit and inner execution record, then reproduce the pre-marker deadline refusal with a controlled startup delay using the unchanged fixture. Compare the baseline fixture to establish whether its timing assumption predates the transport change.
- Make the smallest fixture-only startup allowance repair. Keep all SIGTERM, SIGKILL and explicit-recovery cases and their four-second watchdog-death, process-start identity, no-completed-proof and scratch-cleanup assertions. Do not change production limits or turn the scenario into a mocked process test.
- Re-run the controlled delayed-start case and the three real-process variants after the repair. Preserve the red and green outputs, exact commands, child cleanup and source hashes. Run the declared focused gate and lint/typecheck; run final precheck. Submit the repair to fresh required review.

**Done when:** the controlled pre-marker failure is demonstrated, the fixture reaches its intended real orphan paths with all original assertions intact, the focused gates pass, and current independent review is clean. Production and measured source hashes remain unchanged.

### T6: Observed verification retains failure details

**Depends on:** T5

**Touches:** docs/VERIFICATION.md

**Verification mode:** Goal-based check; manual QA.

**Tests:**
- Ground the snapshot verification entry's evidence-retention gap against the actual supervisor: command receipts keep stdout/stderr digests, while pytest must write a separate report to retain assertion details. Document reporting-only `PYTEST_ADDOPTS` with a fresh absolute JUnit path in the ignored evidence directory, without changing approved command arguments or assertions.
- State that a missing JUnit report leaves the failure unattributed. Preserve its execution record, frozen tree and output digests; a direct diagnostic over that exact tree must retain stdout/stderr and remains distinct from admitted gate proof. Do not infer a cause from disk-space observations or a passing diagnostic.
- Use the documented reporting path for fresh observed task and whole-change gates. Require the execution outcome and matching JUnit counts, retain cleanup evidence, and obtain current whole-change reviews. Keep production files, test assertions and measured source hashes unchanged.

**Done when:** the existing verification entry gives an exercised reporting recipe and its limits, current observed gates pass with retained reports, and independent review is clean.

## Rollout

One Core patch release; no migration or user configuration. Reinstalling the preceding release restores scalar transport. Keep the release number unique relative to the integration base. The release fragment records an observed preparation outcome without a general speed promise.

## Risks

- Batching increases transient buffer size; the fixed chunk cap and measured memory evidence bound the trade-off.
- Full-tree writes, link checks, capture and cleanup remain costs after Git calls fall.
- A baseline that changes input or runs only before the new implementation creates a misleading comparison.
- Running self-host regeneration before the supervisor requests it invalidates the pinned run.

## Changelog

- 2026-11-27: spec approved by owner
- 2026-11-27: plan approved by plan-reviewer

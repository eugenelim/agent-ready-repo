# Snapshot batch blob reads: verification ledger

The [completion evidence handoff](completion-handoff.md) records durable outputs, retention and remaining authority.

## Planning evidence

- Base: `d3bf9833e3addf31614dcc5525c36d9fe499a2b7`.
- Freshness helper: `skipped`; configured origin could not resolve. No retry.
- Dispatch: no matching ready or active spec.
- Grounding: existing Git port, bounded runner, materializer and snapshot architecture own the relevant responsibilities. No new boundary or dependency is needed.
- Read-only disconfirming probe: current `HEAD` has 9,119 entries. The first 256 blobs contain 3,348,845 content bytes; metadata was 13,091 bytes and the framed payload was 3,362,192 bytes. Both calls used `GitPort.run` with explicit output caps; all IDs, types, sizes, separators and final offset matched. This proves compatibility of the proposed batch transport with the current local Git, not performance or implementation correctness.
- The supplied historical measurement is order-biased and uses a different tree. It supplies no full-materialization speed promise.
- Knowledge provider unavailable.

## Resolve-versus-surface dispositions

- Resolved: cold shaping review is Clean after ownership, measurement-boundary and criterion-separation corrections.
- Deferred Nit: adversarial review cites `plan.md:38-42` for repeated limits and measurement schedule. The contract remains authoritative; no mutation is made from this advisory finding.
- Resolved: independent adjudication of the security report is Clean. The owner explicitly approved the available host profile under strict read-only adjudicator instructions on 2026-11-27. This exception grants no write, network, project-code execution, recursive dispatch, or spec/plan approval authority.
- Resolved: the owner approved spec digest `d3ff8581c1bdeb47f1b95d4320999369d3d827955894a21837d78611976863ef`; the plan reviewer approved plan digest `defe29bacdf77f94e57ca9f3b4910ff857268f0e0be80a3ab1c7761dbe77f71f`. Both exact digests came from their approval answers on 2026-11-27.
- Resolved by scope: sparse copies, persistent caches, snapshot deletion and record consolidation are excluded.

## Artifact and review evidence

- Contract alignment: pass, one spec checked, zero findings.
- Spec status: pass; existing corpus warnings remain outside this change.
- Typed graph pointers: pass, one artifact checked, zero violations.
- Priority lint: pass.
- Spec SHA-256: `1bfcea035c52c3aa3ddc0f079d51da9dba59ea788e947637c0742ea682639e88`.
- Plan SHA-256: `1cb8f0bcf1f9edc71d1ccf0e0ab86fbf3c60d5281120730c1e6408a5711f5ada`.
- Adversarial raw report SHA-256: `ab1fe84d7894a17e41ada59502c8a4b24e8b22727528098ae2a90d854f03f530`; validated, one Nit, no footer.
- Security raw report SHA-256: `87042591053239038e48b470b970cd6f1a1da196b3f8309a327b813acf3cbe1a`; validated, zero findings, footer present.
- Security adjudication SHA-256: `47a0414ef9ad23fc57c400daea426e8f1ddd1b32c0196af0d0382dd6016d953a`; validated and strictly classified clean. Spec-stage round 1 recorded with zero retries for the unchanged combined spec/plan subject.
- These file hashes identify reviewed bytes. They are not supervisor approval digests or approvals.

## Approval boundary

The owner answered `approved` to this exact question: "Will you authorize a workflow exception allowing the adjudicator to use this host’s available profile under read-only instructions? Spec and plan approvals would still follow; this exception resolves only the host-profile blocker." The approved exception covers only adjudication under the available host profile and strict read-only instructions; the host still exposes broader tools. The unchanged raw report and target hashes remain bound above.

## Execution evidence

### T1: bounded transport

- Red before production edits: the real-Git call-count and byte cases for 0, 1, 256, 257 and 1,024 objects failed because `GitPort.iter_blobs` did not exist: five failed, 61 deselected, 4.70 seconds. This is recorded red-first evidence, not a supervisor-observed stub receipt.
- Focused green: `test_supervisor_git.py` and `test_supervisor_git_timeout.py`, 159 passed in 49.53 seconds. Ruff and mypy passed (158 source files); `git diff --check` passed.
- Real-checkout metadata audit: tree `8f06909ad05f9c2432c556133b68a8bcd1358fee`, 9,123 records accepted and zero rejected. The refusal matrix covers 34 malformed headers, nine framing/count fixtures, eight invalid IDs, oversized metadata and ten real child-failure cases. Real Git covers SHA-1/SHA-256, empty/binary/duplicate blobs and 64 MiB versus 64 MiB plus one byte.
- Supervisor execution `exec-6bb4e44ec2cfdf91d13e79e6ac558cec` passed both approved commands with exit 0 and no timeout. Its frozen candidate digest is `08ca5fe8f13fce7d854c57a8237961ecc0376d86338f8c540fadd8867ee60716`; successful cleanup is part of that passing outcome. The controller reported the exact request and the supervisor admitted T1.
- Intermediate precheck: expected deferred projection drift (two installed copies), Core patch bump and changelog mismatch. Bandit reported no failure. This intermediate drift was resolved by the release and regeneration evidence below.
- The snapshot verification entry was exercised; its public-command success and deliberate mutation proof appear under T2/T3. Lifecycle evidence uses a disposable fixture and is separate from the full-tree timing comparison.

### T2: batch materialization

- Baseline pin/red before production edits: the independent frozen map/public index/public ref/fresh inode case passed; the batching case failed with 16 scalar calls versus two expected. The focused command selected those two named cases in `test_supervisor_execution.py`: one passed, one failed, 128 deselected, 2.68 seconds. This is red-first evidence, not a supervisor-observed stub receipt.
- Focused green: 40 materializer/failure cases passed in 15.54 seconds. Execution and TDD consumer suites passed 179 cases in 270.73 seconds. The exact public verification recipe passed three cases in 7.31 seconds. Ruff and mypy passed (158 source files); diff whitespace check passed.
- Mutation proof in a disposable source copy: the original copy passed four selected cases in 7.76 seconds. Appending `b"\x00mutation"` to each regular-file write produced three failures and one pass in 8.24 seconds. The independent `assert actual == expected` oracle and both public frozen-candidate execution cases caught the defect. The live implementation was never mutated; the disposable source was restored and its owned copy removed. Patch, commands, source hash and transcripts remain in the run's mutation evidence bundle.
- Refusal coverage includes missing/extra iterator content, generator closure after a failed write, final-yield budget checks, and observed execution with malformed protocol, deadline, overflow, timeout and interruption failures.
- Existing exhausted-budget behavior remains: no live Git child or completed proof, but recorded scratch remains for recovery when cleanup has no time budget. The test checks that state and then removes only its own recorded handle. This is not an unconditional scratch-deletion guarantee.
- Supervisor execution `exec-e59048a9ee862ffb6aca3faa03d292b4` passed both approved commands with exit 0, no timeout and successful cleanup. Frozen candidate digest: `6d643ab4609344c7a57bac5addaa602b5bc5400d2b7974b355067c30b8a1f993`. The supervisor admitted T2 from that exact execution.

### T3: release and measured behavior

- Core pack and plugin versions are 5.0.6. The release fragment states the verified call bound without a general timing promise. The existing Python pack harness was updated by T1/T2; no second harness was added.
- Real CLI doctor, core render, scratch Git initialization, repo-scope Codex install and drift check all exited 0. Expected render and install-state artifacts were verified; the owned scratch was removed. Evidence: `.context/verify/agentbundle-cli/snapshot-core-cli-ua14qxye/`.
- Ruff and mypy passed (158 source files). Diff and verification-entry/source consistency checks passed. Intermediate precheck confirms a consistent release; four installed-script projection drifts remain until the supervisor requests regeneration. Subsequent precheck and reviews are recorded below.

#### Full-tree experiment

Frozen tree: `7141c1f933bd6ca678dc5140ec289368caf74574` from base `d3bf9833e3addf31614dcc5525c36d9fe499a2b7`. Both variants read 9,119 entries, 7,671 distinct blobs and 149,042,978 content bytes. Each surface has five runs per variant; pair order alternates scalar/batch then batch/scalar. All 20 accepted full-tree samples have matching per-surface digests and zero accepted-run errors.

| Surface / variant | Seconds, five observations | Median (range), seconds | Git launches |
| --- | --- | --- | ---: |
| Transport / scalar | 261.384369, 215.085083, 205.829731, 193.385050, 213.366387 | 213.366387 (193.385050–261.384369) | 18,238 |
| Transport / batch | 1.808137, 1.545298, 1.456157, 1.234561, 1.790712 | 1.545298 (1.234561–1.808137) | 72 |
| Materialize / scalar | 216.746761, 191.234292, 213.251962, 202.805477, 198.381963 | 202.805477 (191.234292–216.746761) | 18,239 |
| Materialize / batch | 5.628223, 3.926263, 3.814891, 3.553746, 3.828101 | 3.828101 (3.553746–5.628223) | 73 |

Transport launches are all `cat-file`. Materialization adds one tree-enumeration call: 18,238 versus 72 `cat-file` calls, and 18,239 versus 73 total Git launches. Transport digest: `05b34124392e6ea01ca2fbe92f11708e3b22bcfc0d053227af06762d135621a7`. Filesystem path/mode/link/content digest: `e33f312f77ce7808a665e81b11bee71de5012c6f45cb30c2e3fb7b9cb3c4f1c8`.

These are separate function-level experiments, with module loading, fixed port setup, initial enumeration, post-copy validation and cleanup outside their timers. Their medians are not subtracted or extrapolated to a whole work-loop speed claim.

One materialization driver setup attempt was refused by the unchanged symlink confinement check because its lexical macOS `/tmp` scratch alias was unresolved. It is excluded and retained as `materialization-driver-refusal.json`. The corrected caller resolves scratch exactly as production does. The original transport driver and corrected materialization driver are both archived with their hashes. Preparatory smokes and earlier noisy fixture observations are separate from the accepted samples.

#### Byte budgets and measured memory

Metadata groups contain at most 256 full object IDs: at most 16,640 request bytes and 32,768 response bytes. Each payload request declares at most 67,108,864 content bytes (64 MiB); the maximum framed response allowance is 67,141,888 bytes. These bound requests and captured responses, not total process memory. Runner chunks, a joined response and a yielded blob can temporarily coexist.

| Surface / variant | Python-process peak RSS range, bytes | Range, MiB |
| --- | ---: | ---: |
| Transport / scalar | 41,484,288–44,040,192 | 39.562–42.000 |
| Transport / batch | 124,928,000–125,435,904 | 119.141–119.625 |
| Materialize / scalar | 46,645,248–48,660,480 | 44.484–46.406 |
| Materialize / batch | 129,908,736–131,350,528 | 123.891–125.266 |

RSS is `resource.RUSAGE_SELF`: the Python measurement process over its full lifetime, including later validation. Git-child and aggregate job memory are not measured. Separate allocation probes, excluded from timing comparisons, observed Python allocation peaks of 45,177,541 bytes for batch transport and 51,169,543 bytes for batch materialization.

#### Lifecycle and within-call attribution

Two final small-fixture experiments each contain five alternating runs per variant (20 passing executions altogether). The fixture has 256 data files of 4,100 bytes each, plus its control files. Independent per-variant private indexes make the first capture cold and later captures warm. Every accepted execution retained the same candidate digest. Only `_materialize` differs between variants; CLI, capture, command execution and cleanup remain current.

| Ordinary lifecycle stage | Scalar median (range), seconds | Batch median (range), seconds |
| --- | --- | --- |
| Whole fixture execution | 11.856193 (11.009194–14.557408) | 4.134169 (3.995759–5.065620) |
| Capture | 3.775861 (3.401211–4.118561) | 3.289683 (3.065498–3.804499) |
| Materializer | 7.760724 (6.519889–10.386422) | 0.186528 (0.180265–0.238588) |
| Approved command | 0.197696 (0.182638–0.209239) | 0.157860 (0.150304–0.365255) |
| Cleanup | 0.149000 (0.140621–0.150885) | 0.138127 (0.083312–0.294145) |

Capture, approved-command and cleanup ranges overlap: no measurable difference is claimed for those stages. Stage medians are not added to reconstruct the separately observed total.

| Instrumented materializer component | Scalar median (range), seconds | Batch median (range), seconds |
| --- | --- | --- |
| Blob transport | 9.557940 (7.374222–14.615005) | 0.130628 (0.119660–0.172478) |
| Tree enumeration | 0.014908 (0.013887–0.015677) | 0.014566 (0.012915–0.019171) |
| Derived nontransport remainder | 0.170729 (0.149443–0.409454) | 0.061854 (0.052936–0.090574) |

The remainder is computed within each call as materializer time minus that call's measured transport and tree lookup. It includes preflight, directory/file/mode work, link validation and collector overhead; it is not a standalone filesystem benchmark. Tree-enumeration ranges overlap. No permanent production telemetry was added.

#### Reproduction evidence

The ignored evidence owner is `.context/verify/snapshot-batch-blob-reads/run-754b0afda88ab8d9/`. `benchmark/` retains all 64 baseline scripts, exact drivers, original local context, summaries, raw observations and checksum manifests. `mutation/` retains the deliberate failing proof; `parser/` retains the real-checkout audit. Every parent-supplied evidence hash was verified when copying. Local absolute paths remain only in ignored raw evidence; tracked summaries use generic handles.

- Original transport driver SHA-256: `a38470c2771eb1676f395fc2c0f29a59f87ea0067c8014087387569d6f50c1ef`.
- Corrected materialization driver SHA-256: `7f126b4647e39fa7f964f49d34a8cf82099089f65308cb30f077ca6784a45104`.
- Full-tree summary SHA-256: `b6b39e6cf9ddcf0dc609dfb33257792405c21d7702a56d734872c2c4a3e5e9b7`.
- Lifecycle summary SHA-256: `43dbec27e99b68ba068043fa61ae245940321df79c8614878a98ef7d6e74a8a4`.
- Current transport source SHA-256: `22d5f8bfc60929e6ca3ae093fccb588119c1ce2cc5f6cd18b402401f21b4af3c`.
- Current materializer source SHA-256: `bb95a28d5494718c9c8b1dbee67e75e867858f014c90797c5dcb28ae1581c941`.
- Hardened runner SHA-256: `9576c0062966a3390e24ff4e61c4031523dd7eaa593d7f3406192504f1d86f26`; unchanged.


## T3 observed gate and diagnosis

The first T3 execution `exec-48a543593b9786257e8982545b2c3360` checked candidate `44a993627f6fdaded25d6e5e0685992bf1cf529a014e078455752deb647719f6`. Ruff/mypy exited 0; the declared four-suite pytest command exited 1 without timing out. Scratch cleanup completed. Its record retains output digests, not the failed assertion text; the failure cause remains unknown. The controller reported `gate.passed: false`, and the supervisor admitted `gate-fail` and issued T3 attempt 2. The exact pytest command was rerun with its full transcript and exit metadata retained outside the tracked tree. Production scripts and tests match the admitted T2 bytes; this is a scope observation, not evidence that the failure is flaky.

The implementer completed the simplify pass with no further production change needed: shared header parsing prevents duplication, the existing hardened runner owns subprocess controls, and explicit iterator exhaustion/closure/content release serves the accepted count, deadline and memory constraints. Bundled fixes: none for T1, T2 or T3.

The exact four-suite diagnostic then passed: **338 tests in 382.55 seconds**, exit 0. Its full transcript and command/exit metadata are retained under ignored `diagnostic/` evidence. No cause was established for the initial observed failure, and no production/test repair was made. This diagnostic is not observed-gate proof. The second T3 attempt used the unchanged approved gate declaration.

The second T3 observed execution `exec-8b036cb566c1f835d045aedc7c6d5628` passed both declared commands with exit 0 and no timeout; scratch cleanup completed. Its candidate digest remained exactly `44a993627f6fdaded25d6e5e0685992bf1cf529a014e078455752deb647719f6`. The first failure remains in the run history; the subsequent diagnostic and observed pass do not establish its cause.

The first whole-change observed gate `exec-25ede3b9c6bfbfee6c4f86bbd698818a` passed both declared commands with exit 0 and no timeout; scratch cleanup completed. Its candidate digest is unchanged. The controller checked AC-0001 through AC-0010 against the actual artifacts and recorded a separate criterion-to-evidence map for review.

A fresh pre-regeneration `make precheck` transcript is retained in ignored `precheck/` evidence. Release consistency passed. Bandit ran on the two canonical scripts and two changed test files with the repository medium-severity/medium-confidence floor and emitted no finding/error. The only reported failing component was the four planned installed-script drifts; overall intermediate precheck exited nonzero. The later regeneration precheck passed. SCA, Semgrep and CodeQL wiring is not evidence that those scanners ran.

## First implementation review and bounded repair

All three required reviewers returned against subject `review-subject-sha256:01e6765a0c1fdd7136fc7a3ebc40e14ab388fa6d7b06039258c26fa71a564099`. Adversarial F1 identified the missing required work-loop behavior/output eval. Quality QF-0001 identified 56 new mocked parser/budget cases that unnecessarily performed real Git repository setup, adding at least 168 setup launches by static callgraph count. Both findings were supported by controller source assessments and admitted; no runtime-cost claim was inferred from that count. Security returned scoped clean with scanner, platform and pending-projection limits retained in its raw report. No reviewer identified a production behavior defect.

The cumulative implementation round was recorded under review identity `1c7bfe1d-d524-4e2b-9af1-99cc9a686df9`, retaining both finding fingerprints. With no open attempt, the controller added T4 as an in-envelope repair for those existing obligations. The supervisor admitted the replan and issued one task covering the eval and test-setup fixes. This does not waive either finding or amend the production contract. The subsequent observed gates and independent review are recorded below.

### T4 repair verification

One existing-harness behavior/output eval was added with nine assertions. The six mocked protocol/budget families now construct the lazy Git port directly in their owned temporary directory. An AST comparison confirms their parametrization, fixtures and assertions are unchanged, as are every other test function. Both production scripts and the hardened runner match the measured source hashes exactly.

The 56 affected cases passed in 4.84 seconds. The full Git suite plus neighboring step-zero and preservation-review eval contracts passed 149 tests in 31.21 seconds. Eval structural validation returned zero findings; it is not an agent runtime evaluation. Ruff/mypy passed for 158 source files, and diff whitespace checks passed. Exact commands, exits, transcripts and structure evidence are archived under ignored `t4/`. Bundled fixes: none. The subsequent supervisor-observed gates and review are recorded below.

T4 attempt 1 observed execution `exec-8d1b3f879487a79fa9235873ffff2fa3` failed on candidate `e7b7b3c2bed6882c53d509b0b85be6772ccb9481bedb5e1f54b38d9bbfb1e34b` (Git tree `d39b2865adfcc3c4292cc533c7dcfbc97fa54e9f`). Ruff/mypy exited 0 and the four-suite pytest command exited 1 without timeout; scratch cleanup completed. The record retains the stdout digest, not assertion text. The controller reported the failed gate and the supervisor admitted it, then issued attempt 2. No cause or flakiness is inferred. The diagnostic below reconstructed this exact tree into a new resolved disposable directory and captured the exact suite output before another observed run.

The exact frozen-candidate diagnostic then passed all 338 tests in 301.09 seconds, with empty stderr. It used the failed execution's Git tree in a separate resolved scratch directory; canonical batch reconstruction took 4.39 seconds. Its exact argv, exits and full transcripts are archived under ignored `t4-frozen-diagnostic/`. This did not reproduce the observed failure and supplies no cause or flakiness conclusion. The source hashes are unchanged. This is diagnostic evidence, not admitted execution proof.

T4 attempt 2 observed execution `exec-e189c6c34e78ed6bd504e34531d40207` passed both declared commands with exit 0, no timeout and completed cleanup. The candidate digest remained exactly `e7b7b3c2bed6882c53d509b0b85be6772ccb9481bedb5e1f54b38d9bbfb1e34b`. The sole inherited environment addition requested JUnit output in a fresh owned directory; approved argv, thresholds and test assertions were unchanged. The retained report confirms 338 tests, zero failures/errors/skips, and 292.336 seconds. The supervisor admitted T4 from this frozen passing execution. Both prior opaque failures remain recorded; this pass does not establish their cause.

The post-T4 whole-change observed execution `exec-8fa87c07f2db80efdcb817c37892d49c` passed both declared commands on the same candidate, without timeout and with completed cleanup. JUnit confirms 338 tests, zero failures/errors/skips, and 293.114 seconds. The controller revalidated AC-0001 through AC-0010 against the unchanged production hashes, preserved assertion map, accepted measurements and mutation evidence, and current observed proof. The run's ignored `observed-gates/` archive retains both the completed record and JUnit with hashes.

## Review shape after verification repairs

The canonical production diff has 165 changed lines (135 added, 30 removed) across the existing transport and materializer modules. The two test files have 588 changed lines (580 added, 8 removed). The eval adds 16 JSON lines containing 535 prose words; its material review cost is not represented by its line count alone. The shape remains DEEP because protocol validation and execution admission are security-sensitive. The dependency-ordered T1 transport, T2 materializer, T3 evidence/release, T4 verification-repair and T5 fixture-repair boundaries make the change independently reviewable without a new abstraction or unrelated scope. The supervisor regeneration step admitted the six generated projections as recorded below.

## Prior clean review and generated projections

The second implementation round returned adversarial, security and quality clean reports for subject `review-subject-sha256:2b6c9e17893e11dad918513968f41cd9fe7463c74cc24fab92a1ac053d6f7687`. F1 and QF-0001 are closed without a waiver. Quality independently confirmed the assertion and evidence bindings. Security retained its complete coverage footer; independent read-only adjudication of that unchanged report validated and strictly classified clean. The same review identity recorded the clean round without resetting prior findings, repairs or gate failures.

Requested regeneration changed exactly six projections: the eval corpus and two scripts in both `.agents` and `.claude`. Ruff/mypy passed; 338 focused tests passed in 337.13 seconds; precheck passed self-host consistency, Core release consistency and its actual medium-floor Bandit scan. SCA, Semgrep, CodeQL and agent runtime evals were not run.

An ordinary immediate rebuild refused the intentionally dirty generated tree. No `FORCE=1` command ran. The documented regenerate result row names a gate fact, but the implementation accepts envelope-only completion; the initial payload was refused before admission. A premature next superseded that issuance and advertised uncommitted projections. The controller archived and hashed only those six source-equal copies, restored only them, obtained a fresh issuance, rebuilt without force and confirmed exact equality to the already-tested bytes. No run-store record, history or approval was edited manually. The supported envelope-only completion was admitted; this discrepancy is evidence, not a workflow-policy amendment.

The supervisor committed all six projections at `e10d539c4f8447e3ba358a5afa57694426f00d31`. A normal clean-tree `make build-self` repeat exited 0 in 2.423 seconds with identical HEAD and empty status before and after: zero tracked diff without force. Exact command, test, precheck and rebuild artifacts are under ignored `regeneration-checks/`; the refused repeat and bounded recovery archive are retained separately. The following readiness attempt exposed the orphan-test startup assumption.

The first post-regeneration observed execution `exec-0f15efeb607a10ab97c71f8cc5bbbc24` failed on candidate `6e3fcec32263969e7d77f0dc6744f97d11b0086fa5dfebbbdf3b3b09ca7c61e8`. Ruff/mypy passed; JUnit records 338 tests with one failure and no errors/skips in 335.008 seconds. `test_orphan_gate_deadline_and_recovery[SIGTERM]` never observed its launch marker. Retained inner-fixture records show the command process was checkpointed and then killed with exit -9, `timed_out: true`, and a completed failed execution before the marker was written. The 0.6-second fixture budget covers command observation/startup, not the earlier capture/materialization; the separate marker wait is 20 seconds. Production enforced the deadline, but this attempt did not reach the intended orphan scenario. The controller admitted gate=false and withheld passing evidence for AC-0006 and AC-0010. Exact outer JUnit and inner records are archived under ignored `orphan-fixture-failure/`. The bounded T5 fixture repair below preserves the independent four-second orphan-death assertion and all identity/no-proof/cleanup checks. This identified failure does not prove the cause of the earlier opaque failures.

## Repository capability probe

On 2026-11-28 at 03:13:24 UTC, the actual `gh api user` probe exited 1. The recorded capability decision is `probe-unavailable`; the conditional viewer-permission probe was not run. No personal response body was retained. Evidence: `.context/verify/snapshot-batch-blob-reads/run-754b0afda88ab8d9/github-capability.json`. This result is independent of the earlier base-freshness check.

## T5: orphan-test startup allowance

Before T5, the orphan-test function was byte-identical in the baseline and current source. Controlled experiments inserted a single 0.8-second delay before the real child identity read, preserving the process identity and production launch controls. The unchanged current fixture failed at the marker assertion in 20.90 seconds with a measured 0.821-second identity-read delay. The corrected baseline fixture and baseline execution module, run through the current harness, failed at the same assertion in 20.94 seconds with a 0.8175-second delay. Both experiments confirmed the process was gone and owned scratch removed. An initial baseline-loader adapter did not apply the delay; it is retained as a harness diagnostic and excluded from causal evidence.

The two-line repair changes only the test's startup budget from 0.6 to 2 seconds and adds its rationale. The recovery case retains its 30-second budget. All 150 assertion ASTs in the file are unchanged, including the separate four-second orphan-death bound, process identity, absence of passing proof and scratch recovery checks. No production deadline, launcher control, protocol check or measured production source changed.

The delayed green case passed in 5.52 seconds with a measured 0.819-second real identity-read delay. The three original termination/recovery variants passed in 10.49 seconds. Ruff/mypy passed for 158 files. The worker cleanup audit found no surviving gate groups, watchdogs or owned scratch. These experiments diagnose the identified post-regeneration failure; they do not establish a cause for the two earlier opaque failures.

## Final implementation readiness

- T5 observed execution `exec-9e541554750f36319fcd8ff4bc85e87d` passed both approved commands, without timeout and with completed cleanup. JUnit records 338 tests, zero failures/errors/skips, and 330.480 seconds. Candidate digest: `058955d427c31577ae927d32e359189b5c199f10dcd0c0230ec85e847ed53df3`.
- T5 was admitted at `f94f272655dc98a699f6f5706247cd8aba4d7bdc`. The ignored run archive retains 46 hash-verified files under `t5/`; its `sha256.json` binds the causal experiments, excluded diagnostic, unchanged assertion map and cleanup audit. The audit checked eight real gate identities and found no live matching gate or watchdog and no remaining scratch.
- Whole-change execution `exec-f8d3bd4bbbfdbcdab496dc50c0c534a5` passed on the same candidate. Both approved commands exited 0, no timeout occurred and cleanup completed. JUnit records 338 tests, zero failures/errors/skips, and 314.705 seconds. The controller revalidated all ten criteria; `criteria-after-t5.md` and `post-t5-observed/` in the ignored run archive retain the map and exact proof.
- All three mandatory reports are current and clean for `review-subject-sha256:a8d041e3998909508f4b3f6965b0dc3198d4253dd268c411b5dd2e4f5066a7c3`. Adversarial report: `adversarial-reviewer-6010f619-07bf-440c-8873-ef63629a30f9`, SHA-256 `b9d6eb306daed8b587ccd7e32bc6eb31c4ac72126045d0a79f6f9088ef971690`. Security report: `security-reviewer-0dcf74d6-637e-4e32-a3fa-f028386afced`, SHA-256 `1f5284120ab9178dd3cfc7fa87607ebd562febab8d90391b82001ac69c60ca18`. Quality report: `quality-engineer-6c1a2218-d16c-4734-81f1-6b7b76ce6d2e`, SHA-256 `97b6a86bfb88ae605442a37d4769c0e87beba684bdc286c9d5523d18520c6f38`. Supervisor-owned delivery evidence binds these reports to the subject.
- The complete security raw report, including its coverage footer, has SHA-256 `35e03eda7bd35a2fa417783be439146a957ed7ad8e1f239ec8f2ec759ddb3918`. Independent read-only adjudication was persisted verbatim, validated and strictly classified clean; SHA-256 `725c98cab7c87438e5ac1b24f695c9773cdba7fe25a702ea8722bb13b8ffbf5d`. The cumulative implementation count is three rounds, with no open findings. Prior findings, repairs and failed gates remain recorded.
- Final `make precheck` passed in 6.679 seconds, including self-host consistency, Core release checks and the actual medium-floor Bandit scan. A normal clean-tree `make build-self` passed in 1.576 seconds with identical HEAD and empty status before and after. Diff whitespace checks passed. Exact proof is in ignored `final-checks/`. Artifact consistency checks passed: contract alignment (one spec, zero findings), spec metadata (all 349 specs; 184 warn-only corpus warnings), typed graph pointers (one selected artifact, zero violations), and priority fields. Exact commands, exits and logs are retained in ignored `closeout-checks/`.
- This single controller documentation bundle requires genuine owner history adoption because the approved spec has no controller record-path allowance. No adoption answer is inferred from the implementation approvals.
- Before this documentation bundle, the supervisor returned terminal at `c72ebfdd67db48d256da730d496f8fba0617fc0e` and `status --check` exited 0: all ten criteria supported, all selected reviewers satisfied and no open findings. After owner adoption, required fresh gates and reviews will be recorded by the supervisor; this ledger does not assert that future readiness has occurred.


## Independent contract slice and coverage limits

The final quality reviewer independently ran the real Git oracle with Python 3.14.9 and Git 2.56.0. For SHA-1 and SHA-256, `--batch-check` returned object ID, `blob`, canonical decimal size and LF; `--batch` added exactly the raw content and one LF. Empty, binary and duplicate objects matched; a four-byte content cap split requests, and real tree/missing objects were refused. Live introspection confirmed `iter_blobs(oids, *, check_budget, limit=67108864)` and the hardened runner signature. The framing oracle is runtime evidence, not static type proof. Reviewer-reported execution exited 0 in 0.9 seconds; its returned source and observations are archived under ignored `quality-oracle-3/`, source SHA-256 `8c9b7aefea3244005c9864e9bab540df2839fbf425a7ad776307172c5d1eb7c1`.

Review and execution evidence cover this local POSIX environment. Fresh SCA, Semgrep, CodeQL and secret scans, remote CI enforcement, parser fuzzing, independent concurrency stress, aggregate process-tree memory exhaustion, deployed containment/network egress, other platforms, runtime agent evals and installed-host audit verification were not performed. Existing scanner wiring is not a clean-CVE result. The complete raw footer remains in ignored review storage; no unsupported risk acceptance is invented.

Generated projections account for 362 changed lines across six files. Their transformation invariant is exact equality to the canonical eval and scripts; the normal `make build-self` zero-diff repeat and independent byte comparisons verify it. Reverting this delivery requires canonical source and release cochanges to be reverted together and the projections regenerated; existing supervisor evidence remains retained.

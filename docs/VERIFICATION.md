# Verification entries

Per-surface launch-and-drive recipes for this repository. Follow the `work-loop` skill's verify-entries doctrine when you use or edit one.

## Verify: agentbundle CLI

### Surface

The `agentbundle` command line, run from this checkout's own module so the run drives the tree under change.

### Launch

`PYTHONPATH=<checkout>/packages/agentbundle python3 -m agentbundle` (written `<ab>` below).

### Ready

`install` exits 0 and `<scratch>/repo/.agentbundle-state.toml` exists.

### Doctor

`PYTHONPATH=<checkout>/packages/agentbundle python3 -m agentbundle --version` exits 0.

### Isolation

Create `<scratch>` with `mktemp -d` and record the path as the handle. Every render and install writes under `<scratch>`. The run never writes to `<checkout>`.

### Drive

Run in order:

1. `PYTHONPATH=<checkout>/packages/agentbundle python3 -m agentbundle render <checkout>/packs/core --output <scratch>/render`
2. `git init <scratch>/repo`
3. `PYTHONPATH=<checkout>/packages/agentbundle python3 -m agentbundle install <checkout> --pack core --scope repo --adapter codex --yes --output <scratch>/repo`
4. `PYTHONPATH=<checkout>/packages/agentbundle python3 -m agentbundle diff --root <scratch>/repo --scope repo <checkout>/packs/core`

### Features

Render of the core pack's distribution build, repo-scope install with the Codex adapter, and drift detection between the install and a fresh render.

### Evidence

Write each command, its exit status, and its output to `<evidence-dir>`, which is `.context/verify/agentbundle-cli/<run-id>/` (ignored by Git). Render passes when it exits 0 and `<scratch>/render/apm/core/.apm/skills/work-loop/SKILL.md` exists. Render with no `--target`: a direct-install adapter target such as `codex` selects no distribution recipe, so it exits 0 and writes nothing. Install passes when it exits 0. Diff passes when it exits 0.

### Proof limits

`diff` proves the install matches a fresh render. It does not prove that installed skills behave.

### Cleanup

Remove only `<scratch>`, the directory this run created. Then check that `<evidence-dir>` still holds the transcript. If the handle is empty, do nothing.

### Helpers

None. The entry uses `git`, `python3`, and `mktemp`.

### Stand-in gap

Codex is the one adapter driven. The other adapters stay uncovered.

## Verify: repository precheck

### Surface

`make precheck` (runs `tools/precheck.py`), run from this checkout. It maps changed paths to the checks they trigger.

### Launch

`make precheck`. Pass flags with `make precheck PRECHECK_ARGS="--with-tests --base origin/main"`. The Makefile puts the checkout's `packages/` on `PYTHONPATH`; the runner adds the same paths itself, so `python3 tools/precheck.py` runs the same checks.

### Ready

It prints each triggered check, or `no trigger matched`, and exits.

### Doctor

`make precheck PRECHECK_ARGS=--help` exits 0.

### Isolation

Create a throwaway worktree on a new branch cut from the checkout's current `HEAD`, which carries `make precheck`: `git worktree add -b <throwaway-branch> <scratch>/wt HEAD`. Record the worktree path and branch name as the handle. The run drives only that worktree, never the checkout under change. With another start point or base, extra checks can trigger, because `make precheck` also reads committed changes against the base.

### Drive

Run in the throwaway worktree, in order:

1. Append one line to `packs/repo-governance/.apm/skills/new-adr/references/infra-decisions.md`. That pack is self-hosted, so its projections under `.claude/` and `.agents/` now differ. Commit nothing. Do not edit a `SKILL.md`, a `.py` file, or anything under `packs/core/`.
2. Run `make precheck PRECHECK_ARGS="--base HEAD"`. The committed diff against `HEAD` is empty, so only the edit triggers. Expect a non-zero exit with a self-host drift result. No other check triggers: deep lint needs a `SKILL.md`, bandit needs a `.py` file, and the core release check needs a path under `packs/core/`. Pack tests only print a "not run" line without `--with-tests`.
3. Run `PYTHONPATH=packages/agentbundle python3 -m agentbundle catalogue self-host --root . --write --force`. `--force` skips only the dirty-tree check; the tree is dirty on purpose, by the edit in step 1.
4. Run the same `make precheck` command again. Expect exit 0 with the same single self-host check.

### Features

The four checks (self-host drift, deep skill lint, core release bump, and bandit on the changed files) and the named skips for a missing tool.

### Evidence

Write each command, its exit status, and its output to `<evidence-dir>`, which is `.context/verify/repository-precheck/<run-id>/` (ignored by Git). The first run passes when it exits non-zero and names self-host drift. The second passes when it exits 0.

### Proof limits

It is not CI. It runs pack tests only with `--with-tests`. It proves nothing about suites it does not trigger.

### Cleanup

Remove only the worktree and branch this run created. Check the recorded handle first, and if it is empty, do nothing. Then check that `<evidence-dir>` still holds the transcript.

### Helpers

None. The entry uses `git`, `make`, and `python3`.

### Stand-in gap

A tool missing from the interpreter is a named skip, so that check stays uncovered.

## Verify: supervised feature publication

### Surface

The installed `work-supervisor.py status <spec-dir> --json --check` command in a
fresh publication checkout, after the original run has reached terminal.

### Launch and isolation

Use disposable Git repositories. The real-Git regression suite creates and
completes a calculator fixture, publishes its final tree as one feature commit,
and clones it without the original store or supervisor commit trailers:

```bash
WORK_SUPERVISOR_INTEGRATION=1 python3 -m pytest packs/core/tests/skills/work-loop/test_supervisor_publication.py -q
```

For installed-artifact verification, regenerate the adapters, drive the same
fixture with `.agents/skills/work-loop/scripts/work-supervisor.py`, and invoke
that installed CLI from the publication clone. The host must permit the
supervisor to inspect its own process start time; never bypass that guard.

### Drive and evidence

1. Complete the fixture through gates and review. Retain the original branch and
   local store.
2. Publish its final tree as one ordinary feature commit; retain `delivery/`.
3. Make a depth-one clone and run installed `status --json --check` there.
4. Require exit 0, `terminal: true`, `readiness.ready: true`,
   `verification: committed-records-only` and `publication.status: current`.
5. Run `next` from that clone. Require exit 1 with `supervisor-changed` and no
   new run store.

The publication suite also exercises correction, file modes, drift, malformed
records, terminal atomicity and no-write checks. Record exit codes and observed
JSON in the feature verification ledger. The scratch repositories are the
cleanup handles; remove only those created by the verification run.

### Proof limits

The binding checks committed evidence consistency, not signatures or original
attempt attestation. Changed content is stale; `status --check` alone means
sound or terminal, so its exit code is not a current-completion claim.
Synthetic fixtures exercise real Git and the supervisor, not an adopter's own
test commands or every host platform.

## Verify: supervisor snapshot transport

### Surface

The frozen candidate read by `execute-gates` and admitted by `report`, plus the
Git blob transport and full scratch materializer measured separately.

### Launch

From `<checkout>`, run the real-command preservation cases:

```bash
WORK_SUPERVISOR_INTEGRATION=1 PYTHONPATH=packages/agentbundle:packages/credbroker python3 -m pytest packs/core/tests/skills/work-loop/test_supervisor_execution.py packs/core/tests/skills/work-loop/test_supervisor_tdd.py -q -k 'test_execute_gates_observes_frozen_candidate or test_report_admits_observed_tree_after_working_tree_mutation'
```

The case setup in `test_supervisor_execution.py::_execution_repo` creates a
disposable Git repository, commits the approved gate declaration, starts a run
and obtains its implementation request. Its CLI boundary is:

```bash
python3 <checkout>/packs/core/.apm/skills/work-loop/scripts/work-supervisor.py execute-gates <spec-dir> --request <request-id>
python3 <checkout>/packs/core/.apm/skills/work-loop/scripts/work-supervisor.py report <spec-dir> <result-file>
```

Run those commands only from the fixture repository, using its issued request
and the report document built by the preservation case.

### Ready

The fixture has an `implement-task` request. A successful execution returns an
execution ID, a frozen candidate digest and `outcome: passed`. A successful
report admits the observed candidate after the checkout has changed.

### Doctor

`python3 <checkout>/packs/core/.apm/skills/work-loop/scripts/work-supervisor.py --help`
exits 0. `git cat-file -t <tree>` prints `tree` for the frozen measurement input.
The active Python environment has the repository's test tools; do not install
the repository packages.

### Isolation

Use a new scratch directory for each lifecycle run. Record its path and every
child handle. The fixture owns its Git state, execution records and candidate
files. The measurement driver reads one named tree from `<checkout>` and writes
only to its own temporary directories. Keep the driver, its context file,
baseline sources, hashes and raw results in `<evidence-dir>` outside the measured
tree. Use the changed source files for the batch variant, including uncommitted
edits; finish edits before comparing variants.

### Drive

1. Run the launch command and retain its complete output and exit code. Check
   that the cases ran, without integration skips. The execution case checks
   frozen bytes, gate output and recorded outcome; the report case checks the
   admitted bytes after a checkout edit.
2. In a disposable copy of the driven implementation, make one deliberate
   content or executable-mode mutation at materialization. Rerun the matching
   preservation case. Require a nonzero result from its content or mode oracle.
   Record the exact patch and catching assertion; remove only that copy afterward.
3. Restore the external measurement drivers and `context.json` from the delivery's
   evidence bundle. Verify the recorded hashes of every driver, the context and
   all baseline and current source files. The baseline sources come from
   `d3bf9833e3addf31614dcc5525c36d9fe499a2b7`; its context names the baseline and
   current script directories, repository root and one fixed tree. Both variants
   must use that same tree. Missing source bytes, hashes, a driver or its context
   block measurement.
4. For each of `transport` and `materialize`, run five pairs. Use scalar then
   batch for pairs 1, 3 and 5; batch then scalar for pairs 2 and 4. Each invocation
   is `python3 <evidence-dir>/measure.py --variant <scalar-or-batch> --mode <mode>`.
   Keep each JSON result and exit code. Do not use `--max-entries` for a reported
   full-tree sample. Run separate samples with `--trace` for allocation evidence;
   exclude those from the timing comparison.
5. Run `PYTHONPATH=packages/agentbundle:packages/credbroker python3 <evidence-dir>/lifecycle.py --variant <scalar-or-batch>`
   once for each variant.
   It uses the execution fixture and real `execute-gates` command to time capture,
   materialization, approved gate execution and cleanup separately. It creates
   256 files of 4,100 bytes each and repeats the same candidate five times,
   recording the first cold scan and later warm scans. Require passing outcomes
   and one unchanged candidate digest. The selector changes only the materializer;
   both variants use the current capture, CLI, gate runner and cleanup code.
   Preserve those source-selection inputs with the results.
   For a separate breakdown within each materialization call, run
   `PYTHONPATH=packages/agentbundle:packages/credbroker python3 <evidence-dir>/lifecycle-attribution.py`
   in a fresh evidence bundle directory. It alternates five samples per variant
   and creates `lifecycle-attribution.jsonl`; retain its source and hash too.
6. Compare each variant's item count, content byte count, content digest and
   error count before interpreting times. Report the median, minimum, maximum
   and five-run count for each surface. Overlapping ranges mean no measurable
   difference. Reject failed, partial or changed-tree samples.

### Features

Frozen bytes and modes, admission after checkout mutation, bounded blob transport,
transport call counts and full-copy cost.
The focused Git suite separately exercises binary and empty blobs, duplicate
content, protocol refusals, byte caps, deadlines and child cleanup.

### Evidence

Keep commands, source revisions and hashes, the frozen tree ID, path and unique
blob counts, content bytes, Git-call counts, timings, error counts and mutation
output in `<evidence-dir>`. Record durable summaries in the delivery's verification
ledger. Preserve the external driver and context alongside the raw results so
the run can be repeated.

For each observed pytest gate, create a fresh absolute `<absolute-evidence-dir>`
under ignored `.context/verify/` storage, outside disposable or shared scratch.
The supervisor's `_supervisor_execution.py::_observe` retains stdout/stderr
digests, not their text. Before `execute-gates`, set this inherited reporting-only
environment value for the approved pytest command:

```bash
PYTEST_ADDOPTS='--junitxml=<absolute-evidence-dir>/pytest.xml' python3 <checkout>/packs/core/.apm/skills/work-loop/scripts/work-supervisor.py execute-gates <spec-dir> --request <request-id>
```

Replace the placeholders; use a new report path for every execution and record
the environment value alongside its execution ID. Keep the approved argv and
test assertions unchanged. Require the actual `execution.outcome` and the
matching report's test, failure, error and skip counts; JUnit alone is not gate
proof. Retain the execution record, frozen candidate tree, output digests,
report and child/scratch cleanup evidence together.

Pytest or host failure may leave no JUnit report, leaving the failure
unattributed. Preserve the failed execution, tree and digests. When details are
needed, run the same approved command against that exact frozen tree in a fresh
diagnostic directory and retain stdout/stderr directly. Diagnostic output is
not supervisor-admitted proof. Neither a passing rerun nor a low-disk observation
establishes the cause of a past failure.

Report these modeled limits separately from measured memory: 256 IDs per
metadata request; 16,640 request bytes and 32,768 metadata response bytes at the
SHA-256 ceiling; 67,108,864 declared content bytes per payload request; and
67,141,888 bytes including maximum framing. Runner chunks, the joined response
and a yielded blob can coexist. Report Python peak allocations and process peak
RSS separately; the content cap is not a 64 MiB process-memory promise.
RSS comes from `resource.getrusage(resource.RUSAGE_SELF).ru_maxrss` for the Python
measurement process, including validation after timing. It excludes Git children
and the total memory used by the job.

For the within-call breakdown, subtract that call's measured blob transport and
tree enumeration times from its materialization time. The remainder includes
path preflight, directory creation, file writes, link checks and timing-collector
overhead; it is not a direct filesystem timer. Never subtract medians from
separate timing series to derive this remainder.

### Proof limits

Transport timing excludes directory creation and file writes. Materialization
timing excludes initial module loading, fixed port setup, validation after the
copy and cleanup. Lifecycle stage samples expose those other costs with a fixed
current lifecycle; they do not compare the full historical supervisor or establish
a general speed claim. The scratch directory is neither an OS sandbox
nor a hermetic environment. A parser test alone does not prove passing execution
or admission. The deliberate failing proof has no passing grade or receipt.

### Cleanup

Remove only the scratch directories and processes whose handles this run
recorded. Require every refused batch child to have exited. Never weaken process
identity checks to bypass a host restriction. Keep the evidence bundle, then
check that its transcripts, driver, context and mutation proof still exist.

### Helpers

The existing `test_supervisor_execution.py` fixture, the preservation cases in
that suite and `test_supervisor_tdd.py`, `test_supervisor_git.py`,
`supervisor_harness.py`, the public supervisor CLI, and
the archived external `measure.py`, `lifecycle.py` and `lifecycle-attribution.py`
drivers. No measurement
helper is installed or shipped with the pack.

### Stand-in gap

Lifecycle files and gates are synthetic but use real Git and the public command
boundary. Full-tree transport and materialization use the named repository tree.
Failure fixtures replace selected Git responses; real-Git cases cover accepted
framing and sizes. Network behavior, other operating systems and arbitrary
consumer gate commands remain uncovered.

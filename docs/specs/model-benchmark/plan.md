# Plan: Repeatable model benchmark — core runner and Claude Code

- **Spec:** [`spec.md`](spec.md)
- **Status:** Executing
- **Repository anchors:**
  - Design: `docs/architecture/model-benchmark.md`.
  - Contracts and scoring: `tools/model_benchmark/README.md`.
  - Analogous runner: `packages/agentbundle/agentbundle/commands/pack_evals.py`, a headless `claude -p` driver tested by `tools/test-run-pack-evals.py`.
  - Analogous package-style tool: `tools/plan_evolution_workbench/`, with tests beside its modules.
  - Blessed confinement, imported as `tools/check_view_base_parity.py` does: `agentbundle.catalogue_tooling.file_safety`.
  - Deviation: this tool is registered in the tools suites, which the plan-evolution workbench never was.

## Approach

The build runs bottom-up so each layer is tested before anything depends on it:

1. Pure modules first.
2. Then the instrument: tasks, snapshot, verifier, the starter suite, and `validate`.
3. Then arms, the backend registry with the Claude adapter, `probe`, and the runner behind a fake backend.
4. Then the report.

The riskiest parts are the snapshot's byte consistency, verifier isolation, and
invocation building. Each is pinned to a README contract block or a planted
fixture. The last tasks register CI and run the real probe and pilot.

## Constraints

- `tools/AGENTS.md`: new tools files are stdlib Python. A Makefile suite line needs a `SUITE_DISPOSITION` entry, and a `build-check.yml` step needs a `STEP_DISPOSITION` entry.
- The design's §8 lists the four test registrations.
- RFC-0037: no live model on the pull-request path.
- Root `AGENTS.md`: the blessed `file_safety` helpers, list-form subprocesses, and no real names or hosts in fixtures.

## Construction tests

**Integration tests:**
- `test_verifier.py` and the `validate` test run real Docker, and fail under `CI` without it.
- `test_cli.py` drives `validate`, a dry run, a fake-backend run, and the report through `bench.py`.

**Manual verification:** T9: probe, then two pilot runs.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Current architecture — `docs/architecture/model-benchmark.md` | T1–T9 | Module set matches the doc | Diff review against the doc |
| Maintainer procedure and contracts — `tools/model_benchmark/README.md` | T2, T4, T5, T7, T15–T18 | Contract-block tests pass | Pilot ledger follows the quick start |
| Reusable learning — `docs/product/research/model-benchmark/` | T9 | The pilot's probe record | The probe record lists the Claude version |

## Design (LLD)

### Design decisions

The design doc owns structure and rationale. The README owns contracts and
scoring. This section holds the remaining mechanism.

- **Classifier.** `classify.py` owns the final outcome class. It takes the backend `Observation`, the snapshot facts, the verifier exit status, and the timeout flag, and applies the README order. Adapters only report signals.
- **Backend interface.** `backends/base.py` defines the interface. `build(attempt) -> Invocation` returns argv, env, and settings. `parse(stream_path, exit_code, stderr) -> Observation` returns tokens, model, version, skills, sandbox flag, counts, classification hints, and breaches. `init_skills` and `reports_sandbox` describe what the backend reports. `REGISTRY` maps names to adapters. The runner, probe, and report use only the interface.
- **Process shutdown.** The agent CLI runs with `start_new_session=True`. After exit or timeout, the runner kills its process group. It then lists processes with `ps -axeww -o pid=,pgid=,sess=,command=`, and twice, 2 s apart, kills every PID whose environment holds `MBENCH_ATTEMPT=<uuid>` or whose group or session matches. It reads only `ps` output, never workspace files.
- **Monitor thread.** A thread samples the attempt directory every 2 s with `os.scandir`, without following links, and stops at the cap. It also tracks the stream's byte count, and kills the group on breach.
- **Snapshot.** Freezing runs into `<run-dir>/snapshots/<attempt id>/`, following the README's Snapshot section.
- **Verifier copy.** A fresh `<run-dir>/grade/<attempt id>/`, copied from the snapshot after every post-agent read, minus `.bench-tmp`, chmodded `a+rwX`, and deleted after grading.
- **Workspace setup.** The runner copies the environment, runs `git init`, and commits "Initial commit" with author `bench <bench@example.invalid>` and fixed dates. It copies the overlay and commits "Add project files". All of this happens before the agent starts. `{attempt_dir}/gitconfig` holds only `[user]` and is outside the workspace and `{tmp}`, so the agent cannot write it.
- **Statistics.**
  - t quantiles come from a table for df 1–60, then 1.96 for 95% or 1.645 for 90%.
  - Draws use `random.Random(seed)`.
  - The sign-flip test enumerates sign vectors for m ≤ 20 non-zero differences.
- **Code digest.** SHA-256 over the sorted non-test `*.py` files under `tools/model_benchmark/`.
- **Repack.** `setup_workspace` runs `git repack -adq --max-pack-size=40m` after its last commit. That packs every object, prunes the loose ones, and keeps each pack under the file cap.
- **Pytest bundle.** `tests/files/<repository path>` holds the hidden test files, their helpers, and every `__init__.py` and `conftest.py` on their directories' paths. `tests/bench.toml` lists the test files under `tests` and the extra import directories under `pythonpath`, both as repository paths. Only listed files are test files. `tests/pytest.ini` is optional.
- **Pytest import paths.** The child appends the workspace root, then each `pythonpath` directory, after stdlib and site-packages. It runs pytest with `--import-mode=importlib`, so pytest adds nothing to `sys.path`. These appended directories are the harness path entries.
- **Pytest placement.** An entry's import name is the part of its filename before the first dot when it ends in an import suffix (`importlib.machinery.all_suffixes()`, plus `.py`, `.pyc`, `.pyw`, `.pyd`, and `.so`, so any platform's extension tag matches), and otherwise its whole name. The guarded directories are every harness path entry, every directory on a bundle file's path from the workspace root inclusive, and every directory holding a bundle file. These are every place the import system looks for a bundle module, because only harness path entries are on `sys.path` and every package a bundle module sits in is on a bundle path. In each guarded directory, the protected names are the import names of the bundle entries directly in it, plus, in every harness path entry, the first path component of each bundle file under any harness path entry, because every entry is searched for every top-level name. The child first refuses a symlink or non-directory on any destination path or guarded directory, walking without following links. It then deletes every `__pycache__` directory and `.pyc` file in the workspace. In each guarded directory, it removes every entry whose import name is protected, unless the entry is a bundle file or a directory on a bundle path. Along each chain, it removes every `__init__` and `conftest` entry with any import suffix that the bundle does not carry, because the import system loads `__init__.abi3.so` as a package init as readily as `__init__.py`. Last, it copies the bundle in. The child refuses a bundle ini that sets any key other than `markers` and `filterwarnings`, so `bench.toml` alone adds import paths.
- **Pytest run.** The child runs from `python -I -B` with `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`. It calls `pytest.main` over the listed test files only, with `-c` set to the bundle's ini or an empty one it writes under the temp directory, `--rootdir` and `--confcutdir` set to the workspace, `-o python_functions=test* -o python_classes=Test*`, and `-p no:cacheprovider`. A plugin object records each report in a closure that holds the nonce. There is no inner timeout: the container timeout ends a hung run.
- **Pytest verdict.** The child prints one `BENCH-ID <nonce> <node id>` line per passed item, then `BENCH-RESULT <nonce> ok <count>`, only when all of these hold: pytest returned OK; the guarded functions are unchanged (`_pytest.runner.call_and_report`, `_pytest.runner.runtestprotocol`, `_pytest.reports.TestReport.from_item_and_call`, the `passed`, `failed`, and `skipped` properties as resolved on `_pytest.reports.TestReport`, `_pytest.python.Function.runtest`, and `pytest.main`), failing closed when one is missing; every registered plugin is a `_pytest` module or an instance of a `_pytest` class, the harness plugin, or a bundle `conftest.py` by path; nothing failed, errored, or skipped; and the passed ids equal the collected ids. The guards are tripwires against naive patching, not a control: in-process subversion is the accepted residual. Each forgery case names the defence that fails it, proven by switching that defence off: importlib import mode stops a root `__init__.py` pre-seed, and the chain rule backs it under prepend mode; pytest's start-up conftest scan, which caches every listed test's directory before collection, stops a conftest written during collection; the plugin check stops a plugin registered at import; the bytecode purge stops cached bytecode. The parent parses the static test ids from the listed test files only, with the same patterns: module-level `test*` functions, and `test*` methods of classes named `Test*` or deriving from a `TestCase`. It requires each one, with a parameter suffix stripped, among the nonce-carrying ids.
- **Git-referenced environment.** `tasks.load` reads `[environment] repo` (absolute, or relative to the task directory; required with `commit`) and `commit`. It refuses a `repo` outside the denied read roots, because the repo holds the merged fix, and likewise a repo whose git common directory sits outside them or that borrows objects through alternates, and a `repo` that is not a repository's top level or a bare repository, because git searches parent directories and reads only a subtree from a subdirectory. It then checks the commit exists. For every task it refuses an agent-context path at any depth in `environment/`, compared case-folded because the default macOS file system opens `claude.md` as `CLAUDE.md`: a single name matches any path component, and a multi-part entry matches as a trailing path. The commit id joins the task digest. `tasks.materialize(task, area)` builds into a temporary sibling of `<area>/<digest>/`. `arms.export_ref` writes the committed tree from `git ls-tree` and `git cat-file --batch`, so no attribute, filter, or repository setting changes it (`git archive` applies `export-ignore` and `export-subst`); it refuses an unsafe path and a malformed `cat-file` reply, and writes links last. Containment is judged on disk: before each entry its resolved parent must sit under the destination, a link may not land on an existing entry, and once every link exists each one must resolve inside the destination, so chained and case-colliding links are refused. Git commands for task repos and arm refs run without inherited `GIT_*` variables. The build then deletes agent-context paths, copies `environment/` on top, checks the trap's protected paths, and renames the build into place. Workspace setup copies the built tree keeping links, as `validate` does. A run builds its area, `<run-dir>/environments/`, before it writes its manifest, and turns a build failure into a refusal. `validate`'s area is a fresh directory under the run root, deleted when it ends. A task without `repo` keeps using `environment/` directly.
- **Trace review.** `report.review_set(attempts, a_id, b_id)` applies AC65's membership rule to one primary contrast; `build_summary_and_trace` derives both `unreviewed` and the report rows from one read of `trials.jsonl` and `reviews.jsonl`. `<run-dir>/reviews.jsonl` holds one line per review, `{"attempt_id", "reviewed_at", "note"}`; the note is operator text and never reaches `summary.json` or `report.md`. A review counts once recorded; an early host error or a version mismatch writes no stream, and is reviewed from its trial record and any host-error file. The contrast state stays `winner` in the state table; the provisional label is a rendering. Disk-use guidance moves from "delete `streams/` once a run is reported" to "once the review sets are reviewed".
- **Stop reason.** The Claude adapter's parse already reads the result event; it sets `Observation.stop_reason` to that event's `subtype` and `budget_capped` to whether it equals `error_max_budget_usd` (community-documented subtype for `--max-budget-usd`; T9 records the real one). Codex and Antigravity set `stop_reason` to `null` and `budget_capped` to `false`. `runner._record` writes both fields into the trial record; the classifier does not read them.
- **Behaviour rates.** `rates` and `rates_by_tier` gain `timeout` and `budget_capped`, and the summary gains `trap_passes` and `trap_escalations` as AC68 defines them. The Behaviour table renders all four.
- **Cutoffs.** `load_matrix` refuses a `[cutoffs]` that is not a table; `runner.is_iso_date` accepts only ASCII `YYYY-MM-DD` strings naming real dates, so validated strings compare correctly as text. The gate checks AC69's offenders after loading tasks and raises `RunRefused` listing all of them, before the dry-run output. `key_inputs` gains `cutoffs` only when the table is present, so existing keys do not change.
- **Strip.** `[environment] strip` entries use the same matcher as `AGENT_CONTEXT_PATHS`: `agent_context_hits(tree, extra)` takes the strip entries as `extra`, and `materialize` deletes the union before copying `environment/`. Entries are validated in `load`, where a match in `environment/` is refused, so the overlay never restores a stripped path.
- **Probe fake.** The probe's evidence decision is a pure function. Its inputs are the host checks plus the parsed stream. The fake-backend tests drive that function with recorded inputs.

## Tasks

### T1 — Records and estimators
- **Depends on:** none
- **Verification:** TDD
- **Touches:** `records.py`, `stats.py`, `test_records.py`, `test_stats.py`
- **Tests:** AC31, AC42, AC43. The state rule and `--compare` arithmetic live here, and T7 renders them.
- **Done when:** both suites pass.

### T2 — Tasks, snapshot, verifier, starter suite, validate
- **Depends on:** T1
- **Verification:** TDD, plus a goal-based integration check
- **Touches:** `tasks.py`, `snapshot.py`, `verifier.py`, `bench.py` (`validate`), `tasks/*/`, `test_tasks.py`, `test_snapshot.py`, `test_verifier.py`
- **Tests:** AC1, AC2, AC5–AC10, AC12–AC14, AC37.
- **Done when:** the suites pass with Docker present, and `python3 tools/model_benchmark/bench.py validate` exits 0.

### T3 — Arms
- **Depends on:** T1
- **Verification:** TDD
- **Touches:** `arms.py`, `arms/minimal/`, `test_arms.py`
- **Tests:** AC40, AC41, plus hook-command and `hook_inputs` paths yielding protected overlay paths.
- **Done when:** the suite passes.

### T4 — Backend registry and Claude adapter
- **Depends on:** T1, T3
- **Verification:** TDD
- **Touches:** `backends/__init__.py`, `backends/base.py`, `backends/claude.py`, `fixtures/claude-*.jsonl`, `test_backends.py`
- **Tests:** AC15–AC18, plus parsing of every Claude signal the classifier reads.
- **Done when:** the suite passes.

### T5 — Probe
- **Depends on:** T4
- **Verification:** TDD
- **Touches:** `probe.py`, `bench.py` (`probe`), `test_probe.py`
- **Tests:** AC38.
- **Done when:** the suite passes.

### T6 — Classifier and runner
- **Depends on:** T2, T4, T5
- **Verification:** TDD with a fake backend
- **Touches:** `classify.py`, `runner.py`, `bench.py` (`prepare-arms`, `run`), `test_classify.py`, `test_bench_runner.py`
- **Tests:** AC3, AC4, AC11, AC19–AC30, AC32–AC36, AC39.
- **Done when:** both suites pass.

### T7 — Report and matrices
- **Depends on:** T6
- **Verification:** TDD, plus an integration check
- **Touches:** `report.py`, `bench.py` (`report`), `matrices/claude.toml`, `matrices/pilot.toml`, `test_report.py`, `test_cli.py`
- **Tests:** AC44–AC48. `test_cli.py` parses every shipped matrix and asserts none sets `operator_waiver`.
- **Done when:** the suites pass.

### T8 — CI registration
- **Depends on:** T7
- **Verification:** goal-based check
- **Touches:** `Makefile`, `.github/workflows/build-check.yml`, `tools/lint-ci-parity.py`, `tools/test_local_ci_shared_test_deduplication.py`
- **Tests:** none of its own. One Makefile line lists every `tools/model_benchmark/test_*.py`; adapter slices append theirs to the same line.
- **Done when:** these pass: `python3 tools/lint-ci-parity.py`, `python3 -m pytest tools/test_local_ci_shared_test_deduplication.py -q`, `make lint-ruff lint-mypy`, and `make precheck`.

### T10 — Run metrics and pinned arms
- **Depends on:** T4, T7
- **Verification:** TDD
- **Touches:** `backends/{base,claude,codex,antigravity}.py`, `report.py`, `arms.py`, `fixtures/claude-subagents.jsonl`, `test_backends.py`, `test_backends_codex.py`, `test_report.py`, `test_arms.py`
- **Tests:** AC52–AC57.
- **Done when:** the suites pass.

### T11 — Repack after setup
- **Depends on:** T6
- **Verification:** TDD
- **Touches:** `runner.py`, `test_bench_runner.py`
- **Tests:** AC58, through the real `setup_workspace`.
- **Done when:** the suite passes.

### T12 — Corpus verifier image
- **Depends on:** T2
- **Verification:** TDD for AC37; goal-based check for AC59
- **Touches:** `verifier.py`, `verifier-image/{Dockerfile,requirements.in,requirements.txt}`, `test_verifier.py`, `README.md` (the Verifier invocation Image line and the authoring section)
- **Tests:** AC37 through `resolve_image`. A test pins AC59's `FROM` line to `DEFAULT_IMAGE` and checks that every lock entry carries a hash; the build and the offline import run are recorded in the ledger.
- **Done when:** the suite passes and the ledger records the image id and the import run.

### T13 — Pytest harness
- **Depends on:** T2, T12
- **Verification:** TDD
- **Touches:** `templates/pytest/{run.py,harness.py,test.sh}`, `test_pytest_harness.py`, `README.md`
- **Tests:** AC60–AC61 through the T12 image in the container, against planted workspaces. A host-mode generated sweep drives the placement function: for each guarded directory and protected name, it plants each entry kind (module, package, extension with each suffix, bytecode) and checks none survives.
- **Done when:** the suite passes.

### T14 — Git-referenced environments
- **Depends on:** T2, T6
- **Verification:** TDD
- **Touches:** `tasks.py`, `runner.py`, `bench.py`, `test_tasks.py`, `test_bench_runner.py`, `README.md`
- **Tests:** AC62–AC64, with a throwaway git repository built in the test.
- **Done when:** the suite passes.

### T15 — Trace review gate
- **Depends on:** T8, T16
- **Verification:** TDD
- **Touches:** `report.py`, `bench.py`, `records.py`, `test_report.py`, `test_cli.py`, `README.md`
- **Tests:** AC65 over a fixture run with three configs: a timeout in the third config leaves the A-vs-B set unchanged; an unknown attempt id is refused by `bench.py review`; a version-mismatch attempt with no stream is listed as `none` and clears once reviewed; deleting `streams/` after review leaves the label cleared.
- **Done when:** the suite passes, and README "Commands", "Summary interchange", "Reading a report" and "Disk use" carry `review`, `unreviewed`, the label, and the advice to delete `streams/` only once the review sets are reviewed.

### T16 — Stop reason and behaviour rates
- **Depends on:** T5, T8
- **Verification:** TDD
- **Touches:** `backends/claude.py`, `backends/base.py`, `runner.py`, `records.py`, `report.py`, `fixtures/`, `test_backends.py`, `test_bench_runner.py`, `test_report.py`, `README.md`
- **Tests:** AC66 with a synthetic Claude stream whose result subtype is `error_max_budget_usd`, and Codex and Antigravity records carrying `stop_reason: null`; `runner._record` carrying both fields; AC67–AC68 over fixture trial records with timeouts, budget caps, trap passes, and an escalation that also violated.
- **Done when:** the suite passes, and README "Trial record" (rows for `stop_reason` and `budget_capped`, and how `stop_reason`, the CLI result subtype, differs from `stop`, the run-halting reason), "Scoring" (Rates line), "Summary interchange" and "Reading a report" name the new fields and columns.

### T17 — Model cutoffs
- **Depends on:** T6
- **Verification:** TDD
- **Touches:** `runner.py`, `test_bench_runner.py`, `README.md`
- **Tests:** AC69: each offender refused by name under `run --dry-run`, including a native TOML date and a non-ISO string; a matrix without `[cutoffs]` keeps its key, and adding cutoffs changes it.
- **Done when:** the suite passes, and README "Matrix format" and "Comparability key" document `[cutoffs]`.

### T18 — Extra stripped paths and authoring rules
- **Depends on:** T14
- **Verification:** TDD, plus a goal-based README check
- **Touches:** `tasks.py`, `test_tasks.py`, `README.md`
- **Tests:** AC70: a strip entry removed at any depth and in any letter case from the built tree; each refused form, `strip` without `repo`, and an entry matching `environment/` refused at load.
- **Done when:** the suite passes, and README "Authoring a scored task" carries the unstated-assertion step, the tuning-separation rule, and the advice to strip pack guidance a task does not change.

### T9 — Probe and pilot
- **Depends on:** T7
- **Verification:** manual QA
- **Touches:** `notes/verification-ledger.md`, `docs/product/research/model-benchmark/cli-isolation-probes.md`
- **Tests:** AC49–AC51.
- **Done when:** the ledger records the probe capabilities, the result subtype a real `--max-budget-usd` stop emits, both pilot commands, the outcome counts, and the compare result.

## Changelog

- 2026-12-17: drafted from the design and the owner's request to build.
- 2026-12-18: owner added the run metrics and pinned arms (T10, AC52–AC57) to this change.
- 2026-12-18: owner added scored-corpus support (T11–T14, AC58–AC64, and AC37's accepted image forms) to this change.
- 2026-12-18: after three spec review rounds, owner chose the complete placement rule and building with code review as the backstop.
- 2026-12-18: owner added benchmark hygiene from a review of known benchmark failure modes (T15–T18, AC65–AC70) to this change and reset the review round counts.
- 2026-12-18: after implementation review, owner required `repo` to be given and to be a repository's top level, and agent-context matching to ignore case (AC62, AC63).

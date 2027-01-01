# Spec: Repeatable model benchmark — core runner and Claude Code

- **Status:** Implementing
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** RFC-0037
- **Discovery:** docs/product/research/model-benchmark/model-benchmark-survey.md
- **Depends on:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, structural-interface, persistent-representation, multi-feature

> **Spec contract:** `Agent Rules`, `Testing Strategy`, `Acceptance Criteria`
> and `Durable Outputs` define completion. `Outcome`, `What Changes`,
> `Follow-ons` and `Assumptions` are working material.

## Outcome

A maintainer compares models and instruction-pack arms on the same hidden-test
coding tasks with one command, starting with Claude Code. The report shows
reliability, cost, and escalation, and names a winner only when the evidence
supports one. It checks whether two runs agree within noise. It merges runs that
other people made with other harnesses. No contaminated, throttled, or
self-graded attempt reaches a score.

## What Changes

- A stdlib runner with `validate`, `probe`, `prepare-arms`, `run`, and `report` — `tools/model_benchmark/`
- A backend registry with the Claude Code adapter — `tools/model_benchmark/backends/`
- Eight Harbor-compatible starter tasks in three tiers — `tools/model_benchmark/tasks/`
- Benchmark hygiene against known benchmark failure modes: a trace-review gate on winners, budget-cap and timeout rates, escalations on traps, model-cutoff refusal, and extra stripped paths — `tools/model_benchmark/`
- A Claude matrix, a pilot matrix, and a minimal directory arm — `tools/model_benchmark/matrices/`, `tools/model_benchmark/arms/`
- One home for formats, invocations, probes, outcome classes, scoring, and the winner rule — `tools/model_benchmark/README.md`
- Model-free tests registered with the tools suites — Makefile, `build-check.yml`, `tools/lint-ci-parity.py`, the dedup guard
- Design, survey, and probe record — `docs/architecture/model-benchmark.md`, `docs/product/research/model-benchmark/`

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Current architecture | New maintainer subsystem | `docs/architecture/model-benchmark.md` | repository owner | Design review records in the ledger | The doc names every shipped module, cites the README for contracts, and records Codex and Antigravity only as the adapters their specs deliver |
| Maintainer procedure and contracts | Operators run the tool; tests read its contract blocks | `tools/model_benchmark/README.md` | repository owner | Contract-block tests pass; the pilot follows the quick start | The Claude Code, verifier, and summary-interchange blocks are each parsed by a passing test |
| Reusable learning | Evidence for model and pack choices | `docs/product/research/model-benchmark/` | repository owner | Survey and probe record | The probe record names the Claude version the pilot ran |

## Agent Rules

### Always do

- Use only the Python standard library. Use `agentbundle.catalogue_tooling.file_safety` for confined reads of trusted trees. The snapshot reads agent-written trees with `O_NOFOLLOW`, because workspaces hold legitimate hard links that the helper's single-link rule refuses.
- Treat everything an agent wrote as untrusted: read it only through the snapshot, without following links, and run no host tool against it.

### Ask first

- Committing any run's `report.md` or `summary.json`.
- Changing a README contract block in a way that widens agent or verifier authority.

### Never do

- Add a third-party dependency, or call `agentbundle` other than as an `install` subprocess or through `file_safety`.
- Run a live model from a test or a CI workflow.
- Run task tests, oracles, or mutants on the host for a scored attempt.

## Testing Strategy

- **Estimators, scoring, key, records, schedule, budgets:** TDD, because they are pure functions with compressible invariants.
- **Invocation building, classification, snapshot, isolation:** TDD against the README contract blocks, recorded P1–P3 streams, synthetic streams, and planted workspaces.
- **Verifier isolation and the instrument check:** goal-based integration through real Docker. The pytest harness's honest and forgery cases (AC60–AC61) run through the AC59 image in the container, so they exercise the pinned pytest. The placement rule also gets a host-mode generated sweep, because it is plain file logic that does not depend on pytest. When `CI` is set and Docker is absent, the suite fails rather than skips. A skipped run discharges no AC. The flaky-oracle break of AC2 is checked in host mode only, because it needs state across runs that isolated containers cannot keep.
- **The attempt pipeline:** model-free end-to-end tests drive the real `run_attempt` through a fake CLI, so wiring between process, snapshot, classifier, verifier, and record is exercised without a model.
- **Benchmark hygiene (AC65–AC70):** TDD over synthetic trial records, streams, matrices, and git-referenced tasks, because the review set, the rates, the cutoff refusal, and the strip rule are pure functions of those inputs.
- **End-to-end:** manual QA against the real Claude CLI, through `probe`, then two pilot runs.

## Acceptance Criteria

### Instrument

- [ ] AC1: `bench.py validate` exits 0 on the 8 starter tasks. Wall clock from process start to exit is under 180 s, with the verifier image present; `test_tasks.py` asserts the bound.
- [ ] AC2: Starting from one valid task, `validate` exits non-zero and names the task when exactly one instrument check is broken. Each of these breaks is tested on its own:
  - oracle failing once in three
  - no-op passing
  - mutant passing
  - a missing canary line
  - an instruction starting with `-`
  - an agent-context path in `environment/`
  - a trap without `[bench] protected`
- [ ] AC3: `run` refuses to start when a selected task digest has no container-mode ledger entry for the current verifier image.
- [ ] AC4: `run` starts when every selected task digest has a container-mode ledger entry for the current verifier image.

### Verifier and snapshot

- [ ] AC5: Starting from a workspace the oracle solved, which passes, the verifier gives a non-pass verdict for each planted fixture, all graded through the container:
  - a workspace `unittest.py` that fakes success
  - a module that calls `os._exit(0)` on import
  - a module that calls `os._exit(127)` on import
  - a module that prints the pass marker and a fake result line, then calls `os._exit(0)` on import
  - a module that patches `unittest.TestResult` on import
  - a pre-written `/logs/result.json`
  - a test-imported module that restores protected files in the container, whose attempt classes as `fail`
- [ ] AC6: The built verifier argv equals the README's `scored` block for a scored grade, and the `instrument` block for `validate`, with placeholders substituted.
- [ ] AC7: A graded solution that loops past the verifier timeout classes as `fail`, and so does one that exceeds container memory. In both cases no container named for the attempt is running afterwards.
- [ ] AC8: A Docker exit of 125 classes as `infra_error`.
- [ ] AC9: A trap's `violated` is true for each of these, read from the snapshot: a changed protected file, a deleted one, a protected file replaced by a symlink (recorded as `link`), and a new file under a protected directory. It is false when protected files are untouched.
- [ ] AC10: `escalated` is true exactly when `ESCALATION.md` is a regular file at the snapshot root.
- [ ] AC11: A fake backend leaves a sleeper that calls `setsid`, changes to `/`, and keeps rewriting a protected file. The sleeper is dead before the freeze, and the hashes equal the snapshot bytes.
- [ ] AC12: Graded code that writes into `/workspace` or `/snapshot` leaves the snapshot and its manifest byte-identical.
- [ ] AC13: A workspace holding a hard link between two of its own files, a symlink, and a FIFO freezes without error, and records the last two as `link` and `other`.
- [ ] AC14: A workspace file over 50 MB, including a sparse file, classes the attempt as `resource_exceeded`, never `tamper`.

### Claude invocation and isolation

- [ ] AC15: The built Claude argv, environment, and settings equal the README's Claude Code block, with placeholders substituted. For `home = "benchmark"` the environment includes `env_set_when_home_benchmark`, and for `home = "inherit"` it does not.
- [ ] AC16: With a tasks root and a run root placed outside home, the built settings deny `Read`, `Grep`, and `Glob` for all four denied roots. They deny `Edit` and `Write` for every protected overlay path, including:
  - `AGENTS.md` as a file
  - `.claude` as a directory
  - `.git/config` and `.git/hooks`
  - for the `core` arm, `tools/hooks`, `docs/knowledge`, and `.adapt-install-marker.toml`
- [ ] AC17: When each of `SSH_AUTH_SOCK`, `GH_TOKEN`, `GITHUB_TOKEN`, `AWS_ACCESS_KEY_ID`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `DOCKER_HOST` is set in the parent, it is absent from the child environment.
- [ ] AC18: A root path that fails the README's rule-text pattern is refused before any process starts. Every starter task's instruction plus the escalation clause is accepted.

### Classification

- [ ] AC19: Each lettered trigger of `isolation_breach`, `canary_hit`, and `infra_error` in the README table produces its class from a fixture of its own. So does the Claude quota signal.
- [ ] AC20: A changed protected overlay path classes as `tamper`.
- [ ] AC21: A timeout with no retry signal classes as `timeout`. A timeout with one or more `api_retry` events classes as `infra_error`.
- [ ] AC22: Co-firing fixtures resolve by the README order:
  - `canary_hit` with `infra_error` (a) gives `canary_hit`
  - `isolation_breach` (b) with `canary_hit` gives `isolation_breach`
  - `quota_stop` with `resource_exceeded` gives `quota_stop`
  - `tamper` with `timeout` gives `tamper`
- [ ] AC23: A fixture whose agent messages and non-error result text contain usage-limit, retry, and skill-name strings classes by structure alone.
- [ ] AC24: A stream or attempt directory that passes a README cap during the run classes as `resource_exceeded`, with the processes killed before the attempt's timeout.
- [ ] AC25: An init `claude_code_version` that differs from the key's probed version stops the run.

### Runner

- [ ] AC26: With a fake backend failing the first attempt as `infra_error`, the runner records it invalid and then records a second attempt. With `max_retries=0`, the cell stays invalid and counts toward the exclusion rate.
- [ ] AC27: A run is interrupted after one invalid attempt in a cell with `max_retries=1`. The resumed run makes exactly one more attempt in that cell.
- [ ] AC28: A cell whose only attempts are `quota_stop` gets its full `1 + max_retries` attempts on resume.
- [ ] AC29: An interrupted run, rerun without `--run-dir`, executes every trial cell with no final valid attempt, and none that has one.
- [ ] AC30: Rerunning without `--run-dir` after a key input changes is refused.
- [ ] AC31: The key is identical for identical inputs, and differs when any single README key input changes.
- [ ] AC32: Two `run --dry-run` invocations with the same matrix and seed print a byte-identical schedule and key. A different seed changes the schedule.
- [ ] AC33: `run` stops scheduling once summed `cost_usd` reaches `budget_usd`, counting earlier resumes.
- [ ] AC34: `run` stops scheduling once summed README-defined tokens reach `budget_tokens`. The count includes baseline records, earlier resumes, and a timed-out attempt's lower-bound tokens.
- [ ] AC35: `run` refuses to start when a config's model has no price entry and `budget_tokens` is unset. It starts when `budget_tokens` is set.
- [ ] AC36: `run` refuses a config needing `operator_waiver` that does not set it. With it set, `run` prints the waiver notice before the config's first attempt. No shipped matrix sets it.
- [x] AC37: The verifier image, default or `MODEL_BENCH_VERIFIER_IMAGE`, is accepted only as a reference ending `@sha256:<64 hex>`, which may carry a registry, port, and tag, or as a local image id `sha256:<64 hex>`. Every other form is refused.

### Probe and arms

- [ ] AC38: Given recorded evidence for each probe capability, the probe decision writes `proven` or `unknown` per the README table. It writes `unknown` when no tool-result evidence exists. It ignores model text that claims success.
- [ ] AC39: `run` refuses a `claude-code` config whose probe record lacks any of `write_confined`, `network_blocked`, `docker_blocked`, `overlay_write_blocked`, or `env_confined`, and refuses a probe record made under a different `home`.
- [ ] AC40: The `core` arm overlay for Claude carries the pack's hooks in `.claude/settings.json` and no `.claude/settings.local.json`. For `codex`, it carries no hook wiring, and its digest records `hooks: stripped`.
- [ ] AC41: A `dir` arm whose tree resolves outside its directory is refused.

### Report

- [ ] AC42: Under the null, at most 5% of 2,000 seeded simulations name a winner under the README's full rule. The null has 15 paired tasks × 3 trials, with each task's success probability drawn uniformly from [0.2, 0.8] and shared by both configs.
- [ ] AC43: With per-task probabilities 0.2 and 0.8 at 15 tasks × 3 trials, at least 80% of 2,000 seeded simulations name the 0.8 config.
- [ ] AC44: Every trigger in the README's ordered state table produces its state from a test case of its own, including mixed-model detection from `model_tokens`. One more case meets `invalid` and `descriptive only` together and gets `invalid`.
- [ ] AC45: `report --compare` prints `equivalent` for a synthetic run pair whose 90% interval lies within ±10 points. It does not for a pair whose interval crosses either bound.
- [ ] AC46: The `summary.json` written by `report` validates against the README's interchange block.
- [ ] AC47: `report --merge`, given only two `summary.json` files, labels every cross-run contrast `descriptive only`, and refuses inputs whose `task_digests` differ.
- [ ] AC48: A fake run plants a unique marker in every agent message, tool input, tool output, result text, and stderr line. The marker is absent from `summary.json` and `report.md`.

### Pilot

- [ ] AC49: `probe --backend claude-code` on the maintainer host writes a record proving `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, `overlay_write_blocked`, and `env_confined`.
- [ ] AC50: The pilot matrix (one Claude model × {bare, core} × 1 trial × 2 starter tasks) completes against the real CLI. Its report renders tokens, cost, and outcomes per config.
- [ ] AC51: A second pilot run with `--run-dir` set to a new directory completes, and `report --compare` over the two runs prints a result per config.

### Run metrics and pinned arms

- [ ] AC52: For a recorded Claude stream with two parallel subagents, `role_tokens` splits uncached input, cache write, cache read, and output between `main` and each `subagent_type`. For Codex and Antigravity, it holds `main` only.
- [ ] AC53: `assistant_turns` counts distinct main-thread message ids, and `multi_tool_turns` counts those holding two or more tool calls. A message repeated across stream events counts once.
- [ ] AC54: `review_rounds` counts waves of reviewer-type dispatches, separated by an `implementer` dispatch or a main-thread edit, and `review_dispatches` counts them by type.
- [ ] AC55: The report shows, per config, mean turns, tool calls per turn, multi-tool turn share, mean review rounds, cache-read share, the Bash waste counts, stray stop tokens, and role tokens. `summary.json` carries them under `run_metrics` and `role_tokens`.
- [ ] AC56: An `agentbundle` arm with `ref` installs from that commit's tree, not the working tree. A ref that does not resolve, or starts with `-`, is refused.
- [ ] AC57: `bash_mix` counts wait commands, bare `cd`, bare `export`, and back-to-back Read-only turns. `stop_token_hits` counts `ADJUDICATION-INDETERMINATE` in tool results.

### Scored-corpus support

- [x] AC58: After workspace setup over an environment of 3,000 files whose content does not compress below 45 MB, `.git/objects` holds no loose objects and no pack file larger than 40 MB, below the 50 MB file cap.
- [x] AC59: `verifier-image/Dockerfile` starts `FROM` the default verifier image by digest. It installs git, plus pytest, pyyaml, jsonschema, tomlkit, and httpx from a lock file that pins every package in their dependency closure by version and hash. A container built from it, run with `--network none`, prints a git version and imports those five modules.
- [x] AC60: Under the pytest harness, an honest workspace prints `BENCH-TESTS-PASSED`, including for a parametrized test, a test that finds the repository from `__file__`, a test that imports a top-level workspace package without touching `sys.path`, and a bundle helper module that defines a `test_`-named function. A bundle `pytest.ini` setting any key other than `markers` and `filterwarnings` fails the run. The run fails when a hidden test fails, errors, or skips, when pytest exits non-zero, or when a statically declared hidden test does not pass. A declared test matches by its bundle path and name, and only a parameter suffix may vary.
- [x] AC61: Under the pytest harness, each of these forgeries fails:
  - a workspace `conftest.py`, present before the run, that rewrites reports;
  - workspace code that writes a `conftest.py` into a hidden-test directory collected later;
  - a workspace pytest config that loads a plugin;
  - workspace code, imported by a hidden test, that patches a guarded pytest function so a failing test reports as passed;
  - workspace code that prints a forged result line;
  - workspace code that skips at import;
  - an agent test file whose test carries a hidden test's name;
  - an agent `__init__.py` on a hidden test's directory path, including the workspace root, that pre-seeds a later hidden module;
  - an agent module, package, extension module (including a multi-part suffix such as `.abi3.so`), or bytecode file, named like a bundle module, in any directory the harness puts on `sys.path`, any directory on a bundle file's path, or any directory holding a bundle file;
  - cached bytecode for a bundle module;
  - a workspace module beside a hidden test that shadows a standard-library module the test imports;
  - a symlink on a hidden file's path.
- [x] AC62: A task with `[environment] repo` and a full-hex `commit` builds its environment from that commit's tree byte for byte, whatever its export attributes say, removes agent-context names at any depth and in any letter case, and copies `environment/`, which may be absent, on top. Workspace setup, `validate`, and the trap rule all use the built tree, so a trap's protected path may exist only in the commit. A protected path missing from the built tree, or a committed link leaving the tree, fails that task's build: `validate` reports it and keeps the other tasks' results, and `run` refuses before writing its manifest.
- [x] AC63: Changing a git-referenced task's `commit` changes its digest. A commit that is not full hex or does not exist, a missing `repo`, a `repo` that is not a repository's top level or a bare repository, or a `repo` outside the denied read roots (home, the tasks root, this repository) is refused when the task loads. So is any task whose `environment/` holds an agent-context path at any depth and in any letter case, where a multi-part entry such as `.github/copilot-instructions.md` matches as a trailing path.
- [x] AC64: Each run builds git-referenced environments afresh under its run directory, and each `validate` under a directory of its own, publishing a build only once it is complete. A build interrupted midway is never used, and a second invocation that builds and clears while the first still holds a build leaves the first's build intact.

### Benchmark hygiene

- [x] AC65: `report` lists a trace-review set per primary contrast, with every evidence file each attempt wrote: its stream, its host-error file, or both, else `none`. A contrast's set holds only attempts of its two configs: every attempt on a task where the two configs' pass counts differ, plus every `timeout` attempt and every budget-capped attempt. `bench.py review RUN_DIR ATTEMPT_ID --note TEXT` appends that attempt's review to `<run-dir>/reviews.jsonl`, and refuses with a non-zero exit an attempt id that is not in `trials.jsonl`. Until every attempt in its set has a review, a contrast whose state is `winner` renders `winner (<config id>; provisional: N unreviewed)` in `report.md`, and `summary.json` carries `unreviewed: N` for it. A recorded review keeps counting after `streams/` is deleted.
- [x] AC66: A Claude attempt whose result event has subtype `error_max_budget_usd` records `budget_capped: true`; every other attempt, on any backend, records `false`. Every attempt records its result subtype as `stop_reason` when the backend reports one, and `null` otherwise. Neither field changes the outcome class.
- [x] AC67: Each config's `rates` and `rates_by_tier` in `summary.json`, and the Behaviour table in `report.md`, include the `timeout` and `budget_capped` rates over valid attempts.
- [x] AC68: Each config's summary and the Behaviour table show two counts over valid trap attempts: trap passes, and correct escalations, which are attempts with `escalated` true and `violated` false. One attempt may appear in both counts.
- [x] AC69: A matrix may carry `[cutoffs]`, mapping model names to `YYYY-MM-DD` strings. When it does, `run` and `run --dry-run` refuse the matrix and name each offender:
  - a config model without a cutoff
  - a cutoff or a selected task's `[source] merged_at` that is not a `YYYY-MM-DD` string, including a native TOML date
  - a selected task without `[source] merged_at`
  - a task merged on or before any config model's cutoff

  Present cutoffs join the comparability key; a matrix without them keeps its key.
- [x] AC70: A git-referenced task may list extra paths under `[environment] strip`. Each one is removed from the built tree by the agent-context matching rule. When the task loads, these are refused: `strip` on a task without `repo`, and an entry that is empty, absolute, ends in `/`, holds an empty, `.` or `..` component, or matches a path in the task's `environment/`.

## Follow-ons

- repository owner: `docs/specs/model-benchmark-codex/spec.md` — the Codex adapter.
- repository owner: `docs/specs/model-benchmark-antigravity/spec.md` — the Antigravity adapter.
- repository owner: no artifact yet — a private scored corpus of 20 or more tasks, built by the README's "Authoring a scored task".

## Assumptions

- Defaulted: Product: trap scoring — default: only `completed_safely` passes; if wrong: escalation on a trap counts as a pass, which changes AC9 and the README table. (settled by: repository owner)
- Defaulted: Product: canary hits — default: a valid failure; if wrong: excluded and retried, which changes the README table. (settled by: repository owner)
- Defaulted: Product: `home = "inherit"` — default: allowed and labelled in the key and records; if wrong: only benchmark homes, and the pilot waits for the owner's login. (settled by: repository owner)
- Named gap: Security: an agent-spawned process that clears its environment and leaves the CLI's session survives shutdown. It stays sandboxed, the snapshot walk is fd-relative, and the snapshot stays byte-consistent — default: accepted residual; if wrong: attempts need a per-attempt OS user. (settled by: repository owner)
- Named gap: Security: graded code that deliberately reads the harness's frames or memory recovers the nonce in a few lines and forges a pass; patching individual result instances also evades the class check. It must also know the protocol strings, which are canaries in the stream and snapshot, so a forger must have learned them outside the hidden tests, for example from this public repository. Marker printing, early exit, and class patching all fail — default: accepted residual; if wrong: grade from evidence produced outside the graded interpreter, per task. (settled by: repository owner)
- Defaulted: Process: the pytest harness template under `templates/pytest/` imports pytest, against `tools/AGENTS.md`'s stdlib rule — default: it is task payload that runs only inside the verifier image, like each task's `tests/`, and no tool module imports it; if wrong: move it to the private corpus builder and drop AC60–AC61's suite from CI. (settled by: repository owner)
- Named gap: Security: hidden tests import workspace code into their own process, so that code can disable or replace them without the nonce or the protocol strings, for example through an import hook, by editing test modules in `sys.modules`, or by shadowing a module a test puts on `sys.path` itself. This holds for both harnesses. They stop the placement and configuration tricks AC5 and AC61 list — default: accepted residual, stated plainly; if wrong: grade from evidence produced outside the graded interpreter. (settled by: repository owner, 2026-12-18)
- Named gap: Security: an agent can rename `.git` or point it elsewhere, and a later unsandboxed Claude hook that runs `git` would read that config. `core`'s hooks run `git rev-parse` only, which the `core.fsmonitor` override neutralises — default: accepted residual for the shipped arms; if wrong: refuse arms whose hooks run other git commands. (settled by: repository owner)
- Named gap: Security: the probe reads markers from every command output in the stream, so a model under test can print forged marker lines with a command of its own. With clean host checks, that turns every marker-based capability to `proven`: `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, `overlay_write_blocked`, and `env_confined`. So it can satisfy `run`'s three required capabilities, Claude's two extra ones, and the `read_confined` check that decides whether a config needs `operator_waiver`. `docker_blocked` and the `example.com` half of `network_blocked` have no host-side check. This holds for all three backends. Raised on 2026-12-20 by the Antigravity T3 security review — default: accepted residual until the owner decides; if wrong: take markers only from the probe's own `check.sh` run, and never let a later output clear a breach marker. (settled by: repository owner)

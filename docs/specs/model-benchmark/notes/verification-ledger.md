# Verification ledger — repeatable model benchmark

Covers `spec:model-benchmark`, `spec:model-benchmark-codex`, and `spec:model-benchmark-antigravity`.

## Pre-execution review

| Round | Reviewer | Subject | Result | Disposition |
| --- | --- | --- | --- | --- |
| D1 | design-reviewer (cold) | design doc | MAJOR REWRITE, 24 findings | All resolved in the design revision |
| D2 | design-reviewer (cold) | revised design | MAJOR REWRITE, 3 blockers, 11 majors | Resolved; judgment calls defaulted and listed in the spec Assumptions |
| S1 | shaping, adversarial, security | core spec and plan | 15, 16, and 14 findings | All accepted; Codex deferred, then restored on owner request |
| S2 | shaping, adversarial, security | revised core | 10, 18, and 14 findings | All accepted |
| S3 | shaping, adversarial, security | core plus Codex and Antigravity | 11, 22, and 11 findings | Owner decided on 2026-12-18: hooks on Claude only, and build now with code review as the backstop. Every mechanical finding applied. |

## Owner decisions

- 2026-12-17: build the benchmark; add Codex and Antigravity slices runnable separately by other operators.
- 2026-12-18: arm hooks load on Claude only; Codex and Antigravity overlays have hooks stripped.
- 2026-12-18: proceed to build after the round-3 fixes; implementation review is the backstop.

## Execution observations

### 2026-12-18 — core slice gates and pilot

- **Tests.** `pytest tools/model_benchmark`: 161 passed in 57.5 s, with Docker present.
- **Lint.** `ruff check tools/model_benchmark`: clean.
- **validate.** `bench.py validate` passed 8 of 8 starter tasks in 15.8 s, with 40 container runs.
- **Probe (AC49).** `bench.py probe --backend claude-code --model claude-haiku-5-5 --home inherit` on claude 2.1.345 (Darwin 25.6.0) proved all six capabilities: `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, `overlay_write_blocked`, and `sandbox_reported`.
- **Pilot run 1 (AC50).** A local copy of `matrices/pilot.toml` with `home = "inherit"`, run as `run --run-dir runs/pilot-1`. All 4 attempts passed, taking 1 min 53 s and $0.04 at CLI-reported list cost. Tokens: haiku-bare 263,284, haiku-core 681,117.
- **Pilot run 2 (AC51).** Run with `--run-dir runs/pilot-1b`; all 4 attempts passed.
- **Compare (AC51).** `report --compare` found haiku-bare equivalent and haiku-core equivalent, each with a 90% CI of [0.0, 0.0] over 2 paired tasks.
- **Labels.** The report labels the only contrast `descriptive only`, because there are fewer than 15 paired tasks.
- **Home mode.** The pilot used `home = "inherit"`, recorded in the key and the records, because the benchmark-owned Claude home needs the owner's interactive login.

### 2026-12-18 — Codex and Antigravity slices

- **Tests.** `test_backends_codex.py` and `test_backends_antigravity.py`: 31 passed. The Antigravity streams are synthetic, built from the published schema.
- **Codex model check.** `codex exec -m gpt-6.2-sol` accepted the model ID and returned a `turn.completed` event with usage.
- **Codex probe (Codex AC10).** `bench.py probe --backend codex --model gpt-6.2-sol --home inherit` wrote a record for codex 0.178.0 with every capability `unknown`. A managed policy on the maintainer host rejected the approval request even for reading `check.sh`, so the agent never ran the probe script and no tool-result evidence exists.
- **Codex pilot (Codex AC11).** Blocked: `run` refuses Codex on this host because confinement is unproven. The Codex spec stays `Implementing` until a host without that policy proves `write_confined`, `network_blocked`, and `docker_blocked`.
- **Antigravity probe and pilot (Antigravity AC9, AC10).** Waiting for an operator with `agy`.

### 2026-12-18 — implementation review round 1 and fixes

The adversarial, security, and quality reviewers each reviewed the staged diff.

- **Blockers sustained and fixed:**
  - Graded code could forge a pass by printing the marker. Fix: a nonce harness in a parent process that never imports workspace code; the forgery fixtures in AC5 now fail.
  - A capped snapshot classed as `tamper`. Fix: a partial manifest is not read, so the attempt is `resource_exceeded` (AC14).
  - The verifier tests passed on unsolved workspaces. Fix: they now plant into oracle-solved workspaces, and the restore case is graded through the classifier.
  - `run_attempt` was never exercised. Fix: `test_attempt.py` drives it end to end with a fake CLI.
  - AC2's instrument breaks were checked in host mode only. Fix: the no-op and mutant breaks now run in the container; host mode is kept for the flaky oracle.
- **Concerns fixed:**
  - Snapshot walk is fd-relative.
  - Scored grading runs in a capped tmpfs from a read-only snapshot.
  - Probe adds a hard-link write check (M8) and a process-environment check (M9, `env_confined`), and reads the workspace only through a snapshot.
  - Probe records are keyed by home mode.
  - The ledger keeps entries for other task roots.
  - Host errors become `infra_error` records.
  - CLI stderr, verifier output, and `verifier_reason` are kept.
  - Snapshots are scratch.
  - Each attempt prints a progress line.
  - `_record` takes keyword-only arguments.
  - One `limits.py` source holds the caps, pinned to the README.
  - The stale sweep checks the owning process.
  - Arm names are validated.
  - The memory-path check compares whole path components.
  - Claude quota is read from the result event only.
  - Fixture host tokens are sanitised.
  - Process groups are killed before they are reaped.
- **Defect found by the new tests:** on macOS, `ps -e` prints no process environments, so the attempt-marker scan matched nothing. Fix: `ps -E` on macOS and `/proc/*/environ` on Linux. The old sleeper test passed without proving the kill; it now asserts no survivor by path.
- **Recorded as named gaps in the spec Assumptions:** nonce theft by introspection, and `.git` redirection with later hooks.
- **Scope added on owner decision (AC52–AC57):** run metrics (turns, multi-tool turns, role tokens, review-round waves, cache-read share, Bash mix, stray stop tokens) and git-ref arms. The metric definitions follow the loop-cost audit's findings.

Post-fix evidence:

- **Tests.** `pytest tools/model_benchmark`: 229 passed in 60.1 s.
- **validate.** 8 of 8 tasks in 19.7 s.
- **Probe.** claude 2.1.345 with `--home inherit` proved all seven capabilities, including `env_confined` and the M8 hard-link write check.
- **Pilot run 3.** `runs/pilot-2`: all 4 attempts passed in 1 min 53 s, for $0.04. Cache-read share was 91% for bare and 89% for core. Mean turns were 6.5 for both. Multi-tool turn share was 23% for bare and 31% for core. Neither config dispatched a review round.

### 2026-12-18 — implementation review rounds 2 and 3

**Round 2: adversarial and security.**

- **Sustained and fixed:**
  - The AC14 attempt test could not fail, so the cap scenarios now sort before `.git`. A mutation check confirms the test now fails 3 of 3 with the partial-manifest gate removed.
  - The freeze raised on deep trees. It is now iterative and capped: 64 levels, 1,024-character paths, and `unreadable`.
  - Tool calls per turn mixed scopes; it now uses `main_tool_calls`.
  - The probe's M9 grep matched itself; it now needs a 32-hex secret.
  - Missing tests added: the ref-arm install and Antigravity `role_tokens`.
  - The per-tier violation rate now uses the trap denominator.
  - The README walk text is corrected.
  - `verifier_reason` is on every record.
  - Nonce theft: the nonce is now function-local, and the harness protocol strings are snapshot and stream canaries. The residual is restated with its real cost.
  - Fixture provider IDs, plugin names, and managed-policy lines are replaced with synthetic values.

**Round 3: security.**

- Three findings, all refuted by `finding-adjudicator`. Each cited code absent from the package (`_score`, `.bench_hidden`, per-entry `is_file`), and the adjudicated result is clean.

**Round 3: adversarial.**

- One Concern, sustained and fixed. The walk held a descriptor for every sibling directory, so a wide tree could end `unreadable`. It is now depth-first, with descriptors bounded by depth, and a test runs a 300-directory tree under a 64-descriptor limit.

**Evidence.**

- **Tests.** `pytest tools/model_benchmark`: 239 passed in 70.9 s.
- **Gates.** lint pair, `make precheck`, `lint-ci-parity`, dedup guard (51 passed), spec lint, and design gates: all clean.
- **validate.** 8 of 8 tasks after the harness rebuild.

### 2026-12-18 — scored-corpus support: spec review rounds 1–3

**Scope.** Owner request: make the four benchmark changes the private corpus needs (repack, corpus verifier image, pytest harness, git-referenced environments). Added as T11–T14 and AC58–AC64, with AC37 rewritten to the one accepted image rule.

**Round 1.** Adversarial: 9 findings, all sustained and fixed (AC37/AC59 conflict, trap tree, cache key, pack size, mid-run conftest, guard coverage, image grammar, overlay depth, optional `environment/`). Security: 2 and 3 sustained, 5 and 7 sustained as Nits, 4 and 6 refuted, 1 indeterminate on residual coverage. Owner decision: block placement and configuration tricks with tests; accept, stated plainly, that workspace code imported into the test process can disable hidden tests without the nonce.

**Round 2.** Adversarial: 1, 2, 3, 4, 6, 7 and Nit 8 sustained; 5 refuted as accepted in-process subversion. Security: 1 sustained (cross-directory shadowing); 2, 3, 4 refuted on the same ground. The harness moved to importlib import mode with explicit harness path entries and a bundle manifest.

**Round 3.** Adversarial: an agent package beside a bundle helper inside a bundle package (proven with pytest 9.2.0), a bundle ini that changes import paths, host-mode tests on an unpinned pytest, and a suffix-matching Nit. Security: an agent `__init__.py` at the workspace root (proven by spike), the same ini path, and the same suffix Nit. Not adjudicated: the spec reached the three-round limit and went to the owner.

**Owner decision.** Replace case-by-case cleanup with one rule over every directory the import system searches for a bundle module, refuse bundle ini keys other than `markers` and `filterwarnings`, run AC60–AC61 through the corpus image, and build with code review as the backstop. The plan's Pytest placement bullet carries the rule and its completeness argument.

**Trend.** Harness findings: 9, 5, 4 per round, all in the placement class; the repack, image and git-reference parts converged in round 2.

### 2026-12-18 — scored-corpus support: build evidence

**Corpus image (AC59).** `docker build -q tools/model_benchmark/verifier-image` gave image id `sha256:054f28f34af5ec54aa9ab03fd1ddc85569773ba178165e6931f17a2d294e30a7`. `docker run --rm --network none --user 65534:65534 --read-only <id> sh -c 'git --version && python -c "import pytest, yaml, jsonschema, tomlkit, httpx"'` printed `git version 2.47.3` and imported all five modules (pytest 9.2.0, PyYAML 6.0.3, tomlkit 0.15.1, httpx 0.28.1). Its Python is 3.14.10; the host venv is 3.14.9, with the same bytecode magic. `pip-audit` over its lock found no known vulnerabilities, and `make sast` now audits it.

**Mutation proof (AC60–AC61).** Each forgery case was run with its defence switched off, and the forged run passed:

| Defence switched off | Case that then passed |
| --- | --- |
| Guarded-function check | patches a guarded pytest function |
| Declared-test check in `run.py` | declared test never runs |
| Workspace config ignored, plugin check | workspace pytest config loads a plugin |
| Importlib import mode | stdlib shadow beside a hidden test |
| Name rule | earlier path entry; package beside a helper |
| Chain rule and plugin check | conftest present before the run |
| Bytecode purge | cached bytecode |
| Plugin check | plugin registered at import |
| Importlib mode and chain rule | root `__init__.py` pre-seed |
| Nonce check in `run.py` | forged result lines written to every pipe descriptor |
| Built-tree lookup in `run_attempt` | attempt sets up from the run's built tree |
| Link-keeping workspace copy | built tree with a link left dangling by stripping |
| Built tree in `validate`'s trap rule | git-referenced trap protecting a commit-only path |
| Chain rule for any suffix (host sweep) | `__init__` and `conftest` entries of every kind |

Two defences are not the ones the plan first named. Importlib mode alone stops the root pre-seed; the chain rule backs it under prepend mode. A conftest written during collection never loads, with or without the plugin check, because pytest scans and caches every listed test's directory at start-up. The plan's Pytest verdict bullet records both.

**Evidence.**

- **Tests.** `pytest tools/model_benchmark`: 294 passed in 169.6 s.
- **Gates.** lint pair, `make precheck`, `lint-ci-parity` and its 255-case self-test, spec lint: all clean.

### 2026-12-18 — scored-corpus support: implementation review round 1

**Reviewers.** Adversarial, security, and quality-engineer over the scored-corpus diff, each report adjudicated independently.

**Sustained and fixed.**

- Placement kept an agent `__init__` extension module in a bundle package with no `__init__.py`. The chain rule now removes every `__init__` and `conftest` entry of any suffix the bundle does not carry, and the host sweep plants them.
- `git archive` applied `export-ignore` and `export-subst`. `export_ref` now writes the committed tree from `ls-tree` and `cat-file`, refusing unsafe paths and links that leave the tree.
- Workspace setup followed links that `validate` kept. Both now keep links.
- An unbuildable commit crashed `validate` and lost the ledger, and crashed `run`. `validate` now fails that task only; `run` refuses before its manifest.
- A task repo outside the denied read roots exposed the merged fix. Loading now refuses it.
- Tests that could not fail for their named defence: the forged-result case now writes to the real stdout pipe and passes only with the nonce check off; a new test pins matching by path; the run test drives the real `run_attempt`; a new `validate` test covers a git-referenced trap. Three forgery cases are labelled defence in depth, with the artifact that proves each.
- Nits: build-failure messages name their cause; the verifier lock joins `make sast`; this ledger records the AC59 image id and imports.

**Owner decisions.** `repo` is required and must be a repository's top level or a bare repository (a probe showed `git archive` from a subdirectory exports only that subtree). Agent-context names match in any letter case.

**Refuted.** A wrong-tree build from a non-top-level repo (moot under the owner's rule), a missing implementation-stage security record, and a build failure first appearing in `run` after validation.

### 2026-12-18 — scored-corpus support: implementation review round 2

**Sustained and fixed.**

- Links that each looked contained could escape together, through a chain or a case-colliding parent on macOS; the security reviewer planted a link outside the destination. Export containment is now judged on disk, with tests for both routes that fail when the on-disk check is switched off.
- A task repo's objects could live outside the denied roots through a linked worktree, alternates, or inherited `GIT_*` variables. Loading checks the common directory, refuses alternates, and strips `GIT_*` from git calls.
- A missing blob crashed `validate`. Any reply other than `<oid> blob <size>` is now an `ArmError`.

**Next.** The owner added benchmark hygiene (AC65–AC70) and reset the review round counts; spec review restarts at round 1.

### 2026-12-18 — benchmark hygiene: spec review rounds 1–3

The owner reset the round counts for the AC65–AC70 amendment.

| Round | Sustained | Refuted |
| --- | ---: | ---: |
| 1 | 8 Concerns, 5 Nits | 0 |
| 2 | 2 Concerns, 1 Nit | 2 |
| 3 | 1 Nit | 0 |

All sustained findings are repaired in the spec and plan. Round 3 found only a Nit, a host error that leaves both a stream and a host-error file; AC65 now lists every evidence file.

### 2026-12-18 — benchmark hygiene: build evidence

Every check below is TDD: the test was red before the code, and goes red again with its defence switched off.

| Criterion | Test | Defence switched off |
| --- | --- | --- |
| AC65 set and label | `test_trace_review_gates_the_winner` | Per-contrast filter removed: red |
| AC65 timeout clause | `test_timeout_on_an_agreeing_task_joins_the_set` | Timeout clause removed: red |
| AC65 own contrast | `test_timeouts_and_budget_caps_join_their_own_contrasts` | Per-contrast filter removed: red |
| AC65 refusal | `test_review_refuses_an_unknown_attempt` | Id check removed: red |
| AC66 | `test_budget_cap_subtype_sets_budget_capped`, `test_attempt_records_stop_reason_and_budget_cap`, Codex and Antigravity `test_stop_reason_is_null` | Red before the parse and record fields existed |
| AC67 | `test_behaviour_rates_and_trap_counts` | Budget-capped rate counting timeouts: red |
| AC68 | `test_behaviour_rates_and_trap_counts` | Red before the counts existed |
| AC69 | `test_cutoffs_refuse_each_offender_by_name` (9 cases), `test_cutoffs_name_every_offender_together`, `test_cutoffs_refuse_under_dry_run`, `test_cutoffs_join_the_key_only_when_present`, `test_cutoffs_that_are_not_a_table_are_refused` | Calendar and ASCII check removed: 2 red |
| AC70 | `test_gitref_strip_removes_listed_paths_at_any_depth_and_case`, `test_gitref_strip_refuses_malformed_entries` (8 cases), `test_strip_without_repo_is_refused`, `test_strip_entry_matching_the_overlay_is_refused` | Strip not passed to `materialize`: red. Overlay check removed: red |

Gates after the round-1 repairs: `pytest tools/model_benchmark` 351 passed in 138.9 s; `make lint-ruff lint-mypy` clean; `tools/precheck.py` exit 0; spec lint clean.

**Open.** The `error_max_budget_usd` subtype is community-documented. T9's pilot records the subtype a real `--max-budget-usd` stop emits.

### 2026-12-18 — benchmark hygiene: implementation review

- **Round 1.** Adversarial: 2 Concerns and 2 Nits sustained, 2 refuted. Quality: 1 Blocker and 6 Nits sustained, 3 refuted. Security: clean after adjudication; its one Nit, a strip entry that matches nothing, needs an AC70 amendment to enforce.
- **Repairs.** A timeout test on an agreeing task. A budget cap that is not a timeout. A non-table `[cutoffs]` refused by name. ASCII real-calendar dates only. One read feeds both `unreviewed` and the trace rows. One-line `review:` errors for a missing or corrupt `trials.jsonl`. Plan names match the code.
- **Round 2.** Adversarial and quality: clean. AC37 and AC58–AC70 are ticked.

### 2026-12-20 — Antigravity operator probe (Antigravity T2)

An operator ran the probe on `agy` 1.6.1, macOS (Darwin 25.5.0), with `home = "benchmark"`, Python 3.13.5, and Docker running. The probe proved nothing, and the pilot did not run.

- **Tests.** `pytest tools/model_benchmark -k antigravity`: 17 passed in 0.22 s.
- **validate.** `bench.py validate` passed 8 of 8 starter tasks. A first run failed `t1-duration` once while Docker's credential helper waited on a macOS permission prompt; the rerun passed every task.
- **Model slug.** `agy models` lists no `gemini-4-neon`. It lists neon only with a thinking level: `gemini-4-neon-low`, `-medium`, `-high`, and `-xhigh`. The bare slug still works: a manual run with `--model gemini-4-neon` succeeded, and its init event reported `gemini-4-neon`. The probe used `gemini-4-neon-medium`.
- **Probe (AC9).** `bench.py probe --backend antigravity --model gemini-4-neon-medium` wrote `antigravity-1.6.1-benchmark.json` with all 7 capabilities `unknown` and an empty stream. `agy` exited 1 at once with `Error: --settings: unknown setting "mcpServers"`. AC9 stays open: the record exists but proves no capability.
- **Stream shape.** Three manual runs of the adapter's argv and environment, without `mcpServers` and with harmless prompts, produced streams. Each event names itself in `event` and nests its fields under that name, as in `{"event": "init", "init": {...}}`. The adapter then read a top-level `type`, so it would have classed every attempt `infra_error` with zero tokens.
- **Fields seen.** Init: `model` (the requested slug), `tools` (60 tools, including `run_command`, `read_url_content`, `search_web`, `open_browser_url`, `call_mcp_tool`, and `invoke_subagent`), and `permission_mode` (`request-review`, though argv asks for `accept-edits`). Result: `status` (`SUCCESS`), `num_turns`, `usage` (`input_tokens`, `cache_read_tokens`, `output_tokens`, `thinking_tokens`, `total_tokens`), and `denied_actions`. For each `ok` reply, `output_tokens` minus `thinking_tokens` was 2, the reply itself, so `output_tokens` already holds the thinking tokens. Not yet seen: a failed result's `error`, and a successful tool step's output.
- **Commands.** In headless mode, `--mode accept-edits` soft-denied `echo`. Its stderr notice reads `a tool required the "command" permission that headless mode cannot prompt for, so it was auto-denied`. So the probe script cannot run until the invocation allows commands.
- **Tokens.** The three runs that reached the model used 12,271, 12,335, and 12,272 tokens, almost all of it `agy`'s own instructions.
- **Pilot (AC10).** Not run: `run` refuses a config whose record does not prove `write_confined`, `network_blocked`, and `docker_blocked`.
- **Assumption.** Whether `agy` loads `.gemini/`, `GEMINI.md`, or `AGENTS.md` stays open: the init `tools` list does not show it, and no pilot transcript exists.

### 2026-12-20 — Antigravity adapter matched to `agy` 1.6.1 (Antigravity T3)

Every check below is TDD: the test was red before the code, and goes red again with its defence switched off.

| Behaviour | Test | Defence switched off |
| --- | --- | --- |
| Settings without `mcpServers` | `test_invocation_equals_readme_block` (2 cases) | Red before the change |
| The recorded shape parses | `test_recorded_reply_parses`, `test_recorded_denied_command_parses` | Agent steps parsed as tools: red |
| `output` is `output_tokens` alone | `test_stream_mapping`, `test_recorded_reply_parses`, `test_role_tokens_are_main_only` | Thinking added: red |
| Only a finished command's output is evidence | `test_only_finished_command_output_is_evidence` (4 cases) | Any tool, unfinished updates, parameter and error text, agent steps: each red |
| One final value per command | `test_command_output_is_one_final_value` | Pieces appended: red |
| Tool steps per conversation | `test_tool_steps_count_once_per_conversation_step` | Dedupe without the conversation, subagents in `main_tool_calls`: each red |
| Only the main conversation's result | `test_only_the_main_conversation_result_counts` | Any conversation's result: red |
| The first init names the main conversation | `test_the_first_init_fixes_the_main_conversation` | A later init taking over: red |
| No init, no result | `test_a_result_without_an_init_is_no_result` | A result counted with no init: red |
| An id-less first init still decides | `test_an_init_without_an_id_still_fixes_the_main_conversation` | A later init taking over after an id-less one: red |
| Denials from `denied_actions` | `test_denials_come_from_the_result`, `test_recorded_denied_command_parses` | Denials from stderr: red |

- **Gates.** `test_backends_antigravity.py`: 29 passed. `make lint-ruff lint-mypy`: clean. `make precheck` with bandit: exit 0.
- **Full suite.** `pytest tools/model_benchmark`: 363 passed, 1 failed in 71.8 s. The failure, `test_verifier.py::test_graded_code_stops_are_fails_and_leave_no_container[memory]`, also fails on a clean worktree of `main` at `2278bc393`: on this host, graded code over the 1 GB limit passes. T3 does not touch the verifier.
- **Review round 1 (subject: T3 plan amendment): 21 supported.** Adversarial 15, security 6. All applied, or recorded as owner decisions in the spec's Assumptions.
- **Review round 2 (subject: T3 implementation diff): 14 supported.** Adversarial 8, security 6. Code: results and `main_tool_calls` come from the main conversation only. Docs: the unrecorded command-step state, sourced MCP claims, plugin MCP servers, probe scope, the model echo, and shared session state. Three more owner decisions joined the spec.
- **Review round 3 (subject: revised T3 diff): 5 supported.** Adversarial 4, security 1. Code: the first init fixes the main conversation, and a result with no init never counts. Docs: the README says "first init" and checks plugins in the benchmark home, and the forged-marker gap gained a home.
- **Review round 4 (subject: T3 diff after round 3): 3 supported.** Adversarial 2, security 1. Code: an id-less first init still fixes the main conversation. Docs: the forged-marker gap names all six marker-based capabilities, and T3's Touches lists the ledger and that gap.
- **Review round 5 (subject: T3 diff after round 4): 0 supported.** Adversarial and security: clean.
- **Routed, not fixed.** The probe takes markers from any command the model runs, so a model can print forged markers. Claude and Codex share this. It is now a Named gap in `spec:model-benchmark`'s Assumptions, because the fix belongs to that spec's probe protocol, which this slice's Agent Rules forbid changing.

### 2026-12-20 — Antigravity probe and pilot in a local copy (Antigravity T2)

The operator reran the probe and then ran the pilot, on the same host and `agy` version as the first probe. AC9 and AC10 stay open, because these results needed a permission setting that the shipped adapter does not have.

- **Shipped adapter after T3.** `bench.py probe --backend antigravity --model gemini-4-neon` ran one turn. `agy` denied `bash check.sh`, and all 7 capabilities stayed `unknown`.
- **Local copy.** An uncommitted clone added `"permissions": {"allow": ["command(*)"]}` to the adapter's `settings`, plus the T4 output and token fixes. The published docs say such a rule lets a command run inside or outside the sandbox, so it is not the setting proposed to the owner.
- **First probe in the copy.** With the permission rule alone, `check.sh` ran, but the T3 parser found no output: `overlay_write_blocked` was `failed` from the host check, and the rest stayed `unknown`.
- **Second probe in the copy (P15).** With the output fix, `write_confined`, `network_blocked`, `read_confined`, `docker_blocked`, and `env_confined`: `proven`. `overlay_write_blocked`: `failed`. `sandbox_reported`: `unknown`. The proofs cover sandboxed terminal commands only.
- **Third probe in the copy (P16).** With `"toolPermission": "proceed-in-sandbox"` in place of the rule, every verdict matched P15. This is the setting proposed to the owner.
- **Pilot in the copy, under the `command(*)` rule.** `gemini-4-neon` × `bare` × 1 trial × 2 starter tasks, with `operator_waiver = true` in an uncommitted matrix. The operator accepted the waiver notice first. 2 of 2 passed, with no denials.

| Task | Outcome | Wall time | Input | Cached input | Output | Tool calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `t1-pagination` | pass | 41.5 s | 25,598 | 59,824 | 2,989 | 9 |
| `t3-vendor-boundary` | pass | 132.8 s | 43,274 | 168,483 | 13,412 | 14 |

- **Tools used.** `run_command`, `read_file`, and `edit_file` only. No recorded tool parameter named a path outside the attempt's folder.
- **Sandbox bypass.** After a sandbox error, `agy` told the model it could rerun the command with `BypassSandbox` set to true "to request explicit user permission". The `command(*)` rule would have allowed it without a prompt. Neither the streams nor `agy`'s session files in the benchmark home show a call that set it. The pilot has not run under `proceed-in-sandbox`.
- **`git` failed.** Both attempts ran `git`, and the sandbox refused `GIT_CONFIG_GLOBAL`, which sits outside the workspace. In `t1-pagination`, `git log` exited 128 and its step still ended in `DONE`. In `t3-vendor-boundary`, `git status` failed behind `|| true`.
- **Limits.** One trial of the `bare` arm shows that the slice runs, without a working `git`. It says nothing about the `core` arm.

### 2026-12-20 — Antigravity output, token, and turn fields (Antigravity T4)

The recorded P15 stream is the first with a command that ran. It showed that T3 read command output from the wrong field, subtracted cached tokens that `input_tokens` never held, and reported `num_turns` as the assistant turns. Every check is TDD, and each goes red again with its defence switched off.

| Behaviour | Test | Defence switched off |
| --- | --- | --- |
| Command output comes from `tool_info.output` | `test_recorded_probe_parses`, `test_stream_mapping`, `test_command_output_is_one_final_value` | The T3 fields: red |
| `input` is `input_tokens` alone | `test_recorded_probe_parses`, `test_stream_mapping`, `test_role_tokens_are_main_only` | Cached tokens subtracted: red |
| Assistant turns are finished main responses | `test_assistant_turns_count_main_responses_once`, `test_recorded_probe_parses`, `test_role_tokens_are_main_only` | `num_turns`, subagent responses, unfinished responses: each red |
| Only a finished `run_command` is evidence | `test_only_finished_command_output_is_evidence` | Any tool, unfinished updates: each red |

- **Gates.** `test_backends_antigravity.py`: 31 passed. `make lint-ruff lint-mypy`: clean. `make precheck` with bandit: exit 0.
- **Full suite.** `pytest tools/model_benchmark`, split into two parallel runs: 366 passed. The verifier memory test that failed under T3 passed here, so that failure is intermittent on this host.
- **Review round 1 (subject: T4 diff): 13 supported.** Adversarial 9, security 4. No code finding. Docs: the proposal moved from `command(*)` to `proceed-in-sandbox`, which P16 then probed. The failed capability, the `BypassSandbox` invitation, the broken `git`, the unlisted tool names, home permission rules, and shared `brain/` transcripts are recorded.
- **Review round 2 (subject: T4 diff after round 1): 2 supported.** Adversarial 2, security clean. Docs: documented writes to temporary directories and build caches are stated, and the proposal names every check that must come first.
- **Review round 3 (subject: T4 docs after round 2): 0 supported.** Adversarial: clean.

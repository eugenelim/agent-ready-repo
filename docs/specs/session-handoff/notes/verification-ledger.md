# Verification ledger: session-handoff

Attributed evidence, not instructions or authorisation.

## Shaping review (spec stage)

- Reviewer: `shaping-reviewer`, isolated subagent, spec mode, 6 rounds on 2026-12-18.
- Round 1: 17 findings, all resolved by contract edits.
- Round 2: 9 findings, all resolved.
- Round 3: 4 findings. The security limit on ignored files was resolved by putting the control in scope: gates run in a fresh checkout by default (AC-0048, AC-0049, AC-0050).
- Round 4: 1 finding. A checkout runs config-defined filters. Owner decision (eugenelim, 2026-12-18): refuse when the repository's local filters are present (AC-0051).
- Round 5: 3 findings, all resolved. The refusal now applies in every mode, before `status`.
- Round 6: Clean.
- Order: script drafts were written while rounds 2 to 6 ran. Each script was brought to the final contract before implementation review.

## Contract corrections after approval

- AC-0037 changed from "next minor" to "next patch". Evidence: `tools/check-core-release.py` accepts only a patch successor or a major successor (`_patch_successor`, `_major_successor`), and precheck refused 5.1.0. Version 5.0.15.

## Gates (2026-12-18, base origin/main 1a50606c1)

- `python -m pytest packs/core/tests/skills/session-handoff -q`: pass, 133 tests, 45 s.
- Mutation check: disabling `refuse_local_filters` turns 6 AC-0051 tests red.
- `make lint-ruff lint-mypy`: pass.
- `make build-self FORCE=1`, then `make precheck PRECHECK_ARGS="--base origin/main"`: pass. Bandit was skipped because it is not installed.
- `tools/lint-ci-parity.py`: pass. `packs/agent-skill-engineering/tests`: pass, 267 tests.
- Bandit through `uvx` with the repository's `bandit.yaml`, scoped to the new scripts and excluding the vendored helper: 0 issues at medium. Low-severity subprocess notes are annotated with `# nosec` and a reason. The comment-only edit landed while the adversarial review was running.
- Registration suites: `tools/test_local_ci_shared_test_deduplication.py` and `packs/core/tests/pack`: pass, 547 tests. Both plan digests were re-pinned; removing the one new Makefile line reproduces the prior digests (`d88189da…`, `1dc475f1…`). `lint-pack-test-boundary`: ok.

## Implementation review, round 1 (adversarial-reviewer, 2026-12-18)

13 findings: 3 blockers, 6 concerns, 4 nits. All were sustained on evidence and fixed. No finding was disputed.

1. Deep JSON raised RecursionError. Fixed: refused with exit 2; regression test added.
2. The log digest matched only the kept head of a line. Fixed: 64 KiB overlap matching; test added.
3. No security pass was recorded, and a submodule clean filter fired during `status`. Fixed: `--ignore-submodules=dirty` and `submodule.recurse=false`. New AC-0052 and its test go red without the fix. A security-reviewer pass is dispatched.
4. Schema and script disagreed on a trailing newline. Fixed: `(?![\s\S])` anchors, and control characters rejected in paths; fixtures added.
5. A large `--pid` raised OverflowError. Fixed: range refusal; test added.
6. Line-break characters split output lines. Fixed: `clip` joins them with a space; tests added.
7. The skill cited AGENTS.md rules that are not yet on main. Fixed: `Depends on: spec:work-loop-cost-reduction`, so this merges after that spec.
8. The Durable Outputs row named REGISTRY. Fixed: the row and plan T3 now name the inline `x-spec` pointer.
9. Projections were stale. Fixed: rebuilt; all four scripts are byte-identical across `.apm`, `.claude` and `.agents`.
10. wait_for missed a match early in a line over 1 MiB. Fixed: overlap matching; test added.
11. The `--worktree` config scope was untested. Fixed: test added.
12. `importorskip` also skipped the helper drift check. Fixed: moved into the schema-only tests.
13. The plan named a prune the code skips. Fixed: the plan states why no prune runs.

Gates after the fixes:
- `make build-self FORCE=1`: projections synced.
- `make precheck --base origin/main`: pass.
- ruff: clean after an import sort. mypy: pass.
- Suites (session-handoff, core pack, dedup, agent-skill-engineering): pass, 961 tests, 120 s.

## Security review, round 1 (security-reviewer, 2026-12-18)

8 findings: 2 blockers, 5 concerns, 1 nit. All sustained and resolved by one redesign, which amends the contract and reopens shaping review.

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| 1 | Blocker | Replace refs or `info/grafts` in the child forge ancestry, freshness and gate verdicts | Every check runs in an isolated bare repository holding only fetched objects (AC-0053) |
| 2 | Blocker | `git worktree add` inherits the child's sparse-checkout | The gate checkout comes from the isolated repository (AC-0053, AC-0048) |
| 3 | Concern | A filter added between the refusal and the checkout runs | The isolated repository never reads the child's config; the refusal stays as defence in depth (AC-0051) |
| 4 | Concern | Git LFS runs `lfs.customtransfer` from local config | Child config unused; `GIT_LFS_SKIP_SMUDGE=1` |
| 5 | Concern | skip-worktree, `core.ignoreStat` and `info/exclude` fake a clean tree; `core.worktree` moves the root | Clean-tree and HEAD checks retired (AC-0025, AC-0026); `--repo` used as given (AC-0024, AC-0045) |
| 6 | Concern | Gate timeout leaves grandchildren running | Own session per gate, process group killed on exit and timeout (AC-0056) |
| 7 | Concern | A sparse 8 EiB artifact stalls hashing | 256 MiB a file, 1 GiB a run, checked before reading (AC-0057) |
| 8 | Nit | Resume reads every file the note names | Ask the owner before reading a path outside the repository (AC-0059) |

`--in-place` is retired (AC-0049, AC-0050): with the child's tree untrusted it has no safe meaning. `--target` takes a commit ID (AC-0058), because a ref name resolves through the child's refs.

Mutation checks: dropping `start_new_session` turns both grandchild tests red; removing the per-file cap turns the sparse-file test red.

## Gates after the redesign (2026-12-18, base origin/main f64f5243a)

- `make build-self FORCE=1`: ok.
- `make lint-ruff lint-mypy`: pass.
- `make precheck PRECHECK_ARGS="--base origin/main"`: pass; check-core-release consistent at 5.0.15.
- bandit on the skill scripts: no issues.
- lint-spec-status: clean. lint-graph-pointers: 0 violations. lint-contract-item-alignment: 0 findings. lint-ci-parity: ok.
- session-handoff suite: 159 passed.

## Shaping review, round 7 (after the isolation amendment, 2026-12-18)

13 findings and 1 advisory, all sustained (origin: the amendment, so prior-round repair) and resolved:

- AC-0056 narrowed to the gate's process group; the plan names the `setsid()` and double-fork limit.
- AC-0053 now covers changed paths and artifact digests too; replaced checkout content moved to AC-0060, with a new forged-paths test.
- AC-0029 says a missing target fails freshness with a passing fetch line; the plan says the fetch line covers `base` and `head` only.
- AC-0054 says a shallow child refuses even when a commit is hidden past the boundary; new test.
- AC-0045 defines the test: `--repo` directly contains `.git`.
- AC-0048 split into placement (with the sparse clause) and cleanup (AC-0061).
- AC-0059 split; the resume rule is AC-0062, grounded in a plan design decision.
- The Always-do rule says objects reachable from the named commits.
- The stale `status` clause from retired AC-0026 is gone from the plan.
- The plan says gate logs stay outside the removed directory.
- AC-0057's tracked branch has a test with a committed 257 MiB file.
- AC-0058 says 40 or 64 lowercase hex characters.
- The plan links caps, the gate limit and refusals to their criteria instead of restating them.
- Advisory: Outcome says "no pass verdict", which agrees with AC-0051.

Suite after the fixes: 162 passed.

## Security review, round 2 (security-reviewer, 2026-12-18)

Round-1 fixes 1 to 5, 7 and 8 verified as holding; fix 6 held only in part. 2 concerns and 5 nits, all sustained and resolved:

- Concern: a `setsid()` or double-fork descendant outlives the gate. AC-0056 is narrowed to the process group (shaping round 7). `coordination.md` now states the limit.
- Nit: Git calls inherited the coordinator's stdin, and child config could stall each fetch 120 s. Every Git call now gets an empty stdin, and all fetches share one 120 s deadline.
- Nit: an annotated tag ID passed as `base`, `head` or `--target`. The fetched object must now be a commit (AC-0055); new test.
- Nit: user-level `safe.bareRepository=explicit` broke the script with a false "shallow" reason. Isolated-repository calls now pass `--git-dir`, and a Git failure has its own refusal (AC-0064); new test.
- Nit: the group kill after reaping could hit a reused PID. The script now waits with `waitid(WNOWAIT)` and kills before reaping.
- Nit: resume could follow an in-repository link to a file outside it. `SKILL.md` now counts such a path as outside.
- Nit: protections depend on the Git version. The script refuses Git older than 2.45.1 (AC-0063) and fetches with `fetch.fsckObjects=true`.

Mutation checks: dropping `--git-dir` turns the `safe.bareRepository` test red, and dropping the commit-type check turns the tag test red.

Gates after the fixes: build-self ok; lint pair pass; bandit no issues; lint-spec-status clean; lint-contract-item-alignment 0 findings; session-handoff suite 165 passed.

## Shaping review, round 8 (delta, 2026-12-18)

Round-7 repairs verified. 5 findings, all sustained (origin: prior-round repair) and resolved:

- AC-0063 now forbids every Git command but `git --version` before the version refusal, and refuses unparseable output; the shim test asserts no other call.
- AC-0054 now refuses a shallow `--repo` before any fetch, through `rev-parse --is-shallow-repository`, ahead of AC-0055.
- The fetch deadline is a criterion: `--fetch-timeout`, default 600 s, allowed 1 to 86400 (AC-0065).
- `fetch.fsckObjects` is dropped, with the rationale in the plan: `index-pack` verifies object IDs, and strict fsck fails valid legacy histories.
- AC-0055 says "the ID of a commit object", which the tag test checks.

Suite after the fixes: 167 passed. Lint pair pass; alignment lint 0 findings.

## Security review, round 3 (delta, 2026-12-18)

Clean — ready to commit. Every round-2 fix was verified with a reproduction. One nit: a fetch refused by `fetch.fsckObjects` read as "not found". This is moot because `fetch.fsckObjects` was removed in shaping round 8.

## Shaping review, round 9 (delta, 2026-12-18)

5 findings, all sustained (origin: prior-round repair) and resolved:

- AC-0065 is split three ways: the deadline with a 5 s tolerance (AC-0065), the cut-off output (AC-0066) and the range refusal (AC-0067). A new test stalls `upload-pack` through a child `include.path=/dev/stdin` under `--fetch-timeout 2`.
- AC-0054 holds only the pre-fetch refusal and its order. The post-fetch check is design-only defence in depth.
- AC-0063 states the version grammar. New tests cover vendor suffixes and malformed output.
- The plan labels 600 s a starting value, not a measurement.
- The plan's signature line now includes `[--fetch-timeout S]`.

## Shaping review, round 10 (delta, 2026-12-18)

All round-9 repairs verified. 1 low finding, a stray comma in AC-0054. It was fixed as a nonmaterial wording correction, which needs no new review round. The contract shaping is now clean.

## Implementation review, round 2 (adversarial-reviewer, 2026-12-18)

2 blockers, 4 concerns and 2 nits, all sustained and resolved. Origin: the isolation redesign, a prior-round repair.

- Blocker: the isolated repository ignored the child's object format, so SHA-256 handoffs always failed. It now uses `rev-parse --show-object-format` (new AC-0069, with a SHA-256 test and a user `defaultObjectFormat` test).
- Blocker: a read-only directory left by a gate survived cleanup. Removal now restores write permission first, and any leftover gives a failing `cleanup:` line (AC-0061 extended; new test).
- Concern: SIGTERM or SIGINT left the gate running and the checkout behind. Both now unwind through the group kill and the removal, and print one line with exit 2 (new AC-0068; tests for both signals).
- Concern: the deadline test could not catch per-fetch timeouts. It now runs three fetches under `--fetch-timeout 4` and asserts under 9 s.
- Concern: the read-cap test timed the run instead of observing reads. It now calls `check_artifacts` in process with `_hash_stream` wrapped, and asserts no call for oversized tracked and untracked files.
- Concern: the skill text never named the timeout flags. The synopsis and `coordination.md` now name both, and say a timed-out copy reads as not found.
- Nit: a missing `base` now has a test alongside `head`.
- Nit: the source-test docstring names AC-0062.

Mutation checks: each fix turns its test red when undone (object format, chmod walk, SIGTERM handler, shared deadline).

Gates: build-self ok; lint pair pass; bandit no issues; alignment lint 0 findings; session-handoff suite 179 passed.

## Shaping review, round 11 (delta, 2026-12-18)

2 findings, both sustained (origin: prior-round repair) and resolved:

- The plan's `cleanup:` fallback contradicted an absolute AC-0061. AC-0061 is now limited to entries the user can remove once write permission is restored. New AC-0070 pins the `cleanup:` line and exit 1, with an in-process test that disables removal.
- AC-0068 bundled four outcomes and its "one line" was unclear. AC-0068 now says the whole output is exactly one `refused: interrupted` line, with exit 2. The group kill on a signal is AC-0071, and checkout removal on a signal is part of AC-0061. The plan says check lines are buffered.

## Implementation review, round 3 (adversarial-reviewer, 2026-12-18)

The round-2 repairs were verified. 2 concerns, both sustained (origin: prior-round repair) and resolved:

- A repeated signal during cleanup cut the removal short, yet the line still claimed it worked. The handler now sets SIGINT and SIGTERM to ignored before unwinding. The refusal line reports a leftover directory (AC-0068, AC-0061). A new test repeats SIGTERM every 20 ms during a 40,000-file removal. Removing the ignore step turned it red in 3 of 3 runs.
- `remove_tree` had no security pass, and `Path.chmod` follows a link swapped in after the check. Permission repair now uses `os.open(O_NOFOLLOW | O_DIRECTORY)` and `fchmod`. A security pass was requested on this change.

Gates: build-self ok; lint pair pass; bandit no issues; alignment lint 0 findings; session-handoff suite 181 passed.

## Shaping review, round 12 (delta, 2026-12-18)

2 findings, both sustained (origin: prior-round repair) and resolved:

- AC-0068 and AC-0070 contradicted each other for an interrupted run whose removal also failed. AC-0070 now excludes interrupted runs. The code already behaves this way: an interrupt re-raises before the `cleanup:` line.
- The spec never defined "the temporary directory". The Testing Strategy now defines "the working directory" once, as the directory holding both the isolated repository and the gate checkout. AC-0061, AC-0068 and AC-0070 use that term.

## Security review, round 4, and implementation review, round 4 (2026-12-18)

Security round 4: Clean — ready to commit, with 4 nits. Adversarial round 4: 1 blocker, the same defect as security nit 2. All sustained (origin: prior-round repair) and resolved:

- Blocker / security nit 2: a first signal during end-of-run cleanup cut the removal short, yet the line said "removed". Signals are now held as pending while the working directory is created or removed, then acted on with the true leftover state. A new test sends one SIGTERM after a passing gate's 40,000-file checkout is handed to removal. It passed 3 of 3 runs, and removing the deferral made it fail 3 of 3.
- The same test exposed a second gap: a late SIGTERM could kill the script after it printed but before its output buffer was written out. Output is now printed and flushed with signals held.
- Security nit 1: a mode-000 directory defeated cleanup. Permission repair now walks by descriptor and chmods each child relative to its parent before entering it. New tests cover mode-000 inner and outer directories.
- Security nit 3: a signal between gate creation and the kill `try` could leave the gate running. Gate start and the group kill now run with signals held.
- Security nit 4: only the last path component was guarded against links. The descriptor walk enters each directory relative to its parent with `O_NOFOLLOW`. On Linux, where there is no `lchmod`, a final-component swap needs a process already running as this user, so it gains nothing; the plan records this.
- AC-0068 now covers a signal during removal as well as during a gate.

Gates: build-self ok; lint pair pass; bandit no issues; alignment lint 0 findings; session-handoff suite 184 passed.

## Shaping review, round 13 (delta, 2026-12-18)

2 low findings, both resolved:

- A signal outside a gate or the removal was covered by neither AC-0068 nor AC-0070. AC-0068 now covers any signal after the scratch directory is created and before output is printed. The code already handles that whole window: the handler raises anywhere in `accept()`, and the `finally` removes the directory.
- "Working directory" collided with a process's current directory. The defined term is now "the scratch directory", and the plan's AC-0048 bullet says "current directory".

## Implementation review, round 5 (adversarial-reviewer, 2026-12-18)

The round-4 repairs were verified. 1 concern, sustained (origin: prior-round repair) and resolved:

- On glibc before 2.32, a no-follow chmod with `dir_fd` raises `ValueError`, not `NotImplementedError`. Cleanup would then end in a traceback. The fallback now catches `NotImplementedError`, `ValueError` and `ENOTSUP`/`EOPNOTSUPP`, and `remove_tree` also suppresses `ValueError`. A new parametrized test simulates each form. Narrowing the catch back to `NotImplementedError` fails 2 of its 3 cases.

## Implementation review, round 6 (adversarial-reviewer, 2026-12-18)

The round-5 repair was verified. 1 concern, resolved: the widened part of AC-0068 had no test. A new test sends SIGTERM and SIGINT during a fetch stalled by the child's `include.path=/dev/stdin`. It asserts exit 2, empty stdout, one stderr line, and no scratch directory left. Both cases pass.

## Implementation review, round 7 (adversarial-reviewer, 2026-12-18)

Clean — ready to commit. The fetch-signal test fails without the SIGTERM handler (exit -15) or without the interrupt cleanup (scratch directory left). Its timing is not fragile.

## Security review, round 5 (delta, 2026-12-18)

Clean — ready to commit. All four round-4 nits were verified as fixed, including on Linux (glibc 2.41) in a container and with a simulated `ValueError`. 1 nit, resolved: a signal held during one gate's kill was acted on only after the next gate had started. `run_gate` now checks for a pending stop before creating any process. This is a one-line change and was checked by reading the code; no timing test.

## Quality review, round 1 (quality-engineer, 2026-12-18)

2 concerns and 6 nits, all sustained and resolved:

- Concern: the oversize fixture was also invalid JSON, so removing the size cap stayed green. It is now a schema-valid handoff padded past 256 KiB, and the test asserts the size wording. Removing the cap turns it red.
- Concern: an interrupted gate left its log in TMPDIR, though the line said "temporary files removed". The log is now deleted on interrupt, and the signal tests assert no `gate-*.log` remains. Removing the deletion turns 2 tests red.
- Nit: the two 40,000-file tests take about 30 s. The count is kept and documented in the test as calibrated: fewer files let removal finish before the signal lands, and the test then cannot fail when the guard is removed.
- Nit: tests patched shared standard-library modules. The cleanup test now patches the loaded module's own `remove_tree`. The chmod and Windows tests swap the loaded module's `os` for a proxy.
- Nit: the dead `script_refuses` helper is removed from the schema test.
- Nit: the code is restructured. Gate processes and cleanup have their own section. `_NO_FOLLOW_DIR` is defined before use, and pending-signal handling lives in one helper, `_take_pending`. The unreachable `KeyboardInterrupt` catch is gone, and gate running is split into `run_gate` and `_run_gate_logged`.
- Nit: `line()` now fails with the script's full output.
- Nit: background script runs go through `_Spawned`, which kills the script and its gate group on every exit path.

Gates: build-self ok; lint pair pass; session-handoff suite 189 passed.

## Quality review, round 2 (delta, 2026-12-18)

Both round-1 concerns were verified as fixed. 2 nits, both in code added that round, resolved:

- A signal between creating the log and entering the guarded block could leave the log behind. Log creation now sits inside the guarded `try`, with signals held.
- `_Spawned.__exit__` sent a group kill even after a clean exit, when the gate's ID might already belong to another process. The kill is now sent only when the test had to kill the script or is failing.

Gates: lint pair pass; bandit no issues; session-handoff suite 189 passed.

## Quality review, round 3, and final gates (2026-12-18, base origin/main f64f5243a, branch fresh)

- Quality round 3: Clean — ready to commit. Every reviewer is now clean: shaping (round 13), security (round 5), adversarial (round 7) and quality (round 3).
- `make precheck PRECHECK_ARGS="--base origin/main"`: pass; check-core-release consistent at 5.0.15.
- lint-spec-status: clean. lint-graph-pointers: 0 violations. lint-contract-item-alignment: 0 findings. lint-ci-parity: ok.
- Touched suites (session-handoff, core pack, dedup, agent-skill-engineering): 1003 passed in 154 s.
- All acceptance criteria are ticked; AC-0039 was confirmed after staging the projections, when `make build-self` left no change. Spec `Shipped`, plan `Done`.

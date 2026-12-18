# Plan: Session handoff

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/core/.apm/skills/explain-diff/` (a recent core skill with a script, evals and its registration set, commit 278cda7d7); `packs/core/.apm/skills/repository-grounding/scripts/file_safety.py` (a vendored, byte-identical blessed helper); `packs/core/tests/skills/explain-diff/` (subprocess-driven script tests); ADR-0054 (skill naming).

## Approach

Build the scripts test-first, then the skill text against the scripts' real flags, then register and project. The acceptance script is the only security-relevant surface; it treats the handoff file as untrusted data and the command line as trusted.

## Constraints

- Standard library only; Python 3.10+ syntax, as the other core scripts use.
- The confinement helper is a byte copy, never an edit.
- Version: the next patch above fetched `main` at the time of the bump; `tools/check-core-release.py` accepts only a patch or a major successor.
- No new ADR: a new core skill follows the `explain-diff` precedent.
- `SKILL.md` carries the standard output-rendering block, as every core skill does.
- `work-loop`, the seed and root `AGENTS.md`, and other skills are out of bounds.

## Construction tests

- `packs/core/tests/skills/session-handoff/test_wait_for.py` — AC-0013, AC-0014, AC-0015, AC-0016, AC-0017, AC-0018, AC-0041.
- `packs/core/tests/skills/session-handoff/test_log_digest.py` — AC-0019, AC-0020, AC-0021, AC-0042.
- `packs/core/tests/skills/session-handoff/test_accept_handoff.py` — AC-0022, AC-0023, AC-0024, AC-0027, AC-0028, AC-0029, AC-0030, AC-0031, AC-0032, AC-0033, AC-0034, AC-0043, AC-0044, AC-0045, AC-0046, AC-0048, AC-0051, AC-0052, AC-0053, AC-0054, AC-0055, AC-0056, AC-0057, AC-0058, AC-0060, AC-0061, AC-0063, AC-0064, AC-0065, AC-0066, AC-0067, AC-0068, AC-0069, AC-0070 and AC-0071, using a temporary Git repository built per test.
- `packs/core/tests/skills/session-handoff/test_handoff_schema.py` — AC-0035, and the drift check for AC-0036.
- `packs/core/tests/skills/session-handoff/test_skill_source.py` — AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007, AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0047, AC-0059, AC-0062.

## Durable-output map

| Spec row | Task |
| --- | --- |
| Maintainer procedure | T4 |
| Interface compatibility | T3 |
| User-facing promise | T5 |
| Release history | T5 |

## Design (LLD)

### Design decisions

- **Trust split in `accept_handoff.py`.** The handoff file is child-authored, so it is data: it carries no command field, unknown keys are refused, and only regex-validated gate names are ever echoed. Gate commands come only from `--gate` on the coordinator's own command line.
- **Checks report counts and indices, not names.** Artifact failures print the artifact's index in the list; path-set failures print missing and extra counts. That keeps child-authored text out of the coordinator's context.
- **Git hardening.** Every Git call uses an argument list, a timeout, an environment with every `GIT_*` variable removed plus `GIT_NO_REPLACE_OBJECTS=1` and `GIT_LFS_SKIP_SMUDGE=1`, `-c core.fsmonitor=false -c core.hooksPath=<null device> -c core.useReplaceRefs=false -c submodule.recurse=false`, and `--no-ext-diff --no-textconv --no-renames` on diffs. Commit IDs, `--target` included, are validated as 40 or 64 lowercase hex before reaching Git. Every Git call gets an empty stdin, so a child `include.path=/dev/stdin` reads nothing of the coordinator's. Calls on the isolated repository name it with `--git-dir`, so a user-level `safe.bareRepository=explicit` keeps working (AC-0064).
- **Every verdict comes from an isolated repository.** The child's repository can hold replace refs, `info/grafts`, sparse-checkout, `core.worktree` and filter config, any of which forges a check run inside it. The script therefore runs `git init --bare` in a fresh temporary directory and fetches `base`, `head` and `--target` by commit ID from the `--repo` path into `refs/handoff/<label>` with `--no-tags --no-write-fetch-head --no-recurse-submodules --update-shallow`. Only objects cross; Git verifies each against its ID. A fetch that exits 0 can still reject a ref, so the stored ref is read back, compared, and its object type must be `commit`; an annotated tag fails the fetch line. Fetches share one `--fetch-timeout` deadline (AC-0065), which bounds how long child config, such as an include that stalls `upload-pack`, can delay the copy; the 600-second default is a starting value, not a measurement, and a coordinator raises it for a slow copy. `fetch.fsckObjects` stays off: `index-pack` already verifies every object against its ID, checkout's own path checks block `.git` entries, and strict fsck would fail valid legacy histories. `upload-pack` runs in the child with the child's config; Git 2.45.1 and later disable its lazy fetch from a promisor remote and honour `uploadpack.packObjectsHook` only from system or user config, so the script refuses an older Git (AC-0063). The isolated repository takes the child's object format from `rev-parse --show-object-format`, so SHA-256 commit IDs fetch whatever the user's `init.defaultObjectFormat` says (AC-0069). `--update-shallow` makes a shallow child produce a shallow copy, which the script refuses. Ancestry, changed paths, tracked artifact bytes, freshness and the gate checkout all run there. The fetch line covers `base` and `head` only; a missing `--target` fails the freshness line instead. A shallow child is refused before any fetch by `rev-parse --is-shallow-repository` in `--repo`, so a commit hidden past its boundary never reads as missing. The same check on the isolated repository after fetching is defence in depth against a child that hides its shallow state; such a child may instead get a failing fetch line. A child's grafts can make the fetch fail outright; that reads as a failing fetch line, never a pass. `--target` is a commit ID the coordinator resolved itself, such as from `git ls-remote origin refs/heads/main`, because a ref name would be resolved by the child's refs.
- **`--repo` is used as given.** It must be the top directory of a working tree (it holds `.git`); Git discovery is not used, so `core.worktree` or a parent repository cannot move the root.
- **Gates run in a full checkout of `head` from the isolated repository.** `git worktree add --detach` in the isolated repository creates it under the same temporary directory, which a `finally` removes whole, so no worktree entry is ever left in the child. Removal first restores owner write permission on every directory, never following a link, because a gate can leave read-only directories (a Go module cache, for one); if anything still remains, a failing `cleanup:` line names the temporary path (AC-0070). Check lines are buffered and printed only at the end, so an interrupted run prints nothing but its refusal line (AC-0068). SIGINT and SIGTERM are turned into an exception whose handler first sets both to ignored, so a repeated signal cannot cut the gate's group kill or the removal short. While a gate starts, while its group is killed, while the working directory is created or removed, and while output is printed, a signal is held as pending instead of raised, then acted on once that step ends; so the gate never escapes its kill, the removal always finishes, and printed output is flushed whole. An interrupted gate's log is deleted, because no gate line would point at it; both run on the way out, and the refusal line reports a directory that could not be removed. Permission repair walks by descriptor: each child directory is chmodded relative to its parent's descriptor without following a link where the platform allows, and entered with `O_NOFOLLOW | O_DIRECTORY` relative to that descriptor, so no path component can lead outside the working directory, and a mode-000 directory is reopened before it is entered; `shutil.rmtree` uses its descriptor-based, link-safe path where the platform has one, and the script exits as AC-0068 states (AC-0061, AC-0071). The child's sparse-checkout, hooks, ignored files and config are absent. Each gate starts in its own session (`start_new_session=True`) and the script kills the process group with `SIGKILL` after the gate exits or times out, so no group member outlives the gate's line. The script waits with `waitid(WNOWAIT)` so the leader stays unreaped, and its group ID reserved, until the kill is sent. A descendant that calls `setsid()` or double-forks leaves the group and is not killed; no standard-library mechanism tracks it on macOS. On Windows only the direct process is killed. Gate logs are created with `mkstemp` in the system temporary directory, outside the removed directory, and kept on failure so the printed path stays valid.
- **Local filter refusal stays as defence in depth**, as the repository owner chose: before any fetch, `git config --local --includes --get-regexp '^filter\.'` and the same with `--worktree` run in `--repo`, and either listing a key refuses. The isolated repository never reads that config, so the refusal guards a future change rather than a live path. User-level config, Git LFS included, stays trusted; `GIT_LFS_SKIP_SMUDGE=1` stops LFS fetching or running a transfer program during the gate checkout.
- **Artifact hashing.** A path tracked at `head` (`cat-file --batch-check` reports a blob) is hashed by streaming `cat-file blob` from the isolated repository. Any other path is opened through the vendored helper's `_open_confined_regular_file(root, path, max_bytes=...)`, which rejects links, non-regular files, multiple links, escapes and an apparent size over the cap before reading, so a sparse file is refused without being read. Both paths stop reading at the AC-0057 caps; a tracked blob over the cap is refused from its `--batch-check` size without reading.
- **Resume asks before reading outside the repository (AC-0062).** A handoff note is attributed evidence written by an earlier session; a path it names outside the repository can hold credentials or personal files the work does not need, so the owner decides.
- **`wait_for.py` polls inside one process** at `--interval` (default 2 s), so the agent spends one tool call. Log reads seek to the last 1 MiB for the tail. Pattern matching scans from the last offset, searching each new segment of a line together with the previous 64 KiB of that line, so a match anywhere in a line of any length is found unless the matched text exceeds 64 KiB.
- **Output lines never contain a line break.** `clip` joins every Python line-break character (`\r`, form feed, U+2028 and the rest) with a space before cutting to 300 characters.
- **Submodule work trees are never read.** Git calls run with `submodule.recurse=false`, and no Git command runs in the child's working tree except the config read for AC-0051, so a submodule's own config never runs a filter (AC-0052).
- **Deep JSON** that exhausts the parser's recursion limit is refused with exit 2, like any other invalid handoff.
- **Path strings reject control characters**, in the script and in the schema, so the two agree whatever a validator's end-of-string semantics; schema patterns end in `(?![\s\S])` rather than `$` for the same reason.
- **`log_digest.py` streams** the input once, holding only the first match block and a tail ring buffer. Each line keeps its first 1,200 bytes for printing, and matching uses the same 64 KiB overlap as `wait_for.py`, so a match past the kept head still counts.

### Interfaces & contracts

Handoff file, `session-handoff/v1`:

```json
{
  "schema": "session-handoff/v1",
  "base": "<40 or 64 hex>",
  "head": "<40 or 64 hex>",
  "changed_paths": ["relative/posix/path"],
  "artifacts": [{"path": "relative/posix/path", "sha256": "<64 hex>"}],
  "gates": {"lint": {"exit_code": 0, "log": "relative/posix/path"}}
}
```

- Relative paths: no leading `/`, no backslash, no drive letter, no empty, `.` or `..` segment; at most 4096 characters.
- Limits: at most 5000 changed paths, 1000 artifacts, 100 gates. Gates are an object keyed by name, so names are unique by construction; names match `^[a-z0-9][a-z0-9._-]{0,63}$` through `propertyNames`. `log` is optional.
- Strings carry `maxLength`; `exit_code` is an integer from 0 to 255.
- `additionalProperties: false` at every level.

Command lines:

- `wait_for.py (--pid N | --file PATH | --log PATH --pattern REGEX) --timeout S [--interval S] [--tail N]`; exit 0 met, 1 timed out, 2 refused.
- `log_digest.py PATH|- [--pattern REGEX] [--tail N] [--max-lines N]`; the default pattern is `error|fail|traceback|exception`, case-insensitive.
- `--repo` is the top directory of the child's working tree, used as given for untracked artifacts and as the fetch source. `--gate-timeout` defaults to 1800 seconds.
- `accept_handoff.py HANDOFF --repo DIR [--target COMMIT] [--gate NAME=COMMAND]... [--gate-timeout S] [--fetch-timeout S]`; exit 0 all pass, 1 a check failed, 2 refused; the `--gate` limit is AC-0043's and the `--fetch-timeout` limits are AC-0065's and AC-0067's.
- Refusals print one line to stderr; `argparse`'s usage output is replaced by that one line.

### Behavior & rules

Acceptance output, one line per check, at most 20 lines:

```
schema: PASS
fetch: PASS
ancestry: PASS
changed-paths: FAIL (2 missing, 1 extra)
artifacts: FAIL (#3 digest mismatch, #7 unreadable; 10/12 pass)
freshness: not checked
gate lint: PASS (exit 0; claimed 0)
gates claimed, not re-run: 2
RESULT: FAIL
```

The fixed lines are 7 (schema, fetch, ancestry, changed-paths, artifacts, freshness, claimed) plus `RESULT`, at most 10 gate lines, and a `cleanup:` line only when removal fails, so the worst case is 19 lines. A failing fetch line replaces the four commit checks and every gate line. When more artifact indices fail than fit, the line lists the first 5 and a count. A gate's captured output goes to a temporary file whose path is printed on that gate's own line on failure, so a failing gate still takes one line.

### Failure, edge cases & resilience

- A Git failure on a check fails that check, not the run. Failure to create the isolated repository refuses with exit 2; the other refusals are AC-0045's and AC-0054's.
- `--gate` with no `=`, an empty command, or an invalid name refuses with exit 2 before any check runs.

## Tasks

### T1: Blocking wait and log digest pass their tests

**Depends on:** none

**Touches:** packs/core/.apm/skills/session-handoff/scripts/wait_for.py, packs/core/.apm/skills/session-handoff/scripts/log_digest.py, packs/core/tests/skills/session-handoff/test_wait_for.py, packs/core/tests/skills/session-handoff/test_log_digest.py

**Tests:**
- AC-0013, AC-0014, AC-0015, AC-0016, AC-0017, AC-0018 and AC-0041 via subprocess against `tmp_path` files and a short-lived `sleep` child process; the Windows refusal is checked by monkeypatching the platform probe through an in-process call of `main()`.
- AC-0019, AC-0020, AC-0021 and AC-0042 with a generated 10 MiB single-line file, a mixed log, a no-match log, and `--max-lines 10 --tail 20`.

**Done when:** both test files pass under `python3 -m pytest packs/core/tests/skills/session-handoff -q`.

### T2: Handoff acceptance passes its tests

**Depends on:** none

**Touches:** packs/core/.apm/skills/session-handoff/scripts/accept_handoff.py, packs/core/.apm/skills/session-handoff/scripts/file_safety.py, packs/core/tests/skills/session-handoff/test_accept_handoff.py

**Tests:**
- AC-0022, AC-0023, AC-0024, AC-0027, AC-0028, AC-0029, AC-0030, AC-0031, AC-0032, AC-0033, AC-0034, AC-0043, AC-0044, AC-0045, AC-0046, AC-0048, AC-0051 and AC-0058 against a per-test Git repository with two commits; AC-0022's and AC-0023's "no Git command, no gate" is observed with a `--gate` whose command would create a marker file, and a `PATH` shim that records `git` calls; AC-0058 uses the same shim.
- AC-0033 by seeding the four free-text fields with canaries and asserting none in stdout or stderr.
- AC-0046 with distinct `base`, `head` and artifact digests, asserting none appears in stdout or stderr.
- AC-0052 with a submodule whose own config sets a `clean` filter that writes a marker, and a touched file inside it.
- AC-0051 with `.gitattributes` assigning `filter=x` to tracked files and `filter.x.smudge` and `filter.x.clean` commands that write marker files, set by `git config --local` and again through an `include.path` file; with and without `--gate`; asserting exit 2 and no marker.
- AC-0048 and AC-0061 with a gate that records its current directory in a file outside the tree and an ignored file present only in the working tree; AC-0048's sparse clause with `git sparse-checkout set` in the child removing a file the gate lists.
- AC-0053 in the child repository: `git replace --graft` and an `info/grafts` line that make an unrelated commit `head`'s parent (the child's own `merge-base` agrees, which the test asserts first); and `git replace` of `head` by a forged commit, with the handoff claiming the forged commit's paths and artifact digest, which must fail.
- AC-0060 with `git replace` of `head` by a commit with different file content, read back by a gate.
- AC-0054 with a `--depth 1` clone as `--repo`, once with `base` equal to `head` and once with `base` hidden past the boundary; AC-0055 with a `head` the child does not hold.
- AC-0024's working-tree clause with `core.worktree` pointed at another directory that alone holds the artifact, and a tracked artifact edited after its commit.
- AC-0056 with a gate that starts a sleeping grandchild and records its process ID, once exiting at once and once timing out; the test polls up to 10 seconds for the process to be gone.
- AC-0055's commit-type clause with an annotated tag ID as `head`; AC-0063 with a `PATH` shim that reports Git 2.45.0 and logs every other call, asserting the log stays empty; AC-0065 and AC-0066 with a child whose `include.path=/dev/stdin` stalls `upload-pack`, under `--fetch-timeout 4` with `--target`, so three per-fetch timeouts would overrun the bound; AC-0067 with out-of-range values under the `git` spy; AC-0064 with a `HOME` whose `.gitconfig` sets `safe.bareRepository = explicit`.
- AC-0057 in process: `check_artifacts` is called with `_hash_stream` wrapped to record calls, over a 300 MiB sparse untracked file and a committed 257 MiB zero file, asserting no call; and by subprocess with five 220 MiB sparse files, where the fifth crosses the 1 GiB total.
- AC-0061 with a gate that leaves a read-only directory, under a private `TMPDIR`; AC-0068, AC-0071 and AC-0061's signal clause by sending SIGTERM and SIGINT once the gate has written its process ID, by SIGTERM and SIGINT during a fetch stalled on the child's config, by repeating SIGTERM every 20 ms during a gate, and by one SIGTERM sent after a passing gate that left 40,000 files has exited, so it lands in the end-of-run removal; read-only, mode-000 inner and mode-000 outer directories for AC-0061; AC-0070 in process by calling `main()` with `shutil.rmtree` in the module replaced by a no-op, asserting the `cleanup:` line, its path, and exit 1; AC-0069 with a SHA-256 repository and with a `HOME` whose `.gitconfig` sets `defaultObjectFormat = sha256`; AC-0055 for both `base` and `head`.

**Done when:** `test_accept_handoff.py` passes.

### T3: Schema and script agree

**Depends on:** T2

**Touches:** contracts/jsonschema/session-handoff.v1.schema.json, packs/core/.apm/skills/session-handoff/scripts/accept_handoff.py, packs/core/tests/skills/session-handoff/test_handoff_schema.py

**Tests:**
- AC-0035 over a fixture set with one valid case and one invalid case per rule in Interfaces & contracts, validated by `jsonschema` (already in `tools/requirements.txt`).
- AC-0036 by byte comparison.

**Done when:** `test_handoff_schema.py` passes.

### T4: Skill text and evals pass the source checks

**Depends on:** T1, T2

**Touches:** packs/core/.apm/skills/session-handoff/SKILL.md, packs/core/.apm/skills/session-handoff/references/coordination.md, packs/core/.apm/skills/session-handoff/assets/handoff.md, packs/core/.apm/skills/session-handoff/evals/*, packs/core/tests/skills/session-handoff/test_skill_source.py

**Tests:**
- AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007, AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0047, AC-0059 and AC-0062 in `test_skill_source.py`.
- The deep skill lint run by `make precheck`.

**Done when:** `test_skill_source.py` passes and the skill lint reports no finding for `session-handoff`.

### T5: Registration, projection and release pass the gates

**Depends on:** T3, T4

**Touches:** packs/core/pack.toml, packs/core/.claude-plugin/plugin.json, packs/core/README.md, packs/core/JOURNEY.md, web/src/content/journeys/core.md, Makefile, tools/lint-ci-parity.py, docs/product/changelog.d/*, packs/agent-skill-engineering/tests/fixtures/skill-census.json, projections written by `make build-self`

**Tests:**
- AC-0037 and AC-0038 by the repository's version and changelog checks.
- AC-0039 by `make build-self` then `git status --porcelain`; AC-0040 by `make precheck`.

**Done when:** `make lint-ruff lint-mypy` and `make precheck` pass and `make build-self` leaves no diff.

## Rollout

- **Delivery:** ships with the next core patch; additive, removable by deleting the skill.

## Risks

- A new listing line competes for activation with existing skills; the evals file measures it, and the activation study found session names fire at pause and resume moments.

## Changelog

- Drafted.

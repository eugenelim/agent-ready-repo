# Plan: Bounded agent context tools

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** confined reads go through `repository-grounding/scripts/file_safety.py` (`read_confined_regular_file` refuses links, hard links, special files and files over `max_bytes`; the module is mirrored byte-for-byte, so it is used, never edited); `explore-grounding.py` owns `MAX_READ_BYTES`; `read-locator.py` decodes and confines a locator, strips a `:N`/`#LN` suffix, and writes raw bytes after `source:`, and `repository-exploration/scripts/read-locator.py` wraps its `main(max_bytes=…)`; hardened Git precedent is `work-loop/scripts/_supervisor_git.py` (system and global config off, lazy fetch off, code-running keys refused) and `lint-graph-pointers.py` `_git` (private index copy); the supervisor runs gates in `_supervisor_execution.execute` and `_observe`, stores records with `ws.attempts._put` (owner-only files via `_confined_mutation`), prints through `_emit` in `work-supervisor.py`, and hashes every `work-loop/scripts/` file into its pins. Named uncertainty: none.

> **Plan contract:** this is the implementation strategy. After approval, a
> change needs an amendment only when it touches the spec's protected sections.
> Execution observations go in `notes/verification-ledger.md`.

## Approach

Session-route delivery in three ordered slices, one PR. Slice 1 builds a shared output module, the reader and search, and routes `read-locator.py` through them. Slice 2 builds the read-only Git view in the same skill, so it shares that module and stays outside the supervisor's pinned scripts, and names it where reviewers fetch a diff. Slice 3 extends the existing gate runner: the closed record is untouched, retained output is written only after the outcome is fixed, and the display is derived from both. The last task writes guidance, evals, release and projections, then replays tasks for the ledger.

## Constraints

- `packs/AGENTS.md`: `.apm/` is the source; no test under `.apm/`; bump `pack.toml` and `plugin.json` together; load skill modules in tests by pack- and skill-qualified name; shipped text cites no internal records; a non-cosmetic pack update also updates the eval harness; every `.apm/` script that prints reconfigures stdout and stderr to UTF-8 first.
- Root `AGENTS.md`: `make lint-ruff lint-mypy` and `make precheck` are the local gate; projections come from `make build-self`.
- Standard library only; Python 3.11+; Git 2.32+, and 2.44+ for `git-context.py` in a partial clone (`GIT_NO_LAZY_FETCH`).
- Run pytest once per test directory.

## Construction tests

**Integration tests:** supervisor cases run with `WORK_SUPERVISOR_INTEGRATION=1`; a result where every new case is skipped is not a pass.
**Manual verification:** run the scripts from `.claude/skills/` and `.agents/skills/` on this repository and read one answer of each.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Interface reference | T6 | pin tests | files agree with scripts |
| Current architecture | T6 | read of the three docs | docs name the new files |
| Release history | T7 | release checker, fragment | fragment names the version |

## Design (LLD)

### Interfaces & contracts
Traces to: AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007, AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0013, AC-0014, AC-0015, AC-0016, AC-0017, AC-0018, AC-0019, AC-0020, AC-0021, AC-0022, AC-0023, AC-0024, AC-0025, AC-0026, AC-0027, AC-0028, AC-0029, AC-0030, AC-0031, AC-0032.
Owned by: T1, T2, T3, T4, T5

**Shared output module** (`repository-grounding/scripts/_bounded_output.py`). An `Answer` holds a budget, a list of lines, and the fixed lines (header, `next`, status). `add(block)` accepts a whole block only when the encoded bytes of the lines so far, the block and the longest possible fixed lines still fit the budget. The fixed lines are measured exactly from the arguments the `next` would carry. For `inspect-repo.py` and `git-context.py` the worst case is the `@ compare` header (about 190 bytes), `# next: ` plus at most 1024 bytes of caller arguments plus about 120 bytes of generated ones (`--skip`, `--expect`, `--max-bytes`, full ids), and a status line under 200 bytes: under 1600 bytes, inside the 2048 floor. For `read-locator.py` the worst case is `received:` (2048 base64 characters decode to at most 1536 bytes, at most 6 ASCII bytes each once JSON-escaped: about 9.3 KB), `source:` (same bound), `root:` and `source:` (resolved paths of at most 4096 bytes, at most 6 bytes each once escaped: about 24.6 KB each), `next` (about 3.3 KB) and the status line: about 62 KB, inside the 65536 floor. `render_source_line(n, text, kind)` applies the escape rule. `quote_next(argv)` uses `shlex.quote`. `finish()` writes the status fields `shown`, `total` (when known), `reason`, `bytes=<used>/<budget>` and returns the exit code. Git helpers live here too: `git_env()` (copy of `os.environ` without `GIT_*`, plus `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=<devnull>`, `GIT_NO_LAZY_FETCH=1`, `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0`), `git_flags()` (`--no-pager --no-replace-objects --literal-pathspecs -c core.fsmonitor=false -c core.hooksPath=<null device> -c diff.submodule=short -c status.submoduleSummary=false -c core.attributesFile=<devnull> -c core.untrackedCache=false -c core.splitIndex=false -c color.ui=never`, plus `-c core.excludesFile=…`, `-c core.autocrlf=…`, `-c core.eol=…` and one `-c safe.directory=…` per value, carrying the effective `core.*` values read once with `git config --no-includes --get` in the root under the ordinary environment (so a repository's own value wins), and the user's `safe.directory` values from `--system` and `--global` with `--get-all`; an unset `core.excludesFile` carries Git's default `$XDG_CONFIG_HOME/git/ignore` or `~/.config/git/ignore`), `diff_flags()` (`--no-ext-diff --no-textconv --no-color --ignore-submodules=dirty`, on every diff call, so no child `git status` runs inside a submodule), `git_version_ok()` (parses `git version`, floor 2.32; `git-context.py` also refuses below 2.44 when local config sets `extensions.partialClone` or any `remote.*.promisor`), `run_git()` (60-second timeout giving `git-timeout`; a non-zero exit gives `git-failed`; a missing `git` program, or `rev-parse --is-inside-work-tree` exiting non-zero with Git's `not a git repository` message, is the only route to `basis=walk`; `LC_ALL=C` keeps that message untranslated; `rev-parse` answering `false` (a bare repository, or a root inside `.git`) also walks; every other probe failure is `git-failed` or `git-timeout`), and `config_refusal(root)` for `git-context.py` only, which lists `git config --list -z --no-includes` under the isolated environment and returns `git-config` for any `filter.*.clean|smudge|process`, `diff.*.command|textconv`, `include.path` or `includeIf.*` key, and, on live views, `git-filter` when any `.gitattributes` from `ls-files -z --cached --others --exclude-standard` or `info/attributes` has a `filter=` attribute. `inspect-repo.py` runs only `ls-files`, which runs no filter, so it applies the isolation and version floor but not the config refusal.

**`inspect-repo.py`**:
- `read RANGE... [--root R] [--max-bytes B]`: a trailing `:N-M`, `:N-` or `:N` is a range; a path whose own name ends that way is written `PATH:1-`. Each file is read once with `read_confined_regular_file(root, path, max_bytes=MAX_READ_BYTES)` and decoded strictly as UTF-8. Header `@ PATH N-M/TOTAL[ crlf=C]`. `next` is `read` plus the first unshown range and the remaining ranges.
- `search PATTERN [SCOPE...] [--regex] [-i] [--path GLOB]... [--context N] [--view V] [--skip K] [--max-files F]`: candidates from `git ls-files -z --cached --others --exclude-standard -- <scopes>` with `git_env`/`git_flags`, names decoded strictly; an undecodable or control-character name counts as the skip `unsafe-name`. Scope paths are checked first: missing or refused is `unavailable`. The scan finishes to count the total; `--skip` skips whole groups (matches view), paths or rows.
- `list [SCOPE...] [--path GLOB]... [--skip K]`.
- Before its first Git call, `inspect-repo.py` reads the repository's config files from copies like `git-context.py`; a config that includes another file (which could block every Git call) selects `basis=walk`.

**`read-locator.py`**: `main` keeps every existing check and line. After a read, it derives the located line from the decoded locator text with the same suffix rules `_strip_line_suffix` uses, and renders through `_bounded_output` with `--max-output-bytes` (spec grammar range and default). `--lines N-M` overrides the window. `next` repeats `--root`, each `--approved-root` and `--locator-b64` with `--lines`. `LocatorResult` is unchanged. The wrapper in `repository-exploration` forwards the new options unchanged.

**`git-context.py`** (`repository-grounding/scripts/`):
- One selector: `--staged`, `--unstaged`, `--worktree REV` (default `HEAD`), `--range A..B|A...B`. A revision must not start with `-` or hold whitespace or control characters, and resolves with `rev-parse --verify --quiet --end-of-options REV^{commit}`; `A...B` resolves `merge-base` of the two ids.
- `config_refusal` runs first, before any Git call in the root: Git follows `include.path` on every command that reads config (even `git config --no-includes`), so the script finds the Git directory by walking up for `.git`, copies each regular config file (`config`, `config.worktree`, the common directory's `config`) through the confined reader, and lists the copy with `git config --file <copy> --list -z --no-includes` from a temporary directory. `git_version_ok` follows. Live selectors copy the index (path from `rev-parse --git-path index`, read confined with a 256 MiB cap, else `index-too-large`) into a temp directory and set `GIT_INDEX_FILE`.
- Path arguments follow `--`, and the `inspect-repo` path rule (AC-0006) refuses bad ones before any Git call.
- Rows come from one `git diff --raw --numstat -z -M --no-abbrev` call. Untracked files (live views) come from `ls-files -z --others --exclude-standard` and are read confined: text gives `?` with its line count; binary gives `bin`; a refusal gives `unavailable <reason>`.
- Fingerprint: SHA-256 over `git diff --binary --full-index -U0` output for the comparison plus each untracked path with its content digest, or, for a file the reader refuses, its `lstat` type, mode, size and modification time; first 16 hex digits. It is computed before and after the rows or hunks; a difference ends `stale reason=changed-during-call`.
- `overview`: rows `<status> +A -D <path>`, renames `R<score> +A -D <old> -> <new>`, binary counts `bin`, sorted by path; the status line carries `files=N insertions=A deletions=D`, so no extra fixed line needs reserving.
- `patch [PATH...] [--context N] [--from FILE:HUNK]`: per file `@ <path> <status>`, then each `@@` hunk verbatim from one `git diff -U<N>` call per file; an untracked file is rendered as `@@ -0,0 +1,<n> @@` with `+` lines. `--from` names the file (by its position in the sorted rows) and the hunk to resume at, so a page runs Git only for the files it reaches; a file without hunks is one unit. An overview row, hunk or line too large for an empty page is named `oversize`, and `next` raises the budget (`raised_budget` in the shared module) or moves past it. A hunk line holding an escaped character is prefixed `~`.
- `show REV PATH[:N-M]`: `cat-file -s` caps size at 2 MB, then `cat-file blob <id>:<path>`; rendered like `read`.

**Gate display** (`work-loop/scripts/_supervisor_execution.py`, `_supervisor_loop.py`, `work-supervisor.py`):
- `_observe` gains an optional `detail` dict it fills with `seconds`, `overflow`, `read_error` and the captured bytes. Its return value and pass rule are unchanged.
- `execute` keeps each command's detail in memory. After the completed record is written, it calls `retain(ws, record, details, flags)` inside `try/except Exception`; flags are `cleanup_ok`, `gate_budget_exhausted` and `lock_deadline_passed`, computed from values `execute` already has. Before retention and display, `execute` masks each whole stream (AC-0026) under its own environment, the one the gates inherited, inside `try/except`; a masking failure gives that execution no excerpts (`excerpt: unavailable` with the reason) and no retention; otherwise the display and `retain` both take that masked text, so excerpts exist and are masked whether retention succeeds, fails or is limited to zero. `retain` computes each stream's digest check from the raw bytes, splits the execution's budget evenly across its non-empty streams, keeps each stream's tail from its first line boundary (or with a `[cut]` marker when the window has none), and shrinks the tails until the execution's encoded JSON is at most 512 KiB. It reads the current `gate-output.json` (confined, 2 MiB cap); an unreadable or over-cap file is dropped. It keeps the two newest other executions, adds this one, and writes with `confined_atomic_replace`; three entries of 512 KiB stay under the cap. Retention runs after the outcome is fixed and after the record is on disk, so it cannot move any deadline the outcome reads.
- `present` masks, retains, then calls `build_display(record, declared, details, masked, flags, ...)`, which is pure and tested without a supervisor run. Command status: `timed-out` if timed out; `output-overflow` if overflow; `stream-error` if a read error or a reader outlived the process; `launch-failed` if no exit code; `signalled` if exit < 0; `failed` if exit ≠ 0; otherwise `passed`; declared commands absent from the record are `not-run`. Excerpts are cut from the masked text; `gate-output` masks again under its own environment as defence in depth.
- `execute_gates` returns `{"execution": record, "display": display}`; any exception while building it yields `{"available": false, "reason": "<class name>"}`.
- `gate-output` is read-only and judged as trusted on a host whose writes can race, like `park` and `gates`. It validates the identifier, resolves the run store, reads the started and completed records and `gate-output.json` confined with fixed caps, and answers one JSON object trimmed to `--max-bytes` (default 12000). It takes `--json` after the verb like every verb. Liveness uses the same supervisor pid and start-time check as `recover`.
- `migrate-supervisor.py` `_tree` skips `gate-output.json` at the root it fingerprints and `run-*/gate-output.json` below it, so both the run-store call and the store-base call skip it.

### Failure, edge cases & resilience
Traces to: AC-0004, AC-0005, AC-0010, AC-0019, AC-0028, AC-0031.
Owned by: T1, T3, T4, T5

A unit larger than the budget is named, never cut. A search over a tree that changes mid-scan reports what it read. A retention or display failure leaves the record, printed execution and admission unchanged. An interrupted execution has no retained output, because retention follows the completed record.

## Tasks

### T1: Output module and `inspect-repo.py`

**Depends on:** none

**Tests:** TDD in new `packs/core/tests/skills/repository-grounding/test_inspect_repo.py` over temporary repositories: AC-0022 for `ls-files` (local fsmonitor and hook markers never written, index bytes unchanged, a faked `git version 2.30` giving `git-version`, a global `core.excludesFile` and `safe.directory` honoured, a local `core.excludesFile` winning over the global one, a faked hanging `git` giving `git-timeout`, a faked `rev-parse` failure giving `git-failed`, and a root inside `.git` walking); multi-range shared budget and the `next` round trip (AC-0001, AC-0003); oversize line at a small budget and above 200000 bytes (AC-0004); each unavailable reason and each refused path form (AC-0005, AC-0006); literal, regex and `-i` (AC-0007); scope, globs, untracked, ignored and no-Git `basis=walk` (AC-0008); context merging and views (AC-0009); skips, `--max-files`, missing scope, clean empty (AC-0010); search paging round trip with total (AC-0011); list paging (AC-0012); exit codes and argument caps (AC-0013); budget bound for 2048, 2049, 4000, 12000 and 200000 on read, search and list (AC-0002); escape rule for CR, VT, U+2028 and a trailing CRLF; a file named with shell metacharacters round-trips through `shlex.split` of its `next`.

**Touches:** `packs/core/.apm/skills/repository-grounding/scripts/_bounded_output.py`, `inspect-repo.py`, the test file

**Done when:** the tests pass and ruff and mypy are clean on both scripts.

### T2: `read-locator.py` through the bounded renderer

**Depends on:** T1

**Tests:** update the two main-output cases in `test_read_locator.py` and the exploration reader suite; add a located-line window, a `--lines` continuation reaching the end, a budget bound including the `received:` line, a binary file and an `--approved-root` file paged with `next` (AC-0014, AC-0002). All refusal cases keep their output.

**Touches:** `packs/core/.apm/skills/repository-grounding/scripts/read-locator.py`, `packs/core/.apm/skills/repository-exploration/scripts/read-locator.py`, `packs/core/tests/skills/repository-grounding/test_read_locator.py`, `packs/core/tests/skills/repository-exploration/test_exploration_reader.py`

**Done when:** both suites pass.

### T3: `git-context.py`

**Depends on:** T1

**Tests:** TDD in new `packs/core/tests/skills/repository-grounding/test_git_context.py` over temporary Git repositories: each selector's rows (AC-0015); untracked rows and hunks (AC-0016); identity with named revisions (AC-0017); fingerprint changes on an edit, a mode change and a new untracked file, stable otherwise (AC-0018); `next` binding, `--expect` stale, and a range never stale (AC-0019); hunk paging round trip and an oversized hunk (AC-0020, AC-0003, AC-0004); `show` at a revision, missing path and revision (AC-0021); AC-0022 with a local hook, fsmonitor, external diff, textconv and filter driver each writing a marker file, a `.gitattributes` naming the filter, an option-shaped path such as `--output=x` creating no file, `color.ui=always` producing no escape bytes, a global config file set through `HOME` and `XDG_CONFIG_HOME` whose filter is not read while its `core.excludesFile` is, a partial clone whose missing blob is not fetched, a faked `git version 2.40` refusing only the partial clone, a dirty submodule whose own config defines a filter that writes a marker, a local `include.path` pointing at a FIFO not blocking; AC-0023 for each refusal reason; untracked link, binary and oversize rows and fingerprint changes; a control-character path printed as `json:` and a hunk line holding a lone carriage return escaped; and index bytes, `count-objects -v` and `for-each-ref` equal before and after; budget bound (AC-0002).

**Touches:** `packs/core/.apm/skills/repository-grounding/scripts/git-context.py`, the test file

**Done when:** the tests pass.

### T4: Gate display and retained output

**Depends on:** none

**Tests:** TDD in `test_supervisor_execution.py` (integration-gated): declarations that pass with 5000 output lines, fail on stderr, time out, overflow 1 MiB, exit by signal, and print an environment secret, a PEM block straddling the retention window start, and a `token=` line cut by the excerpt limit (AC-0024, AC-0025, AC-0026); each reason, including a patched lock deadline and cleanup failure (AC-0027); the same declaration with limits patched to 0 and to large values, with retention raising, and with display building raising, gives equal records, printed executions and `--report` admissions (AC-0028); file mode 0600, three-execution window, the 512 KiB encoded bound with escape-heavy output, a window with no line feed, and recovery from a corrupt and an oversize current file (AC-0029); excerpts present and masked with retention raising and with limits at zero (AC-0025). Update `test_supervisor_execute_gates_report.py` key-set assertions to include `display`.

**Touches:** `packs/core/.apm/skills/work-loop/scripts/_supervisor_execution.py`, `_supervisor_loop.py`, `work-supervisor.py`, `packs/core/tests/skills/work-loop/test_supervisor_execution.py`, `test_supervisor_execute_gates_report.py`

**Done when:** the new cases pass, not skipped, with `WORK_SUPERVISOR_INTEGRATION=1`, and the touched suites stay green.

### T5: `gate-output` and migration

**Depends on:** T4

**Tests:** in `test_supervisor_execution.py`: slices by command, stream, lines and tail, paging, budget, digest match and whole-stream flag (AC-0030); running, interrupted, not-retained, malformed identifier, unknown command and stream (AC-0031); a `--lines` slice starting inside a masked PEM block shows no key line. In the migration suite: a store with `gate-output.json` migrates at both fingerprint roots (AC-0032). Update `test_supervisor_untrusted_unsafe_host.py` so its verb walk gives `gate-output` its required `--execution`, and any verb-list pins.

**Touches:** `packs/core/.apm/skills/work-loop/scripts/work-supervisor.py`, `_supervisor_execution.py`, `migrate-supervisor.py`, `packs/core/tests/skills/work-loop/test_supervisor_execution.py`, `test_supervisor_untrusted_unsafe_host.py`, the migration test file

**Done when:** the new cases pass, not skipped, and the touched suites stay green.

### T6: Guidance, evals and architecture

**Depends on:** T2, T3, T5

**Tests:** goal-based pins in new `packs/core/tests/skills/repository-grounding/test_bounded_context_guidance.py` for each file AC-0033 names; one eval case each in `repository-grounding/evals/evals.json` and `work-loop/evals/evals.json`.

**Touches:** `repository-grounding/SKILL.md`, `repository-exploration/SKILL.md`, `work-loop/references/session-loop.md`, `supervisor-mode.md`, `supervisor.md`, `state-schema.md`, `packs/core/.apm/agents/adversarial-reviewer.md`, `quality-engineer.md`, `security-reviewer.md`, both `evals/evals.json`, `docs/architecture/repository-grounding.md`, `code-intelligence.md`, `work-loop-execution-supervisor.md`, the pin test

**Done when:** the pins pass and every suite that reads a touched file stays green.

### T7: Release, projections, install check and replay

**Depends on:** T6

**Tests:** goal-based: `tools/check-core-release.py --base origin/main` and the fragment (AC-0035); subprocess runs of each installed copy against its source (AC-0034); the replay script's tables in the ledger, run through the installed copies (AC-0036).

**Touches:** `packs/core/pack.toml`, `packs/core/.claude-plugin/plugin.json`, `docs/product/changelog.d/`, projections written by self-host, the ledger

**Done when:** self-host leaves no drift and `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Rollout

One `core` patch release, reversible by revert. Editing `work-loop/scripts/` changes the supervisor's pinned digests, so a supervised run in flight across the upgrade migrates with `migrate-supervisor.py` as for any `core` release. Before push, fetch `origin/main` and re-point the version if main shipped a newer `core`.

## Risks

- A caller parses `read-locator.py`'s raw body: mitigated by unchanged header lines, exit codes and refusals, and a numbered body that keeps exact text.
- Masking misses a secret shape: retained output stays owner-only inside the Git directory, and masking is defence in depth, not a guarantee.

## Changelog
- 2027-01-01: owner eugenelim's request authorized delivery of all three slices; spec-stage shaping, adversarial and security reviews closed after five rounds (ledger).

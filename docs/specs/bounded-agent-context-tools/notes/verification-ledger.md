# Verification ledger: Bounded agent context tools

Session-route delivery. Observations only; the spec and plan are the contract.

## Spec-stage review

Reviewers: `shaping-reviewer`, `adversarial-reviewer` (spec mode) and `security-reviewer` (spec stage), each in a fresh context, over the working copy of `spec.md` and `plan.md`.

- Review round 1 (subject: first draft): 52 supported (7 security, 20 shaping, 25 adversarial; overlaps counted per report).
  - Git configured programs (security 1, adversarial 6, shaping H2): filter drivers, config includes, system and global config and lazy fetch were uncovered. Fixed: AC-0022 names all of them; the plan isolates config, sets `GIT_NO_LAZY_FETCH` and refuses repository config that defines a filter, textconv, diff command or include; T3 plants markers for each.
  - Option-shaped paths (security 2): fixed in AC-0006 and AC-0022 (paths after `--`, leading `-` refused).
  - Unquoted `next` (security 3): fixed in the grammar (shell-quoted) and T1's metacharacter round trip.
  - Forged control lines (security 4, adversarial 14): fixed in the grammar: line-feed split, escape rule with `~`/`=` markers, script-only `@ `/`# ` lines, control-character names skipped as `unsafe-name`; Agent Rule marks all printed text as untrusted data.
  - Secrets in retained output (security 5, shaping M6, adversarial 15): fixed in AC-0025 (masking when shown) and AC-0028 (owner-only, atomic, window of three); the unmasked-at-rest choice is an Assumption with its alternative.
  - `inspect-repo.py` Git hardening (security 6): fixed; AC-0022 covers both scripts.
  - Gate identifier validation (security 7): fixed in AC-0030.
  - Budget versus paging and oversize units (shaping H1, M9, adversarial 3, 4): fixed: budget floor 2048, exact fixed-line measurement, argument caps in AC-0013, oversize end state in AC-0004, round trip limited in AC-0003.
  - Exit codes in prose (shaping M1): fixed in AC-0013; line format limited to `read`, `search`, `show` and the locator body.
  - `read-locator.py` budget and paging (shaping M2, adversarial 2, 20, 21, 22): fixed in AC-0014: `--lines` continuation after every locator check, `--max-output-bytes` as a separate name, exit codes kept and exempt from the mapping, located line derived in `main` with `LocatorResult` unchanged.
  - Excerpt holes and hidden warnings (shaping M3, M10): fixed in AC-0024.
  - Lock-deadline reason (shaping M4, adversarial 8): fixed in AC-0026.
  - Running versus interrupted (shaping M5, adversarial 10, 23): fixed in AC-0030; command status renamed `stream-error`.
  - `git-context.py` paging binding (shaping M7, adversarial 13): fixed in AC-0019.
  - Untracked files (shaping M8, adversarial 5): fixed in AC-0016 and AC-0018.
  - Split and unclear criteria (shaping L1, L2, L3, L6): fixed: search split into AC-0007 to AC-0010 with the stated limits; AC-0033 names the files; `past-end` in AC-0005 and `basis=walk` in AC-0008.
  - Ledger as a durable output (shaping L4): row removed.
  - Agent Rules repeating criteria (shaping L5, adversarial 24, 25): duplicates cut; projection byte identity left to the self-host check.
  - Fingerprint race (shaping L7): fixed in AC-0019 (`changed-during-call`).
  - Replay through installed copies (shaping L8): fixed in AC-0035.
  - Migration and store bounds (adversarial 1): fixed in AC-0028 (one fixed file, three executions, 64 KiB tails) and AC-0031 (migration skips it).
  - Suites the change breaks (adversarial 7): T4 and T5 name them; `gate-output` is judged as trusted on a racing host, like `park` and `gates`.
  - Display failure blocking admission (adversarial 9) and retention timing (adversarial 12): fixed in AC-0027 and the plan (retention after the completed record).
  - Retained output verification (adversarial 11): fixed in AC-0028 and AC-0029 (raw tail, record digest, whole-stream flag).
  - Stale read-locator docs (adversarial 16): `repository-exploration/SKILL.md` and `docs/architecture/code-intelligence.md` added to Durable Outputs and AC-0032.
  - Reviewers fetch their own diff (adversarial 17): the three reviewer agents are in scope (AC-0032).
  - Supervisor pin coupling (adversarial 18): `git-context.py` moved to `repository-grounding`; Rollout states the migration effect of the `work-loop/scripts/` edits.
  - Missing scope path as `no-match` (adversarial 19): fixed in AC-0010.
- Review round 2 (subject: round-1 repairs): 29 supported (4 security, 12 shaping, 13 adversarial). Criteria after AC-0022 were renumbered by one when AC-0023 was added.
  - Fixed-line budget (shaping N1, adversarial 1): caps now cover every echoed argument: 1024 bytes of caller arguments for `inspect-repo.py` and `git-context.py` (AC-0013), and locator, root and budget limits for `read-locator.py` (AC-0014), whose budget floor is 32768; the plan shows the worst-case sums.
  - Exit-code scope (shaping N2, adversarial 8): AC-0013 names its two scripts.
  - Global ignore and line-ending settings, LFS (shaping N3): the user's `core.excludesFile`, `core.autocrlf` and `core.eol` are carried (AC-0016, AC-0022); an attributes filter gives `git-filter` (AC-0023).
  - Git version (security 2, shaping N4): floor 2.44, else `git-version` (AC-0022).
  - `inspect-repo.py` config handling (shaping N5, adversarial 3): it runs only `ls-files`, gets the isolation and version floor, and T1 plants markers; the config refusal is `git-context.py` only (AC-0023).
  - Not-retained output (shaping N6, adversarial 5): `not-retained` in AC-0031; the display offers the call only when output was retained (AC-0025).
  - Masking list and order (shaping N7, security 1, adversarial 9): AC-0026 lists every shape and requires masking over the whole stream under the gates' environment before any cut; retained output is now stored masked, which removes the unmasked-at-rest assumption.
  - Oversize end state (shaping N8): AC-0004 names each oversize unit once on an `incomplete` page.
  - Budget range and digest check (shaping N9, N10, adversarial 10): out-of-range budget is a usage error; the digest check is `match`, `mismatch` or `not-checkable`, computed from raw bytes before masking (AC-0029).
  - Unfalsifiable criteria (shaping N11): AC-0029 now says admission and `--report` pass with the file missing or corrupt; AC-0032 says one entry per run store.
  - Cross-skill path (shaping N12): AC-0033 fixes the relative path and the native-Git fallback.
  - Git path names and hunks (security 3) and bidirectional characters (security 4): the grammar escapes both and adds the bidirectional set.
  - Dropped diff flags (adversarial 2): `--no-ext-diff --no-textconv --no-color` on every diff and `color.ui=never` (AC-0020).
  - Retained file bound (adversarial 4): 256 KiB per execution whatever the command count; read cap 2 MiB.
  - Refused untracked files (adversarial 6) and index size (adversarial 7): AC-0016, AC-0018 and AC-0023 define them.
  - Agent Rule versus Git reads (adversarial 11), `--json` (adversarial 12), both migration roots (adversarial 13): fixed.
- Review round 3 (subject: round-2 repairs): 16 supported (2 security, 6 shaping, 8 adversarial).
  - Submodule child processes (security 1): `--ignore-submodules=dirty` on every diff; AC-0022 says no Git process looks inside a submodule's work tree; T3 plants a submodule filter.
  - `json:` literals (security 2): ASCII-only with `\uNNNN` escapes.
  - `read-locator.py` default and printed paths (shaping R1, R2, adversarial 1, 8): the floor and default are 65536, measured from resolved paths of at most 4096 bytes; longer ones are refused `unsafe-file`.
  - Stale T4 bound (shaping R3), hex lines masked (shaping R4), bidirectional characters in `next` (shaping R5), no-line-feed window (shaping R6): fixed.
  - Encoded-size bound and stuck retention (adversarial 2): 512 KiB of encoded JSON per execution; an unreadable or over-cap file is replaced.
  - Excerpts depending on retention (adversarial 3): masking happens before both; AC-0025 holds whether retention succeeds, fails or is zero.
  - Git timeouts and includes (adversarial 4): 60-second timeout giving `git-timeout`; config listed with `--no-includes`.
  - `safe.directory` and other Git failures (adversarial 5): the user's values are carried; other failures give `git-failed`; `basis=walk` only without Git or outside a work tree.
  - Version floor (adversarial 6): 2.32 for both scripts, like the supervisor; 2.44 only for partial clones in `git-context.py`.
  - Filter refusal scope (adversarial 7): live views only, tracked and untracked attributes.
  - Stall check over rounds 1 to 3 (52, 29, 16): not stalled, since 16 is below 52.
- Review round 4 (subject: round-3 repairs): 5 supported (security clean; 2 shaping, 3 adversarial).
  - Carried values overriding local settings (adversarial 1): effective values are carried, read in the root, so a repository's own setting wins; T1 covers a local excludes file.
  - Partial-clone floor scope (adversarial 2): AC-0022 names `git-context.py`.
  - Locale-dependent walk fallback (adversarial 3): `rev-parse --is-inside-work-tree` decides, with `LC_ALL=C`.
  - Stale constraint (shaping L1) and masking failure (shaping L2): fixed in the plan.
- Review round 5 (subject: round-4 repairs; adversarial and shaping confirmation): 2 supported (adversarial).
  - Walk fallback catching every probe failure: the walk needs Git's `not a git repository` message (untranslated under `LC_ALL=C`); other failures are `git-failed` or `git-timeout`.
  - Masking-failure outcome missing from the criteria: AC-0025 and AC-0029 name it.
- Review round 6 (subject: round-5 repairs; adversarial confirmation): 2 supported nits — T1 now names the failing-probe and `false` cases, and AC-0025's masking-failure clause is its own sentence. Shaping (round 5) and security (round 4) closed `Clean — ready to commit.`; the adversarial reviewer's last round held only these two nits, now fixed. Spec-stage review closed.
- Stall check over rounds 4 to 6 (5, 2, 2): not stalled, since 2 is below 5.

## Implementation review

Reviewers: `quality-engineer`, `security-reviewer` and `adversarial-reviewer`, each in a fresh context, over the uncommitted change rebased on `main`.

- Review round 1 (subject: the whole change): 30 supported (15 quality, 6 security, 9 adversarial).
  - Quality: overview oversize rows, temporary hooks folder, Git failure causes, fingerprint streaming and the untracked cap, `patch --from`, one shared budget raise, a pure display builder, masking that keeps line counts, bounded failure details, two always-true asserts, the list cap, cache fixtures and the migration test seam. Fixed, each with a test. The execution-id pattern stays duplicated because `work-supervisor.py` loads no sibling before its pin check; a parity test covers it.
  - Security: name forgery of grammar lines, `diff.submodule`, an invalid `.git` folder, a cut secret prefix, more credential shapes (AC-0026 amended; no entropy rule, an accepted assumption) and a malformed retained entry. Fixed.
  - Adversarial: racy index times, subdirectory roots, the `read` continuation reserve, an oversize retained line, the lines above a paged located window, `patch` needing the overview's selector, AC-0017 for answers with no comparison, a trailing `/` on a scope, and spec status at closeout. Fixed; the status change is done at closeout.
- Review round 2 (subject: round-1 repairs): 4 supported (1 security Blocker, 1 adversarial, 2 quality nits).
  - A `core.worktree` naming an enclosing repository moved reads outside the root (security). Fixed: the top level must be the folder holding the checked `.git`, else `git-config`.
  - A cut gate-output line still reported `whole` (adversarial). Fixed.
  - The masking-order test and an unnamed oversize unit with a long path (quality). Fixed, each with a test that fails without the fix.
- Review round 3 (subject: round-2 repairs): 1 supported quality nit (the order test's key lines were masked by another rule); fixed with lines only the key-block rule masks. Security and adversarial closed `Clean — ready to commit.`
- Review round 4 (subject: round-3 repair): quality `Clean — ready to commit.`
- Stall check over rounds 1 to 3 (30, 4, 1): not stalled.

## Replay (AC-0036)

Each task ran once through native commands and once through the installed copies under `.claude/skills/`, which are byte-identical to the sources. Bytes are stdout plus stderr. Slices 1 and 2 ran against this worktree with the change uncommitted: 84 changed paths, 9,476 insertions and 118 deletions. Slice 3 ran real `execute-gates` calls in supervisor-harness repositories; its script bytes are the whole printed JSON answer (record plus display), indented as the CLI prints it.

### Slice 1: reading, searching and listing

| Task | Native bytes | Native calls | Script bytes | Script calls |
| --- | ---: | ---: | ---: | ---: |
| Find a constant's definition and read around it (`grep -rn` over the repository, then `cat`) | 25,897 | 2 | 7,034 | 3 |
| Read three ranges from two files (three `sed -n`) | 8,944 | 3 | 10,070 | 1 |
| List a skill's test files (`find`) | 22,067 | 1 | 462 | 1 |
| Find a helper's call sites (`grep -rn`) | 25,839 | 1 | 1,610 | 2 |
| **Total** | **82,747** | **7** | **19,176** | **7** |

Slice 1 cut bytes by 77% with the same call count. Exact multi-range reads cost 13% more bytes than `sed -n`, for line numbers and headers, but take one call instead of three.

### Slice 2: Git context for review

| Task | Native bytes | Native calls | Script bytes | Script calls |
| --- | ---: | ---: | ---: | ---: |
| Overview of the working change (`git status`, `git diff --stat`) | 9,567 | 2 | 5,717 | 1 |
| Review one file's hunks (`git diff -- path`) | 21,605 | 1 | 21,965 | 2 |
| Read part of a file at the last commit (`git show HEAD:path`) | 30,949 | 1 | 3,116 | 1 |
| Review the whole change, reading two files closely (`git diff`) | 250,503 | 1 | 12,952 | 3 |
| **Total** | **312,624** | **5** | **43,750** | **7** |

Slice 2 cut bytes by 86% and added 2 calls. Reading every hunk of one file costs 2% more than `git diff` and one extra overview call; the saving comes from choosing paths and ranges.

### Slice 3: compact gate results

| Task | Native bytes | Native calls | Script bytes | Script calls | Follow-up native bytes | Follow-up script bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Noisy pass, 5,000 lines | 243,890 | 1 | 2,584 | 1 | — | — |
| `pytest -v`, one failure among 400 | 32,964 | 1 | 6,664 | 1 | 32,964 | 11,696 |
| Lint failing with 800 warnings, then a passing check | 34,989 | 2 | 7,424 | 1 | 34,989 | 10,959 |
| Timeout after 3,000 lines (`reason=timed-out`) | 28,890 | 1 | 6,872 | 1 | 28,890 | 4,070 |
| **Total** | **340,733** | **5** | **23,544** | **4** | **96,843** | **26,725** |

The follow-up finds earlier output for each failing task: natively, by re-running the command; through the scripts, by one `gate-output` slice of lines 1–200. Slice 3 cut first-call bytes by 93% and follow-up bytes by 72%, with one call fewer.

Token savings remain a hypothesis: these numbers measure bytes and calls only.

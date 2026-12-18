# Spec: Session handoff

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0054
- **Brief:** none
- **Discovery:** none
- **Depends on:** spec:work-loop-cost-reduction
- **Contract:** [`contracts/jsonschema/session-handoff.v1.schema.json`](../../../contracts/jsonschema/session-handoff.v1.schema.json)
- **Shape:** mixed
- **Risk triggers:** security-boundary, structural-interface

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` define completion. `Durable Outputs` is also protected
> after approval: changing it needs an amendment. See
> new-spec’s `references/spec-and-plan-contract.md`, “What needs an amendment
> after approval,” for the full protected-section rule. `Outcome`, `What Changes`, `Follow-ons`
> and `Assumptions` are working material: they orient a reader and an author
> corrects them in place as the work teaches, without an amendment and without a review round.
> A review finding against working material is advisory — it cannot block, because nothing
> gates the text it cites.

## Outcome

An adopter whose agent sessions pause, resume, wait on jobs, or coordinate other sessions gets one core skill, `session-handoff`, that moves work across a pause through a short note and gives the agent three bounded-output tools: a blocking wait, a log digest, and a one-command check of a child session's handoff. Success is that every tool prints at most its stated line bound, the handoff check runs no command the handoff file names, takes no pass verdict from the child repository's refs, config or checkout settings, runs no repository-local Git filter, and the skill names no host-specific command.

## What Changes

- A new core skill, `session-handoff`: the handoff note and resume, clear-and-resume, and retiring owner sessions — `packs/core/.apm/skills/session-handoff/SKILL.md`, `assets/handoff.md`.
- A coordination reference: the message protocol, the sweep procedure, the stall ladder, and handoff acceptance — `references/coordination.md` in that skill.
- Three standard-library scripts in that skill: `scripts/wait_for.py`, `scripts/log_digest.py`, `scripts/accept_handoff.py`, plus a byte-identical copy of the blessed confinement helper as `scripts/file_safety.py`.
- A published handoff format — `contracts/jsonschema/session-handoff.v1.schema.json`, with its spec named in `x-spec`.
- Activation evals and pack registration — `evals/`, `packs/core/pack.toml`, the plugin manifest, the core README and journey pages, the test and parity registrations, and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | The skill is the procedure agents follow at pauses and in coordination | `packs/core/.apm/skills/session-handoff/` | Core pack | Skill tests and deep skill lint pass | SKILL.md and `references/coordination.md` hold every rule the criteria pin |
| Interface compatibility | Child sessions write, and the acceptance script reads, a published format | `contracts/jsonschema/session-handoff.v1.schema.json`, backward pointer in its `x-spec` key | Core pack | The schema-agreement test passes | The schema and the script accept and refuse the same fixture set |
| User-facing promise | Adopters discover skills from the pack README and journey | `packs/core/README.md`, `packs/core/JOURNEY.md`, `web/src/content/journeys/core.md` | Core pack | Each page read whole names the skill once with its job | No page contradicts the shipped skill |
| Release history | `.apm/**` content changes | `packs/core/pack.toml`, `packs/core/.claude-plugin/plugin.json`, a core changelog fragment | Core pack | Version and changelog checks pass | Versions are the next patch above fetched `main` |

Retention: every row is repository-durable. The verification ledger lives at `docs/specs/session-handoff/notes/verification-ledger.md`. The evidence study stays in ignored local storage and is not a durable output.

## Agent Rules

### Always do

- Use only the Python standard library in shipped scripts.
- Word skill text in host-neutral terms.
- Cite, rather than restate, a session rule the root and seed `AGENTS.md` own: waiting, filtered output, no re-reads, and no reply to an informational message.
- Treat gates as re-running repository code at `head` by design, as CI does, and user-level Git configuration as trusted.
- Treat the child's repository as untrusted: copy only objects reachable from the named commits out of it, and judge every Git fact in a repository the script owns.
- Treat this skill as the owner of the pause, resume and clear-and-resume procedure for every session, and of the peer-message protocol for coordination.

### Ask first

- Any edit to `work-loop`, a root or seed `AGENTS.md`, or another skill. Those belong to the work-loop cost-reduction spec.
- Adding a fourth script, or a new mode to an existing script, including a network mode for waiting on CI.

### Never do

- Execute, print, or pass to a shell any string read from a handoff file, other than a gate name that passed validation.
- Add a runtime dependency or a new top-level directory.
- Write a host-specific session command into the skill.

## Testing Strategy

- **AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007, AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0047, AC-0059 and AC-0062 — goal-based check.** Skill text and registration are facts of source files. A source-check test reads them; each text criterion names the literal phrase the test pins, and that phrase is the accepted stand-in for the rule.
- **AC-0013, AC-0014, AC-0015, AC-0016, AC-0017, AC-0018, AC-0019, AC-0020, AC-0021, AC-0041 and AC-0042 — TDD.** Wait and digest behaviour is a function of the file system and the clock, checked by driving each script as a subprocess against temporary files and processes.
- **AC-0022, AC-0023, AC-0024, AC-0027, AC-0028, AC-0029, AC-0030, AC-0031, AC-0032, AC-0033, AC-0034 and AC-0043, AC-0044, AC-0045, AC-0046, AC-0048, AC-0051, AC-0052, AC-0053, AC-0054, AC-0055, AC-0056, AC-0057, AC-0058, AC-0060, AC-0061, AC-0063, AC-0064, AC-0065, AC-0066, AC-0067, AC-0068, AC-0069, AC-0070, AC-0071 — TDD.** Acceptance results are a function of the handoff file, the command line and a temporary Git repository, checked by driving the script as a subprocess.
- **AC-0035 — goal-based check.** One parametrized test runs the script and a JSON Schema validator over the same fixture set.
- **AC-0036, AC-0037, AC-0038, AC-0039, AC-0040 — goal-based check.** Release, projection and helper drift are mechanical facts checked by existing repository gates and one byte comparison.

Every output bound below covers stdout and stderr together. The scratch directory is the one temporary directory `accept_handoff.py` creates to hold the isolated repository and the gate checkout.

## Acceptance Criteria

### Skill text

- [x] **AC-0001.** `packs/core/.apm/skills/session-handoff/SKILL.md` has frontmatter `name: session-handoff` and a `description` of at most 450 characters.
- [x] **AC-0002.** `SKILL.md` contains the phrase `before you pause, write a handoff note` and names `assets/handoff.md`.
- [x] **AC-0003.** `SKILL.md` contains the phrase `read the handoff note and only the files it names`.
- [x] **AC-0004.** `SKILL.md` contains the phrases `cannot clear or compact its own context` and `about 200k tokens`.
- [x] **AC-0005.** `SKILL.md` contains the phrase `retire an owner session when its unit is verified done`.
- [x] **AC-0006.** `SKILL.md` contains the phrase `never retire a session on elapsed time alone`.
- [x] **AC-0007.** `references/coordination.md` contains the phrase `message only on done, blocked, needs-decision or handoff-ready`.
- [x] **AC-0008.** `references/coordination.md` contains the phrase `a sweep that finds no change ends without output`.
- [x] **AC-0009.** `references/coordination.md` contains the phrase `at most 5 tool calls` and the phrase `read no peer transcript`.
- [x] **AC-0010.** `references/coordination.md` states the stall ladder as the phrase `notify after 15 minutes, reassign after 30, reassign after 8 when the worker produced no output, and hand to the owner after 2 automatic reassigns`.
- [x] **AC-0059.** `references/coordination.md` contains the phrase `--target takes a full commit ID`.
- [x] **AC-0062.** `SKILL.md` contains the phrase `ask the owner before reading a path outside the repository`.
- [x] **AC-0011.** No file under `packs/core/.apm/skills/session-handoff/` contains `vtell`, `vstat`, `vflow`, `vrefer`, `vrun` or `VelaTerm`, case-insensitively.
- [x] **AC-0012.** `evals/eval_queries.json` in the skill holds at least 8 should-trigger and 8 should-not-trigger queries.
- [x] **AC-0047.** `session-handoff` is listed in `packs/core/pack.toml` `[pack.evals].skills`.

### Blocking wait

- [x] **AC-0013.** `wait_for.py --file PATH --timeout S` exits 0 when `PATH` exists before `S` seconds elapse, and exits 1 when `S` elapses first.
- [x] **AC-0014.** `wait_for.py --log PATH --pattern REGEX --timeout S` exits 0 when a line of `PATH` matches `REGEX` before `S` seconds elapse, including a line present before the call, and exits 1 when `S` elapses first.
- [x] **AC-0015.** On a POSIX host, `wait_for.py --pid N --timeout S` exits 0 when process `N` no longer exists before `S` elapses, and exits 1 when `S` elapses first.
- [x] **AC-0016.** On Windows, `wait_for.py --pid N` exits 2 without waiting.
- [x] **AC-0017.** `wait_for.py` exits 2 without waiting when `--timeout` is outside 1 to 86400 seconds or `--tail` is outside 0 to 200.
- [x] **AC-0018.** A `wait_for.py` run that exits 0 or 1 prints one status line plus at most `--tail` lines of the watched file (default 20), each at most 300 characters.
- [x] **AC-0041.** A `wait_for.py` run that exits 2 prints one line of at most 300 characters.

### Log digest

- [x] **AC-0019.** For any input, including a single line of 10 MiB (10,485,760 bytes), `log_digest.py` prints at most `--max-lines` lines (default 60), each at most 300 characters.
- [x] **AC-0020.** When `--max-lines` allows, `log_digest.py` prints the total line count, the matching line count, the first line matching `--pattern` (default `error|fail|traceback|exception`, case-insensitive) with up to 5 following lines, and the last `--tail` lines (default 20); when nothing matches, the first-match line reads `first match: none`.
- [x] **AC-0021.** When those parts exceed `--max-lines`, `log_digest.py` keeps both counts and the first-match block and drops the oldest tail lines first.
- [x] **AC-0042.** `log_digest.py` exits 2 and prints one line when `--max-lines` is outside 10 to 500 or `--tail` is outside 0 to 200.

### Handoff acceptance

- [x] **AC-0022.** `accept_handoff.py` exits 2 and runs no Git command and no gate when the handoff file is over 256 KiB, is not valid JSON, or is rejected by `contracts/jsonschema/session-handoff.v1.schema.json`.
- [x] **AC-0023.** `accept_handoff.py` exits 2 and runs no Git command and no gate when a `--gate` value has no `=`, has an empty command, or has a name not matching `^[a-z0-9][a-z0-9._-]{0,63}$`.
- [x] **AC-0024.** The artifact check fails when any listed artifact is neither a file tracked at `head` nor a regular file confined to the `--repo` directory, or has bytes whose SHA-256 differs from the listed digest. A path tracked at `head` is hashed from its committed bytes; any other path is hashed from the `--repo` directory as given, whatever the child's Git configuration says its working tree is.
- [x] **AC-0027.** The ancestry check fails when the handoff's `base` is not an ancestor of its `head`.
- [x] **AC-0028.** The changed-paths check fails when the set of `changed_paths` differs from the paths Git reports changed between `base` and `head` with rename detection off, so a rename counts as its old and new paths whatever the repository's configuration says.
- [x] **AC-0029.** With `--target COMMIT`, the freshness check fails when `COMMIT` is not an ancestor of `head`, and fails with a passing fetch line when `COMMIT` is not found in `--repo`; without `--target`, the output reports freshness as not checked.
- [x] **AC-0030.** Each `--gate NAME=COMMAND` runs `COMMAND` without a shell, and its check fails when the command exits non-zero or runs past `--gate-timeout`.
- [x] **AC-0031.** A gate listed in the handoff but not given as `--gate` is reported as claimed and not re-run, and never counts as a pass.
- [x] **AC-0032.** Output is at most 20 lines.
- [x] **AC-0033.** When every `changed_paths` entry, artifact `path`, gate name and gate `log` in a valid handoff is a distinct canary of the form `canary-<n>-<8 hex>` and no `--gate` is given, no canary appears in the output.
- [x] **AC-0034.** After a valid handoff and a valid command line, `accept_handoff.py` exits 0 when every check that ran passed and no claimed gate went un-re-run, and exits 1 otherwise.
- [x] **AC-0035.** The schema-agreement fixture set holds at least one valid fixture and one invalid fixture for each JSON Schema keyword the schema uses, and `accept_handoff.py` exits 2 on exactly the fixtures the schema rejects. Size and parse refusals are outside this set.
- [x] **AC-0043.** `accept_handoff.py` exits 2 and runs no Git command and no gate when more than 10 `--gate` values are given.
- [x] **AC-0044.** `accept_handoff.py` exits 2 and runs no gate when `--gate-timeout` is outside 1 to 86400 seconds.
- [x] **AC-0045.** `accept_handoff.py` exits 2 and runs no gate when `--repo` does not directly contain a `.git` entry, whatever Git's discovery or `core.worktree` reports, or no `git` executable is found.
- [x] **AC-0046.** No output line of `accept_handoff.py` contains the handoff's `base`, `head` or any artifact `sha256` value.
- [x] **AC-0048.** Every gate runs in a temporary checkout of the handoff's `head` outside `--repo` that holds every file tracked at `head`, whatever sparse-checkout setting `--repo` has.
- [x] **AC-0061.** The scratch directory no longer exists when the script exits, including when a gate left a read-only directory in it and when the script received SIGINT or SIGTERM once or repeatedly, for every entry the script's user can remove once write permission is restored.
- [x] **AC-0070.** Except in an interrupted run, which AC-0068 covers, when the scratch directory cannot be fully removed, the output has one failing `cleanup:` line naming that directory's path, and the run exits 1.
- [x] **AC-0063.** `accept_handoff.py` exits 2 and runs no Git command other than `git --version` when that output reports a version older than 2.45.1 or does not begin with `git version ` followed by at least two dot-separated decimal numbers; any text after the numbers is ignored.
- [x] **AC-0065.** Every fetch from `--repo` ends within `--fetch-timeout` seconds (default 600) plus 5 seconds, counted from the start of the first fetch.
- [x] **AC-0066.** A fetch cut off by `--fetch-timeout` gives the same output as a commit not found in `--repo`.
- [x] **AC-0068.** On a POSIX host, when SIGINT or SIGTERM arrives after the scratch directory is created and before any output is printed, the whole output is exactly one line beginning `refused: interrupted` that names the scratch directory when it could not be removed, and the run exits 2.
- [x] **AC-0071.** On a POSIX host, when SIGINT or SIGTERM arrives during a gate, no process in that gate's process group is still running once the script exits.
- [x] **AC-0069.** A valid handoff from a repository using SHA-256 object IDs passes, and a user-level `init.defaultObjectFormat` does not change any check's result.
- [x] **AC-0067.** `accept_handoff.py` exits 2 and runs no Git command when `--fetch-timeout` is outside 1 to 86400 seconds.
- [x] **AC-0064.** A user-level `safe.bareRepository=explicit` setting does not change any check's result.
- [x] **AC-0051.** `accept_handoff.py` exits 2, creates no checkout, runs no gate and runs no Git command that reads the working tree when the repository's local or worktree Git configuration, including files it includes, defines any `filter.` key.
- [x] **AC-0052.** A `clean` or `smudge` filter set in a submodule's own Git configuration does not run during `accept_handoff.py`.
- [x] **AC-0053.** Replace refs or an `info/grafts` file in `--repo` never turn the ancestry, changed-paths, artifact or freshness check into a pass.
- [x] **AC-0060.** A replace ref in `--repo` never changes a file's content in a gate's checkout.
- [x] **AC-0054.** `accept_handoff.py` exits 2, fetches nothing and runs no gate when `git rev-parse --is-shallow-repository` in `--repo` does not print `false`. This refusal comes before AC-0055's fetch failure.
- [x] **AC-0055.** When `base` or `head` is not the ID of a commit object in `--repo`, the output has a failing fetch line, no ancestry, changed-paths, artifact, freshness or gate line, and the run exits 1.
- [x] **AC-0056.** On a POSIX host, no process in a gate's process group is still running once that gate's line is printed, whether the gate exited or timed out.
- [x] **AC-0057.** An artifact larger than 256 MiB (268,435,456 bytes), or one that would take the run's hashed total past 1 GiB (1,073,741,824 bytes), fails the artifact check without its bytes being read past the cap.
- [x] **AC-0058.** `accept_handoff.py` exits 2 and runs no Git command when `--target` is not 40 or 64 lowercase hex characters.

### Packaging

- [x] **AC-0036.** `scripts/file_safety.py` in the skill is byte-identical to `packages/agentbundle/agentbundle/catalogue_tooling/file_safety.py`.
- [x] **AC-0037.** `packs/core/pack.toml` and `packs/core/.claude-plugin/plugin.json` carry the next patch version above fetched `main`, the successor `tools/check-core-release.py` requires.
- [x] **AC-0038.** A core changelog fragment names `session-handoff`.
- [x] **AC-0039.** After `make build-self`, `git status --porcelain` shows no projection change left uncommitted.
- [x] **AC-0040.** `make precheck` passes.

## Retired identifiers

- AC-0025
- AC-0026
- AC-0049
- AC-0050

## Follow-ons

- eugenelim: `docs/specs/work-loop-cost-reduction/spec.md` — reduce `work-loop/references/session-loop.md`'s clear-and-resume and peer-message statements (that spec's AC-0050 and AC-0052) to a link to `session-handoff`, so each rule has one home.

## Assumptions

none

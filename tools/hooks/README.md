# Lifecycle hooks

Three agent-lifecycle hooks ship in this directory. Runtime: `python` ≥
3.11 (the hooks parse TOML via stdlib `tomllib`); no other
dependencies. The hooks are stdlib-only and run on native Windows,
macOS, and Linux — invoke via `python` (not `python3`) so the same
command works across platforms (`python3.exe` is rarely on Windows
PATH; `python.exe` and the `py` launcher are). The SessionStart
binding for Claude Code is shipped pre-wired by the install pipeline;
everything else is consumer-side. See `## Wiring` below for what
lands where (Claude Code's `.claude/settings.local.json` and the
equivalents on other tools).

## What's here

### `session-start.py`

Runs at the open of an agent session. Reads
`docs/knowledge/patterns.jsonl` and prints the entries — optionally
filtered to a path or narrower glob — so the agent starts with
accumulated patterns / gotchas / antipatterns already in context.

Output goes to stdout as a `=== knowledge ===` block. Empty knowledge
file produces no output and exits 0 — wire it unconditionally; the
hook is a no-op until you start accumulating entries.

Usage:

```bash
python tools/hooks/session-start.py                                  # every entry
python tools/hooks/session-start.py --scope packages/auth/server.ts  # entries whose stored scope covers this path
```

The `--scope` argument is the caller's path or narrower glob; the
hook returns every entry whose **stored** scope covers it. A caller
of `packages/auth/server.ts` gets entries scoped to
`packages/auth/**` plus the repo-wide `*`. An empty or dash-prefixed
value exits 2 with `--scope requires a path or glob value`.

See [`docs/knowledge/README.md`](../../docs/knowledge/README.md) for
the schema and curation conventions.

### `work-loop-check.py` (shipped, adopter-facing)

Runs once per session. Prints a short `=== work-loop ===` reminder to
stdout so the agent is nudged to load the work-loop skill for
non-trivial work (anything beyond a one-line edit) rather than "just
going". Input-free and stdlib-only; always exits 0. Wired to Claude
Code's `SessionStart`, which also fires after a clear, resume or
compaction (and the Copilot / Cursor / Gemini / Codex equivalents). It
does not fire per prompt, because a per-prompt reminder is re-sent with
every message between agents. Kiro IDE has no session-start event and
gets the same nudge via the companion `promptSubmit` `.kiro.hook`. Deciding what counts as non-trivial is the
agent's call — the hook only reminds.

Usage:

```bash
python tools/hooks/work-loop-check.py
```

### `pre-pr.py` (shipped, adopter-facing)

Runs before a PR opens. The **shipped** hook runs:

1. `.claude/skills/work-loop/scripts/lint-knowledge.py` over
   `docs/knowledge/patterns.jsonl` — the knowledge base the work-loop's
   Capture step appends to. Both the file and its linter ship with
   `core`, so the gate applies to an adopter's tree as much as to this one.
   Skipped when the file is absent.
2. `.claude/skills/work-loop/scripts/work-supervisor.py status <spec-dir> --check`
   against every `docs/specs/*/` that holds `delivery/approvals.jsonl` — the
   supervisor's readiness check. It fails on any non-zero exit, and fails when an
   approved run exists but the script cannot be found.
3. Your project's own lint / typecheck / test commands, wired into the stub
   in `pre-pr.py` (the `adapt-to-project` skill can fill these in).

Both shipped gates check files that ship with the pack. It runs **none** of
this catalogue's own artifact linters — those enforce the catalogue's
conventions on its own tree and don't apply to an adopter's repo.
Exits non-zero on the first failure; a missing tool is skipped, not fatal.

**This catalogue's own full gate** is the repo-native, never-projected
`tools/catalogue/pre_pr_catalogue.py`. Standalone `make pre-pr` runs portable
`agentbundle catalogue verify` (which includes agent-artifact lint at step 11),
then the catalogue gates such as `lint-agents-md`, `lint-build`, and
`agentbundle catalogue lint --deep`, before delegating to the shipped
`pre-pr.py`. `make build-check` instead reaches the same aggregator through
`tools/repo/build_gate_chain.py` with `--skip-verify`, after the chain has
already completed portable verification. See
[the plan and execute reference § Enforcement](../../guides/core/reference/plan-and-execute-details.md#enforcement).

## Runtime

The hooks and the catalogue linters under `tools/lint*.py`
require **Python ≥ 3.11** (for stdlib `tomllib`). The repo's
`packages/agentbundle/pyproject.toml` already pins this floor.
Invoke as `python tools/hooks/<name>.py` — works on native Windows
out of the box; on macOS/Linux ensure `python` resolves to a 3.11+
interpreter (or substitute `python3.11` etc.). The dev/CI bash
test-runners under `tools/test-*.sh` invoke `python3` instead — they
target POSIX, where `python3` is the conventional 3.x name; the
adopter-facing wiring example uses bare `python` because it needs to
work on Windows + POSIX with a single string.

**`CLAUDE.md` shape on Windows.** `tools/lint-agents-md.py` check #2
accepts two shapes equivalently: a real symlink to `AGENTS.md` (Unix,
or Windows with Developer Mode) **or** a regular file whose entire
content is the literal string `AGENTS.md` (Windows without Developer
Mode, where `git config core.symlinks false` is the default — git
materialises the symlink as a regular file containing the link
target). Either shape passes the lint; anything else fails as a
drift hazard.

## Wiring

The **SessionStart binding** for Claude Code ships pre-wired by the
install pipeline (and by `make build-self` in this repo); see
`### Claude Code` below for what lands and where. Everything else under
`### Other tools` and the `pre-pr.py` paragraph stays consumer-side —
those surfaces aren't portable across agent tools, so consumers wire
them by hand if they want them.

### Claude Code

The SessionStart wiring is **shipped pre-wired** by `agentbundle install`
(and by `make build-self` for this repo's self-host). Two projection
surfaces carry it, with the same JSON body in both:

- **Install-via-`agentbundle`:** `<install-root>/.claude/settings.local.json` —
  verified: `agentbundle install --pack core … --output <root>` writes the
  `SessionStart` bindings there. There is no
  `claude-plugins/core/` subtree and no plugin-cache edit target: that route
  publishes only packs whose `allowed-scopes` admits `user`, and `core` is
  repo-scoped (`docs/specs/claude-plugin-route-scope`).
- **Self-host (this repo):** `<workspace>/.claude/settings.local.json` —
  the flat workspace path `make build-self` writes (gitignored at
  `.gitignore:18`).

Reproduced below for audit / verification — this is the JSON shape both
projections write under the `hooks` managed key:

```json
{
  "hooks": {
    "SessionStart": [
      {
        "hooks": [
          { "type": "command", "command": "python tools/hooks/session-start.py" }
        ]
      }
    ]
  }
}
```

Adopters should not need to paste this by hand. Reconcile a Tier-2
`.upstream` settings companion through the
[current companion-merge guide](../../guides/core/how-to/adapt-to-project.md).
Core is repo-scoped and is absent from the Claude plugin marketplace; plugin-cache
instructions apply only to packs that publish a user-scope plugin route.

`pre-pr.py` is most useful as a manual or git-hook command rather than
an agent-lifecycle hook — Claude Code doesn't fire on `git push`, so
wire it via `.git/hooks/pre-push` if you want it automatic, or run it
by hand before opening a PR:

```bash
python tools/hooks/pre-pr.py
```

### Other tools

Gemini CLI, Codex, Kiro, and other agent tools each have their own
hook surfaces. The scripts are pure-stdlib Python — wire whatever
event your tool exposes (session-open, pre-commit, etc.) to invoke
them with `python tools/hooks/<name>.py`.

## Testing the hooks

Run them directly against the working tree:

```bash
python tools/hooks/session-start.py
python tools/hooks/pre-pr.py
```

Two pytest smoke suites form the canonical parity net. Pack-local coverage
stays under `packs/core/tests/hooks/`; coverage that compares the pack hook
with repository tooling lives under `tests/roster/`:

- `test_session_start_py.py` — exercises `--scope` validation, the
  malformed-line warning, the `KNOWLEDGE_FILE` override, and the
  empty/missing-file silent-exit paths.
- `tests/roster/test_core_pre_pr_hook.py` — asserts the **shipped** `pre-pr.py` is adopter-clean
  (references no catalogue linter, runs the knowledge lint + the supervisor check +
  a wire-your-gate stub, degrades gracefully) and that the catalogue hook
  runs its own checks + delegates.

Two bash self-tests still ship for parity with the pre-Phase-3
contract — they invoke the Python hooks rather than the bash
versions, but their sandbox setup remains bash:

- `tools/test-pre-pr.sh` — corrupts each layer the **catalogue** gate
  (`tools/pre-pr-catalogue.py`) runs and asserts it fails with the right label.
- `packs/core/tests/hooks/test_session_start_projection.sh` — the bash-runner equivalent of
  `test_session_start_py.py`.

The umbrella `tools/test-all.py` runs a **curated** list of self-tests, not
every `tools/test-*` script — several are gated elsewhere instead (the
catalogue aggregator and `tools/repo/build_gate_chain.py` each run their own
set). Run it by hand whenever a linter, hook, or `work-supervisor.py` changes. It
is hand-run only; nothing invokes it in CI, which is how two entries naming
absent files went unnoticed for weeks. What *is* gated is its manifest:
`tools/test-test-all.py` runs in the `build-check` chain and fails if any
`TESTS` entry no longer resolves to a file.

**CI parity.** One workflow is watched, and only one:
`.github/workflows/build-check.yml`. `tools/lint-ci-parity.py` — chained into
`make build-check` — holds a **disposition per step**: each `run:`/`uses:` step
of that workflow declares either the `make` target that covers it locally or why
no local gate can. A step cannot be added, renamed, or removed without someone
dispositioning it, and that check reads no shell commands, so no shell shape
defeats it. Extraction still runs, but only to corroborate a `locally-covered`
claim — a bug there raises a false alarm, never a false pass.

It does not prove the two environments verify the same things, and it does not
catch a gate added *inside* a step that already has a disposition. The linter's
own § What it does not prove is the canonical statement of the bound.

Nothing gates the local↔CI correspondence for any other workflow. `make pre-pr`
overlaps much of `docs.yml` (which has a job per catalogue linter, the
caps-enforcer self-test, and a `hooks` job exercising the aggregator end-to-end
after seeding a healthy `state.json`), but that overlap is incidental and
unverified — do not read a green `make pre-pr` as evidence about `docs.yml`.
Before opening a PR, run `make ci`; `SKIP_SAST=1` makes it faster and ends the
run with an INCOMPLETE banner naming the leg CI will still run.

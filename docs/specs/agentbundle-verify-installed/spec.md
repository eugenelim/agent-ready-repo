# Spec: agentbundle verify-installed

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** none
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, structural-interface

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

`agentbundle verify-installed` lets an adopter's CI fail when an installed pack file no longer matches the SHA-256 recorded in its scope's state file (issue #1828). It works offline and read-only, names each file that differs, and never passes having checked nothing.

## What Changes

- A new read-only command, `agentbundle verify-installed`, in `packages/agentbundle/agentbundle/commands/verify_installed.py`, registered in `cli.py`.
- The per-scope state-file locations move into one shared helper used by `list-installed` and `verify-installed`, and `load_state`'s parsing becomes a text entry point both can use; neither change alters `list-installed` or `load_state` behaviour.
- The CLI reference in `guides/_shared/reference/agentbundle.md` gains a `verify-installed` section.
- A new minor agentbundle version and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | A new public command | `guides/_shared/reference/agentbundle.md` § `verify-installed` | agentbundle package | AC12, AC15 | Flags, statuses, exit codes and the trust limit are stated once |
| Release history | A minor package release | `docs/product/changelog.d/`; `version.py`, `pyproject.toml`, `CHANGELOG.md`, `README-pypi.md` | agentbundle package | AC16, AC17 | Fragment names the new version |

## Agent Rules

### Always do

- Read only confined, no-follow regular files under the scope's root.
- Keep the command read-only and offline: it writes nothing and resolves no catalogue.
- Render every value taken from a state file through the repository's escaping for externally supplied strings on any human-readable surface.

### Ask first

- Any way to accept an intended local edit, such as an allow-list, or a trusted baseline from outside the checkout.

### Never do

- Change the observable behaviour of `list-installed` or `diff`, or the state file format.
- Add a dependency.

## Testing Strategy

- Statuses, selection, exit codes and output: TDD — unit tests in `packages/agentbundle/tests/unit/test_verify_installed.py` against state files written with `dump_state` in `tmp_path`, through `main([...])`.
- Confinement of installed files: TDD — an escaping path, a directory, a symlinked file, a symlinked parent directory and a hard-linked file, with link tests skipped where the platform lacks them.
- Zero coverage and bad state files: TDD — no state file, an explicit scope without one, a dangling-symlink state path in one scope beside valid entries in another, a directory, a hard-linked state file, a path that cannot be examined, invalid TOML and invalid UTF-8.
- Escaping: TDD — a recorded path holding a newline, an ESC character and U+202E; a pack name holding ESC and U+202E; an unsupported `schema-version` holding ESC, checked on stderr.
- `list-installed` and `load_state` unchanged: their existing suites.
- Release and docs: goal-based — changelog validator, the release-surface roster pin, lint gates.

## Acceptance Criteria

- [x] AC1 — For every file entry the state loader accepts under each selected `(scope, pack, adapter)` row, the command reports `changed` when the on-disk SHA-256 differs from the recorded one and `missing` when no file exists at the path; a matching file is not listed.
- [x] AC2 — It reports `unverifiable` for an entry whose recorded SHA is absent or not a 64-character lowercase hex string, a path outside the scope's root, a path with a symlink in any part, a path that is not a regular file, and a file with more than one hard link.
- [x] AC3 — `checked` is the number of selected `(scope, pack, adapter, path)` entries, whatever their status.
- [x] AC4 — The command exits 0 when `checked` is above 0 and nothing is listed, and 1 when anything is listed.
- [x] AC5 — `--pack NAME` (repeatable) limits the check to those packs.
- [x] AC6 — A `--pack` name that no selected scope has installed exits 2 with an error naming it.
- [x] AC7 — `--scope repo|user|local` limits the check to that scope, and exits 2 when that scope has no state file.
- [x] AC8 — Without `--scope`, every scope with a state file is checked, and a scope with nothing at its state path or an unresolvable user root is skipped.
- [x] AC9 — When the selection has `checked` 0, the command exits 2 with an error saying nothing was verified.
- [x] AC10 — A state path that is a symlink, a directory or another non-regular entry, a hard-linked state file, or a state file that cannot be examined or read, is not UTF-8 or is not valid, exits 2 with an error naming the file; the state file is read through a confined, no-follow, single-link read.
- [x] AC11 — On exit 2, the error goes to stderr and stdout is empty, in both formats.
- [x] AC12 — Table output prints a header line when anything is listed, one `STATUS SCOPE PACK ADAPTER PATH` line per listed entry, then `<checked> files checked, <listed> listed`.
- [x] AC13 — In table output and on stderr, every value taken from a state file is escaped, so a control, format or separator character cannot start a new line or reorder text.
- [x] AC14 — `--format json` prints one object with `ok` (true exactly when the exit code is 0), `checked` and a `files` list of `{status, scope, pack, adapter, path}`, with values unescaped.
- [x] AC15 — The command writes no file, makes no network call, and leaves every state file byte-identical.
- [x] AC16 — `guides/_shared/reference/agentbundle.md` has a `verify-installed` section stating the flags, the three statuses, exit codes 0, 1 and 2, a CI example using `--pack`, and that the check trusts the state file in the checkout: an edit that also rewrites or removes its recorded entry passes, an unrecorded file is not checked, and an integrity guarantee needs required review of state-file changes.
- [x] AC17 — `version.py`, `pyproject.toml`, `CHANGELOG.md` and `README-pypi.md` carry the next minor version above `main`'s agentbundle version at merge, and a changelog fragment names it.
- [x] AC18 — `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy`, `make precheck` and `python3 -m pytest packages/agentbundle/tests/ -q` exit 0.

## Follow-ons

none

## Assumptions

none

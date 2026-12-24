# Plan: agentbundle verify-installed

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packages/AGENTS.md` and `packages/agentbundle/AGENTS.md` (version bump, test homes, UTF-8, symlink skips); `docs/guides/how-to/cut-a-package-release.md` (a new command needs a release).

## Approach

Move the per-scope state-file locations out of `list-installed` into a shared helper, then walk each selected row's recorded files and classify each one with the confined hash helper.

## Design (LLD)

- **Scopes.** `state_locations(root, scopes)` in `commands/_common.py` yields `(scope, base, state_path)`: repo is `<root>/.agentbundle-state.toml`, local is `<root>/.agentbundle-local-state.toml`, and user is `<user root>/.agentbundle/state.toml` via `scope.resolve_user_root()`, skipped when that root is unresolvable. `list-installed` keeps its skip-with-warning on a bad state file; `verify-installed` exits 2.
- **State path.** `os.lstat` decides only absence: `FileNotFoundError` means no state file, and any other error is a refusal. The bytes are then read with `read_confined_regular_file(base, state_path)`, which refuses a symlink, a non-regular entry and a hard link, and parsed by `config.parse_state_text`, the text half of `load_state`. `ConfigError`, `UnsafeContentError`, `OSError`, `UnicodeDecodeError` and `ValueError` are refusals.
- **Classification.** An entry whose SHA is not a 64-character lowercase hex string is `unverifiable` without reading. Otherwise `sha256_confined_regular_file(base, base / relpath)`: an `UnsafeContentError` caused by `FileNotFoundError` is `missing`, any other `UnsafeContentError` or `OSError` is `unverifiable`, and a digest unlike `PackState.file_sha(relpath)` is `changed`. The helper already refuses escapes, symlinks in any part, non-regular files and hard links.
- **Escaping.** Table lines and stderr messages pass state-derived values through `catalogue_tooling.diagnostics.escape_rendered_value`; JSON stays raw, JSON-escaped.
- **Order.** Rows sort by scope, pack and adapter, and files by path.

## Tasks

### T1 — Shared scope locations

- **Spec mapping:** groundwork for AC5.
- **Verification mode:** Behavior pin — the existing `list-installed` suites stay green.
- **Depends on:** none
- **Tests:** `tests/unit/test_list_installed_status.py`, `tests/unit/test_list_installed_cmd.py`.
- **Done when:** both pass with `list_installed.py` calling the helper.

### T2 — Command, tests and docs

- **Spec mapping:** AC1–AC12.
- **Verification mode:** TDD, red before green, plus mutation proof on each status branch, the zero-coverage refusal and the escaping.
- **Depends on:** T1
- **Tests:** `tests/unit/test_verify_installed.py`; version pins and gates.
- **Done when:** tests and gates pass.

## Changelog

- 2026-12-23: owner chose a new `verify-installed` command for #1828.
- 2026-12-23: approved after two shaping rounds and a spec-stage security review.

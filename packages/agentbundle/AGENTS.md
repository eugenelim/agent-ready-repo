# AGENTS.md — `packages/agentbundle/`

Applies to `packages/agentbundle/`. Inherits the root `AGENTS.md`. Scope-specific deltas only.

## Package boundary

`agentbundle` is the catalogue engine and public CLI. Edit source inputs, not its
packaged scaffold or adapter projections. See `AGENTS.local.md` for release context.

## Package-specific traps

- Concurrent-install assertions may race on Windows; skip that focused test there.
- Normalize CRLF before byte comparisons of checked-out text.
- Use `Path.as_uri()` for `file://` URLs; string formatting makes broken Windows URLs.
- Prefer library APIs over subprocess wrappers; a justified Semgrep suppression belongs
  on the line the rule anchors.
- Force UTF-8 in subprocess environments to avoid `UnicodeEncodeError`.
- Skip symlink- and execute-bit-dependent tests where the platform lacks them.
- Detect a filesystem root with `normalised == normalised.parent`.
- Never cite an RFC or ADR number in a shipped file: package code, its tests or the
  bundled contracts. `tests/roster/test_agentbundle_governance_markers.py` fails CI.
- An edit to `contracts/adapter.toml` updates three byte-identical copies: the
  source, `_data/adapter.toml` and an unpublished release snapshot. It also updates
  that snapshot's digest in `contracts/catalogue-spec.toml`. A spec that changes a
  contract adds a `contracts/REGISTRY.md` row.
- `make precheck` skips the roster suite. Before pushing a contract or adapter
  change, run `python3 -m pytest tests/roster tools -q -n auto` with this package on
  `PYTHONPATH`.

## Essential commands

```bash
python3 -m pytest packages/agentbundle/tests/ -q
```

## Deeper pointers

The adapter contract and catalogue schemas own format details; package tests own
runtime and projection behavior.

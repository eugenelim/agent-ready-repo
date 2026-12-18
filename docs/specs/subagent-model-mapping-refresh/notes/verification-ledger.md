# Verification ledger: subagent model mapping refresh

Execution observations for the approved plan. This file records how tasks were
verified, not new obligations.

## Release version (AC-0013), 2026-12-18

- `origin/main` (`c641b413f`) `packages/agentbundle/agentbundle/version.py`:
  `CLI_VERSION = "0.62.0"`.
- PyPI `https://pypi.org/pypi/agentbundle/json` `info.version`: `0.62.0`.
- The greater of the two is 0.62.0, so this change ships **0.62.1**.

## Catalogue specification 0.3

- `rewrite_member_ids.py --version 0.3` moved every member `$id` to 0.3.
- The snapshot under `contracts/releases/catalogue/0.3/` copies the 10 members
  and `docs-site/spec-src/catalogue/overview.md`, which is byte-identical to the
  0.1 and 0.2 page.
- `check_contract_parity.py`, `check_spec_version.py`,
  `check_release_immutability.py` and `sync_contract_inventory.py --check` each
  report ok.

## Projections

- `make build-self FORCE=1` changed only the `model` and
  `model_reasoning_effort` lines of the 6 `.codex/agents/*.toml` files. A second
  run changed nothing. `FORCE=1` skips only the dirty-tree refusal, because the
  source edits were uncommitted.

## Live checks not run

- Copilot CLI refused every prompt on the probe host ("Access denied by policy
  settings"), so the Copilot model fallback rests on the CLI reference.
- No host had Kiro, so the dotted Kiro IDs rest on the configuration
  reference's ID form. The spec's Assumptions carry both.

## Package suite

`pytest packages/agentbundle/tests -n auto` passes except two tests that fail
the same way on a clean `origin/main` checkout, so this change does not cause
them:

- `test_credentials_wheel.py::test_agentbundle_credentials_is_removed_from_installed_wheel`
  needs `pip`, which the local uv venv lacks.
- `test_direct_install.py::test_the_publisher_allowlist_refuses_invisible_code_points`
  fails on the local Python 3.14.9, whose Unicode data is 16.0.0.

## Live Codex smoke

On 2026-12-18, `codex exec -m gpt-6.2-sol -c model_reasoning_effort="medium"`
answered a one-line prompt. `gpt-6.2-astra` is refused on the probe host's
ChatGPT sign-in, so the Astra mapping rests on OpenAI's model list.

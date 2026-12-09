# Repository marketplace delivery plan

- **Status:** Done
- **Owner:** Catalogue maintainers

## Tests

1. Check the public pack roster, broker exclusion, explicit dependency versions and both indexes' relative source resolution from a clean checkout.
2. Exercise role conversion, native extension paths and parent invocation. Include missing tool controls, absent child support, denied inline execution, unknown roles and skill-name collisions.
3. Validate every package against the pinned portable schema. Mutate or remove a generated file to prove the drift check detects it. Verify the real Codex client can register a disposable marketplace and install a selected pack.
4. Run the affected exporter, route registry and marketplace suites plus repository lint and precheck. Record actual coverage separately for each host and each source type.

## Approach

| Task | Depends on | Deliverable | Verification |
| --- | --- | --- | --- |
| 1. Project roles | None | Extend the existing exporter and route contract. Declare each role's fallback in its pack. | Automated exporter and route contract tests check role policy, confined reads, native output and portable skills. |
| 2. Publish the roster | 1 | Generate both host indexes and package directories from the public user-scope roster. Show required dependencies at selection time. | Regenerate offline and compare every published file. Check source paths, excluded packs and dependency versions. |
| 3. Verify installation | 2 | Document the Git URL, host commands and prerequisites in the installation guide. | Drive a fresh Codex profile, inspect the installed package, and record the evidence available for VS Code. |
| 4. Close review | 1, 2, 3 | Reconcile the feature intent and spec with the verified implementation. | Run repository gates and independent review. Report outstanding host checks and findings. |

## Codex discovery follow-up

Drive the packaged foreground lead to the first human decision in a fresh Codex project. Exercise both G2 role procedures with separate synthetic review packets. Check unavailable controls, invalid results, timeout and forbidden writes before marking the host path verified. Rebuild both marketplace indexes and the pack after updating its version.

## Repository anchors

| Task | Verification mode | Evidence |
| --- | --- | --- |
| 1 | Goal-based check and manual role-dispatch QA | `packages/agentbundle/tests/build_pipeline/test_agent_plugin_projection.py` exercises the exporter boundary. Record parent-workflow observations in `verification.md`. |
| 2 | Goal-based check | `python3 tools/catalogue/agent_plugin_marketplace.py --check` compares the working tree with a fresh build. |
| 3 | Manual QA | `verification.md` records marketplace registration, installation, and host limitations. |
| 4 | Goal-based check | `make lint-ruff lint-mypy`, `make precheck`, and review findings recorded in `verification.md`. |

The baseline is the [route architecture](../../architecture/distribution-routes.md), [shipped portable contract](../portable-agent-plugin-projection/spec.md) and [current scope resolver](../../../tools/pack_scope.py). The [feature contract](spec.md) owns the acceptance criteria.

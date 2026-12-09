# Install a portable Agent Plugin from the repository URL

- **Status:** Shipped
- **Owner:** Catalogue maintainers
- **Risk triggers:** security-boundary, structural-interface
- **Discovery:** intent:repository-agent-plugin-marketplace
- **Constrained by:** RFC-0092, ADR-0090, ADR-0021

## Architecture change

The current [distribution architecture](../../architecture/distribution-routes.md) builds a portable package and a separate Claude marketplace. Of 22 public packs, 16 allow user scope. The portable exporter initially represents nine of those.

Six more have subagents. The remaining pack, credential-brokers, installs executables and libraries through agentbundle. The December 8, 2026 owner decision admits the six agent-bearing packs and excludes credential-brokers from this marketplace.

The published Agent Plugins specification targets version 1.0.0. The portable components are skills and MCP. A plugin declares its schema in a root manifest.

Hosts can recognize their own extension namespace. The existing closed manifest, vendored schema checks and route refusal rules remain the baseline for package validation. [Agent Plugins specification](https://agent-plugins.org/specification)

The upstream 1.1.0 working draft adds hooks and portable assets. It still provides no standard subagent component. Target 1.0.0 for compatibility with both selected hosts and validate against the matching vendored schema offline. [Upstream 1.1.0 working draft](https://github.com/agentplugins/agent-plugins-spec/blob/main/spec/1.1.0.md)

Codex supports repository marketplaces with relative plugin paths. VS Code supports portable manifests and defines Copilot agents under the com.github.copilot root directory. A standard plugin's manifest alone cannot register a multi-pack marketplace. [Codex authoring reference](https://developers.openai.com/plugins/build/plugins) · [VS Code authoring reference](https://code.visualstudio.com/docs/agents/reference/agent-plugin-reference)

## Interfaces and ownership

| Surface | Owner and contract |
| --- | --- |
| `.agents/plugins/marketplace.json` and `.github/plugin/marketplace.json` | The marketplace generator derives both indexes from the same public user-scope roster. Both resolve packages under `.github/plugins/<pack>/`. |
| `pack.metadata.agent-plugin.role-fallbacks` | Pack authors declare `inline`, `child-required` or `foreground-controller` per role. The exporter checks names, tools, collisions and declared roles before writing. |
| `com.github.copilot/agents/` | The namespace registry assigns generated-only ownership to `copilot-profile`. The exporter accepts canonical role sources and rejects authored namespace overrides. |
| `skills/<role>/SKILL.md` | The exporter adds the execution requirements and rewrites links relative to the installed role. The host must enforce context and tool restrictions. |

A Codex user runs `codex plugin marketplace add <repository-url>`, then `codex plugin add architect@agent-ready-repo`. A VS Code user adds the same Git repository as a marketplace, selects Architect and installs it. Both clients resolve a complete plugin directory in that revision.

Generate both host indexes and self-contained package trees from the same pack metadata and source. Check them into the repository so adding an ordinary Git URL works without a local build, separate publisher identity or extra branch selection. The cost is repository size and generated-file churn.

CI must reconstruct the tree and detect stale, extra and missing files. A separate distribution branch would reduce main-branch size but require tested support for cross-ref sources in both hosts.

The canonical role owns its instructions. Its declared policy controls whether the caller can use an inline skill. Prefer a registered native role, then a generic child that can enforce the role's tool and context constraints, then expressly permitted inline work.

A skill name supplies neither isolation nor tool enforcement. Missing capabilities keep the role unavailable. A self-check can produce advice while an independent-review gate stays open.

Product Engineering declares its discovery lead as a foreground controller. The canonical solo workflow already has one user-facing author who maintains the sidecar and asks the human to decide. In Codex the role skill runs in that existing session with its existing authority and consent gates.

Both discovery reviewers retain their independent execution requirement. The lead can prepare their input and receive their findings. Only the human can ratify a consent gate.

Keep external dependencies visible to users before installation. Atlassian, Figma and Linear declare credential-brokers ^0.3 and require separate broker setup for credentialed workflows.

Preserve the canonical credential lookup and failed-prerequisite behavior. Plugin installation grants no new access and triggers no broker installation.

Generate into a fresh directory so validation failures preserve the checked-in packages. To recover from a bad published revision, restore the known-good sources, bump affected pack versions, rebuild both indexes and packages, then refresh the host marketplace and update the plugin.

## Acceptance Criteria

- [x] AC1. Both host indexes resolve to the same validated portable packages in the repository revision. Derive entries from public user scope and explicitly exclude credential-brokers. Check unique identities, confined sources, completeness and consistency.
- [x] AC2. Generate each role from its canonical source with an explicit execution policy. Handle unknown roles and generated-name collisions before publishing. A host supporting the documented Copilot agent namespace can discover the projected native agents.
- [x] AC3. Exercise the parent workflow in native, child-capable and inline-only situations. A permitted inline synthesis retains its requested output. A reviewer requiring independence or an enforced tool boundary can produce a qualifying verdict only in a context meeting those requirements.
- [x] AC4. Disclose required external dependencies in discovery and provide actionable setup guidance. An absent broker leaves credentialed work blocked. The route neither obtains secrets nor runs a broker installer.
- [x] AC5. Regenerate offline, compare full output across runs, and check install discovery against a fresh host profile where the client is available. Record the client version, selected pack, and whether the test used a local source or the published URL. Document untested clients explicitly.
- [x] AC6. On Codex, drive Product Engineering to human intake using the foreground lead. At review, launch a fresh restricted session per role with bounded artifact evidence as data and no author history. Check the supported CLI and effective capabilities before sending evidence. Disable shell execution, writes, approvals, external tools, and delegation. A missing control, timeout, or invalid result leaves the gate open. Use the client's existing authentication without reading or copying its credentials.

Native Codex-only packaging and the dedicated publisher remain governed by their [original brief](../../product/briefs/codex-plugin-route-delivery.md). This change uses the portable package already served by the distribution layer.

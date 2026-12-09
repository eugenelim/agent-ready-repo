# Install a user pack from the catalogue URL

- **Slug:** repository-agent-plugin-marketplace
- **Level:** feature
- **Status:** Fulfilled
- **Accepted:** 2026-12-08. The requester approved automatic role projection with explicit fallback and excluded the broker plugin.
- **Fulfilled:** 2026-12-08 by the repository maintainer on the [shipped spec](../../specs/repository-agent-plugin-marketplace/spec.md) and [verification record](../../specs/repository-agent-plugin-marketplace/verification.md). Codex installed all 15 plugins from a Git fixture. Copilot CLI installed Architect. VS Code desktop installation and live host enforcement of role controls remain unverified.
- **Shaping-reviewed:** 2026-12-08
- **Owner:** Catalogue maintainers
- **Parent intent:** capability:first-class-distribution-routes
- **Related intents:** intent:portable-agent-plugin-projection, intent:codex-plugin-route
- **Decomposed:** 2026-12-08 spec

## Outcome

A user adds the agent-ready-repo Git URL in Codex or VS Code, chooses a pack, and installs it through the host. Both hosts can consume the same standard package. The user sees any required external dependency before choosing a pack.

## Scope

Serve public user-scope packs except credential-brokers. Its executable and library installation remains a separate user action. Atlassian, Figma and Linear each declare this broker as a prerequisite. A plugin install must neither collect credentials nor imply the broker was installed.

Generate a skill from each supported subagent and route its callers according to the role's explicit fallback policy. A host that cannot enforce a role's controls reports the unmet requirement. Only an independent reviewer can satisfy an independent review gate.

## Proof

**Riskiest assumption.** A host can resolve a role from the installed plugin and enforce its tool and context requirements. Test installation with a fresh host profile. Exercise the calling workflow with each capability available and removed. An unavailable independent reviewer must leave the gate open.

The [delivery contract](../../specs/repository-agent-plugin-marketplace/spec.md) covers discovery from a single Git source, installation of a selected package, and execution through its parent skill when the host lacks a registered agent. It also covers the difference between an installable package and a workflow whose prerequisite is missing.

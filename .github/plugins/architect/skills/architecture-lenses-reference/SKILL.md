---
name: architecture-lenses-reference
description: Route into the compiled OKF bundle `architecture-lenses` using generated indexes.
metadata:
  boundaries: [filesystem_read_untrusted]
  generated-by: compile-okf agentbundle-okf/v1
  source-path: okf/architecture-lenses
  source-digest: sha256:003d70b7ea9bcabf3bb7eee3ab637c6c10c24b694e5e7fa3be1f83600f851586
---

# Skill: architecture-lenses-reference

## Module index

Read `references/okf/index.md` first. Descend only through named child indexes
under `references/okf/`; do not load the full bundle up front. Cite the selected
normalized concept path. Deprecated or stale entries are historical data, and
deprecated procedural entrypoints must not be executed.


## Plugin role dispatch

For these roles (design-reviewer), use the native agent only when the host enforces the declared tool allowlist and required context isolation. When either guarantee is unavailable, open the same-named role skill in this plugin and apply its execution requirements before invoking the procedure. Use this dispatch wherever the workflow or a reference invokes the role.


## Copilot agent names

In GitHub Copilot CLI, dispatch this plugin's agents by their registered identifiers: `architect:design-reviewer`. The calling session launches each required agent separately. A child that needs another role returns the request to its caller. Relay consent questions to the user and resume from their answer. In other Copilot hosts, resolve the matching role in this plugin's registered agents. If it is absent, apply the role's fallback requirements.

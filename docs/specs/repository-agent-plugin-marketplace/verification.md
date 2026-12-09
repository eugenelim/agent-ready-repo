# Repository marketplace verification

## Installation on December 8, 2026

Both CLI checks used fresh profiles and the same committed Git fixture. A temporary Git URL rewrite resolved the HTTPS test locator to a local repository containing both new indexes and the existing Claude index. This exercised Git checkout and package resolution without publishing the worktree.

| Client | Observed result |
| --- | --- |
| Codex CLI 0.173.0 | Registered the Git source and installed all 15 packages. The installed Architect cache contained its standard manifest and six skills. |
| GitHub Copilot CLI 1.0.107 | Registered the same Git source and installed Architect 0.15.31. The client reported six skills. |
| VS Code | The authoring reference documents this index, manifest and Copilot extension directory. The desktop UI was unavailable for a live check. |

Both indexes resolve to the same 15 directories. Offline validation checked 15 standard manifests and 108 skill names and descriptions. The broker prerequisite appears in each affected package manifest, both indexes and the install guide. Codex CLI's available-plugin list displays identity and status fields only.

## Role dispatch

A separate QA agent exercised the generated Desk Research parent with a supplied release-policy passage. Under a modeled host with a restricted named retriever, the parent selected the native role. With only an isolated, restricted generic child available, it resolved the same-named skill and handed over the task, passage, citation and restrictions. In both cases the answer was two approvals for an emergency release, attributed to the supplied primary source. The exercise checked workflow decisions and output. Live runtime enforcement was outside this fixture.

With an enforced read-only session and no child available, the same retrieval exercise returned the cited answer and disclosed inline execution. In the Architect convergence workflow, the inline-only case stopped at the independent-review requirement and kept the gate open. The actual QA session lacked an enforced role-specific tool list. Its eligible behavior was refusal. Native and generic child enforcement in live clients remains unverified.

## Product Engineering runtime check

Codex CLI 0.173.0 ran the packaged `discovery-loop` entry point from a disposable directory with user configuration ignored. The fixture requested a community kiln booking calendar and excluded externally registered discovery agents. Codex opened the generated `discovery-lead` skill, reported that its generic child launcher could not enforce the declared tools, and stopped before G0 without launching a child.

In a separate read-only Codex session, the packaged `lean-canvas` skill requested the initiative slug. With `shared-kiln-calendar` supplied, it produced a nine-box draft inline and marked its cost and value assumptions. This exercised a standalone skill from the same package.

Copilot CLI recognized the same Product Engineering 2.1.3 directory through `--plugin-dir`. The account's Copilot policy denied the model request before role dispatch, leaving native execution unverified.

## Review

Intent review passed after the risk and parent capability were supplied. Independent implementation review found broken relative role links and an undeclared generated namespace. The exporter now rebases those links for both destinations and reserves the Copilot namespace for generated content. Security review found a host setting that could widen native tool access. Generated Copilot agents now declare `strict-tools-list: true`, and dispatch requires a host that enforces the role boundary. Security re-review passed.

Architecture, implementation and quality re-reviews passed. The collision regression builds a valid package first, then proves a newly conflicting skill name leaves every previously published file intact.

## Mechanical checks

On Python 3.14, 71 exporter, route, golden and marketplace tests plus two subtests passed in 52.26 seconds. Ruff, mypy, repository precheck and spec metadata checks passed. In a disposable copy, the freshness check accepted the original snapshot and rejected an altered Architect manifest.

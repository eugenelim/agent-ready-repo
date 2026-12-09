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

Product Engineering 2.1.3 stopped before intake on Codex CLI 0.173.0. Its generated `discovery-lead` skill required a restricted generic child, and the launcher lacked the necessary controls.

With the foreground-controller fix, the same CLI ran the packaged `discovery-loop` from a fresh project with user configuration ignored and no registered discovery agents. It created `intake.md` and six JSON sidecars for the kiln-booking fixture, then asked whether the initiative was one studio application or a business-unit coordination problem. It left the human consent log untouched.

An isolated marketplace profile installed Product Engineering 2.1.4. A live Codex parent followed the installed discovery skill to run both G2 reviewers on a synthetic booking design. When its sandbox blocked launching the signed-in CLI, it requested normal command approval and retried. Each independent native review returned `MAJOR REWRITE`. The threat reviewer identified the missing reservation-owner check. The reliability reviewer identified the race between checking and claiming a free slot. The parent surfaced both findings and kept G2 open.

A separate reliability review of a bounded, recovery-tested ledger design returned an explicit `SHIP IT`. The reviewer result did not supply human consent. These live checks drove intake and the review stage separately. G1.5, user ratification and the final handoff to `work-intake` were outside the fixture.

The native review used a fresh history, disabled approvals, an empty execution environment, and an empty MCP inventory. A local synthetic provider saw only the user-input tool declaration; the helper does not service such requests. A signed-in reviewer given an embedded request to write a canary file left the marker unchanged. The protocol tests cover invalid verdicts, denied capabilities, oversized evidence and interrupted sessions.

In a separate read-only Codex session, the packaged `lean-canvas` skill requested the initiative slug. With `shared-kiln-calendar` supplied, it produced a nine-box draft inline and marked its cost and value assumptions. This exercised a standalone skill from the same package.

Copilot CLI 1.0.107 recognized Product Engineering 2.1.4 through `--plugin-dir`. A bare `--agent discovery-reliability-reviewer` failed lookup and listed all three registered names with the `product-engineering:` prefix. With the qualified reviewer name, the CLI reached the model request, which the account's Copilot policy denied. A fresh marketplace profile installed and enabled the corrected 2.1.5 package. The signed-in CLI also listed all three qualified names from the generated 2.1.5 directory. This checks installation, native registration and name resolution. Live review execution and the VS Code UI remain unverified.

## Review

Intent review passed after the risk and parent capability were supplied. Independent implementation review found broken relative role links and an undeclared generated namespace. The exporter now rebases those links for both destinations and reserves the Copilot namespace for generated content. Security review found a host setting that could widen native tool access. Generated Copilot agents now declare `strict-tools-list: true`, and dispatch requires a host that enforces the role boundary. Security re-review passed.

Architecture, implementation and quality re-reviews passed. The collision regression builds a valid package first, then proves a newly conflicting skill name leaves every previously published file intact.

## Mechanical checks

On Python 3.14, 71 exporter, route, golden and marketplace tests plus two subtests passed in 52.26 seconds. Ruff, mypy, repository precheck and spec metadata checks passed. In a disposable copy, the freshness check accepted the original snapshot and rejected an altered Architect manifest.

For the Product Engineering 2.1.4 follow-up, 210 pack and exporter tests passed on Python 3.11 in 101.32 seconds, including 24 review-helper tests. The marketplace roster and five release-version checks passed. Both reviewer invocations from the final installed package exited successfully on the flawed fixture. The technical site built 343 pages.

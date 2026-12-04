# GitHub working-view verification

On 2026-12-03 the core and GitHub packs were installed into an isolated Codex checkout. All issues, identities, roles, approvals and Project items in this verification are synthetic.

## Source and effect checks

| Acceptance area | Evidence |
| --- | --- |
| Empty board, ancestry, cross-repository brief and same-repository brief | The exporter tests read committed Git blobs from independently initialized repositories. The feature and receiving brief each own one managed item. |
| Native depth and fan-out | The installed dated limit extract supplies both bounds. The tests exercise collapse, a full parent, overflow and single-parent restrictions. |
| Populated board, collision and replay | Provider fixtures exercise body and comment claims, duplicate or foreign claims, a lost local mapping, interrupted responses, stale confirmations and moved issues. |
| Bounded writes and existing consumers | The core and GitHub/Jira roster suites exercise capability refusal, exact confirmation, receipt persistence and existing refresh and create routes. |
| Human edit and independent Project readback | Four installed CLI cases used real policy, grant and receipt handling with a recording GitHub transport. One created an issue. The other linked an existing issue and appended a versioned comment. Two further cases changed the issue at final preflight and dropped the reply after a successful comment. Recovery used a fresh approval for the first and exact readback for the second. Each obtained a separate membership approval. Replay left one issue and one membership. |

The [recorded confirmation](verified-edit.json) contains the exact linked-issue payload, protected fields, approval binding, subsequent Project preview and recorded transport writes. Issue I_1 retained its original body “Human notes”. Its separate Project item was PVTI_1.

## First worker from each entry route

Two independent coordinator sessions received equivalent synthetic inputs. One received the requirements inline. The other received the contents of the referenced intent, brief and offline architecture. Neither received a finished worker spec. Both produced the following contract independently.

| Field | Agreed result |
| --- | --- |
| Outcome | The delivery lead exports blocked issue keys offline. |
| Input | A JSON array with a string key and a string or null blocker. |
| Output | UTF-8 CSV with one column named key. |
| Targets | src/export.py and tests/test_export.py |
| Non-Goals | Protect src/private and make no network requests. |
| Acceptance | GIVEN blocked EX-1 and clear EX-2, WHEN exported, THEN the parsed rows are the header followed only by EX-1. |

A separate subprocess fixture exercised the feature pickup command with both acquired issues and a pinned checkout. It checked source attribution, worker-contract extraction, rejection of a different repository and absent dispatch authority.

## Wave recovery

The installed brief runner first selected foundation. After the prerequisite was committed as Shipped, a fresh process selected export on brief/delivery/export. A linked worktree for brief/other/unrelated remained present. The synthetic coordinator received an open PR on that unrelated branch. The export worker explicitly acknowledged the two owned paths and left that PR to its owner. The runner returned a null grant on both invocations. No remote mutation was authorized or performed in this scenario.

# Jira working-view verification

On 2026-12-03, two synthetic Jira feature tickets reached the same first worker contract through an isolated Codex installation. The catalogue installer installed the credential, core and Atlassian packs into a temporary host. Each feature ran in its own Git repository. Every coordinator invocation started a new Python process.

## First worker contract

The linked ticket described the feature and pointed to committed intent and brief files. The inline ticket supplied its outcome, input shape, output format, boundaries and example in Jira. Both runs read the pinned offline architecture and preserved the admitted issue revision.

| Observed handoff | Linked ticket | Inline ticket |
| --- | --- | --- |
| First skill | `author-delivery-brief` | `work-intake` |
| Skill after shaping and saving the spec and plan | `work-loop` | `work-loop` |
| Eligible slice | `export` | `export` |
| Dispatch authorized by the ticket | false | false |

For each route the reviewing agent checked the requirements in the returned context before authoring the synthetic slice. Each handoff returned all six contract sections. The spec digest in both was `fd61c00496f78b12178b8ad1ce1da597abc4b684f34ff39cea6a946e7151d714`.

The outcome was a delivery lead exporting blocked story keys. The input was a JSON array with a string key and nullable blocker per story. The output was UTF-8 CSV with a key column.

The worker owned `src/export.py` and `tests/test_export.py`. Its Non-Goals protected `src/private` and excluded remote Jira reads and writes. GIVEN one blocked and one unblocked story, WHEN the lead exports them, THEN the CSV contains only the blocked key.

## Conflict and recovery

The shaping fixture recorded a network-fetch requirement that conflicted with the offline architecture. The installed helper returned the named gap and routed the ticket to intake. Identifying a semantic conflict is a shaping responsibility.

The two-wave fixture returned only `export` on first pickup. After recorded tests and review passed, a fresh process returned `export` as completed and `empty` as eligible. After the second receipt, another process returned both slices completed and selected `close-work`. These checks use synthetic gate and review receipts.

## Confirmed edit

A recording Jira transport served an existing Epic, `EX-8`. The installed projection command linked it and issued an `update-preview`. The [saved preview](verified-edit-plan.json) contains the complete prior and proposed Jira documents, including text marks, target, method and disposition. The synthetic approval returned its exact write digest, `9c0b7a7f85be48858a178b4df540bcc27a4b45326b2d6ae2164c29bc730ba2bf`.

| Observed effect | Result |
| --- | --- |
| Approved PUT | One request containing only the description field |
| Human-authored content | Original bold paragraph and summary preserved |
| Delivery fields | Label `human`, assignee `owner` and status `Doing` preserved |
| Readback and replay | Both verified the mapping. Replay sent zero additional writes. |
| Concurrent edit before preview completion | Refused with zero writes. The concurrent human note remained. |

The installed conflict, resume, normal edit and concurrent edit checks passed in 3.26 seconds. These fixtures exercise the public command and real Jira client through a local recording transport. They make zero live Jira requests.

# Turn a researched design into assigned Jira work and track delivery

- **Slug:** jira-ticket-session-delivery
- **Level:** feature
- **Status:** Fulfilled
- **Fulfilled:** 2026-12-03 — the [implementation contract](../../specs/jira-ticket-session-delivery/spec.md) records the shipped criteria and verification.
- **Accepted:** 2026-12-03 by the repository owner, following synthetic fixture validation.
- **Owner:** Atlassian pack maintainers
- **Decomposed:** 2026-12-03 spec
- **Parent intent:** capability:external-tracker-projection
- **Related intents:** capability:mechanized-delivery, intent:intent-backed-working-view

## Outcome

After desk research and architecture design finish, a delivery lead can turn the agreed slices into Jira tickets grouped by work cluster. Each cluster has a named person. The ticket shows that assignee, the worker’s progress and its next handoff. Measure elapsed time from the completed design to the first verified ticket and the fully assigned backlog, then from a session event to its verified Jira update.

## Implementation slices

| Independently demonstrable result | Existing owner and dependency | Acceptance exercise |
| --- | --- | --- |
| Create and assign the planned backlog | The delivery skill consumes a bounded, approved handoff and the Jira client creates each issue with its cluster’s account ID. | Read back the key, content and assignee for each ticket. Resume after a lost create response without duplicating issues or moving work to another person. |
| 1. Update one existing ticket quickly | Atlassian story triage and refresh. Reuse their separate write contracts. | Preview the smallest diff, confirm it, and read it back. Preserve human content, invalidate approval after relevant drift and report each partial effect. Count the simulated requests and verify the final field values. |
| 2. Launch or recover one selected ticket session | Core intake and host admission, then Atlassian adapter. Needs trusted scope, one writer and durable request binding. | Two simultaneous requests for the same launch yield one worker. After a lost acknowledgment, recover its identity or park. An unavailable host returns an actionable handoff. No permission to post is required. |
| 3. Keep the ticket current through handoff | Jira refresh processor, authorized session observations and durable write receipts. Depends on slice 2, a verified pending receipt, and trusted action and issue scope. | A restarted coordinator finds the active worker, posts a milestone once and records verified readback. A failed mirror preserves the live session. A terminal worker without acceptance leaves the ticket open. |
| 4. Release ready work across a selected backlog | Reuse the GitHub coordination contract for verified ownership and dependency evidence. Depends on slice 3. | Given a blocked chain, one independent ticket and an accepted prerequisite, dispatch only eligible work. Show owner, evidence and next action on each issue. |

## Evidence and boundaries

A prerequisite can be accepted while child work remains open. A comment recording evidence and an approved closure therefore need distinct permissions. Verify these cases with generic fixtures.

The working-view spec owns general hierarchy projection. This delivery path creates the selected design slices in one Jira project and carries each verified issue into session coordination. Jira Align, a hosted trigger and automatic merge are outside the first rollout. The [architecture](../../architecture/unattended-delivery-runner/06b-jira-session-delivery.md) defines recovery and authority.

## Validation hook

Use synthetic research and design artifacts, fixture account IDs, a mocked Jira transport and a simulated session host. Advance a deterministic clock for each operation. Record the origins, readback endpoints and assumptions for all three durations. Fail on a duplicate ticket, mismatched assignee, lost edit, false closure or unacknowledged launch. This exercise requires no accounts, live Jira writes or operator timing.

## Fixture validation

The synthetic integration exercise starts with a verified issue edit, loses a host acknowledgment, recovers the original worker and verifies the milestone through Jira readback. A held prerequisite blocks dependent work while an independent issue proceeds. Acceptance pinned to the current revision releases the dependent. The [implementation spec](../../specs/jira-ticket-session-delivery/spec.md) owns the delivery evidence.

The [automated design-to-ticket benchmark](../../specs/jira-ticket-session-delivery/notes/cluster-benchmark.md) verifies both cluster assignments and all three timing endpoints with synthetic inputs.

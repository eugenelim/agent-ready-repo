# Deliver repository work from a Jira Software ticket

- **Slug:** jira-ticket-session-delivery
- **Level:** feature
- **Status:** Accepted
- **Accepted:** 2026-12-03 by the repository owner, following synthetic fixture validation. Live pilot measurements are a separate follow-up.
- **Owner:** Atlassian pack maintainers
- **Parent intent:** capability:external-tracker-projection
- **Related intents:** capability:mechanized-delivery, intent:intent-backed-working-view

## Outcome

A delivery lead can make a verified ticket update, start an eligible agent session for that work, and find its owner, blocker or acceptance evidence from Jira. A repeated request recovers the same handoff.

## Implementation slices

| Independently demonstrable result | Existing owner and dependency | Acceptance exercise |
| --- | --- | --- |
| 1. Update one existing ticket quickly | Atlassian story triage and refresh. Reuse their separate write contracts. | Preview the smallest diff, confirm it, and read it back. Preserve human content, invalidate approval after relevant drift and report each partial effect. Compare elapsed time and operator turns against the manual task. |
| 2. Launch or recover one selected ticket session | Core intake and host admission, then Atlassian adapter. Needs trusted scope, one writer and durable request binding. | Two simultaneous requests for the same launch yield one worker. After a lost acknowledgment, recover its identity or park. An unavailable host returns an actionable handoff. No permission to post is required. |
| 3. Keep the ticket current through handoff | Jira refresh processor, authorized session observations and durable write receipts. Depends on slice 2, a verified pending receipt, and trusted action and issue scope. | A restarted coordinator finds the active worker, posts a milestone once and records verified readback. A failed mirror preserves the live session. A terminal worker without acceptance leaves the ticket open. |
| 4. Release ready work across a selected backlog | Reuse the GitHub coordination contract for verified ownership and dependency evidence. Depends on slice 3. | Given a blocked chain, one independent ticket and an accepted prerequisite, dispatch only eligible work. Show owner, evidence and next action on each issue. |

## Evidence and boundaries

A prerequisite can be accepted while child work remains open. A comment recording evidence and an approved closure therefore need distinct permissions. Verify these cases with generic fixtures.

The existing working-view spec owns creating and linking missing Jira issues. This feature starts from an existing or projected issue. Jira Align, a hosted trigger and automatic merge are outside the first rollout. The [architecture](../../architecture/unattended-delivery-runner/06b-jira-session-delivery.md) defines recovery and authority.

## Validation hook

Pilot the same ticket edit, launch and handoff manually and through the skill. Record elapsed time, confirmations, duplicate workers or comments, and whether a teammate can locate the proof from Jira. Fail the pilot on duplicate dispatch, lost human edits, false closure or a claimed launch without host evidence. Choose a speed target with the adopting team after measuring its baseline.

## Fixture validation

The synthetic integration exercise starts with a verified issue edit, loses a host acknowledgment, recovers the original worker and verifies the milestone through Jira readback. A held prerequisite blocks dependent work while an independent issue proceeds. Acceptance pinned to the current revision releases the dependent. The [implementation spec](../../specs/jira-ticket-session-delivery/spec.md) owns the delivery evidence.

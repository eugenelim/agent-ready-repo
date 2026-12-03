# Jira story assistance and delivery reporting

- **Status:** In progress
- **Owner:** Atlassian pack maintainers
- **Plan:** [Implementation plan](plan.md)
- **Intent:** [Story assistance and delivery impact](../../product/intents/FEAT-0038-jira-ai-assistance-and-delivery-impact.md)
- **Brief:** none

## Outcome

A delivery lead can trace value-team, team and epic progress to individual Jira stories. The report identifies the evidence for assistance, delivery and any recorded business outcome.

## Acceptance criteria

- **AC-0001.** A session can propose an assistance indication on one story. Its approved write adds a tag while preserving a concurrent human label change. A repeated stale approval sends no second write. Readback verifies the indication.
- **AC-0002.** An offline report joins scoped issue and flow exports. A dated membership map determines the value-team view. Combined totals count one story identity per site and immutable ID. Missing or stale mapping discloses the affected scope and withholds its comparison.
- **AC-0003.** Each eligible story shows its literal tag, classification and evidence. Five synthetic stories with six memberships produce four completions, three classified, two assisted and two unknown. Both shares retain their denominators. Missing or contradictory evidence stays unknown.
- **AC-0004.** Epic and team drill-downs show status, work in progress, blockers and distinct completion counts. Completed samples describe cycle and rework where measured. Distribution statistics disclose sample size and respect the existing floors. A recorded business outcome carries baseline, later value, unit and source. Markdown and JSON expose the same evidence.

## Boundaries

Inputs are local exports from the same Jira site, reporting window and scope. The report has no service credentials. Stored issue text cannot set output paths, supply approvals or direct tools. An observed cohort difference alone cannot establish causation or individual productivity.

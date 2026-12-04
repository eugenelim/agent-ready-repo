# Jira and GitHub delivery reporting verification

Two independent Codex installations read synthetic provider responses. The Atlassian installation included its credential-broker dependency. The GitHub installation contained the GitHub pack. Neither installation needed the other provider, an agent session or write permission to report.

## Agreement and time

The architecture review checked positive and negative examples for state, assignment, blocking and elapsed time. A third-system tabletop check used a task list with an assignee, dated work start, prerequisite and acceptance event. All four definitions could be evaluated without Jira or GitHub fields. This was a document review.

The roster agreement fixture derives native issues from synthetic work identities with independently declared expected readings. Each provider matches the expected identity, state, assignees, blocker and elapsed time. A second organization’s provenance is rejected. Backlog and an open prerequisite coexist without adding a completion. The floor fixture checks exact membership with and without intent filtering, and lists excluded or unresolved work.

Both providers exercise sample sizes 4, 5, 10, 11, 28 and 29. Each exposes only the supported percentiles. The fixture at zero returns current state. Tests cover missing starts, reopened work, window-end exclusion and team boundaries. A cache-hit test verifies the original Jira acquisition timestamp. The legacy JSON aggregate preserves its percentile keys and counts.

## Installed reports

The normal Jira entry point is `python -m flow_metrics delivery-report`. The GitHub entry point is `python intake_adapter.py delivery-report`. Both ran against their own snapshot and scope-bound provenance, in JSON and HTML modes. The recorded selection was acquired June 30, 2026 at 12:00 UTC. The June 1–30 UTC half-open window returned 14 stories, 13 completions and one open blocker. The two epics contained five and nine stories. Ten stories carried the assistance tag. Tag counts describe recorded use. No time savings were inferred.

The guide screenshots show the HTML emitted by those installed commands. Browser checks verified the report heading, all 19 table rows and viewport containment at 1440 pixels. The [Jira guide](../../../../guides/atlassian/how-to/measure-flow-and-dora-metrics.md) and [GitHub guide](../../../../guides/github/how-to/refresh-tracked-work-from-github.md) explain selection, grouping and coverage.

## Boundaries

The provider tests drive synthetic Jira and GitHub responses, missing board access, incomplete timestamps and scope mismatches. The bridge tests read established mappings after a verified issue operation. A projection receipt alone supplies neither a start time nor an accepted delivery event. The verification used no private organization data and made no live tracker changes.

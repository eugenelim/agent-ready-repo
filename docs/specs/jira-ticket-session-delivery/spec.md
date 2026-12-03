# Jira ticket session delivery

- **Status:** Shipped
- **Owner:** Atlassian pack maintainers
- **Plan:** [plan.md](plan.md)
- **Brief:** none
- **Intent:** [Jira ticket session delivery](../../product/intents/FEAT-0037-jira-ticket-session-delivery.md)
- **Discovery:** intent:jira-ticket-session-delivery
- **Shape:** integration
- **Risk triggers:** security-boundary, persistent-representation, structural-interface

## Outcome

A team can create assigned issues from completed research and design, update one selected issue, start or recover its worker and hand off eligible work. Each action requires its own authority. The foreground pilot covers one trusted clone and one selected session host.

## Acceptance Criteria

- [x] **AC-0001.** An approved field plan reads back its exact fields. Drift prevents a stale edit. A failed readback reports uncertainty.
- [x] **AC-0002.** A durable claim shared across worktrees grants one dispatch per authorized request and prevents two writers owning the same ticket or workspace. Only host evidence acknowledges or releases a worker. A lost reply requires lookup or a manual handoff.
- [x] **AC-0003.** A separately confirmed milestone produces a durable receipt and verifies the exact Jira comment. A failed readback preserves the session. Unknown writes park. Worker exit alone cannot close the ticket.
- [x] **AC-0004.** A bounded dependency selection uses acceptance proof pinned to the current revision. Cycles, missing edges, holds and stale evidence block affected issues. Independent work remains eligible.

- [x] **AC-0005.** A cluster plan binds the completed research and design references, Jira destination, cluster owners and ticket contents. One approved plan creates the selected issues. A readback must verify each issue and its owner before counting it. Concurrent or interrupted attempts cannot blindly repeat a create.
- [x] **AC-0006.** An unattended synthetic run measures elapsed time from handoff to the first verified ticket, handoff to the fully assigned backlog, and a session event to its verified progress update. At least two clusters have different synthetic assignees. A progress comment preserves ownership.

## Verification

Run the Atlassian tests, the installed skill helpers against temporary Git worktrees, catalogue checks and the documentation build. Use synthetic Jira responses for deterministic drift, lost replies and partial failure. The timed scenario substitutes a deterministic clock, synthetic accounts and simulated permission grants. The measured endpoints are verified reads.

## Write authority for milestones

The verified-comment mode requires the shared runtime's pending receipt, exact issue and profile binding, a granted comment capability and a fresh confirmation for the payload. Preserve the unresolved milestone identity across source revisions. Work intake owns lifecycle admission. This operation posts one comment and cannot repair a projection, edit a brief or change an issue's workflow state.

These checks implement the comment-path subset of [trusted inputs](../../product/intents/tracker-refresh-trusted-authority-inputs.md) and [result contracts](../../product/intents/tracker-writeback-result-contracts.md). The general result vocabulary and child-scope repair checks have independent owners.

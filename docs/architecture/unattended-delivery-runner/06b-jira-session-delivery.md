# Jira Software delivery from a foreground session

Draft extension of the [tracker adapter contract](06-tracker-integration-and-authority.md) for a team that already has Jira issues.

The Atlassian pack reads and edits Jira. Core routes repository work. The selected host owns the worker and its workspace.

A person can request one approved edit without starting a session, or start one eligible session without granting ongoing mirror rights. The existing Jira Software projection spec owns creating missing issues for canonical intents.

| Handoff | Decision and durable evidence | Recovery |
| --- | --- | --- |
| Select and edit | Pin the approved site, project, issue identity, repository and acting account. Read current fields and available transitions. Reuse the shipped content-preserving preview and exact approval for story edits. A comment and a transition are separate operations. | Recheck revision and intended fields before effect. Read back each authorized effect. On conflict, show a fresh preview. When a reply is lost, reconcile the pending receipt before retrying. |
| Admit and start | Use the normalized intake and repository gate for the chosen work. A ticket body, label, assignment or PR link alone grants no launch. Bind a durable launch request to issue identity, accepted revision, repository, host, and intended workspace. Atomically claim the request before dispatch. | Recheck hold, eligibility and current owner at dispatch. Concurrent callers reuse the claim. A timeout requires host lookup by request identity. If unsupported, park as uncertain. An intentional new run needs a fresh request and an available writer slot. |
| Track and hand off | Record host acknowledgment, full session identity, worktree and observed revision. Link the authorized, audience-safe handoff to the issue. Relay only milestone, blocker, evidence and next action. Keep private session content in the host. | If the host cannot launch, return a manual handoff. If it starts but Jira fails, retain the session. Retry a verified failed mirror only under a fresh authorized receipt. An unknown effect parks for the operator. A hold stops new dispatch and initiates host reconciliation. Record a worker exit separately from accepted delivery. |
| Release dependants | Recheck the prerequisite and target revision against acceptance evidence before releasing a dependent. A human can accept a foundation with its child issues still open. | Unknown edges or cycles hold affected work. A new revision invalidates stale proof. Independent ready work may proceed. |

For slice 2, the foreground runner owns the launch claim. The pack's local claim store serializes admission across worktrees in the common Git directory. The [runner lock design](03c-run-chain-locks-and-process-boundary.md) defines the separate controller path.

On restart, a matching claim resumes reconciliation. A reused ID with different inputs is refused.

Lock expiry alone cannot prove a worker stopped. Limit the pilot to one repository clone and one host with a verified writer slot. Other clones or hosts require a separate admission mechanism.

The runner records the claim and dispatch decision together in one atomic claim-store update on a local POSIX filesystem before returning the single dispatch permit. A replay after that transaction always requires recovery, even if the original caller crashed before invoking the host.

Look up the original request ID on the selected host. A confirmed session can be acknowledged and resumed. An unresolved dispatch stays reserved for operator reconciliation.

The existing GitHub pack's coordinate mode supplies precedent for verifying the selected project and session, one acknowledged writer, dependency ordering and the manual-relay fallback. Its PR checks and merge permissions remain with GitHub.

The Jira profile supplies its own transition and write capabilities. Foreground launch keeps the first slice usable without a listener. A hosted Jira agent or standing poller needs separate deployment and authorization.

See the [cross-platform survey](../../../jira-agent-delivery-survey.md) and [delivery slices](../../product/intents/FEAT-0037-jira-ticket-session-delivery.md).

## Delivery reporting from the same issues

The proposed read-only delivery mode groups stories by value team, delivery team and Epic. Acquisition owns the bounded Jira snapshot and its scope mappings. The report consumes that snapshot offline.

A story row carries the site and issue identity, Epic, team membership basis, observation time, delivery status, recorded assistance and evidence available to the reporting audience. Deduplicate across scopes and mark an incomplete acquisition or unknown membership before aggregating. An explicitly approved label edit belongs to the write path above.

A launch or successful PR supplies delivery evidence. Only the configured assistance marker or an explicit classification establishes recorded assistance. Show unknowns and sample sizes beside cohort measures.

Keep observed differences separate from independently measured impact. The [reporting intent](../../product/intents/FEAT-0038-jira-ai-assistance-and-delivery-impact.md) defines the fixture and rollout slices.

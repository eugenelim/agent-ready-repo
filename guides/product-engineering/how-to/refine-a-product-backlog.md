---
title: Create and refine a product backlog
summary: Build an intent tree, revise the next feature after design review, and use pilot results to decide what to build next.
pack: product-engineering
kind: how-to
---

# Create and refine a product backlog

Use one outcome to build a backlog you can revise as design and delivery reveal what users need.

## Create the first branch

If Git owns your requirements, follow [Create and refine a repo-origin backlog](refine-a-repo-origin-backlog.md). For tracker-owned shaping, [install Product Engineering](../../_shared/how-to/install-packs.md) and add a declaration to trusted team guidance, for example “Use tracker-owned shaping in Linear for the product team.” Bind the selected tracker workspace to its authenticated connector. Give your agent session read access to the chosen issue through an authenticated tracker connector, CLI, or API. For a tracker-owned backlog, put the outcome, success measure, and assumptions in the strategy issue. You can shape it and start a native agent session before creating a repository intent or committing a file. In this example, workspace owners need to spend less time managing old exports. Start with this prompt.

```text
Frame the strategy of reducing export cleanup time. What assumption should we test with workspace owners first?
```

Record the outcome and the test in the strategy intent. If the bet survives, decompose it into capabilities. Frame and test the retention capability before cutting its first feature. Give each child its parent's intent reference. The example branch looks like this.

| Level | Backlog entry | Evidence to collect |
| --- | --- | --- |
| Product strategy | Reduce time owners spend managing old exports | Minutes per workspace each month |
| Capability | Let owners control export retention | Owners can apply their retention policy |
| Feature | Let owners set a default expiry for new exports | New exports receive the chosen expiry |

## Refine the backlog after design

Suppose the design review finds that existing exports lack the metadata needed to calculate expiry. Ask for a revised cut.

```text
Keep new exports in the first feature. Where should we track the separate outcome for owners of existing exports?
```

Keep the first feature scoped to new exports. Add “Let owners review and expire existing exports” as a sibling under retention. Link the design finding to both entries. Frame and de-risk the first feature. If it survives, decompose it into a delivery contract and use the tracker launch below or hand it to [Core intake](hand-an-intent-to-build.md) for a repository spec. Set an acceptance check: a new export receives the workspace default while existing exports keep their expiry. Build and test that slice after approval. Leave the sibling open until owners confirm the need.

## Start work from your agent session

Open your usual agent in the delivery repository and give it the issue URL or key. With authenticated read access, it can look up the issue and start the requested work in that same session. This route requires neither a tracker-native coding agent nor a repository intent file.

```text
Look up Jira issue DEMO-42 and its parent capability. Use the issue’s accepted criteria for default expiry on new exports. Start that slice here in the workspace service, following this repository’s delivery checks.
```

Record the issue ID and accepted revision or scope in the handoff. If the issue changes during the run, review material scope changes before continuing. For reconciled intents, resolve any conflicting acceptance criteria first.

## Delegate from the tracker

You can also use the tracker's enabled agent integration to launch a session. Before delegation, verify who can read the session and resulting PR, including any work-item comments sent automatically. Share only the approved fields needed for the slice. If the integration would send a secret or restricted ancestor details, withhold the launch until the content and audience are safe. Select the delivery repository and record the agreed scope. For example:

```text
Implement default expiry for new exports in the workspace service. Existing exports keep their expiry. Link the resulting pull request to this feature.
```

| Tracker | Build the tree | Optional native launch |
| --- | --- | --- |
| GitHub Issues | Apply `intent:product-strategy`, `intent:capability`, and `intent:feature` to the corresponding issues. Nest them with sub-issues. | Delegate the feature issue to Copilot.[^github] |
| Jira Cloud | Check the site's work-type hierarchy. Where enabled, use an epic, standard item, and subtask, recording the intent level on each. | Open **Agent sessions → Start work** and select Jira Coding Agent.[^jira] |
| Linear | Label each issue and set its parent. | Delegate the feature issue to the installed agent. Use the same session for follow-up prompts.[^linear] |
| Azure Boards | Map the levels to your process's work item types and use Parent/Child links. | On the feature work item, select **Create a pull request with GitHub Copilot**, then choose a connected GitHub repository and branch.[^azure] |

To inspect the backlog without changing it, ask:

```text
List unparented capability and feature intents in our project. Separate confirmed missing parents from unexpected parent levels and items you cannot verify. State which pages and teams you could read.
```

In Jira Cloud, use this JQL query with your project key to find candidates:

```jql
project = DEMO AND labels IN ("intent:capability", "intent:feature") AND parent IS EMPTY
```

Check the project’s create metadata before interpreting the results. For an Epic → Task → Sub-task tree, a Task can be a genuinely unparented capability if its Parent field is optional. A Sub-task requires a parent at creation. To test missing-parent detection in that setup, create the capability as a Task, find it with the query, then attach it to the strategy Epic. Verify the edge by reading the Task’s Parent field. If the parent cannot be read, report its visibility as unknown.

In Azure Boards, an Agile project can represent strategy → capability → feature with **Epic → Feature → User Story**. Tag each item with its intent level. In **Work items and direct links**, filter the source by project and capability or feature tag. Choose the **Parent** link and **Only return items that do not have matching links**. Leave parent type unrestricted so a parent of an unexpected type does not look missing. This excludes strategy roots and lets you review wrong-level parents separately.

For an API-driven session, the corresponding WIQL link type is `System.LinkTypes.Hierarchy-Reverse` with `MODE (DoesNotContain)`. Read the response’s `queryResultType`: this missing-parent query can return a flat `workItems` list even though `queryType` is `oneHop`. After attaching the parent, read the child's `System.Parent` and rerun the query.

In GitHub Projects, show **Parent issue** for capability and feature rows. In Linear, combine those intent labels with the **top-level issues** filter. In either view, check the parent with the same account before treating a blank as a missing link. Open an existing session before retrying a launch. If acceptance criteria change during a run, compare them with the agreed scope before continuing.

## Refine the backlog after release

Suppose pilot owners set defaults successfully but still spend most cleanup time on existing exports. Use that finding to review the remaining work.

```text
Compare pilot cleanup time with the strategy target. Which open feature should move up, and what evidence supports that decision?
```

Record the pilot evidence against the capability, mark the delivered feature complete, and move the existing-export feature up for framing. If cleanup time already meets the strategy target, defer the sibling and record why. Update the team's tracker view to reflect the decision.

## Reconcile a repository copy

To edit both copies, declare reconciled shaping in trusted repository guidance. For example, “Use reconciled shaping with Jira. Share outcome and evidence, let Jira own priority, and take a Markdown snapshot at build handoff.” Bind the issue ID, repository path, last agreed field values and both revisions at that checkpoint. Ask for a comparison.

```text
Compare the issue and Markdown against our last agreed copy. Show which fields changed on each side before proposing edits.
```

A priority change in the tracker and a new evidence link in Markdown can both stand. If both edits change the expiry rule, resolve that field before dispatch. An interactive agent can propose this comparison. Applying it requires authorized, version-checked writes and confirmation of both resulting copies. For Azure Boards, start the work item’s JSON Patch with a `test` on `/rev` set to the revision you read. If another edit wins, Azure returns HTTP 412. Read the current item and compare the changes again before retrying. Core's [refresh contract](../../_shared/reference/work-intake-routing-and-lifecycle.md) governs updates to admitted artifacts.

[^github]: [GitHub agent workflows](https://docs.github.com/en/copilot/concepts/copilot-surfaces/copilot-on-github)
[^jira]: [Start Jira Coding Agent](https://support.atlassian.com/jira-software-cloud/docs/generate-code-from-a-work-item-in-jira/)
[^linear]: [Linear agent sessions](https://linear.app/developers/agent-interaction)
[^azure]: [Start Copilot from Azure Boards](https://learn.microsoft.com/en-us/azure/devops/boards/github/work-item-integration-github-copilot)

Next: [Review delivery and outcome evidence](review-delivery-and-outcomes.md).

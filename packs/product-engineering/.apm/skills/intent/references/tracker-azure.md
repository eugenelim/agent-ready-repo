# Azure Boards

Bind the organization or collection and work item ID. Record the project and work item revision. Use revision-conditional writes where supported. Re-read the parent and material ancestors as well: an ancestor can change while the child's revision stays constant.

Verify the project's backlog process. For example, map a strategy to an Epic, a capability to a Feature and a feature intent to a User Story in an Agile project. Use intent tags where the team's terms differ. Link the items through Parent/Child relations. Use a **Tree of work items** query to browse. To find candidate missing parents, use **Work items and direct links**, select the capability and feature intent items as the source, select Parent as the link type and return source items without a matching link. Include all permitted parent types in the target criteria. Check access before classifying a missing result.

For an approved feature targeting a connected GitHub repository, select **Create a pull request with GitHub Copilot** and confirm the repository and branch. Review the linked draft PR and use its existing agent channel for follow-up. The work item alone does not establish that another launch is safe. Apply the shared [launch and recovery rules](tracker-intents.md).

[Azure Boards queries](https://learn.microsoft.com/en-us/azure/devops/boards/queries/using-queries) · [GitHub Copilot from Azure Boards](https://learn.microsoft.com/en-us/azure/devops/boards/github/work-item-integration-github-copilot)

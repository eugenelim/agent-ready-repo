# Jira Software Cloud

Bind the site and work item ID. Use the issue key for display and re-read the selected shaping fields, update time and native parent before a decision. Moving a work item can change its key or the applicable hierarchy. Verify identity, permissions and type mapping again.

Check the site's configured hierarchy before mapping strategy, capability and feature. For example, a site may permit Epic → Task → Subtask. Verify that the team accepts those meanings and that the project supports those parent edges. An intent label preserves the intended level. A generic issue link cannot prove a native parent. Where the hierarchy lacks a required rung, report the gap and retain a readable reference until the team chooses a supported mapping.

For missing parents, filter by the team's capability and feature labels, then inspect the Parent field and parent visibility for each candidate. A subtask with a hidden parent needs a visibility check. Count intentional strategy roots separately.

On a permitted feature, open **Agent sessions → Start work**, select the configured agent and target repository, then record the returned session identity. Selecting several repositories can create a session per repository. Reopen the existing session for follow-up. Apply the shared [launch and recovery rules](tracker-intents.md) before any automated action.

[Jira parent field availability](https://support.atlassian.com/jira/kb/parent-field-is-not-showing-on-a-few-issue-types/) · [Jira agent sessions](https://support.atlassian.com/jira-software-cloud/docs/generate-code-from-a-work-item-in-jira/)

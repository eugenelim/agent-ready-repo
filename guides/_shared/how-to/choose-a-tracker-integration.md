---
title: Connect your tracker
summary: Bring work from Jira, Linear, or GitHub into the repository as a spec or brief, without writing back to the tracker.
pack: _shared
uses: [core, atlassian, linear, github, product-engineering]
kind: how-to
---

# Connect your tracker

Install the pack for your tracker, then name an issue, and your agent reads it. Intake never writes to the tracker.

## Pick your tracker

Install `core` plus the pack for your tracker (see [Install packs](install-packs.md)), then use the matching request:

| Tracker | Pack | First request |
| --- | --- | --- |
| Jira | `atlassian` | `Intake Jira issue PROJ-123 as repository work.` |
| Jira Align | `atlassian` | `Intake Jira Align Feature 4521 as repository work.` |
| Linear | `linear` | `Intake Linear issue LIN-123 as repository work.` |
| GitHub | `github` | `Intake GitHub issue 123 as repository work.` |

GitHub also needs the [`gh` CLI](https://cli.github.com), signed in.

## Run the first intake

Ask your agent, adding "Start read-only" so nothing is written:

```text
Intake Linear issue LIN-123 as repository work. Start read-only.
```

The agent reads the item and decides from its content, not its type, whether it becomes a spec, a brief, or a bug fix, and asks before it writes anything.

## Keep planning in the repository

If you shape work in the repository and want the tracker to mirror it, install `product-engineering` and ask:

```text
Decompose this intent and show me the tracker projection for its slices.
```

Choose which system owns each intent. To create and refine work on the board or start an agent session from an issue, follow the [tracker-owned backlog guide](../../product-engineering/how-to/refine-a-product-backlog.md). To shape work in Git, [project slices to a tracker](project-slices-to-a-tracker.md), and review differences before syncing, follow the [repo-origin backlog guide](../../product-engineering/how-to/refine-a-repo-origin-backlog.md).

Next, [find your first piece of work](../../core/how-to/start-a-project.md#find-your-first-piece-of-work).

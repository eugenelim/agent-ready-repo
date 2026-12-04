---
title: Refresh tracked work from GitHub
summary: Compare a repository artifact with its GitHub source, then confirm each comment, label, link, or closure written back.
pack: github
kind: how-to
---

# Refresh tracked work from GitHub

Compare an artifact in your repository with the GitHub Issue it came from, review what changed field by field, and confirm each coordination change written back to GitHub. You need [the `github` and `core` packs installed](../../_shared/how-to/install-packs.md), the [`gh` CLI](https://cli.github.com) signed in, and an artifact whose source-authority record names GitHub as its source. Intake creates that record, which notes the tracker item the artifact came from, but it leaves field ownership empty: before the first refresh you assign each field's owner, `source` or `local`, and set the approver-role policy. [Start, remember, inspect, or refresh repository work](../../_shared/how-to/use-work-intake.md#refresh-tracked-requirements) covers both.

## Ask for the comparison

Ask the agent to compare without writing anything:

```text
Refresh docs/specs/export-retention/spec.md from the tracker source in its source-authority record. Show every changed field and do not write back yet.
```

The agent runs `work-intake` refresh, which hands the GitHub side to the `github-refresh` skill, and shows each changed field. Nothing changes locally until you decide each one.

## Confirm a write-back

Ask for a GitHub change only when you want one, and name it:

```text
Add the reviewed pull-request link to the linked GitHub issue. Show the destination, action, and target, then wait for confirmation.
```

For an artifact acquired from a tracker, the skill supports five coordination changes: a comment, a trace link (a comment carrying a link into the same repository, such as the artifact), a pull-request link, a status label, and closing the issue. Each one needs its own fresh confirmation. The agent records a pending receipt, a local note that the change is about to be made, before it calls `gh`, uses your signed-in `gh` CLI, and does not retry a failure on its own. The repository and host come from trusted configuration; text inside an Issue never selects them.

## What GitHub refresh never rewrites

GitHub refresh never rewrites an Issue's title, description, or body, or a pull request's title or body. For a tracker-origin issue, it can add a comment, a trace or pull-request link, a status label, or close the issue. Each one is shown first and confirmed on its own, so there are no keep, append, or replace choices, no saved prior-value file, and no undo to run. If you ask the agent to rewrite a description, it offers a comment instead.

A GitHub refresh creates nothing under `~/.agentbundle/tracker-write-back/`. That folder is used by the Jira and Jira Align update flow. If you use it, see [how to clean up its saved files](../../atlassian/work-with-jira.md#clean-up-the-saved-files).

## What this job does not do

Refreshing a tracker-origin artifact does not create another artifact, choose a repository, or change local requirements, and nothing here rewrites an Issue title, body, or requirement on GitHub. Local fields change only through your decisions in the comparison. A spec that is Implementing, or a brief that is Executing, refuses requirement refresh, and shipped requirements are locked.

Next, [intake GitHub work into the repository](intake-a-github-milestone-as-a-brief.md).

## Publish or link a feature issue

With the GitHub and core packs installed, give the agent a pinned feature intent, the repository and the selected Project. Ask it to preview the existing issue or new issue first. Review the Project membership separately. After a partial write, ask it to verify the issue and Project item before retrying.

To resume delivery, give one coordinator the issue with its described repository pointers or equivalent inline requirements. It shapes the first worker contract and resumes later waves from the brief and accepted evidence. Shaped updates appear as versioned issue comments, preserving the original description.

## Read delivery progress without updating issues

Ask the agent to run **delivery observation** in `github-brief-intake`. Select the repository and, for a board-specific report, its Project. Supply the fields used for value team, team and epic. Include either a known native-only selection or verified counting evidence for mixed work.

> Read our selected Project for June 1 through June 29 UTC. Show issue state, board status, blockers and elapsed time. Group progress by value team, team and epic. Produce an offline HTML report and identify the stories with the ai-assisted label.

The end of the window is exclusive. For this example use June 30 at 00:00 UTC. A merged worker PR or another Project membership adds no feature completion. If the board is inaccessible, inspect the coverage message before interpreting counts.

![Synthetic GitHub report showing epic progress, AI tag coverage and observed cycle times.](images/github-delivery-flow.png)

A tagged story, an untagged story and a story with unreadable labels belong to separate cohorts. The sample size counts stories with observed start and completion times. A waiting note retains its attribution. An evidenced open prerequisite can mark an issue blocked even while its board status remains Backlog.

## Forecast one unit from comparable completions

Save the delivery report as JSON and select one target in the same provider scope. In the target file, identify the comparable units from the same team and kind, document the comparison assumption and account for exclusions. The installed skill documents the target fields. Run the command from the reporting skill's scripts directory with paths to your files.

```sh
python intake_adapter.py forecast --report report.json --target target.json --format html > forecast.html
```

The two dates correspond to the median and 75th percentile of historical cycle times. The forecast needs 11 comparable completions with measurable durations. It preserves the sample's acquisition time and shows a fixed business date separately. A request for an initiative finish date or remaining time on active work returns the reason a range is unavailable.

![Single-unit forecast from a synthetic Github delivery report.](images/github-forecast.png)

When a request includes multiple units, the [unavailable forecast example](images/github-forecast-unavailable.png) shows the reason and the evidence required. Choose `--format json` to supply the result to a [strategic progress review](../../product-engineering/how-to/review-delivery-and-outcomes.md).

---
title: "Measure delivery"
summary: "Get cycle time, lead time, throughput, and other delivery measures from your Jira history, and compare two periods."
pack: atlassian
kind: how-to
uses: [atlassian, credential-brokers]
---

# Measure delivery

Check that your agent can reach Jira, then ask for the numbers your team cares about. The agent only reads, so your tickets never change.

## Check Jira access

Confirm your credentials work before you ask for numbers:

```text
Run the Jira access check and tell me whether my credentials work.
```

The agent runs the `jira` skill's check script. If it fails, set up your credentials first with the `credential-setup` skill, because the metrics tool never reads them itself.

## Measure a project

Ask in team language:

```text
What's our cycle time this quarter for PROJ?
```

The agent runs the `flow-metrics` skill and returns cycle time, lead time, throughput, work in progress, and related Flow Framework measures as JSON for the last 90 days. Name a different window, or a filter such as "only issues labelled ai-assisted", to narrow it. It does not report change failure rate or time to restore, because Jira does not carry deployment or incident data.

## Split out a group

To see how one group of work compares with the rest, name the group:

```text
Compare issues labelled ai-assisted against everything else in PROJ this quarter.
```

The agent adds a breakdown with the group on one side and the rest on the other.

## Roll up a program

For a program or portfolio, give its ID instead of a project:

```text
Measure delivery for Jira Align program 42 from February to April.
```

The agent joins the program's issues through `jira-align`, which must be installed and signed in.

## Compare two periods

Ask for each period, then for the comparison:

```text
Measure PROJ for Q1 2024 and Q4 2025, then write a report comparing them.
```

The agent runs `flow-metrics` for each window and pairs the results with `ai-adoption-report` into a Markdown report and a JSON file. Both periods must cover the same scope, and the earlier one must end before the later one starts.

Results are cached under `.context/flow-metrics/cache/`, so ask for a fresh run when your Jira data has changed. To measure the build loop itself, [export loop telemetry](../../core/how-to/export-loop-telemetry.md) from `core`.

Next, [report AI adoption as a delivery lead](report-ai-adoption-as-a-delivery-lead.md). [The `atlassian` skills reference](../atlassian-skills.md) lists every flag.

## Read current delivery and one window of flow

Ask the agent to run the **delivery observation** mode of `flow-metrics`. Select the Jira site and project, the reporting window with a time zone, and the fields your organization uses for value team, team and epic.

> Show the Payments project's delivery state as of acquisition. For June 1 through June 29 UTC, give me completed work, cycle times and an HTML report grouped by value team, team and epic. Show the AI-assisted tag on each story. This is a native-only project.

The end of the window is exclusive. For June 1 through June 29, use June 30 at 00:00 UTC as the end. Use the native-only declaration only when you know the project contains native work. In a mixed project, supply verified counting and intent evidence. The report lists unresolved units separately.

![Synthetic Jira delivery report showing progress by epic and the AI-assisted story cohorts.](images/jira-delivery-flow.png)

Read **Done / scope** as the current state and **completed in window** as a count of dated deliveries. Missing active-start evidence can leave a completed item without a cycle time. Median, p75 and p90 appear at 5, 11 and 29 valid durations respectively within the same team and cohort. A thin sample still shows its count and range. Compare tag coverage and observed durations with their denominators. An assistance tag alone cannot measure time saved.

## Forecast one unit from comparable completions

Save the delivery report as JSON and select one target in the same provider scope. In the target file, identify the comparable units from the same team and kind, document the comparison assumption and account for exclusions. The installed skill documents the target fields. Run the command from the reporting skill's scripts directory with paths to your files.

```sh
python -m flow_metrics forecast --report report.json --target target.json --format html > forecast.html
```

The two dates correspond to the median and 75th percentile of historical cycle times. The forecast needs 11 comparable completions with measurable durations. It preserves the sample's acquisition time and shows a fixed business date separately. A request for an initiative finish date or remaining time on active work returns the reason a range is unavailable.

![Single-unit forecast from a synthetic Jira delivery report.](images/jira-forecast.png)

When a request includes multiple units, the [unavailable forecast example](images/jira-forecast-unavailable.png) shows the reason and the evidence required. Choose `--format json` to supply the result to a [strategic progress review](../../product-engineering/how-to/review-delivery-and-outcomes.md).

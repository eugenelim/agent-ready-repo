# Design handoff to assigned Jira issues

The synthetic handoff contains four tickets in two clusters. The catalogue owner receives both catalogue tickets, and the navigation owner receives both navigation tickets. The first worker's milestone updates its own ticket and preserves the cluster assignee.

| Timing interval | Synthetic elapsed time | Completion evidence |
| --- | ---: | --- |
| Completed research and design to first verified issue | 2.56 s | GET of the first created issue confirms its approved fields and assignee |
| Same handoff to all four assigned issues | 4.84 s | Four distinct issue keys have verified assignments |
| Worker milestone to verified Jira update | 0.68 s | GET of the returned comment ID confirms its content on the worker's issue |

The [fixture](cluster-benchmark.json) supplies the completed research and design references, cluster owners and timings. The clock advances 1.80 s for handoff preparation and synthetic authorization. Each serial ticket adds 0.18 s for account lookup, 0.42 s for creation and 0.16 s for issue readback.

The worker raises a synthetic milestone 45 s after backlog verification. The progress clock starts at that event and includes 0.22 s to deliver it, 0.32 s to post the comment and 0.14 s to read it back. The scenario uses an in-process HTTP transport, fake account identities and a temporary Git repository.

Run `python -m pytest tests/roster/test_jira_refresh_processor.py -k cluster_delivery_benchmark -q` with the repository test dependencies. The intervals are scenario assumptions. Production latency and any improvement over a team's manual process require separate measurements.

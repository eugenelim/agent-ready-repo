# Jira ticket session delivery implementation

- **Status:** Done
- **Spec:** [spec.md](spec.md)
- **Mode:** full

1. Reuse the Jira approved field plan and check its observed result. Exercise readback failure.
2. Record exclusive request and workspace ownership before host dispatch. Race two callers and exercise a lost acknowledgment and an acknowledged worker exit.
3. Verify the authorized progress comment using its server identity. Preserve pending evidence after an unknown effect and test recovery.
4. Compute the eligible frontier from a pinned backlog and current acceptance records. Test a blocked chain alongside an independent item.
5. Publish the skill through the pack manifest, activation evals and technical documentation. Verify the release and review the integrated change.

| Task | Depends on | Verification mode | Proof |
| --- | --- | --- | --- |
| 1 | None | Behavior pin, AC-0001 | `packs/atlassian/tests/skills/jira/test_preserve_write_cli.py` checks enriched and mismatched GET values. |
| 2 | None | Behavior pin, AC-0002 | `packs/atlassian/tests/skills/jira-delivery/test_launch.py` races claims and exercises recovery in linked worktrees. |
| 3 | 2 | Behavior pin, AC-0003 | `tests/roster/test_jira_refresh_processor.py` exercises durable receipts, unknown effects and confirmation replay. |
| 4 | 2, 3 | Behavior pin, AC-0004 | `packs/atlassian/tests/skills/jira-delivery/test_frontier.py` exercises mixed eligibility and stale evidence. |
| 5 | 1–4 | Smoke and mechanical gates | Run `make precheck`, the pack suites and `make site-link-check`. Run both installed helper entry points in a temporary checkout. |
| 6 | 1, 3 | Behavior pin and measurement, AC-0005–0006 | Run `packs/atlassian/tests/skills/jira-delivery/test_cluster.py` for retry and readback. Run `tests/roster/test_jira_refresh_processor.py::test_cluster_delivery_benchmark` with [the timing fixture](notes/cluster-benchmark.json) for the three intervals. |

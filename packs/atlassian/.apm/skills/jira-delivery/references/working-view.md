# Project a feature onto a Jira board

Use `scripts/projection.py` to preview a repository-backed tree, create an approved feature, link an existing issue, or reconcile an interrupted create. The core work-intake runtime must be installed in the selected repository or beside the delivery skill. Jira credentials resolve through the installed Jira skill and credential broker.

The selected checkout must have the repository's configured origin and exact selected revision. Source paths must exist at that revision. Each invocation is bounded and ends when the command returns.

## Supply the tree

Export the selected tracked intent and brief at the checkout's current revision. The command derives stable identities, titles, levels, parent relationships, descriptions and rollups from the Markdown records. It reads their ancestors from the Git tree. It records the origin and selected revision for each source repository.

```text
python3 scripts/projection.py export --repository ROOT --source docs/product/intents/feature.md --source docs/product/briefs/feature.md --site https://tracker.example.test --project EX --issue-type 5 --actor ACCOUNT_ID > tree.json
```

The feature's typed identity is `intent:SLUG`, while its brief is `brief:SLUG`. The same slug can name both without colliding. `site`, `project`, the native Epic `issue_type` and acting `actor` come from the organization's approved Jira destination. Exported behavior comes from the outcome, scope, boundaries and constraints of the selected artifacts.

For a component repository's cross-repository brief, provide the solution checkout through `--source-repository SOLUTION_ROOT` when exporting and applying. Both origins and revisions must match the exported records. When paths repeat between repositories, select the source as `ORIGIN#RELATIVE_PATH`.

Every feature owned by the target repository becomes one Epic. A delivery brief owned by a different repository from its parent feature becomes one Epic at the component repository. Upper levels appear in the description's rollup. A same-repository brief has no separate representation. Specs, plans, waves, tasks, worker jobs and retries stay in the repository and coordinator records.

Preview the JSON on stdin.

```text
python3 scripts/projection.py preview < tree.json
```

The result includes the plan digest, the exact ADF create payload for each item, its stable correlation marker and its rollup. Only project, issue type, summary and description are create fields. Reject recognizable credentials and private account data in input before previewing.

## Create one approved item

The trusted repository policy and the current human session issue the shared core confirmation. The confirmation binds the exact payload digest, source revision, project, destination, profile and authority ledger. Keep the repository-owned Markdown source-authority ledger separate from the canonical intent. Use the core remote-action confirmation format, with action `create` and target equal to the Jira project key. The projection handler declares `create` under `jira-default` version `1.0`.

```text
python3 scripts/projection.py apply --repository ROOT --item FEATURE_ID --approved-digest DIGEST --authority LEDGER.md --confirmation APPROVAL.json < tree.json
```

The command searches all pages in the project before creating. A matching remote marker without a local reservation is a claim requiring reconciliation. Duplicate markers or an unlinked issue with the same title stop the item. A durable local reservation is written before the core confirmation dispatches one create. A timeout leaves the reservation pending. A subsequent invocation reads the target and can adopt exactly one matching issue with the approved content and creator. An empty search after a timeout never authorizes another create.

## Link an existing issue

Select the issue explicitly in the approved project.

```text
python3 scripts/projection.py apply --repository ROOT --item FEATURE_ID --approved-digest DIGEST --link-key EX-123 < tree.json
```

The command records the selected mapping and previews an appended projected region. The authored description and summary retain their ownership. Existing status, assignee, sprint, priority and labels are outside the projected update. The JSON result supplies `write_plan`, `write_digest` and the human-readable prior and proposed values. Confirm that per-issue write digest before applying it.

```text
python3 scripts/projection.py apply --repository ROOT --item FEATURE_ID --approved-digest DIGEST --write-plan PLAN --write-digest WRITE_DIGEST < tree.json
```

The existing Jira write guard re-reads current values, refuses stale previews, stores prior values, and verifies the affected fields. Run the same projection again to read its verified mapping. A source rename updates the existing projected item through this same preview-and-write flow. A changed projected region requires reconciliation. Human-authored ADF blocks outside the region are preserved.

The projection mapping and uncertain-create reservations live in the Git common metadata directory, shared across worktrees. Back up the repository metadata when moving the checkout. Losing the mapping requires deliberate re-linking before any new write.

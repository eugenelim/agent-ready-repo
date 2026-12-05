# Coordinate one feature from a Jira ticket

Start with the selected issue's admitted `normalized-intake.v1` JSON from
`jira-brief-intake`. The issue supplies attributed requirements. The repository
and revision are selected by the operator. Its trusted scope policy supplies
allowed code paths, protected paths and architecture references. The helper
reads files and Git metadata and prints JSON. It makes no network calls and
does not dispatch a worker.

Run the helper from the installed skill.

```bash
python scripts/coordinator.py --repository /path/to/checkout --revision FULL_COMMIT_SHA --policy coordinator-policy.json --input admitted.json
```

Keep the admitted export confined inside the selected checkout. It is a
minimized intake record, containing no credentials or raw Jira response.
Keep personal or confidential requirement content out of version control
unless that repository is approved for it.

## Select the scope once

The organization owns `coordinator-policy.json`. Commit the policy and
architecture documents before selecting the checkout revision.

```json
{
  "version": "jira-coordinator-policy.v1",
  "context_roots": ["docs"],
  "allowed_paths": ["src", "tests"],
  "protected_paths": ["src/private"],
  "architecture": ["docs/architecture.md"]
}
```

Every context file must match that revision. A changed policy, modified
architecture file, untracked context, inaccessible pointer or symbolic link
refuses pickup. An approved target can be a new file beneath the permitted
paths. Existing ancestors must pass the same confinement checks.

For a repository-backed ticket, the admitted content's `evidence` array can
carry `intent: docs/feature.md` and `brief: docs/delivery.md`. Both pointers
are required for that route. The coordinator output includes their verified
contents and hashes alongside architecture context. The next skill is
`author-delivery-brief`, with its continue mode and the selected existing
brief. A fresh session can then select the first eligible slice.

For an inline ticket, the admitted record's outcomes, constraints, behaviors
and evidence remain the requirement source. Its next skill is `work-intake`.
Pass the existing envelope through the ordinary intake and shaping route,
then use `author-delivery-brief` for a multi-slice feature. The coordinator
authors any missing detail through `new-spec`. The person does not need to
supply a second requirements manifest. Inspect architecture conflicts and
behavioral ambiguity during that shaping pass. Record unresolved choices in
`named_gaps` before attempting dependent implementation. These gaps leave
the helper's ready list empty.

## Prepare a worker contract

Before a slice enters `work-loop`, its spec has nonempty headings
`Outcome`, `Inputs`, `Outputs`, `Targets`, `Non-Goals` and
`Acceptance Criteria`. Each heading is a second-level Markdown heading.
The target section lists one repository path per bullet. Path-only bullets
in Non-Goals also become protected boundaries. Each acceptance bullet
contains GIVEN, WHEN and THEN with observable setup, action and result.

Use the normal `new-spec` authoring, approval, test and review procedures.
The helper checks document completeness, paths and source identity. Semantic
agreement with the feature and architecture is part of those existing loops.
The handoff always states `dispatch_authorized: false`. A returned next skill
does not grant credentials, choose a remote destination or authorize a write.

## Resume the generated slice records

The coordinator records its wave selection in a repository progress file.
This file references the artifacts the ordinary loops authored. Its slices
are local coordination records. They produce no additional tracker item.

```json
{
  "version": "jira-coordinator-progress.v1",
  "source": {
    "mode": "tracker-origin",
    "locator": "https://tracker.example.test/browse/EX-1",
    "revision": "2026-01-01T00:00:00Z",
    "object_type": "issue",
    "tracker_profile": {"id": "jira-default", "version": "1.0"}
  },
  "source_sha256": "SHA256_OF_ADMITTED_EXPORT",
  "slices": [
    {"id": "export", "depends_on": [], "spec": null, "plan": null},
    {"id": "empty", "depends_on": ["export"], "spec": null, "plan": null}
  ],
  "receipts": []
}
```

Commit the generated progress before selecting its revision. Run the same
pickup command with `--progress progress.json`. A ready slice without a
spec and plan routes to `new-spec`. Once those paths name complete contracts,
it routes to `work-loop`. A missing dependency or cycle refuses resumption.

After the existing loops verify and review a slice, record its receipt.

```json
{
  "slice": "export",
  "verdict": "passed",
  "review": "clean",
  "implementation_revision": "FULL_IMPLEMENTATION_COMMIT_SHA",
  "spec_sha256": "SHA256_OF_SPEC",
  "plan_sha256": "SHA256_OF_PLAN",
  "evidence": [
    {"path": "docs/verification/export.md", "sha256": "SHA256_OF_SAVED_EVIDENCE"}
  ]
}
```

The recorded implementation commit must be an ancestor of the selected
checkout. The receipt identifies the spec, plan and saved gate/review evidence.
Current target bytes must match the latest verified implementation touching
them. The helper verifies those identities and reports recorded completion.
It does not rerun the gates or attest who performed a review. That assurance
comes from the existing work-loop evidence and repository approval practice.

A fresh coordinator recovers completed slices and the next eligible wave
using the same ticket export and durable files. Changed ticket revision,
source bytes, spec, plan, evidence or unexplained target changes require
reconciliation. After every slice has recorded completion, the next skill is
`close-work`. Progress comments use the existing separately authorized Jira
delivery path.

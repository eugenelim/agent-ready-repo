# Publish and recover one GitHub working view

Use one coordinator for the feature. Its repository checkout and admitted issue
revision select the requirement source. Canonical export reads committed intent
and brief paths. GitHub account and Project permissions come from the installed
gh authentication. The provider contacts github.com.

## Preview the selected issue

Run from the installed GitHub refresh skill with a selected checkout root.
Each source argument is a trusted repository path. A cross-repository brief
can add another verified checkout through --source-repository.

    python scripts/working_view.py preview --repository ROOT --source docs/product/intents/feature.md --item intent:feature

The output shows one action, exact payload, target, payload digest and protected
fields. Create sends only a title and body. A remote correlation marker is a
candidate requiring the local mapping or pending reservation before adoption.

For an existing issue, add --link NUMBER. Preview reads the issue and shows
its immutable identity. Applying that exact payload establishes the local
mapping. A later conflicting link refuses. Issue intake continues to read.

## Apply one grant

The current session’s approval uses the shared core confirmation format.
Keep its JSON file and the repository-owned Markdown source-authority ledger
within the selected checkout. The authority has mode repo-origin, the
canonical source revision and tracker profile github-default version 1.0.
Its ownership map is empty. The repository’s .work-intake.toml supplies the
permitted approver roles.

    python scripts/working_view.py apply --repository ROOT --source docs/product/intents/feature.md --item intent:feature --approved-digest DIGEST --authority LEDGER.md --confirmation APPROVAL.json

The grant binds the exact action, target, source revision, payload digest and
destination gh://github.com/OWNER/REPOSITORY. The provider validates all local
grant inputs before sending, records a pending receipt and mapping, sends once
and verifies the result. It uses the installed core runtime. Each separate
effect needs its own confirmation.

## Add the selected Project membership

After issue creation or explicit linking, preview the membership effect.

    python scripts/working_view.py preview --repository ROOT --source docs/product/intents/feature.md --item intent:feature --operation project --project-id PROJECT_NODE_ID

Repeat with apply and the approval arguments for that preview. Readback
records the immutable issue identity and Project-item identity separately.
A replay returns the existing membership. Project access failures leave the
verified issue available and identify incomplete membership.

Use --operation parent for a declared native parent. Both issues must have
verified mappings. Readback verifies one parent. The provider checks the
recorded native limits against current remote capacity, ancestor depth and
the child’s subtree before sending.

## Return updated meaning safely

The first projection onto an existing issue and later revisions append a
versioned comment. The comment names the canonical source revision and includes
a stable operation marker. The issue body, title, labels, assignees, milestone,
workflow state and Project fields retain their ownership.

Use --operation content to review the current projected meaning. A changed
issue revision invalidates an outstanding preview. After a confirmed append,
readback verifies comment identity, content and authenticated author. Earlier
comments remain historical evidence. Resolve the current canonical revision
before using any projected requirement.

## Reconcile interrupted effects

The mapping lives in common Git metadata and is shared by worktrees. Pending
creates can adopt exactly one matching issue with the reserved author and exact
approved content. Versioned comments require the reserved issue, author and
operation identity. Recovery verifies the originally approved content even when the canonical source has moved on. A refusal before transport consumes the approval and releases the reservation for a fresh preview. An unknown effect with no matching readback stays pending.

Project membership and parent relationships reconcile independently. Empty
search results grant no permission to repeat an uncertain write. Preserve the
mapping when moving the checkout. A lost mapping requires explicit linking
before further effects.

Use `working_view.py report-evidence --repository ROOT --source PATH` to
export the verified local issue mappings for a read-only delivery report.
Pass its JSON output as the report's provenance. Each entry binds the
canonical unit to the repository, issue number and immutable issue ID.
Pending mappings create no counting evidence.

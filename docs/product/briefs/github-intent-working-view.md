# Deliver a GitHub feature from one issue

- **Slug:** github-intent-working-view
- **Status:** Shipped
- **Cut-closed:** 2026-12-03 The GitHub provider slice and its installed verification shipped together.
- **Owner:** GitHub pack maintainers
- **Parent intent:** intent:github-intent-working-view

## Outcome

A coordinator can start from an existing feature issue or publish an approved repository-backed feature into a selected GitHub Project. A fresh session can locate its next eligible deliverable and explain which prerequisite or decision holds the others.

## Delivery sequence

1. Verify the canonical source, issue identity, selected Project and existing membership. Preview one managed feature and its ancestor references. Reuse an explicitly linked existing issue on a populated board.
2. Verify issue creation, hierarchy and Project membership as separate effects. Resume a partial success by checking the missing relationship. Preserve authored content during a confirmed update.
3. Exercise repository-linked and inline issue pickup, dependency release and restart through the existing GitHub PR coordinator. A worker handoff carries the target revision, allowed edits, observable acceptance and completion evidence. Only separately approved writes update the issue.

## Spec map

| Spec | Status |
| --- | --- |
| `tracker-working-view-github` | <auto> |

## Boundaries

The GitHub organization chooses its own Project and fields. Jira supplies a tested design precedent. The implementations can run in different organizations. FEAT-0012 reads observations independently of projection permissions. [Jira Align](../intents/FEAT-0041-jira-align-intent-working-view.md) and [Linear](../intents/FEAT-0040-linear-intent-working-view.md) each own a direct implementation spec.

# Tracker refresh carries trusted authority inputs

- **Slug:** `tracker-refresh-trusted-authority-inputs`
- **Status:** Accepted
- **Accepted:** 2026-11-05 by eugenelim, lifecycle owner. A fresh independent intent-mode shaping review on 2026-11-05 returned zero MALFORMED tokens.
- **Shaping-reviewed:** 2026-11-05
- **Level:** feature
- **Owner:** eugenelim
- **Parent intent:** capability:external-tracker-projection

## Outcome

Tracker refresh receives trusted materialized-child scope, verified lifecycle and resolved capabilities, and an explicit projection-repair confirmation before any affected local or remote write.

## Boundary

- Trusted input contracts and propagation for Ready-brief refresh, remote write-back availability and enforcement, and repo-origin projection repair.
- Tracker transport implementations, general result-code vocabularies, credential acquisition, and unrelated refresh behavior remain outside this intent.

## Implementation slices

1. **Enforce the selected action at both surfaces.** Core's registry already accepts a required capability and the Jira processor checks its profile at execution. Bind the requested operation and verified lifecycle to registry resolution and to the reported availability. Prove an unavailable action is refused before a receipt or a write.
2. **Restrict a Ready brief refresh to materialized children.** Reuse the work-loop child-scope checks where their inputs agree. Prove that adding an unrelated remote child cannot expand the selected repository scope.
3. **Authorize projection repair separately.** Bind confirmation to the local projection, revision and proposed repair before taking the existing repair lock. Replaying an old confirmation after drift must leave both sides unchanged.

The three captured items retain their identities. Each slice needs security-design review. The [Jira handoff](FEAT-0037-jira-ticket-session-delivery.md) consumes only the permissions relevant to its action.

## Source

- Mode: repo-origin
- Locator: docs/specs/tracker-refresh-writeback/spec.md
- Revision: 79b23d2944ef2e4e534ae26331c4393aacd7360a
- Authority: repo-origin

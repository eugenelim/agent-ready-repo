# ADR-0188: Publish feature history independently of supervisor checkpoints

- **Status:** Accepted
- **Date:** 2026-11-29
- **Areas:** orchestration, work-loop
- **Reversibility:** high
- **Decision-makers:** repository owner
- **Supersedes:** none
- **Supersedes in part:** ADR-0144 D7,D10; ADR-0154 D4
- **Superseded by:** none
- **Superseded in part:** none
- **Related:** ADR-0187

## Context

The supervisor uses one commit chain for recovery, task completion and review provenance. Requiring that chain in published history exposes implementation bookkeeping to adopters. Replacing the live chain adds another recovery system; keeping it on the working branch and squashing the delivered result uses ordinary Git.

The owner requested correction and simplification, thorough tests and supersession of conflicting decisions. Session execution already avoids per-step commits. The remaining gap is checking a completed supervised result after its checkpoint ancestry has been squashed away.

## Decision

Publish coherent feature commits independently of the supervisor's working checkpoints.

- **D1:** Session work commits coherent reviewed changes with their tests, documentation and verification notes. A workflow status transition does not require its own commit.
- **D2:** Supervised work retains its existing checkpoint chain and local store on the working branch. Ordinary squash publication may omit that ancestry from the target branch. No new publication command or second journal is introduced.
- **D3:** A terminal checkpoint includes a portable record bound to the delivered content, modes, canonical spec and plan, and committed delivery evidence. In a checkout without the original run store, status may validate this content binding without reconstructing task history. This partially supersedes ADR-0144 D7,D10 and ADR-0154 D4 only for published read-only completion checks; live derivation, event recovery and owner-authorized history adoption remain unchanged.
- **D4:** Portable verification reports committed-records-only evidence. It grants no execution, replay, merge or signature authority. A malformed record refuses; changed bound content is stale and nonterminal. The existing sound-or-terminal status check does not fail solely because subsequent feature work makes an old publication stale.

## Consequences

The target branch can hold one useful feature commit while the original working branch retains recovery detail. A shallow clone can check published completion. Delivery records still occupy the final tree; this decision reduces history noise, not their storage.

Content hashes establish consistency with committed evidence, not who produced it. A repository writer can forge both evidence and its binding. Live attempt attestation continues to require the pinned local store. Old runs without the portable record retain their original limitations; this release does not rewrite them.

**Revisit if:** adopters need cryptographically attested publication or resumable runs after losing the original store.

## Alternatives considered

- Move every checkpoint to a separate internal chain: rejected because it changes task derivation, review budgets, concurrency and crash recovery without improving the required published history.
- Remove commits from the supervised protocol: rejected because it discards the existing recovery and attempt guarantees.
- Trust preserved terminal trailers after squash: rejected because they do not bind the final content and accepted requirements.

## Confirmation

- **Mode:** architecture fitness test
- **Signal:** real Git runs with correction and adoption publish as one commit, validate in fresh and shallow clones, reject malformed evidence, become stale on content drift and cannot resume without their original store.
- **Owner:** Core maintainers

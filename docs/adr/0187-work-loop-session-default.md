# ADR-0187: Work-loop execution defaults to the session

- **Status:** Accepted
- **Date:** 2026-11-29
- **Areas:** orchestration, work-loop
- **Reversibility:** high
- **Decision-makers:** repository owner
- **Supersedes:** none
- **Supersedes in part:** ADR-0144 D1
- **Superseded by:** none
- **Superseded in part:** none
- **Related:** ADR-0014; ADR-0184

## Context

Full-risk work inherited a commit-driven supervisor, even when a single session
could deliver the change. Per-step records and unsigned native transactions
added bookkeeping and signing conflicts. The repository already has a
verification ledger, independent reviewers and host permission controls.
The owner selected a simpler session default while retaining those controls.

## Decision

New work-loop execution defaults to the current session at either risk depth.

- **D1:** Risk chooses review depth, not execution machinery. The supervisor is
  opt-in for new work. Its protocol still governs existing admitted runs,
  parked supervisor gates and externally bound requests. Missing or corrupt
  records cannot authorize a downgrade or bypass a refusal.
- **D2:** Session work uses normal Git signing and the existing verification
  ledger for checks, full attributed reviews, dispositions and corrections.
  It creates no additional journal type or per-step commit requirement.
  Required reviews and checks remain gates; a ledger entry grants no authority.

## Consequences

Routine work has fewer files and commits. Session recovery relies on actual
repository state and the host, without claiming supervisor attempt attestation
or automatic replay. An unknown external effect must be reconciled before retry.
Existing supervised runs retain their current costs, signing constraints and
recovery limits; this decision does not migrate them.

**Revisit if:** session recovery cannot preserve a required safety boundary or
an adopter requires machine-enforced attempt attestation for ordinary work.

## Alternatives considered

- Keep mandatory supervision and implement signing and more recovery paths:
  viable, but adds machinery to the default the owner asked to simplify.
- Replace the ledger with a new append-only event store: rejected because the
  existing ledger already holds the required observations without a new schema.

## Confirmation

- **Mode:** reviewer-checked
- **Signal:** session routing scenarios preserve risk review, signing and existing run ownership; source and installed projections agree.
- **Owner:** Core maintainers

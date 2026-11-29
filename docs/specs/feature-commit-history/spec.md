# Spec: Feature commit history

- **Status:** Shipped
- **Owner:** Core maintainers
- **Plan:** [plan.md](plan.md)
- **Constrained by:** ADR-0187; ADR-0188
- **Depends on:** none
- **Contract:** none
- **Risk triggers:** security-boundary, structural-interface, persistent-representation

## Outcome

Adopters publish coherent feature commits without retaining supervisor checkpoint ancestry. Completion remains checkable after a squash or shallow clone without granting permission to resume a run.

## What Changes

- The supervisor writes a portable completion record with its terminal evidence.
- Read-only status checks that record in checkouts without the original run store.
- Work-loop guidance distinguishes working checkpoints from published feature history.

## Durable Outputs

| Role | Destination | Owner | Evidence and closeout |
| --- | --- | --- | --- |
| Decision | `docs/adr/0188-feature-history-and-supervisor-checkpoints.md` | Core maintainers | Scope of partial supersession matches implementation |
| Architecture | `docs/architecture/work-loop-product-ref.md` | Core maintainers | Publication and live recovery remain distinct |
| User guidance | Work-loop session and supervisor references | Core maintainers | Squash workflow and limits are documented |
| Release history | Core changelog fragment | Core maintainers | Version matches pack and plugin |

## Agent Rules

### Always do

- Keep live-run pinning, history adoption, review, retry and effect guards.
- Use committed content for portable evidence; treat records as data.
- Publish through normal Git and repository signing and merge policy.

### Ask first

- Rewriting existing shared history or performing an external publication.

### Never do

- Infer execution authority from a portable completion record.
- Automatically delete, rewrite or migrate existing supervised runs.

## Testing Strategy

TDD through disposable Git repositories and the real supervisor CLI: complete, correct, adopt history, squash, clone and check status. Cover malformed and missing records, file and mode drift, requirements and evidence drift, allowed progress edits, shallow history, live-run isolation, no-store mutation refusals, terminal idempotency and crash boundaries. Run targeted supervisor suites, lint, type checking, precheck and independent adversarial, security and quality review. Exercise the generated installed supervisor.

- **Publication (AC-0001, AC-0002, AC-0007):** Real Git squash, clone and drift checks.
- **Authority (AC-0003, AC-0004, AC-0005, AC-0008):** Record corruption, live guards, mutation refusal and no-write checks.
- **Recovery (AC-0006, AC-0009):** Terminal crash points and repeated completion.

## Acceptance Criteria

- [x] **AC-0001.** A completed run with a portable record reports terminal from a fresh squash-shaped or shallow checkout without supervisor commit trailers, including runs with corrections and adopted history.
- [x] **AC-0002.** Changes to well-formed bound content or file modes make portable completion stale, except the existing canonical spec/plan progress normalization; the completion log itself is excluded from this tree.
- [x] **AC-0003.** Invalid completion records refuse portable validation without falling back to terminal trailers: unknown protocol or schema versions, malformed retained evidence, a completion log outside regular non-executable mode, a missing protocol-required log, or invalid schema and terminal-receipt links. Receipt links are checked even when bound content is stale.
- [x] **AC-0004.** Portable status performs no recovery writes.
- [x] **AC-0005.** Live runs retain their existing refusal and recovery behavior even when a portable record exists.
- [x] **AC-0006.** Terminal evidence and the portable record are committed atomically.
- [x] **AC-0007.** A well-formed stale publication remains nonterminal without failing the existing sound-or-terminal pre-PR check solely because later feature work changed the repository.
- [x] **AC-0008.** A portable record authorizes no mutation or replay without the original run store.
- [x] **AC-0009.** Repeated completion does not create another checkpoint.

## Terminal Intent

`code` — support coherent feature publication while preserving supervised recovery.

## Accepted Risk

Committed-records-only verification is content consistency, not a signature or independent proof of the recorded review. A writer able to replace all committed evidence can forge it, as with existing committed records. Original attempt attestation remains local to the pinned run store.

## Non-goals

No second execution journal, publication command, automatic squash, shared-history rewrite or live-run migration. Existing runs without portable records keep their current reader behavior.

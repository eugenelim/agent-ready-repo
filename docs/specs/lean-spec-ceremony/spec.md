# Spec: Lean spec ceremony

- **Status:** Shipped <!-- Draft | Approved | Implementing | Shipped | Archived -->
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary
- **Acceptance Criteria:** none — every obligation is a rule in shipped guidance text, so its only check is a section-scoped content pin; those pins are plan material (plan T1), and Testing Strategy names the completion check.

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> `Agent Rules` and `Testing Strategy` define completion; `Durable Outputs` is
> protected after approval. `Outcome`, `What Changes`, `Follow-ons` and
> `Assumptions` are working material.

## Outcome

An author using `new-spec` on routine work gets a spec with only the steps and
criteria its risk needs, and `adversarial-reviewer` helps cut criteria instead
of adding them, including during review-repair loops. Success is a routine spec
whose every criterion traces to a behavior its Outcome names, reviewed without
manufactured findings and with separable work sent to `Follow-ons` rather than
a deferral marker, while a complex spec keeps steps 3a, 5a and 7 unchanged.

## What Changes

- Standard vs complex spec classification from the existing `Risk triggers:` and `Shape:` headers, and the standard-spec relaxations of steps 3a, 5a and 7 — `packs/core/.apm/skills/new-spec/SKILL.md` `## Proportionality`
- Criterion traceability to `Outcome`, a criterion prune before shaping review, and a limit on criteria added by review repair — `new-spec/SKILL.md` steps 4, 6 and 7
- `Always do` / `Ask first` may defer to effective `AGENTS.md` — `new-spec/SKILL.md` step 4 and anti-patterns, `new-spec/assets/spec.md`
- Over-specification check, scoped second read, premature-extraction suppression, and a Follow-ons-based criterion drift check — `packs/core/.apm/agents/adversarial-reviewer.md`

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Release history | The core pack version changes | core pack changelog fragment and `pack.toml` / `plugin.json` versions | core pack maintainer | `make precheck` core release bump check | fragment and matching versions land in the PR |

No user guide, architecture document or interface changes: the changed skill and agent files are their own current-state record.

## Agent Rules

### Always do

- Bump the core pack patch version, add its changelog fragment, and regenerate the self-hosted projections after every `.apm/` edit.

### Ask first

- Changing the bytes of a rule a shipped spec's test pins, including `new-spec` step 5a and the step 7 three-pass sentence. The owner requested narrowing when step 5a runs and the round cap for standard specs; those rule changes are settled and land beside the pinned text, not inside it.

### Never do

- Add a spec metadata header, a new skill, a new reference file, or a new script.
- Apply the step 3a, 5a or 7 standard relaxations to a spec `new-spec`'s `## Proportionality` classes as complex.

## Testing Strategy

Goal-based. Completion is `packs/core/tests/pack/test_lean_spec_ceremony.py`
carrying one passing test per bullet in the plan's `## Design (LLD)`, each
asserting every rule its bullet names, reading only the section those rules
belong in, and each red before the guidance
edits, plus the existing pin suites named in plan T1 and `make precheck`
staying green.

## Follow-ons

none

## Assumptions

- Defaulted: Process: the new-spec eval harness gains one case for the standard-spec route — default: one `evals.json` case; if wrong: add a reviewer eval case too (settled by: owner).

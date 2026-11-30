# Spec: Supervisor migration with gate records

- **Status:** Shipped
- **Owner:** maintainer
- **Plan:** [plan.md](plan.md)
- **Constrained by:** none
- **Depends on:** none
- **Contract:** none; existing migration CLI and gate record format remain unchanged
- **Shape:** data
- **Risk triggers:** security-boundary, persistent-representation

## Outcome

An owner can preview and apply an idle run's tool migration when the supervisor
store also contains its own gate records. The records remain intact and part of
the approved snapshot.

## What Changes

Recognize the exact `gates` child as reserved metadata in the migration run scan.
Keep directory confinement, the existing total entry limit, and the full-store
snapshot. Add regression tests, update the work-loop eval, and release a core patch.

## Durable Outputs

| Role | Destination | Owner | Evidence and closeout condition |
| --- | --- | --- | --- |
| Behavior | `packs/core/.apm/skills/work-loop/scripts/migrate-supervisor.py` | core maintainers | Migration regressions pass |
| Release history | `docs/product/changelog.d/` | core maintainers | Patch note names restored migration support |
| Capability proof | `packs/core/tests/skills/work-loop/test_supervisor_migration.py` | core maintainers | Real installed migration CLI preserves gate bytes |

## Agent Rules

- Use the existing confinement helpers; never follow directory or file links.
- Keep gate records opaque to migration and covered by its whole-store snapshot.
- Do not change approval authority, bootstrap validation, policy, or run identity.
- Do not migrate any real retained run, change bootstrap approval drift, or fix CI budgets.

## Testing Strategy

TDD through the installed migration CLI in disposable Git repositories, using
the existing adopter fixture and genuine records emitted by `park`.
Capture gate bytes independently before migration and compare after preview,
apply, and retry. Prove stale-preview refusal with changed gate bytes.
Check unknown entries, unsafe links, and the existing scan limit.
Run the migration suite, lint/type checks, precheck, and generated projection checks.

- **Migration and preservation (AC-0001, AC-0002, AC-0003, AC-0004, AC-0005):** TDD through the migration CLI and bounded enumerator tests.

## Acceptance Criteria

- [x] **AC-0001.** Preview and apply succeed for an otherwise valid idle run with genuine gate records beside it.
- [x] **AC-0002.** Preview, apply, and exact retry preserve every gate record byte-for-byte.
- [x] **AC-0003.** Changed gate bytes invalidate an earlier preview without changing pins or writing a migration receipt.
- [x] **AC-0004.** Unknown store children and unsafe gate or run directory links refuse without changing retained run state. Gate descendants remain confined to the Git supervisor store.
- [x] **AC-0005.** The scan retains its limit of 1,000 total children, including `gates`; 1,001 children refuse. Existing full-tree file, byte, entry, and depth bounds stay in force.

## Non-goals

No new gate schema, metadata registry, migration command, dependency, or automatic migration.

## Assumptions

The gate writer defines `agentbundle-supervisor/gates`. The existing migration
snapshot fingerprints the whole store. Both are confirmed in source.

## Terminal Intent

`code` — restore supported owner-invoked migration with gate metadata.

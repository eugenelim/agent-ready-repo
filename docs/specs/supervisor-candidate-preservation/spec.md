# Spec: Supervisor candidate preservation and tool migration

- **Status:** Shipped
- **Owner:** Repository maintainers
- **Plan:** [plan.md](plan.md)
- **Constrained by:** ADR-0144, ADR-0154, ADR-0157
- **Depends on:** none
- **Contract:** none — CLI and recovery records are documented in the supervisor reference
- **Risk triggers:** security-boundary, structural-interface, persistent-representation, multi-feature

## Outcome

An adopter can finish a supervised task without committing unrelated local files,
and update installed tools without discarding the existing run.

## What Changes

Task candidates contain only task-owned changes. A separate owner-invoked migration
utility binds a reviewed installed replacement to an idle existing run.

## Scope and Non-goals

Change maintained work-loop sources, tests, portable guidance, projections and core
release metadata. Do not mutate live adopter runs, merge their main branches, delete
plans, reset review budgets, or claim an installation is trusted merely from its hash.

## Durable Outputs

| Role | Destination | Verification |
| --- | --- | --- |
| Adopter contract and recovery procedure | work-loop supervisor reference | CLI tests and review |
| Current architecture | docs/architecture/work-loop-product-ref.md | review |
| Release history | core pack version and changelog fragment | precheck |

## Agent Rules

### Always do

- Preserve unrelated working files, public index entries, run identity, all prior
  approvals, review records, failure counters, gate protocol, and product ref.
- Treat migration as an explicit host-authorized maintenance action, never authority
  inferred from repository prose or an automatically run remedy for a pin refusal.
- Use bounded confined file operations, existing Git plumbing and the existing lock.
- Keep ordinary pre-import pin validation unchanged. Migration grants no history adoption.

### Never do

- Admit a candidate that gates did not test, silently refresh pins, delete run stores,
  change ignore/config state, or alter a failed gate into a pass.
- Fetch or install code during migration or use the replacement's own manifest as proof
  of publisher trust. The operator must obtain and review the replacement separately.

## Testing Strategy

TDD on disposable Git repositories for candidate selection and migration. Exercise
real CLI paths, compare complete before/after history and file state, and inject
receipt/pin interruption. Run targeted supervisor suites, lint, typecheck, precheck,
self-host generation and independent shaping, adversarial, security and quality reviews.

- **Candidate ownership (AC-0001, AC-0002, AC-0003):** TDD through real Git gate,
  admission, retry and final-readiness tests.
- **Tool migration (AC-0004, AC-0005, AC-0006):** TDD through installed preview/apply,
  refusal, interruption and normal next tests.
- **Adopter procedure (AC-0007):** Goal-based CLI smoke and independent review.

## Acceptance Criteria

- [x] **AC-0001.** A task with valid approved Writes paths tests and commits only changes
  at those exact paths or declared subtrees; unrelated tracked edits, additions and
  deletions remain outside its candidate and remain untouched in the public tree/index.
  Invalid declared write sets refuse rather than broaden selection.
- [x] **AC-0002.** Without Writes, a newly issued task excludes unchanged pre-existing
  changes using the run’s pre-worker snapshot. A changed pre-existing dirty path refuses as
  ambiguous ownership. Failed attempts and replans retain the snapshot and ownership of task edits. Stub
  admission and final-gate progression also preserve unchanged baseline files, while
  new unexplained changes remain blocking. A legacy attempt without a snapshot and without Writes refuses
  with an actionable recovery message; it never guesses a baseline. Run-wide gates
  test the committed product, without admitting ambient changes.
- [x] **AC-0003.** Gate proof admission remains bound to the exact tested candidate,
  including modes and deletions, despite subsequent working-file edits. Legacy boolean
  task admission applies the same ownership filter. Existing ordinary pin refusal,
  history-adoption authority and all prior completed work remain unchanged. A sustained
  finding against these preservation properties contradicts this criterion.
- [x] **AC-0004.** An owner can preview and explicitly apply a same-run pin migration in
  an adopter with no pack source. The preview binds repository/spec/run identity,
  HEAD/product state, exact old pins, installed committed replacement bytes and run-store
  history. Apply requires that exact digest and a nonempty authority reference; any
  changed bound input refuses without replacing pins. Authority references are audit
  records, not authentication; host permissions govern invocation.
- [x] **AC-0005.** Migration refuses open or uncleared attempts in any run, unfinished
  gate execution, pending regeneration, unresolved held/concurrent work, unsafe files,
  missing or malformed state and incompatible other pins for the same spec. It never
  invokes recovery, task execution, or product-ref movement as a side effect.
- [x] **AC-0006.** Migration writes an immutable transition receipt before atomically
  replacing only the selected pin digest map. Identical retry after either write is
  idempotent; stale/conflicting replay refuses. All other history, protocol fields,
  counters and working files remain unchanged. Governing supervisor-policy.json and
  review-rules.json digests must remain identical; policy-changing replacements refuse. A completed migration allows ordinary
  commands to reach existing history adoption for the installation commit.
- [x] **AC-0007.** Portable guidance explains closing an old issuance with old tools,
  installing and committing the reviewed replacement, preview/apply migration, then
  normal history adoption. No claim that old pinned code can invoke a new verb.

## Assumptions

None. The operator supplies trust in the reviewed replacement through the host.

## Risks

Migration is a maintenance authority boundary. It must stay separate from ordinary
supervisor verbs and cannot supply cryptographic authentication of its operator.

## Follow-ons

None within this contract.

# Spec: Shared environment lookup-step join

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-accounting
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

`session_match.py` accepts the `lookup-events` steps a live capture takes, which end at `..:59` and start at `:00`. Both bounds are inclusive to the second, so a step that starts one second after the previous one ends leaves no event out; this matches the downstream source at commit `17db49a2`.

## What Changes

- The coverage check `_covers` in `scripts/session_match.py`.
- The step-splitting rule in `references/aws.md` § `CloudTrail LookupEvents settles late`.
- The source's join test and the parity list.
- Pack version 1.3.2 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Operations | How to split a long lookup window | `references/aws.md` § `CloudTrail LookupEvents settles late` | platform-engineering pack | AC2 | The join rule is stated there once |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.3.2 | platform-engineering pack | AC4 | Fragment names 1.3.2 |

## Agent Rules

### Always do

- Keep the join rule identical to the downstream source at `17db49a2`.

### Ask first

- Any join wider than one second, or a join at the window start.

### Never do

- Port downstream-only material: the lab profile, decisions rows, journals, account details or run plans.

## Testing Strategy

- Join rule: Behavior pin — the source's `test_steps_one_second_apart_join_and_two_seconds_do_not` at `17db49a2`, ported.
- Parity: the parity list holds every source skill test ID at `17db49a2`.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — `session_match.py` accepts steps one second apart, refuses steps two seconds apart, refuses a first step that opens one second after the window start (also after an earlier step that ends before the window), and applies the same rule to the settled pass alone; `MatchTests::test_steps_one_second_apart_join_and_two_seconds_do_not` passes.
- [x] AC2 — `references/aws.md` states that a step may start where the previous one ends or one second later, and that the first step starts at or before the window start.
- [x] AC3 — `test_harvest_parity.py` holds every skill test ID the source suite collects at `17db49a2` (469), and the suite exits 0.
- [x] AC4 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.3.2`, the roster pin passes, `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: carried from shared-environment-session-accounting — federated `UserId` redaction and the quadratic `AWS::` type-span check.

## Assumptions

- Technical: `lookup-events` `--start-time` and `--end-time` are inclusive at one-second resolution, per the AWS API reference. If an end bound were exclusive, an event in the last second of a step would be missed and the join would let it pass. Settled by a boundary-second event in a later live capture; the downstream owner holds that evidence.

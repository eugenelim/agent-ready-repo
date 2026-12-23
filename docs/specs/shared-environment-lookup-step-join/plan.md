# Plan: Shared environment lookup-step join

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Port the source's change to `_covers`: allow a one-second step once a step has reached the window start.

## Design (LLD)

- **Why only after the window start.** The slack exists to bridge two inclusive steps. Before any step reaches the window start, a one-second slack would let the first step open one second late and drop that second's events.

## Tasks

### T1 — Port and release

- **Spec mapping:** AC1–AC4.
- **Verification mode:** Behavior pin (the source's test at `17db49a2`), plus mutation proof on the slack and its guard.
- **Depends on:** none
- **Tests:** `MatchTests::test_steps_one_second_apart_join_and_two_seconds_do_not`; parity list at 469; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- Owner approved porting downstream `17db49a2` into 1.3.2.

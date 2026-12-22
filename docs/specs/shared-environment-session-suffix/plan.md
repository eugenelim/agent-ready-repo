# Plan: Shared environment session-ID suffix length

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Change the four suffix bounds the source changes. The wider redaction shapes all build on `SESSION_PREFIX`, so they take the new range with no further code.

## Design (LLD)

- **Why one shared pattern.** `SESSION_ID_TEXT`, `SESSION_STREAM`, `SESSION_RESOURCE` and `SESSION_ID_ARN` all end in `SESSION_PREFIX`, so one bound covers every shape.

## Tasks

### T1 — Port and release

- **Spec mapping:** AC1–AC5.
- **Verification mode:** Behavior pin (the source's tests at `52306c41`), plus mutation proof on each bound.
- **Depends on:** none
- **Tests:** `SuffixLengthTests`; `WidenedRedactionTests::test_the_wider_shapes_take_a_26_character_suffix`; parity list at 468; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- Owner approved porting downstream `52306c41` into 1.3.1.

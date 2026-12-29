# Plan: Shared environment capture hardening

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean).

## Approach

Write the shape tests from the placeholder cases first, then add a rule only where a test fails.

## Design (LLD)

- **Typed attribute.** One optional `{"S":` wrapper fragment sits between each credential rule's separator and its value, so the lengths and kinds stay the flat rules' own.
- **Encoded ARNs.** A name part is a letter, digit, `.`, `_`, `-` or an escape that decodes to any name character; any other escape ends the ARN, and `/` is `%2F` or literal. Neither slash form is a name character, so each segment ends at one place and the scan stays linear.
- **Typed wrapper.** Each whitespace run in `{ "S" :` sits between fixed characters, so any indent is read once.
- **Resource type.** The keep for a resource reads the captured `ResourceType`, never the name.
- **Kept positions.** A role `UserId` follows the `principalId` rule; an `AWS::STS::AssumedRole` resource name and an encoded session ARN are session positions. A plain `LastModifiedUser` is a user name and is never kept.

## Tasks

### T1 — Port, harden and release

- **Spec mapping:** AC1–AC6.
- **Verification mode:** Behavior pin, plus mutation proof on each new rule.
- **Depends on:** none
- **Tests:** `TypedSecretTests`, `PersonShapeTests`, `CaptureShapeTests`; the ported `InMemoryRedactionTests` and `ScanGapTests` cases; parity list at 470; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- Owner approved building the generic capture-hardening changes into the pack for 2026-12-23.

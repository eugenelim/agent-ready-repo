# Plan: Shared environment review at scale

- **Spec:** [`spec.md`](spec.md)
- **Status:** Approved
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean, standard library only).

## Approach

Two independent changes that ride the 1.4.0 release with field withholding.

## Design (LLD)

- **Union.** `unexplained_events.py` reads each `--events` file as it reads one today (`action="append"`), concatenates the event lists in argument order, then collapses rows by event ID: equal parsed rows become one, differing ones refuse the call. Collapsing runs before classification, so `observer_events` counts each ID once. The 64-file cap bounds memory at 64 MiB of input. `capture.py` writes each step's stdout to `out/<n>.json`, so a reviewer passes those files directly.
- **Linear type-span test.** A profile of `scan_text` on 4,000 comma-joined session ARNs spends 18.6 of 22.5 s in the `any(...)` over `type_spans` per IPv6 candidate. Sorting the spans by start and keeping a running maximum of their ends turns each test into one `bisect` lookup: a candidate `[s, e)` overlaps a span exactly when some span starting before `e` ends after `s`.

## Tasks

### T1 — Several events files

- **Spec mapping:** AC1–AC7.
- **Verification mode:** TDD.
- **Depends on:** none
- **Tests:** three step files against one merged file; an identical repeated row across two files, as a finding, an explain-only read and an observer read; a conflicting repeated row; an oversized file among valid ones; 65 arguments; single-file output against the baseline; a pin on the `review.md` sentence.
- **Done when:** Tests pass.

### T2 — Linear type-span test

- **Spec mapping:** AC8–AC11.
- **Verification mode:** Behavior pin plus Measurement; mutation proof that an off-by-one in the bisect bound is killed by a test.
- **Depends on:** none
- **Tests:** the old overlap test kept as a test oracle and compared over seeded random span sets; the existing suite unchanged; the best-of-5 ratios for `scan_text` and `redact_text`.
- **Done when:** Tests pass.

### T3 — Release note

- **Spec mapping:** AC12.
- **Verification mode:** Goal-based.
- **Depends on:** T1, T2
- **Tests:** changelog validator.
- **Done when:** The release fragment names both changes.

## Changelog

- Drafted for the 1.4.0 release.
- 2026-12-23: approved by the owner after three shaping-review rounds (10, 4, 2 findings, all resolved).

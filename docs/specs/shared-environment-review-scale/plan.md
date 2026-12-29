# Plan: Shared environment review at scale

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); the shared-environment plan's conformance constraints (Python 3.9, ruff clean, standard library only).

## Approach

Two independent changes that ride the 1.4.0 release with field withholding.

## Design (LLD)

- **Union.** `unexplained_events.py` reads each `--events` file as it reads one today (`action="append"`), concatenates the event lists in argument order, then collapses rows by event ID: equal parsed rows become one, differing ones refuse the call. Collapsing runs before classification, so `observer_events` counts each ID once. The 64-file cap bounds memory at 64 MiB of input. `capture.py` writes each step's stdout to `out/<n>.json`, so a reviewer passes those files directly.
- **Captures and coverage.** `session_match.py`'s `_steps` and `_covers` become public (`lookup_steps`, `covers`), `lookup_steps` binds each capture to the profile's observer, environment and region, and `unexplained_events.py` imports them, so both tools read a `lookup-events` step and judge a gap one way. A step's `began` time is the `utc` of the row before its call, as `session_match.py` already takes it. Capture outputs load through `load_json_line` with the capture's `STDOUT_LIMIT` as the limit; `--events` keeps `MAX_LINE`.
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

### T4 — Captures and coverage

- **Spec mapping:** AC7, AC13–AC20, AC22, AC23.
- **Verification mode:** TDD; mutation proof that dropping the settled-coverage check, the outside-window check or the one-second join bound is killed.
- **Depends on:** T1
- **Tests:** fixture captures built as `test_session_accounting.py` builds them: three covering steps, each dropped in turn; a gap of two seconds; no settled repeat; an outside-window step; a filtered step and a paged output; a tampered seal; a chain relabelled as not ending `valid`; a foreign observer, environment and region; a profile with no observer; a withheld event name, source, event ID and request ID; the seal digests in the report; a step output over 1 MiB for both tools; the usage combinations; report equality with `--events` over the same files.
- **Done when:** Tests pass.

### T5 — Pairs timing

- **Spec mapping:** AC21.
- **Verification mode:** Measurement.
- **Depends on:** T2
- **Tests:** best-of-5 ratios on 1 MB and 2 MB of pairs.
- **Done when:** Tests pass.

### T3 — Release note

- **Spec mapping:** AC12.
- **Verification mode:** Goal-based.
- **Depends on:** T1, T2, T4, T5
- **Tests:** changelog validator.
- **Done when:** The release fragment names both changes.

## Changelog

- Drafted for the 1.4.0 release.
- 2026-12-23: approved by the owner after three shaping-review rounds (10, 4, 2 findings, all resolved).
- 2026-12-23: T4 and T5 added with the spec amendment.
- 2026-12-23: AC20 amended to read stored outputs up to twice the capture output limit, after Diagnostics' review.

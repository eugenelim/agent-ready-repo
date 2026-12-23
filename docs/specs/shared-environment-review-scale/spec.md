# Spec: Shared environment review at scale

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-capture-hardening
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, structural-interface

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

A reviewer checks a run's CloudTrail evidence in one `unexplained_events.py` call over the run's sealed captures and its window, and the call refuses when the captures' `lookup-events` steps leave any second of the window unread or were not repeated after the settling delay. Scanning and redacting text dense in ARNs or `AWS::` types costs time roughly linear in its size, with every result unchanged.

## What Changes

- `scripts/unexplained_events.py` accepts `--events` up to 64 times, joins the files' events in argument order, and collapses repeated event IDs before classifying them.
- `scripts/unexplained_events.py` accepts `--capture` up to 64 times with `--start` and `--end`, reading each verified capture's `lookup-events` steps and checking that they cover the window. `scripts/session_match.py` shares that step reader and coverage check.
- `references/review.md` names the captures and window as that input.
- The type-span test in `envlib._matches` that spares `AWS::` types and ARN prefixes from the IPv6 rule.
- Tests for both, in the shared-environment suite.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | How a reviewer runs the event sweep | `references/review.md` | platform-engineering pack | AC7 | The step names the captures, the profile and the window |
| Release history | Carried by the next minor release | `docs/product/changelog.d/` | platform-engineering pack | AC12 | That release's fragment names both changes |

## Agent Rules

### Always do

- Read each `--events` file under the existing per-file limit, and each capture step's output under the capture's own 64 MiB output limit.

### Ask first

- Accepting a glob or stdin as `--events` or `--capture`.
- Any change to which events count as findings, beyond collapsing identical repeated rows.

### Never do

- Raise or remove the per-file 1 MiB limit for `--events`.
- Add a third-party dependency or a new file under `scripts/`.

## Testing Strategy

- Captures and coverage: TDD through `unexplained_events.py main` over sealed fixture captures built with the existing capture test harness.
- Several events files: TDD through `unexplained_events.py main`, comparing one call over several files with one call over a single file holding the same events in the same order.
- Linear scan: Behavior pin, comparing the new overlap test with the old one over random span sets and the suite corpus, plus a Measurement as a best-of-5 time ratio between two input sizes. The suite runs on every PR in build-check `gate-catalogue-tests` shard-2, so the ratio uses sizes where a linear scan takes long enough to measure and noise stays well under the 3x bound that a quadratic scan (4x) breaks. A probe of the linear test measured `scan_text` at about 8 µs and `redact_text` at about 20 µs per ARN (0.068 s and 0.16 s at 8,000; ratio 2.1 per doubling), so AC10 and AC11 together cost about 12 s; their budget in shard-2 is 30 s.
- Release wiring: goal-based, carried by the release gates.

## Acceptance Criteria

The baseline for "unchanged" is the parent commit of this change.

- [x] AC1 — For events files that share no event ID, `unexplained_events.py` with several `--events` gives the same report as with one file holding all their events in argument order, then file order.
- [x] AC2 — When rows share an event ID (`eventID`, `EventId` or the inner `eventID`) and are equal as parsed JSON, the report equals the report over the same input with every later copy removed.
- [x] AC3 — Rows that share an event ID but differ as parsed JSON make the call print `invalid input` and exit 1.
- [x] AC4 — If any `--events` file fails the per-file size check (`MAX_LINE` applied to the file's bytes as `load_json_line` wraps them), the call prints `invalid input` and exits 1.
- [x] AC5 — More than 64 `--events` arguments make the call print `invalid usage` and exit 2.
- [x] AC6 — With one `--events` file and no repeated event ID, output is byte-identical to the baseline for the existing suite's inputs.
- [x] AC7 — `references/review.md` tells the reviewer to pass the run's sealed captures with `--capture`, the profile with `--profile` and the run's window with `--start` and `--end`, and states that the reviewer, not the tool, checks that the window spans the run.
- [x] AC8 — For 1,000 seeded random sets of 1 to 8 spans with every end at most 32, the new type-span overlap test gives the baseline test's answer for every candidate `[s, e)` with `0 <= s < e <= 32`.
- [x] AC9 — `scan_text` and `redact_text` return the baseline's results for every input in the existing shared-environment suite.
- [x] AC10 — The best of 5 `scan_text` timings, each measured with `time.perf_counter` around the call alone, on 40,000 comma-joined session ARNs is under 3 times the best of 5 on 20,000.
- [x] AC11 — The same ratio holds for `redact_text` on the same inputs.
- [x] AC12 — The changelog fragment of the release that ships this change names both changes and the coverage check.
- [x] AC13 — `--capture` without `--profile` or without both `--start` and `--end`, `--start` or `--end` without `--capture`, `--capture` with `--events`, or more than 64 `--capture` arguments print `invalid usage` and exit 2.
- [x] AC14 — With `--capture`, a profile with no string `observer_identity` or a mismatched local profile, or a capture whose seal or chain fails verification, whose chain does not end `valid`, whose `begin` names another observer or environment than the profile, or whose `lookup-events` calls name another `--region`, makes the call print `invalid input` and exit 1. `session_match.py` refuses such a capture the same way.
- [x] AC15 — For captures whose `lookup-events` steps cover the window and whose outputs each pass the `--events` size check, the report, without `info.capture_seals`, equals the report of `--events` over those steps' output files in argument order, then chain order.
- [x] AC16 — A `lookup-events` step with any argument besides one `--start-time` and one `--end-time`, or a `NextToken` in its output makes the call print `invalid input` and exit 1.
- [x] AC17 — When the steps leave any second of `--start`..`--end` unread (bounds inclusive, a step joining the previous one when it starts at most one second after that step's end, and the first step starting at or before `--start`), the call prints `invalid input` and exits 1; leaving out any one step of a covering set of three is refused.
- [x] AC18 — When the steps that began at least 15 minutes after `--end` do not by themselves cover the window under AC17's rule, the call prints `invalid input` and exits 1.
- [x] AC19 — A step whose interval holds no second of `--start`..`--end` makes the call print `invalid input` and exit 1.
- [x] AC20 — A capture step output larger than 1 MiB and within the capture's output limit is read, by `unexplained_events.py` and by `session_match.py`; both read a stored output of up to twice that limit, the room withholding markers can add.
- [x] AC21 — The best-of-5 ratio of AC10 holds for `scan_text` and for `redact_text` on 2 MB against 1 MB of repeated `ResourceName` / `AWS::` type pairs.
- [x] AC22 — A capture-mode report carries `info.capture_seals`, each capture's `seal_sha256` in argument order.
- [x] AC23 — An event whose name, source, event ID or request ID is the withheld marker makes the call print `invalid input` and exit 1.

## Follow-ons

- none

## Changelog

- 2026-12-23: amended after Diagnostics' fit check, before merge, by the owner's choice to build the coverage check in 1.4.0: AC7 and AC12 reworded; AC13–AC23 added.

## Assumptions

- none

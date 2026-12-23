# Spec: Shared environment review at scale

- **Status:** Approved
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

A reviewer checks a run's CloudTrail evidence in one `unexplained_events.py` call over the run's per-step events files, even when together they exceed the 1 MiB a single events file may hold. Scanning and redacting text dense in ARNs or `AWS::` types costs time roughly linear in its size, with every result unchanged.

## What Changes

- `scripts/unexplained_events.py` accepts `--events` up to 64 times, joins the files' events in argument order, and collapses repeated event IDs before classifying them.
- `references/review.md` names the per-step files as that input.
- The type-span test in `envlib._matches` that spares `AWS::` types and ARN prefixes from the IPv6 rule.
- Tests for both, in the shared-environment suite.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | How a reviewer runs the event sweep | `references/review.md` | platform-engineering pack | AC7 | The step names the per-step files |
| Release history | Carried by the next minor release | `docs/product/changelog.d/` | platform-engineering pack | AC12 | That release's fragment names both changes |

## Agent Rules

### Always do

- Read each events file under the existing per-file limit.

### Ask first

- Accepting a folder, a glob or stdin as `--events`.
- Any change to which events count as findings, beyond collapsing identical repeated rows.

### Never do

- Raise or remove the per-file 1 MiB limit.
- Add a third-party dependency or a new file under `scripts/`.

## Testing Strategy

- Several events files: TDD through `unexplained_events.py main`, comparing one call over several files with one call over a single file holding the same events in the same order.
- Linear scan: Behavior pin, comparing the new overlap test with the old one over random span sets and the suite corpus, plus a Measurement as a best-of-5 time ratio between two input sizes. The suite runs on every PR in build-check `gate-catalogue-tests` shard-2, so the ratio uses sizes where a linear scan takes long enough to measure and noise stays well under the 3x bound that a quadratic scan (4x) breaks. A probe of the linear test measured `scan_text` at about 8 µs and `redact_text` at about 20 µs per ARN (0.068 s and 0.16 s at 8,000; ratio 2.1 per doubling), so AC10 and AC11 together cost about 12 s; their budget in shard-2 is 30 s.
- Release wiring: goal-based, carried by the release gates.

## Acceptance Criteria

The baseline for "unchanged" is the parent commit of this change.

- [ ] AC1 — For events files that share no event ID, `unexplained_events.py` with several `--events` gives the same report as with one file holding all their events in argument order, then file order.
- [ ] AC2 — When rows share an event ID (`eventID`, `EventId` or the inner `eventID`) and are equal as parsed JSON, the report equals the report over the same input with every later copy removed.
- [ ] AC3 — Rows that share an event ID but differ as parsed JSON make the call print `invalid input` and exit 1.
- [ ] AC4 — If any `--events` file fails the per-file size check (`MAX_LINE` applied to the file's bytes as `load_json_line` wraps them), the call prints `invalid input` and exits 1.
- [ ] AC5 — More than 64 `--events` arguments make the call print `invalid usage` and exit 2.
- [ ] AC6 — With one `--events` file and no repeated event ID, output is byte-identical to the baseline for the existing suite's inputs.
- [ ] AC7 — `references/review.md` tells the reviewer to pass each step's events file from the capture's `out/` folder with its own `--events`.
- [ ] AC8 — For 1,000 seeded random sets of 1 to 8 spans with every end at most 32, the new type-span overlap test gives the baseline test's answer for every candidate `[s, e)` with `0 <= s < e <= 32`.
- [ ] AC9 — `scan_text` and `redact_text` return the baseline's results for every input in the existing shared-environment suite.
- [ ] AC10 — The best of 5 `scan_text` timings, each measured with `time.perf_counter` around the call alone, on 40,000 comma-joined session ARNs is under 3 times the best of 5 on 20,000.
- [ ] AC11 — The same ratio holds for `redact_text` on the same inputs.
- [ ] AC12 — The changelog fragment of the release that ships this change names both changes.

## Follow-ons

- none

## Assumptions

- none

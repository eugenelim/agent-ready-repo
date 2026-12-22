# Plan: Shared environment session accounting

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests, UTF-8 streams); the shared-environment plan's conformance constraints (Python 3.9, ruff clean, no variable joins onto skill paths).

## Approach

Three-way merge each changed downstream script (base `39875973`, theirs `ab26c79b`, ours on main) so the 1.2.1 and 1.2.2 changes survive, then copy in the two new scripts and port the tests unchanged in behavior.

## Design (LLD)

- **Why only the suffix is stored.** The session-ID prefix is the sign-in name; the 17-character suffix is enough to join the ledger to CloudTrail and names no person.
- **Why the session-ID patterns sit outside the kept prefix.** `_kept_session` keeps only session-name positions; the session-ID patterns are a separate kind, so a kept prefix never keeps a session ID.
- **Why `explain_only`.** `unexplained_events.py` cannot recheck a sealed report, so it lists the reads an `explain` line covers instead of clearing them, and a write keeps needing its own `after` or `resolve`.
- **Why labelled shapes only.** An unlabelled session ID has the same shape as an EC2 instance ID (`i-` and 17 characters), so redaction matches only where a label or resource type says it is a session.
- **Why review headings.** This skill's `review.md` uses `###` sections, so the source's numbered review steps become `Free-modify lines` and `Explain lines`, cited with `§`.

## Tasks

### T1 — Port and release

- **Spec mapping:** AC1–AC11.
- **Verification mode:** Behavior pin (the source's tests at `ab26c79b`), plus mutation proof on each new rule.
- **Depends on:** none
- **Tests:** `test_session_accounting.py` (with `WidenedRedactionTests` and the reworked `unexplained_events` test for the owner decisions); the hunks in `test_owner_tools.py`, `test_capture.py`, `test_capture_hardening.py`; parity list at 463; version pins and gates.
- **Done when:** Tests and gates pass.

## Changelog

- Owner approved porting the six downstream commits up to `ab26c79b` into 1.3.0.
- Owner decided three departures from the source after review: wider session-ID redaction, `explain_only` reads, and no kept session IDs.

# Verification ledger: shared-environment-session-accounting

## Owner decisions

- 2026-12-21: the owner approved porting the six downstream skill commits after `39875973` up to `ab26c79b` into 1.3.0 and merging when CI is green.
- 2026-12-22: after review, the owner chose three departures from the source: redact the session-ID shapes the security review listed (capital `StreamUrl`, `SessionId:` and `--session-id` labels, an `AWS::SSM::Session` `ResourceName`); have `unexplained_events.py` list reads cited only by an `explain` line under `explain_only` and still report such writes; never let a kept prefix keep a session ID.

## Implementation

- Source: the downstream `aws-lab-environment` skill at `ab26c79b` — commits `c9c7f96d` (test), `18665600` and `b5dccc68` (allowlist, with the Lake verbs removed again), `82d1cd1e` (free modify), `ff2e7f57` (session accounting) and `ab26c79b` (review wording).
- Changed scripts were three-way merged against this skill's 1.2.2 copies; the 1.2.1 kept-prefix and 1.2.2 subject-skip code is unchanged.
- Adaptations: Python 3.9 (`dt.timezone.utc`), line length 99, test module loading through `SCRIPT_FILES`, numbered review steps turned into `###` headings, one added pin tying `SETTLING_SECONDS` to the 15 minutes in `aws.md`.
- Suite: 497 passed, 117 subtests (pytest); macOS `/usr/bin/python3` 3.9.6 unittest: only `test_harvest_parity` errors (it needs pytest).
- Gates: `make lint-ruff lint-mypy`, `make precheck` (bandit), deep catalogue lint, changelog validate, roster version pin, spec-status lint — all exit 0.
- Mutation proof: each of these turns a test red — dropping the free-modify scope, once-per-row or adopted check; dropping each session-ID pattern or the `streamUrl` case rule; a zero settling delay; dropping either allowlist verb; swapping the ledger's prefix and suffix; ignoring an open `before` on explain; letting a kept prefix keep a session ID; clearing a write or a read through an `explain` line.

## Review

- security-reviewer (implementation): two concerns, both resolved by owner decision — the uncovered session-ID shapes (AC4) and `explain` IDs clearing events unchecked (AC10). Boundaries found clean: `report_seal` path handling, `_kept_session` reach, ledger and matcher output, free-modify holds and reuse.
- adversarial-reviewer (spec and implementation): spec status left open (fixed at close-out); the kept-prefix split from the source (owner decision, AC11, now pinned); docs that said only `after` and `resolve` explain events (fixed); changelog narrowed the free-modify rule (fixed); docs test read without UTF-8 (fixed). It confirmed the scripts match a three-way merge of the source and that the 1.2.1 and 1.2.2 behavior survives.
- security-reviewer (rounds 2 and 3, bounded to the repairs): the three owner-decided repairs hold. Within the redaction decision it found a `data-channel/` path outside a JSON `streamUrl` (YAML, a bare URL), a `| SessionId |` table row, and a percent-encoded name; all are now redacted, and a bare `data-channel/<EC2 ID>` in free text is still left alone as the source pins. Matching starts at `data-channel/` and looks back for the URL, so 2 MB of hostile text redacts in about 0.4 s. The quadratic `AWS::` type-span check predates this change and is a follow-on.

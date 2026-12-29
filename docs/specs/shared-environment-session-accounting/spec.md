# Spec: Shared environment session accounting

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-seal-subject-scan
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, persistent-representation

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

The shared-environment skill accounts for a booked window's Session Manager sessions: the owner keeps a ledger that stores only each session ID's 17-character suffix, `session_match.py` checks every CloudTrail event of the window against the booking's `expected_events` and that ledger offline, and an `explain` journal line cites the sealed report. A free modify on a created or adopted ID needs only the user's own decisions row, the capture allowlist gains `dynamodb list-tables` and `ec2 describe-nat-gateways`, and CloudTrail Lake queries stay refused, all matching the downstream source at commit `ab26c79b`. Three owner decisions go beyond that source: more labelled session-ID shapes are redacted, `unexplained_events.py` lists reads cited only by an `explain` line apart and never clears a write that way, and a kept session prefix never keeps a session ID.

## What Changes

- Two new tools, `session_log.py` (the ledger) and `session_match.py` (the matcher) — `scripts/`.
- The `explain` journal kind, booking `expected_events`, the free-modify rule and session-ID redaction — `envlib.py`, `envappend.py`, `journal_append.py`, `decisions_append.py`, `unexplained_events.py`.
- Two allowlist verbs — `aws_adapter.py`.
- The owner procedure, the reviewer's `Free-modify lines` and `Explain lines` checks, the record formats and the 15-minute settling delay — `SKILL.md`, `references/owner.md`, `review.md`, `formats.md`, `aws.md`.
- The source's tests, the parity list and one eval query.
- Pack version 1.3.0 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | New journal kind, booking field and ledger format | `references/formats.md` § `Rules the tools enforce` | platform-engineering pack | AC1, AC2, AC6 | Each format is stated once |
| Maintainer procedure | New owner and reviewer steps | `references/owner.md`, `references/review.md` | platform-engineering pack | AC6 | Review cites `###` headings, not step numbers |
| Release history | A minor release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.3.0 | platform-engineering pack | AC7, AC8 | Fragment names 1.3.0 |

## Agent Rules

### Always do

- Keep behavior identical to the downstream source at `ab26c79b`, with the kept session prefix (1.2.1) and the seal-subject skip (1.2.2) still applied, except for the three owner decisions in AC4, AC10 and AC11.

### Ask first

- Any change to which events count as matched, or to the redaction shapes for a session ID.

### Never do

- Port downstream-only material: the lab profile, decisions rows, journals, account details or run plans.
- Add a dependency or a network call; `session_match.py` stays offline and read-only.

## Testing Strategy

- Ledger, matcher, explain line, booking rules and session-ID redaction: Behavior pin — the source's `test_session_accounting.py` at `ab26c79b`, ported.
- Free modify and allowlist: Behavior pin — the source's hunks in `test_owner_tools.py`, `test_capture.py` and `test_capture_hardening.py`.
- Parity: the parity list holds every source skill test ID at `ab26c79b`.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — `session_log.py` reads the raw session ID only from standard input, stores only its 17-character suffix, and refuses a malformed ID or a changed ledger on close; `test_session_accounting.py::LedgerTests` passes.
- [x] AC2 — `session_match.py` refuses an unsealed, altered, paged or gapped capture, scopes events by issuer role and session suffix, writes no file without `--report`, and gives a deterministic report; `MatchTests` passes, and `SETTLING_SECONDS` equals the 15 minutes `aws.md` names.
- [x] AC3 — `journal_append.py --kind explain` is accepted only on a sealed report for a booking with `expected_events` recorded before its window, with no `before` open and no unmatched or void event, and changes no spend, hold or deletable set; `ExplainTests` and `BookingTests` pass.
- [x] AC4 — The sign-in-name part of a session ID is redacted, and its 17-character suffix kept, in a `sessionId` value, a `SessionId:`, `SessionId=`, table-cell `SessionId` or `--session-id` label, the path after `data-channel/` in a URL or a JSON `streamUrl`, a session ARN, and the `ResourceName` of an `AWS::SSM::Session` resource; EC2-style IDs are not; `RedactionTests` and `WidenedRedactionTests` pass.
- [x] AC5 — A free modify (`op: modify`, spend 0, no window, booking mode) passes only with a decisions row of scope `iam`, `modify` or `delete` naming every ID, on IDs currently created or adopted, once per row; `dynamodb list-tables` and `ec2 describe-nat-gateways` are allowed and CloudTrail Lake verbs are refused; the ported tests in `test_owner_tools.py`, `test_capture.py` and `test_capture_hardening.py` pass.
- [x] AC6 — `review.md` has `### Free-modify lines` and `### Explain lines`, `formats.md` states the `explain` kind, `expected_events` and the ledger, and every new citation names a whole heading; `test_portable_content.py` and `test_skill_text.py` pass.
- [x] AC7 — `test_harvest_parity.py` holds every skill test ID the source suite collects at `ab26c79b` (463), and the suite exits 0.
- [x] AC8 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.3.0`, the roster pin passes, and `python3 tools/changelog.py validate` exits 0.
- [x] AC9 — `agentbundle catalogue lint --root . --deep`, `make lint-ruff lint-mypy` and `make precheck` exit 0.
- [x] AC10 — `unexplained_events.py` reports a write cited only by an `explain` line as a finding, lists a sensitive read cited only by one under `explain_only` with exit 0, and reports a read no line cites; `ExplainTests::test_unexplained_events_counts_explained_ids_only` passes.
- [x] AC11 — With `keep_session_prefix` `ci-`, a session ID starting `ci-` is still redacted in a `sessionId` value, a `streamUrl` path, a session ARN and a `SessionId:` label; `WidenedRedactionTests::test_a_kept_prefix_never_keeps_a_session_id` passes.

## Follow-ons

- eugenelim: redaction time grows with the square of input size on text with many `AWS::` type names (the IPv6 check against type spans); present on main before this change.
- eugenelim: a federated user's `UserId` (`account:name`) is not redacted (carried from the shared-environment-session-prefix spec).

## Assumptions

- Technical: real Session Manager ID and CloudTrail event shapes are not yet confirmed against a live account — default: the tools refuse any shape they cannot parse, and a `sessionId` value of any suffix length is still redacted; if wrong: the matcher refuses a real capture until the shape is added. The downstream owner settles it on the next live run.

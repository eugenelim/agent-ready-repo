# Spec: Shared environment session-ID suffix length

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-accounting
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, persistent-representation

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

A Session Manager session ID's suffix is 17 to 64 letters or digits, as a live capture with a 26-character suffix shows. The session ledger, `session_match.py` and every session-ID redaction shape accept that range, matching the downstream source at commit `52306c41`, and the wider labelled shapes this skill adds use the same range.

## What Changes

- The suffix range in `session_log.py`, `session_match.py` and the shared `SESSION_PREFIX` redaction pattern — `scripts/`.
- The ledger and redaction wording — `references/aws.md`, `formats.md`, `owner.md`.
- The source's `SuffixLengthTests`, one test for the wider shapes, and the parity list.
- Pack version 1.3.1 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | The ledger's `id_suffix` accepts a wider range | `references/formats.md` § `Rules the tools enforce` | platform-engineering pack | AC1, AC4 | The range is stated once per surface |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.3.1 | platform-engineering pack | AC5 | Fragment names 1.3.1 |

## Agent Rules

### Always do

- Keep the range identical to the downstream source at `52306c41`.

### Ask first

- Any suffix bound other than 17 to 64.

### Never do

- Port downstream-only material: the lab profile, decisions rows, journals, account details or run plans.

## Testing Strategy

- Suffix range: Behavior pin — the source's `SuffixLengthTests` at `52306c41`, ported, plus a pin for this skill's wider shapes.
- Parity: the parity list holds every source skill test ID at `52306c41`.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — `session_log.py` records a 26- or 64-character suffix, refuses 16 and 65, and `read_ledger` refuses a row whose `id_suffix` is outside 17 to 64; `SuffixLengthTests` passes.
- [x] AC2 — `session_match.py` joins events to a session with a 26-character suffix and keeps another session's events out of scope; `SuffixLengthTests::test_match_joins_agent_events_to_a_26_character_session` passes.
- [x] AC3 — Redaction hides the sign-in name before a 17- to 64-character suffix in a `sessionId`, a `streamUrl` path and a session ARN, leaves 16 and 65 alone in a stream path and ARN, and does the same in this skill's wider labelled shapes; `SuffixLengthTests` and `WidenedRedactionTests::test_the_wider_shapes_take_a_26_character_suffix` pass.
- [x] AC4 — `test_harvest_parity.py` holds every skill test ID the source suite collects at `52306c41` (468), and the suite exits 0.
- [x] AC5 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.3.1`, the roster pin passes, `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: carried from shared-environment-session-accounting — federated `UserId` redaction and the quadratic `AWS::` type-span check.

## Assumptions

none

# Spec: Shared environment seal subject scan

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-prefix
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

`redaction_scan.py` passes a seal folder whose `SEAL.json` `subject` names a tool-made file sealed beside it, while every other `subject` value, and the same key in any other file, is still reported as a name. This matches the downstream source at commit `39875973`.

## What Changes

- `redaction_scan.py` skips a seal's own `SEAL.json` `subject` value when it is a tool-made file name present beside it — `scripts/redaction_scan.py`.
- `aws.md` states that file names are not scanned and names the one skip — `references/aws.md`.
- The source's test, and its ID in the parity list — the suite.
- Pack version 1.2.2 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | The scanner's accepted input changes | `references/aws.md` (the opening rule list) | platform-engineering pack | AC4 | The skip is stated once |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.2.2 | platform-engineering pack | AC5, AC6 | Fragment names 1.2.2 |

## Agent Rules

### Always do

- Keep the skip identical to the downstream source at `39875973`, with the kept session prefix still applied to the rest of the file.

### Ask first

- Skipping any other key, or the `subject` key in any file other than a seal's own `SEAL.json`.

### Never do

- Port the downstream repository's own teardown tooling (`answer_read_teardown.py` and its tests); it is not part of the skill.

## Testing Strategy

- The skip and its limits: Behavior pin — the source's test at `39875973`, ported.
- Parity: the parity list gains the one new skill test ID.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — `redaction_scan.py` exits 0 on a seal folder written by `seal_write.py --subject` for a file named `journal.jsonl`, and on a folder whose `SEAL.json` `subject` is `evidence.txt`, `journal` or `decisions` with that file beside it.
- [x] AC2 — It exits 1 when that `subject` names no file beside it, when it is `alice-smith`, `Pat Example.txt`, `SEAL.json`, `sub/evidence.txt`, `.hidden.txt` or `pat.smith` (each present), and when a file other than `SEAL.json` carries `"subject": "evidence.txt"`.
- [x] AC3 — `test_harvest_parity.py` holds every skill test ID the source suite collects at `39875973` (424; the 59 IDs of the downstream teardown tooling are not skill tests), and the suite exits 0.
- [x] AC4 — `references/aws.md` says file names are not scanned and names the `SEAL.json` `subject` skip.
- [x] AC5 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.2.2`, and `tests/roster/test_repo_governance_rename_completeness.py` passes.
- [x] AC6 — `python3 tools/changelog.py validate` exits 0 with a fragment for platform-engineering 1.2.2.
- [x] AC7 — `agentbundle catalogue lint --root . --deep`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: a federated user's `UserId` (`account:name`) is not redacted (carried from the shared-environment-session-prefix spec).

## Assumptions

none

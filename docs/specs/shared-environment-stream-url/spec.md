# Spec: Shared environment session ID in any streamUrl value

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-suffix
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

Redaction hides and reports the sign-in name of a Session Manager session ID after `data-channel/` in a JSON, YAML or CLI key/value table-row `streamUrl` value, whatever the value's URL shape (issue #1827). A value holding whitespace, a quote or an angle bracket, or with more than 2048 characters, indentation included, between the key and `data-channel/`, or a YAML block scalar, anchor or tag, is not covered. Bare words `data-channel/` in free text stay as they are.

## What Changes

- `envlib.py` treats a `data-channel/` match inside a `streamUrl` value like one inside a URL — `scripts/`.
- The redaction wording — `references/aws.md`.
- Tests for the three value shapes in #1827.
- Pack version 1.4.1 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Current product truth | The redaction rule names every `streamUrl` value | `references/aws.md` § Capture redacts in memory | platform-engineering pack | AC3 | The rule is stated once |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.4.1 | platform-engineering pack | AC4 | Fragment names 1.4.1 |

## Agent Rules

### Always do

- Keep the scan linear: the `streamUrl` check looks back a bounded distance, as the URL check does.

### Ask first

- Redacting a `data-channel/` match outside a URL and outside a `streamUrl` value.

### Never do

- Add a module, a dependency or a profile key.

## Testing Strategy

- Value shapes: Behavior pin — `redact_text` on the three #1827 values, in JSON, in YAML (also indented on the next line), in a CLI key/value table row and inside an escaped JSON string, with a mutation proof on the new check.
- Free text and other keys: Behavior pin — `StreamUrlValueTests::test_another_key_or_free_text_is_left_alone`.
- Release wiring: goal-based — changelog validator, roster version pin, lint gates.

## Acceptance Criteria

- [x] AC1 — `redact_text` redacts the sign-in name and reports one finding for a session ID after `data-channel/` in a `streamUrl` value that is a `wss://` URL, a host path with no scheme, or a bare `data-channel/` path, in a JSON object, a YAML `streamUrl:` line (also with the value indented on the next line), a CLI key/value table row and a JSON string escaped inside another JSON string, with a key that is exactly `streamUrl` in any letter case, and with up to 2048 characters between the key and `data-channel/` but not 2049; `StreamUrlValueTests` passes.
- [x] AC2 — `data-channel/` followed by a session ID in free text, outside a URL and outside a `streamUrl` value, is left as it is. So is one under another key, including a key that starts with `streamUrl` or has a letter, digit, `_` or `-` right before it, such as `upstreamUrl`, or after the word `streamUrl` with neither `:` nor a table `|` between them. `StreamUrlValueTests::test_another_key_or_free_text_is_left_alone` passes.
- [x] AC3 — `references/aws.md` says the path after `data-channel/` is redacted in a URL or in a JSON, YAML or key/value table-row `streamUrl` value, and that a `streamUrl` value holding whitespace, a quote or an angle bracket, or with more than 2048 characters, indentation included, between the key and `data-channel/`, is not covered, nor is a YAML block scalar, anchor or tag.
- [x] AC4 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.4.1`, the roster pin passes, and `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

none

## Assumptions

none

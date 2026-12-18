# ADR-0189: Subagent model tiers map to current vendor models, including on Copilot

- **Status:** Accepted
- **Date:** 2026-12-18
- **Areas:** adapters
- **Reversibility:** high
- **Decision-makers:** eugenelim
- **Supersedes:** none
- **Supersedes in part:** ADR-0013 D8; ADR-0016 D8
- **Superseded by:** none
- **Superseded in part:** none
- **Related:** RFC-0024 (the Copilot projection proposal whose `model` drop this reverses); ADR-0012 (Kiro adapter split — its model IDs sit in D3's elaboration and are restated here, not superseded); docs/specs/subagent-model-mapping-refresh/spec.md (the implementing spec); docs/product/research/subagent-model-mapping-survey.md (the evidence)

## Context

Agent sources name a portable tier (`opus`, `sonnet` or `haiku`), and
`contracts/adapter.toml` maps each tier to a vendor model per adapter. The map is
global: one table per adapter serves every agent in every pack.

On 2026-12-18 several entries no longer named served models:

- Google deprecated `gemini-2.5-pro` and `gemini-2.5-flash`. They silently
  route to `gemini-3.8-flash` and `gemini-3.5-flash-lite`, so `opus`-tier Gemini
  agents ran on a Flash model.
- Codex mapped `sonnet` to `gpt-6.1-sol` while `gpt-6.2-sol` was current, and ran
  `opus` at `xhigh`. On an 18-answer adjudication test, `xhigh` was no more accurate
  than `high` and used 2.5× the output tokens of `medium`.
- Kiro mapped to `claude-opus-4.6` and `claude-sonnet-4.5` while it served the 5.5
  models.
- Copilot dropped `model` entirely. RFC-0024 justified that because "the CLI
  ignores the field" and our tier values are not Copilot IDs. The current Copilot
  CLI reference documents a `model` field with free-form IDs, lists
  `claude-opus-5.5`, `claude-sonnet-5.5` and `claude-haiku-5.5`, and states that a
  model that "can't be honored falls back to the session's value instead of
  failing the dispatch".

Constraints: model access depends on each adopter's account, so a mapped ID can
be refused. Kiro documents display names only. Copilot could not be run on the
probe host ("Access denied by policy settings").

## Decision

We will map each tier to a model each vendor currently serves, and project a
translated `model` on the Copilot adapter route.

- **D1:** Codex maps `opus` to `gpt-6.2-astra` at `model_reasoning_effort = "high"`, `sonnet` to `gpt-6.2-sol` at `medium`, and `haiku` to `gpt-6-luna` at `medium`.
- **D2:** Gemini CLI maps `opus`, `sonnet` and `haiku` to `gemini-4-carbon`, `gemini-4-neon` and `gemini-4-hydrogen`. This replaces ADR-0016 D8's 2.5 map; the rule that nothing is emitted when the source omits `model` stays.
- **D3:** Kiro IDE and Kiro CLI map the tiers to `claude-opus-5.5`, `claude-sonnet-5.5` and `claude-haiku-5.5`, following the dotted ID form of ADR-0012's existing values.
- **D4:** The Copilot adapter route maps the tiers to `claude-opus-5.5`, `claude-sonnet-5.5` and `claude-haiku-5.5`. A source value outside the map emits no `model` line, so Copilot inherits the session model. The Copilot plugin route keeps omitting `model`.
- **D5:** ADR-0013 D8's other rules stand unchanged: Copilot agent `tools` pass through an explicit allow-list where an unmapped name fails the build, and `target` is omitted.
- **D6:** These value changes ship with no adapter contract version bump, as #1762's Codex ID change and the Codex agent-config correction did. They ship as catalogue specification release 0.3.

## Consequences

- Every tier on Codex, Gemini CLI, Kiro and Copilot names a served model again.
- Copilot agents gain per-tier models. An adopter whose plan lacks a model falls
  back to the session model rather than failing.
- Reviewer-tier Codex runs cost less per review at no measured accuracy loss.
- The Kiro IDs and the Copilot fallback are unverified on a live host; a wrong
  Kiro ID fails the first prompt. The adapter guide names both.
- Gemini CLI's README says its harness "isn't tuned for Gemini 4+". Gemini CLI
  now serves only paid API-key, Enterprise and Code Assist Standard and Enterprise
  users; Antigravity CLI needs its own adapter.
- The map dates quickly: vendors retire IDs silently, as the 2.5 routing showed.

**Revisit if:** a vendor retires or re-routes a mapped ID; a live Kiro or Copilot run shows the dotted IDs are refused; or an effort measurement on an Astra-capable account shows `high` losing accuracy against `xhigh`.

## Confirmation

- **Mode:** lint/CI
- **Signal:** the adapter projection tests assert each mapped ID, and a roster test fails when `guides/_shared/reference/adapter-support.md` disagrees with the contract
- **Owner:** repository owner

## Alternatives considered

- **Keep dropping `model` on Copilot:** rejected; reviewer agents then run on whatever cheap model the session uses, and the documented fallback removes the failure risk RFC-0024 guarded against.
- **Map Gemini CLI to the latest 3.x line:** rejected; the 2.5 IDs already route into 3.x Flash, and the Gemini 4 IDs are the current served line on the API.
- **Drop `model` on Gemini CLI (inherit):** rejected; it removes per-tier cost control.
- **Keep Codex `opus` at `xhigh`:** rejected; it cost 2.5× the output tokens of `medium` with no accuracy gain in the test.
- **Bump the adapter contract version:** rejected; no mode, primitive or path changes, and the precedent for value changes is no bump.

## References

- docs/product/research/subagent-model-mapping-survey.md: the adjudicator and effort tests, the availability probes and the vendor sources.
- [GitHub Copilot CLI reference: supported models and custom agent fields](https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference#supported-models).

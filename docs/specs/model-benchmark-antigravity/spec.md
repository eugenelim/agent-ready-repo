# Spec: Repeatable model benchmark — Antigravity CLI adapter

- **Status:** Implementing
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** RFC-0037
- **Discovery:** docs/product/research/model-benchmark/model-benchmark-survey.md
- **Depends on:** spec:model-benchmark
- **Contract:** none
- **Shape:** integration
- **Risk triggers:** security-boundary, structural-interface, unfamiliar, multi-person, multi-feature

> **Spec contract:** `Agent Rules`, `Testing Strategy`, `Acceptance Criteria`
> and `Durable Outputs` define completion. `Outcome`, `What Changes`,
> `Follow-ons` and `Assumptions` are working material.

## Outcome

An operator with the Antigravity CLI (`agy`) installed runs the shared task
suite against Gemini models, on their own machine and independently of other
harnesses. Their run merges with other people's runs in one report.

## What Changes

- An Antigravity backend adapter registered beside Claude — `tools/model_benchmark/backends/antigravity.py`
- An Antigravity matrix — `tools/model_benchmark/matrices/antigravity.toml`
- Synthetic Antigravity stream fixtures built from the published stream schema — `tools/model_benchmark/fixtures/agy-*.jsonl`

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure and contracts | Operators run Antigravity slices | `tools/model_benchmark/README.md` § Antigravity CLI | repository owner | The Antigravity block test passes | The block equals the built invocation, and states that it is unprobed until a host probe exists |
| Reusable learning | Antigravity sandbox facts | `docs/product/research/model-benchmark/cli-isolation-probes.md` | repository owner | An operator's probe record | The probe record lists the `agy` version and its capabilities |

## Agent Rules

### Always do

- Keep every Antigravity-specific fact in `backends/antigravity.py` and the README's Antigravity block.
- Mark every Antigravity stream fact that no recorded stream confirms as `unverified` in the adapter's docstring.

### Ask first

- Admitting an Antigravity config to a primary contrast.

### Never do

- Change the runner, report, or scoring to fit Antigravity.
- Ship an argv flag that no published Antigravity CLI doc or recorded stream names.

## Testing Strategy

- **Invocation and parsing:** TDD against the README block and synthetic streams built from the published `init`, `step_update`, and `result` schema.
- **Isolation and end-to-end:** manual QA by an operator who has `agy`, through `probe` and a pilot run.

## Acceptance Criteria

- [ ] AC1: The built Antigravity argv and environment equal the README's Antigravity CLI block, with placeholders substituted, for both `home` values.
- [ ] AC2: When each of `SSH_AUTH_SOCK`, `GH_TOKEN`, `GITHUB_TOKEN`, `AWS_ACCESS_KEY_ID`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `DOCKER_HOST` is set in the parent, it is absent from the child.
- [ ] AC3: A synthetic stream yields `model_reported` from the init event's `model`, `tokens` by the README's Antigravity mapping, and `turns` from `num_turns`.
- [ ] AC4: A stream whose init event names a model other than the request classes as `isolation_breach`.
- [ ] AC5: A stream with no result event and no timeout classes as `infra_error`.
- [ ] AC6: A result whose `status` is not success and whose `error` names a usage limit classes as `quota_stop`.
- [ ] AC7: An `agy --version` that differs from the key's probed version, read before an attempt, stops the run.
- [ ] AC8: The `core` arm overlay for Antigravity carries no `hooks` key in `.gemini/settings.json`.
- [ ] AC9: An operator's `probe --backend antigravity` writes a probe record.
- [ ] AC10: An operator's Antigravity pilot (one model × bare × 1 trial × 2 starter tasks, `operator_waiver = true` in a local copy of the matrix) completes. Its `summary.json` lists the config with tokens and outcomes.

## Follow-ons

none

## Assumptions

- Open: Technical: no host in this repository has `agy`, so AC9 and AC10 wait for an operator who has it. Until they run, this spec stays `Implementing`. (settled by: an operator with Antigravity)
- Open: Technical: whether `agy` reads the `gemini` adapter's `core` projection (`.gemini/`, `GEMINI.md`, `AGENTS.md`) is unverified. The pilot's init `tools` list and transcript show it. (settled by: an operator with Antigravity)
- Open: Technical: the published docs describe sandbox write and network behaviour only in outline. The operator's probe record decides what `run` accepts. (settled by: an operator with Antigravity)

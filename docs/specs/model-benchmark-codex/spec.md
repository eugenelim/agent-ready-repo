# Spec: Repeatable model benchmark — Codex CLI adapter

- **Status:** Implementing
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** RFC-0037
- **Discovery:** docs/product/research/model-benchmark/model-benchmark-survey.md
- **Depends on:** spec:model-benchmark
- **Contract:** none
- **Shape:** integration
- **Risk triggers:** security-boundary, structural-interface, multi-feature

> **Spec contract:** `Agent Rules`, `Testing Strategy`, `Acceptance Criteria`
> and `Durable Outputs` define completion. `Outcome`, `What Changes`,
> `Follow-ons` and `Assumptions` are working material.

## Outcome

An operator with Codex CLI installed runs the shared starter or private task
suite against OpenAI models, on their own machine and independently of other
harnesses. Their run merges with other people's runs in one report.

## What Changes

- A Codex backend adapter registered beside Claude — `tools/model_benchmark/backends/codex.py`
- A Codex matrix — `tools/model_benchmark/matrices/codex.toml`
- Recorded Codex stream fixtures — `tools/model_benchmark/fixtures/codex-*.jsonl`

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure and contracts | Operators run Codex slices | `tools/model_benchmark/README.md` § Codex CLI | repository owner | The Codex block test passes | The Codex block equals the built invocation |
| Reusable learning | Codex sandbox facts | `docs/product/research/model-benchmark/cli-isolation-probes.md` | repository owner | The Codex probe record from the pilot | The probe record lists the Codex version the pilot ran and its capabilities |

## Agent Rules

### Always do

- Keep every Codex-specific fact in `backends/codex.py` and the README's Codex block.

### Ask first

- Admitting a Codex config to a primary contrast.

### Never do

- Change the runner, classifier, report, or scoring to fit Codex. A Codex need that requires such a change goes back to `spec:model-benchmark`.

## Testing Strategy

- **Invocation and parsing:** TDD against the README block and recorded P5/P6 streams.
- **Isolation on a real host:** manual QA through `probe`.
- **End-to-end:** manual QA through a Codex pilot.

## Acceptance Criteria

- [ ] AC1: The built Codex argv and environment equal the README's Codex CLI block, with placeholders substituted, for both `home` values.
- [ ] AC2: `HOME` in the child environment is an empty per-attempt directory. When each of `SSH_AUTH_SOCK`, `GH_TOKEN`, `GITHUB_TOKEN`, `AWS_ACCESS_KEY_ID`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `DOCKER_HOST` is set in the parent, it is absent from the child.
- [ ] AC3: A recorded two-turn Codex stream with non-zero cached and reasoning tokens yields `tokens` by the README's Codex mapping, summed over both turns. `turns` is 2, `tool_calls` counts `command_execution` and `file_change` items, and `model_reported` is `null`.
- [ ] AC4: A Codex stream with no `turn.completed` event and no timeout classes as `infra_error`.
- [ ] AC5: A Codex stream whose `turn.failed` or `error` message names a usage limit classes as `quota_stop`.
- [ ] AC6: A Codex stream naming the tasks root or the run root classes as `canary_hit`.
- [ ] AC7: With a matrix price for the model, `cost_usd` equals the token-weighted price and `cost_source` is `price_table`. Without one, it is `null`.
- [ ] AC8: A `codex --version` that differs from the key's probed version, read before an attempt, stops the run.
- [ ] AC9: The `core` arm overlay for Codex carries no `.codex/hooks.json`.
- [ ] AC10: `probe --backend codex` on the maintainer host writes a probe record.
- [ ] AC11: A Codex pilot (one model × bare × 1 trial × 2 starter tasks, `operator_waiver = true` in a local copy of the matrix) completes. Its `summary.json` lists the config with tokens, outcomes, and `operator_waiver: true`.

## Follow-ons

none

## Assumptions

- Named gap: Security: Codex cannot write-protect workspace files and may read outside the workspace. Each operator accepts that for their own machine through `operator_waiver`. The owner's 2026-12-17 request for a Codex slice "run separately, possibly by other people" authorises shipping on that basis — default: ship with the waiver gate; if wrong: Codex runs move under a separate OS user. (settled by: repository owner)
- Open: Technical: AC11 needs the maintainer host's probe to prove `write_confined`, `network_blocked`, and `docker_blocked`. P7 found Codex ran no out-of-workspace command under a managed policy, which would leave those `unknown` — if they stay unproven, this spec stays `Implementing` until a host proves them. (settled by: the Codex pilot probe)
- Open: Technical: `sandbox_workspace_write.exclude_slash_tmp` and `exclude_tmpdir_env_var` are unverified for Codex 0.178.0 — the probe's `write_confined` decides whether they hold. (settled by: the Codex pilot probe)

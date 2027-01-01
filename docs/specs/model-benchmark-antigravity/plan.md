# Plan: Repeatable model benchmark — Antigravity CLI adapter

- **Spec:** [`spec.md`](spec.md)
- **Status:** Executing
- **Repository anchors:**
  - Interface: `tools/model_benchmark/backends/base.py`, from `spec:model-benchmark` T4.
  - Analogue: `backends/claude.py`, with its tests.
  - Published docs: `https://antigravity.google/docs/cli/headless.md` and `https://antigravity.google/docs/cli/reference`. External, read 2026-12-17.
  - Harbor's `antigravity_cli.py` invocation, an external analogue.
  - Recorded streams: `fixtures/agy-probe-p12.jsonl`, `fixtures/agy-probe-p13.jsonl`, and `fixtures/agy-probe-p15.jsonl`, from `agy` 1.6.1 on 2026-12-20. The test basis is in the spec's Testing Strategy.

## Approach

Add one adapter behind the existing interface. Test it against the README block
and the recorded streams. Hand the probe and the pilot to an operator who has
`agy`.

## Constraints

- `spec:model-benchmark` Agent Rules apply unchanged.

## Construction tests

**Integration tests:** none beyond the adapter tests.

**Manual verification:** T2, by an operator.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| README § Antigravity CLI | T1, T3, T4 | The block-equality test | The test passes |
| Probe record | T2 | The operator's probe record | The record is listed in `cli-isolation-probes.md` |

## Design (LLD)

### Design decisions

- The version comes from `agy --version` on the resolved absolute path, read by the runner before every attempt.
- `prepare-arms` strips hook wiring from this backend's overlays.
- `parse` reads `model` from `init`, tool steps and finished `agent_response` steps from `step_update`, and the main conversation's `result`.
- From `result` it reads `status`, `num_turns`, `usage`, `denied_actions`, and `error`.
- The init event lists tools, not skills, so `init_skills` is false. It reports no sandbox flag, so `reports_sandbox` is false.
- A soft-denied action is listed in the result's `denied_actions`, which `permission_denials` counts.
- Every field above that no recorded stream has confirmed is marked `unverified` in the adapter docstring.
- README § Antigravity CLI is the one statement of the stream rules: event shape, main conversation, tool-step counting, probe evidence, token mapping, settings, and what stays unverified.

## Tasks

### T1 — Antigravity adapter
- **Depends on:** spec:model-benchmark T4
- **Verification:** TDD
- **Touches:** `backends/antigravity.py`, `fixtures/agy-*.jsonl`, `test_backends_antigravity.py`, `matrices/antigravity.toml`, plus `test_backends_antigravity.py` appended to the core suite's Makefile line, `build-check.yml` line, and dedup-guard list
- **Tests:** AC1–AC8.
- **Done when:** the suite passes and `test_cli.py` parses `antigravity.toml`.

### T2 — Operator probe and pilot
- **Depends on:** T1, T3, T4, spec:model-benchmark T7
- **Verification:** manual QA, by an operator with `agy`
- **Touches:** `notes/verification-ledger.md`, `docs/product/research/model-benchmark/cli-isolation-probes.md`
- **Tests:** AC9, AC10.
- **Done when:** the ledger records the operator's probe capabilities, pilot command, and outcome counts.

### T3 — Match the adapter to the recorded `agy` 1.6.1 stream
- **Depends on:** T1
- **Verification:** TDD
- **Touches:** `backends/antigravity.py`, `test_backends_antigravity.py`, `fixtures/agy-probe-p12.jsonl`, `fixtures/agy-probe-p13.jsonl`, README § Antigravity CLI, `notes/verification-ledger.md`, and a Named gap in `spec:model-benchmark`'s Assumptions for the forged-marker residual its review found
- **Tests:** AC1 with `mcpServers` gone from the block. AC3–AC6 on the recorded streams and on synthetic streams in their shape. A tool step counts once per conversation and step. Marker text in command parameters, denial text, other tools' output, unfinished updates, and agent text yields no probe evidence. A command's output is one final value.
- **Done when:** `pytest tools/model_benchmark` passes, and `make lint-ruff lint-mypy` and `make precheck` are clean.
- **Out of scope:** the owner decisions listed in the spec's Assumptions, starting with how attempts may run shell commands.

### T4 — Correct the fields the first successful command showed
- **Depends on:** T3
- **Verification:** TDD
- **Touches:** `backends/antigravity.py`, `test_backends_antigravity.py`, `fixtures/agy-probe-p15.jsonl`, README § Antigravity CLI and its `assistant_turns` and `main_tool_calls` cells in "Run metrics", `notes/verification-ledger.md`
- **Tests:** AC3 on the recorded P15 stream. Its ten markers reach `probe.markers`, its tokens equal the sum of its three responses, and `assistant_turns` is 3. A response counts once, when finished, and only in the main conversation.
- **Done when:** `pytest tools/model_benchmark` passes, and `make lint-ruff lint-mypy` and `make precheck` are clean.
- **Out of scope:** the setting that lets `agy` run commands. It is an owner decision in the spec's Assumptions.

## Changelog

- 2026-12-17: drafted on the owner's request for a separately runnable Antigravity slice.
- 2026-12-20: added T3 after the first operator probe showed that the adapter's settings and stream reading did not match `agy` 1.6.1.
- 2026-12-20: added T4 after a probe in a local copy ran its script and showed where `agy` puts command output and cached tokens.

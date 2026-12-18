# Plan: Repeatable model benchmark — Antigravity CLI adapter

- **Spec:** [`spec.md`](spec.md)
- **Status:** Executing
- **Repository anchors:**
  - Interface: `tools/model_benchmark/backends/base.py`, from `spec:model-benchmark` T4.
  - Analogue: `backends/claude.py`, with its tests.
  - Published docs: `https://antigravity.google/docs/cli/headless.md` and `https://antigravity.google/docs/cli/reference`. External, read 2026-12-17.
  - Harbor's `antigravity_cli.py` invocation, an external analogue.
  - Deviation: no local stream exists, so fixtures are synthetic.

## Approach

Add one adapter behind the existing interface. Test it against the README block
and synthetic streams built from the published schema. Hand the probe and the
pilot to an operator who has `agy`.

## Constraints

- `spec:model-benchmark` Agent Rules apply unchanged.

## Construction tests

**Integration tests:** none beyond the adapter tests.

**Manual verification:** T2, by an operator.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| README § Antigravity CLI | T1 | The block-equality test | The test passes |
| Probe record | T2 | The operator's probe record | The record is listed in `cli-isolation-probes.md` |

## Design (LLD)

### Design decisions

- The version comes from `agy --version` on the resolved absolute path, read by the runner before every attempt.
- `prepare-arms` strips hook wiring from this backend's overlays.
- `parse` reads `init` (`model`, `tools`, `permission_mode`), `step_update`, and `result`.
- From `result` it reads `status`, `num_turns`, `usage`, and `error`.
- The init event lists tools, not skills, so `init_skills` is false. It reports no sandbox flag, so `reports_sandbox` is false.
- A soft-denied action writes to stderr and is counted in `permission_denials`.
- Every field above that no recorded stream has confirmed is marked `unverified` in the adapter docstring.

## Tasks

### T1 — Antigravity adapter
- **Depends on:** spec:model-benchmark T4
- **Verification:** TDD
- **Touches:** `backends/antigravity.py`, `fixtures/agy-*.jsonl`, `test_backends_antigravity.py`, `matrices/antigravity.toml`, plus `test_backends_antigravity.py` appended to the core suite's Makefile line, `build-check.yml` line, and dedup-guard list
- **Tests:** AC1–AC8.
- **Done when:** the suite passes and `test_cli.py` parses `antigravity.toml`.

### T2 — Operator probe and pilot
- **Depends on:** T1, spec:model-benchmark T7
- **Verification:** manual QA, by an operator with `agy`
- **Touches:** `notes/verification-ledger.md`, `docs/product/research/model-benchmark/cli-isolation-probes.md`
- **Tests:** AC9, AC10.
- **Done when:** the ledger records the operator's probe capabilities, pilot command, and outcome counts.

## Changelog

- 2026-12-17: drafted on the owner's request for a separately runnable Antigravity slice.

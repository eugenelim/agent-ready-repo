# Plan: Repeatable model benchmark — Codex CLI adapter

- **Spec:** [`spec.md`](spec.md)
- **Status:** Executing
- **Repository anchors:**
  - Interface: `tools/model_benchmark/backends/base.py`, from `spec:model-benchmark` T4.
  - Analogue: `backends/claude.py`, with its tests.
  - Event shapes: the probe record's P5 and P6.
  - Deviation: none.

## Approach

Add one adapter behind the existing interface, test it against the README block
and the P5/P6 event shapes, then probe and pilot it on the maintainer host.

## Constraints

- `spec:model-benchmark` Agent Rules apply unchanged.

## Construction tests

**Integration tests:** none beyond the adapter tests.

**Manual verification:** T2.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| README § Codex CLI | T1 | The block-equality test | The test passes |
| Probe record | T2 | The Codex probe record | The record is listed in `cli-isolation-probes.md` |

## Design (LLD)

### Design decisions

- The version comes from `codex --version` on the resolved absolute path, read by the runner before every attempt.
- `prepare-arms` strips hook wiring from this backend's overlays.
- `parse` reads only `thread.started`, `turn.*`, `item.*`, and `error` event types.
- A turn counts when it has a `turn.completed` event.
- Tool calls are `item.completed` events whose item type is `command_execution` or `file_change`.
- Codex reports no init skills and no sandbox flag. So `init_skills` and `reports_sandbox` are false, and those `isolation_breach` triggers are skipped and recorded as skipped.

## Tasks

### T1 — Codex adapter
- **Depends on:** spec:model-benchmark T4
- **Verification:** TDD
- **Touches:** `backends/codex.py`, `fixtures/codex-*.jsonl`, `test_backends_codex.py`, `matrices/codex.toml`, plus `test_backends_codex.py` appended to the core suite's Makefile line, `build-check.yml` line, and dedup-guard list
- **Tests:** AC1–AC9.
- **Done when:** the suite passes and `test_cli.py` parses `codex.toml`.

### T2 — Codex probe and pilot
- **Depends on:** T1, spec:model-benchmark T7
- **Verification:** manual QA
- **Touches:** `notes/verification-ledger.md`, `docs/product/research/model-benchmark/cli-isolation-probes.md`
- **Tests:** AC10, AC11.
- **Done when:** the ledger records the probe capabilities, the pilot command, and the outcome counts.

## Changelog

- 2026-12-17: drafted on the owner's request for a separately runnable Codex slice.

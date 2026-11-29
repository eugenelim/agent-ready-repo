# Plan: Work-loop session default

- **Spec:** [spec.md](spec.md)
- **Status:** Done
- **Repository anchors:** ARCHITECTURE.md; packs/core/.apm/skills/work-loop/SKILL.md; references/light-mode.md and delivery-contract-lifecycle.md beneath that skill; packs/core/tests/skills/work-loop/test_supervisor_cutover_source_checks.py

## Approach

Separate risk depth from execution method at the existing work-loop entry.
Reuse the verification ledger and normal Git. Keep the supervisor runtime
unchanged and move its mandatory procedure behind an explicit route.

## Constraints

The user's selected direction replaces mandatory supervision for new full-depth
session work. Existing run ownership, refusals and host security controls stay
binding. No change is made to the investigated adopter repository.

## Design (LLD)

The main skill selects the execution method before reading engine procedure.
Session execution owns its concise plan/execute/verify/review procedure in one
reference. The existing detailed supervisor instructions remain opt-in; their
gates and per-step commits are not inherited by the session route.

The existing verification-ledger section owns storage. One controller appends
observations and complete review reports with stage, subject and attribution.
It adds corrections rather than rewriting prior results. The ledger is not a
crash-replay database, authorization source or source of shell commands.
Interrupted or missing observations remain unverified and are rerun only when
safe; uncertain external effects require reconciliation before another attempt.

Risk depth still chooses the reviewer roster. Session reviews record findings
directly; independent adjudication is reserved for disputed findings. A stalled
review asks for a design decision instead of opening accounting-maintenance work.
The standard path relies on host isolation and policy, without claiming the
supervisor's attempt attestation or machine-enforced recovery guarantees.

## Tasks

### T1: Route session work and preserve supervised ownership

**Depends on:** none
**Touches:** core work-loop and new-spec skill sources and references; core tests and evals
**Tests:** Goal-based routing scenarios cover ordinary light/full work, explicit opt-in, existing/corrupt supervisor state, prior approvals and ambiguous external requests (AC-0001, AC-0002, AC-0004, AC-0005). Scenarios live in `packs/core/.apm/skills/work-loop/evals/evals.json` and are exercised by an independent reviewer against the rendered skill. Run `python -m pytest packs/core/tests/skills/work-loop/test_supervisor_cutover_source_checks.py -q` for link/source consistency. Inspect anchor tests before editing.
**Done when:** The task's scenarios and affected source checks pass.

### T2: Consolidate default evidence and document the boundary

**Depends on:** T1
**Touches:** core work-loop ledger and session references; Core README and DESIGN; ARCHITECTURE.md; docs/architecture/work-loop-execution-supervisor.md; ADR-0144 applicability
**Tests:** Goal-based scenarios cover review preservation, failed or partial evidence, signing policy, interrupted external effects and in-flight run protection (AC-0003, AC-0006, AC-0007). Use the same eval artifact and independent scenario review as T1. Reconcile ADR-0144 applicability with the authorized session default. Compare supervisor Python and policy/schema sources against the base to prove runtime preservation.
**Done when:** The task's checks pass and independent reviewers find no missing safety boundary.

### T3: Verify the installed procedure and release metadata

**Depends on:** T1, T2
**Touches:** core manifests, evals, generated projections and changelog fragment
**Tests:** Goal-based `make build-self`, targeted pytest, `make lint-ruff lint-mypy` and `make precheck` (AC-0008). Exercise a temporary rendered/installed Core surface and inspect its routing and references. Post-change adversarial, security and quality reviews cover the complete diff.
**Done when:** Required checks and current reviews pass. An unavailable required check leaves the work incomplete; report the limitation and remaining check.

## Durable-output map

T1 owns portable procedure and evaluations. T2 owns current documentation and
ledger rules. T3 owns release metadata, projections and the verification ledger.

## Dispositions

Implementation findings are resolved and complete reports are in the verification ledger. All tasks are verified. The user authorized the unrelated Ruff correction and publication on 2026-11-29; the final checks and review passed. A new logging engine and native
signing extension are declined because the selected session route uses the
existing ledger and ordinary Git.

## Changelog

- 2026-11-28: user selected session execution as the simpler default and reuse of the verification ledger; implementation follows that instruction with full review depth.

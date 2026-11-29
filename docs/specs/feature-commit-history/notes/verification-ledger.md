# Verification: Feature commit history

## Scope and authorization

The owner requested correction, simplification and thorough tests, and authorized
superseding ADRs. This full-depth session changes portable completion, not live
supervisor execution. No shared history is rewritten and no remote publication
is performed. Local remote freshness could not be verified because DNS failed.

## Grounding and assumptions

- The default session procedure already avoids per-step commits (ADR-0187).
- Live task derivation, correction ordering, review rounds and recovery depend
  on supervisor ancestry. Keeping that protocol avoids a second execution engine.
- The existing append-only delivery transaction can carry portable completion
  alongside terminal evidence. Ordinary squash publication needs no new command.
- Provider discovery: knowledge provider unavailable.

## Plan and specification reviews

Independent shaping review, first pass:

> P2 — Define record corruption separately from content drift. AC-0002 covers
> changes to all tracked content, including completion.json. AC-0003 instead
> requires malformed completion records to refuse, while the plan excludes that
> file from the tree binding. Scope the bound tree explicitly and state record
> mode validation.
>
> P2 — Governing supersession is not reviewable yet. ADR-0188 is named but absent.
> Supply its decision and partial-supersession boundary before sealing the spec.
>
> P3 — Split absence of recovery writes from absence of execution authority, and
> atomic recording from repeat-call idempotency.

Disposition: all fixed. The spec separates these guarantees, defines record
validation, and cites the supplied ADR-0188. The append-only filename is
`completion.jsonl` to reuse existing recovery behavior.

Independent shaping re-review:

> Clean. The revised criteria separate content drift, malformed evidence,
> mutation authority, atomicity and idempotency. ADR-0188 resolves the publication
> exception while preserving live-run recovery and authority. No consequential
> grounding gaps. Plan approval is outside this reviewer's supported modes.

Independent adversarial pre-execution plan review:

> Clean — ready to commit.

The review also identified the existing CLI retry-cap check after nonterminal
status. The plan and implementation exclude published stale evidence from live
retry-cap enforcement, with a regression test.

Independent security design review:

> Clean — ready to commit.
>
> Not checked: implementation-level parser bounds, Git-object handling and atomic
> write behavior; verify the code and regression tests before completion.
> Scanner results and generated adapter integrity were not run in this review.

## Regression proof

The initial real-Git squash regression failed before implementation: the clone
contained one feature commit with no supervisor trailers, but status was not
terminal (1 failed, 24.49 seconds). The first implementation pass then passed
16 publication tests in 49.99 seconds. Tests run with process inspection allowed;
the filesystem sandbox prevents the supervisor from checking its own process
start time. Fixtures stay in disposable temporary repositories.

## Final verification and implementation reviews

Independent adversarial implementation review found:

> Content drift skips required receipt-link validation. AC-0003 requires
> completion fields to pass terminal-receipt linkage checks, but those checks run
> only when the content binding is current. Changing the completion receipt ID
> to a nonexistent receipt and changing README.md returns exit 0, stale status
> and no refusal. Validate linkage independently of content freshness.

Disposition: sustained. The regression reproduces the finding. Adjacent tests
also expose unknown protocol fallback and corrupt evidence hidden by staleness
(4 failed, 1 passed, 25.42 seconds). The spec and plan clarify that malformed
evidence refuses independently of well-formed content drift. The reader now
validates all receipt links before checking content freshness and refuses invalid
protocol declarations. The added regressions pass.

Independent adversarial implementation re-review:

> Clean — ready to commit.


### Final test evidence

- Focused real-Git integration: **45 passed, 98 deselected, 223.58 seconds**.
  Covers publication corruption and drift, squash and shallow clones, corrections,
  adoption, terminal crash points, idempotency, no-store status and pinning.
- Release registry: **32 passed, 23.32 seconds**.
- Pack test-boundary self-tests: **162 cases passed**.
- Installed generated CLI: passed an actual subprocess status check in a
  one-feature-commit shallow clone. Status reports terminal, current and
  committed-records-only; mutation refuses without the original run store.
- Ruff and mypy passed (158 source files). Precheck passed self-host parity,
  Core release consistency and Bandit. Deep catalogue lint passed with existing
  warnings. Spec alignment, status, graph pointers and priorities passed.
- An earlier broad integration run was stopped to fix the review finding after
  116 tests passed in 519.38 seconds. This is partial evidence, not a full pass.

### Review scope

No rendered UI or frontend code changed, so experience and frontend reviews do
not apply.

Independent security implementation review (`security-reviewer`, current source):

> Concerns
>
> 1. Later protocol declarations can bypass missing-log protection.
> `_supervisor_publication.py:213` checks only the first approval, although
> admission writes `completion_protocol` on later approvals too. If a legacy
> first approval is followed by a protocol-1 approval, deleting the completion
> log selects legacy validation despite the retained declaration. This is a
> defense-in-depth gap for mixed records; it grants no execution authority.
> Fix: enforce missing-log protection when any retained approval declares the
> portable protocol, with a regression covering an unmarked first approval.
>
> Not checked
>
> SAST/SCA execution and generated adapter integrity: the orchestrator supplied
> passing gate evidence; this review inspected source.
> Runtime isolation on Windows and deliberate same-user replacement of all
> evidence: the former requires platform execution; the latter is an explicitly
> accepted limitation of committed-records-only verification.

Disposition: sustained and fixed by checking every retained declaration. The
regression failed before the fix (1 failed, 32.42 seconds). No migration route
was added.

Independent security implementation re-review:

> Clean — ready to commit.
>
> Not checked
>
> Final regression and scanner execution: the orchestrator owns those gates;
> the corrected guard and regression were inspected.
> Windows runtime isolation and deliberate same-user replacement of all
> evidence: the former needs platform execution; the latter remains an
> explicitly accepted limitation of committed-records-only verification.

Independent quality implementation review (`quality-engineer`, whole spec):

> Concerns
>
> 1. Published status reports the initial review budget as completed-run state.
> `_supervisor_publication.py:236-238`. The approval snapshot predates
> implementation reviews and failed gates, so publishing a completed run resets
> the displayed counters even while `retry_count` reports later failures; the
> normal reader updates these counters in `_supervisor_loop.py:382-428`.
> Fix: expose accurate retained accounting or clearly indicate that completed
> accounting is unavailable, with a regression covering a run that consumed
> review or retry budget.
>
> 2. The duplicate-key regression cannot detect removal of duplicate-key
> validation. `test_supervisor_publication.py:150-151`. This fixture lacks both
> the required trailing newline and the other required fields, so it still
> refuses if `_object` stops rejecting duplicates. Fix: make duplicate keys
> the only defect in an otherwise valid completion record and verify that
> disabling duplicate rejection makes the regression fail.

Disposition: both sustained. Portable status now explicitly marks completed
review accounting unavailable, with a null budget rather than initial counters.
The duplicate-key fixture now has all required fields and framing. Replacing
its parser's duplicate check with ordinary dictionary construction in memory
makes the strengthened regression fail as intended (1 failed, 35.17 seconds).
The unmodified final publication suite passes: **34 passed, 92.78 seconds**.

Independent final adversarial implementation re-review:

> Clean — ready to commit.

Independent final quality implementation and whole-spec re-review:

> Clean — ready to commit.

After these fixes, Ruff, mypy (158 files), self-host regeneration and precheck
(self-host parity, release consistency and Bandit) passed again. The generated
installed CLI's one-commit shallow-clone smoke passed again, including mutation
refusal without a local store. The earlier adoption and pinning evidence remains
applicable; these fixes affect only published-record validation and output.

## Closeout

All nine acceptance criteria have completed proof. All review findings are
resolved. ADR-0188 partially supersedes the old publication-history constraints;
live-run recovery remains unchanged. Core version is 5.0.10 and projections are
regenerated. Existing runs are not migrated. The owner subsequently authorized PR publication,
CI repairs and squash merge once green. Remote freshness was then verified by
fetching origin; the feature branch matched main before its feature commit.
Core 5.0.10 release highlights provide the Now page update.

### CI coverage repair

PR CI found that the new integration suite was absent from the workflow's
explicit suite list. Added it to the existing product-ref job and included its
measured local cost in the job's budget comment; the timeout remains 30 minutes.
The suite-registration tests pass: **6 passed, 0.93 seconds**. Runtime code is
unchanged.

The pack source check also required the new `invalid-completion-record` code in
the refusal table. Added its explanation and recovery guidance, then regenerated
projections. Combined source and CI-registration checks: **22 passed, 7.40 seconds**.

CI's ADR shape gate also rejected explanatory suffixes in two supersession
metadata fields. Removed those suffixes; ADR-0188 retains the publication-only
scope. All 188 ADRs pass shape and index checks; shape fixtures: **91 passed**.
Independent review of the metadata correction is clean. A local full build-check
attempt stopped earlier at an unrelated existing supervisor record whose status
needed a sandbox-denied Git write; this is not a full local gate pass.

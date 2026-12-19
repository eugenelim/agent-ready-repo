# Work-loop finish checklist

A supervised or light-mode run refuses to declare done until every assertion below holds. Session execution finishes by [Session loop](session-loop.md).

## Finish checklist

Refuse to declare done until all five assertions hold. Each one groups the
obligations it asserts, and nothing nested under it is optional. Light
mode's checklist deltas are in [`references/light-mode.md`](light-mode.md).
Knowledge capture is not a completion condition and is not on this list; it
runs after the loop closes, under [Capture](../SKILL.md#capture).

- [ ] **Acceptance criteria satisfied.** The original accepted intent is complete, or its owner explicitly narrowed
  or waived the remaining required work. A merged PR, retry cap, or review
  stasis alone is not completion; work the intent did not require needs no
  backlog entry unless the owner explicitly requested capture through
  `work-intake`.

- [ ] **Verification passed.**
  - GATES were clean (lint, typecheck, tests).
  - **If the change ships something a user invokes** (CLI, library API, agent, UI): the real built artifact was exercised end-to-end through its documented happy path and the observed result recorded — a passing unit gate alone does not satisfy this. Trust the running artifact, not the build exit code.
  - Did the run drive a surface or feature its verify entry does not cover? If so, record or promote it per the verify-entries doctrine.

- [ ] **Review passed, residuals surfaced.**
  - **Full mode:** the supervisor's review readiness is satisfied: every role it selected from `review-rules.json` has a current report and has no unresolved Blocker or Concern, every finding has an assessment, and every supported finding is fixed or accepted as a risk by its named owner. A role is a named skip only when `review-rules.json` marks it non-mandatory. A missing, invalid, or named-skipped mandatory reviewer blocks. Silent skips are not allowed.
  - **Light mode:** the reviewer obligations in [`references/light-mode.md`](light-mode.md) are satisfied.
  - Whole-spec high-risk pass (final loop of a multi-loop spec only, and only when the spec's whole change surface is high-risk): same select-or-note rule.
  - The resolve-vs-surface disposition record exists: every REVIEW Blocker and Concern is resolved, and every unacted Nit is deferred with its citation.
  - One `json review-verdict.v1` record was emitted per [`references/review-verdict-record.md`](review-verdict-record.md); in full mode byte-identical to the PR `Review verdict` block, its findings taken from the supervisor's reports and assessments; no score altered state.
  - **Review-shape check completed.** Inspect raw diff lines, material volume,
    and reviewable behavior and test lines for each intended PR or stack layer.
    Apply PLAN step 5's independence question and its size heuristic; this
    checklist restates neither. Record the review shape and its consequence.
    WIDE work links its source artifact, transformation invariant, command,
    zero-diff re-run, tests, sampled review, and rollback; MIXED and DEEP work
    links its dependency-ordered boundaries.

- [ ] **Artifacts consistent.**
  - **Implementation completion only (code mode and direct-light):** the
    completion evidence handoff exists, including durable-output status
    and stable evidence references; tests and implementation evidence are
    capability proof, not product intent, rationale, ownership, or authority, and
    close-work remains separate.
  - **Direct-light only:** the session handoff states the requested outcome, implemented scope, verification evidence, non-goals and independently scoped follow-ons, and any discovered reason future work should use a durable spec.
  - **When a persisted spec exists, doc-drift invariants hold**: spec `**Status:**` set to `Shipped` (code mode) or `Approved` (spec-plan mode, which ends after plan approval without proceeding to EXECUTE); **full mode:** also `plan.md` `**Status:**` `Done` — in `spec.md` use spec vocabulary only (`Draft | Approved | Implementing | Shipped | Archived`; plan vocabulary `Drafting/Executing/Done` there is invalid and will fail `lint-spec-status.py`); every final accepted AC is `[x]`; any separable follow-on is outside the AC list with its own owner/artifact reference; historical `(deferred: <slug>)` anchors still resolve through `docs/product/captured/<slug>.md` or an open intent, brief or spec file; intra-repo references the change touches resolve. Run `python '<skill-dir>/scripts/lint-spec-status.py' --root .` where Python is available. Per-spec invariants cover the specs changed against the base ref; the dangling-reference and deferral-anchor invariants always cover every spec. Add `--all` for the exhaustive per-spec sweep — use it when a base ref will not resolve, or in a gate. Add `--verbose` to list the warn-only findings the clean summary only counts. When no spec exists, do not run the spec-status lint.
  - **Typed graph pointers in changed artifacts.** Run `python '<skill-dir>/scripts/lint-graph-pointers.py' --root . --base-ref <base>`, where `<base>` is the same target the base freshness check used (for example `origin/main`, or the `--target` given). Exit 1 names an artifact whose intent, brief, or intent-valued Discovery pointer is untyped or points at nothing: rewrite it as a typed reference naming an existing target. Exit 2 means the check could not complete (for example the base does not resolve); that is not a pass. Artifacts the change did not add or modify are never checked.
  - **Priority fields in the corpus.** Run `python '<skill-dir>/scripts/lint-priority-field.py' --root .`. Exit 0 is clean. Exit 1 names an item and its code: for `duplicate_priority`, keep exactly one `Priority:` line; for `invalid_priority`, set the value to one of `urgent`, `high`, `medium`, `low`. Exit 2 means the check could not complete safely; that is not a pass.
  - **A shipped feature's user-facing documentation is updated.** A spec is the
    team's permanent record of the contract; its user-facing description belongs in
    the guides — reference for authoritative description, how-to if users need a
    recipe, explanation if it introduces a concept. The spec workflow is not done
    until those are updated.

- [ ] **Repository state valid.**
  - `git status` shows no uncommitted or untracked files (except gitignored scratch).
  - Conventional commit format used; no force-push to shared branches.
  - [ ] **Pull request opened, or the offer withheld.** Decide capability from
    exit status and the `viewerPermission` enum. The delimited table below is the
    whole decision; nothing outside it is an input.

    <!-- pr-capability-decision:start -->
    - when: `gh api user` exits non-zero | offer: no | message: none | record: `probe-unavailable`
    - when: `gh api user` exits zero and `gh repo view --json viewerPermission --jq .viewerPermission` is unreadable | offer: no | message: none | record: `permission-unavailable`
    - when: `gh api user` exits zero and `gh repo view --json viewerPermission --jq .viewerPermission` is outside `WRITE` `MAINTAIN` `ADMIN` | offer: no | message: none | record: `permission-insufficient`
    - when: `gh api user` exits zero and `gh repo view --json viewerPermission --jq .viewerPermission` is one of `WRITE` `MAINTAIN` `ADMIN` | offer: yes | message: none | record: `pull-request-opened` or `offer-declined`
    <!-- pr-capability-decision:end -->

    Fill this repository's own pull-request template when it has one — the
    installer preserves an existing convention precisely so it stays
    authoritative, and overriding it here would hand reviewers a body in a shape
    their repository does not use. Fall back to the template in this skill's
    `assets` folder only when the repository has none. Either way, write the body
    by [`references/pr-authoring.md`](pr-authoring.md). Record the outcome
    name in the completion evidence: silence is owed to the reader, not to the
    record, and without it a run that never probed is indistinguishable from one
    that probed and refused. The reason the table reads an exit status rather than
    a message is that a blocked credential store makes `gh auth status` report an
    invalid token and `gh repo view` report a connection failure, so neither
    message states the cause; an exit status carries no such claim.

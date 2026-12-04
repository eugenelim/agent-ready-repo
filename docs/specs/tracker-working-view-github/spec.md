# Spec: tracker working view github

- **Status:** Shipped <!-- Draft | Approved | Implementing | Shipped | Archived -->
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0127; ADR-0077; ADR-0019
- **Brief:** brief:github-intent-working-view
- **Discovery:** none
- **Contract:** none
- **Shape:** integration
- **Depends on:** spec:tracker-projection-profile-table, spec:bounded-remote-create-action, spec:tracker-working-view-jira-software


> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` are what a completion gate reads, and an amendment
> changes them. `Outcome`, `What Changes`, `Durable Outputs`, `Follow-ons` and
> `Assumptions` are working material: they orient a reader and an author corrects them in place
> as the work teaches, without an amendment and without a review round. A review
> finding against working material is advisory — it cannot block, because nothing
> gates the text it cites. Marking the tiers is the spec's job; honouring them
> when a finding is adjudicated is the reviewing surface's.

<!-- **Durable-spec fill.** This template governs work that needs a durable
behavior contract for one delivery slice. Fill Outcome, What Changes, Agent
Rules, Testing Strategy, and Acceptance Criteria to the depth the durable work
requires, and Assumptions only where something is unresolved. The sibling plan carries the implementation and verification strategy.
Eligible direct-light work does not create this artifact. -->

<!-- **Present tense, as-built.** Write every body section below as if the
feature already exists and always worked this way — no "will be", no
"previously X, now Y", no deprecation timelines, no version-stamped history.
The body describes the current contract; decision history lives in ADRs and the
release changelog. `plan.md` holds to the same rule: its `## Changelog` records
approvals, not how the approach evolved. -->

## Outcome

A team running GitHub Issues + Projects sees its canonical intent tree as
GitHub work it can act on, within the depth GitHub's sub-issue hierarchy
allows, and gets shaped intent written back onto issues it already holds.
Success is that the board carries the tree's structure without anyone
rebuilding it by hand.

## What Changes

- GitHub Issues + Projects gains a column in the shared level-to-object profile
  table —
  `packs/product-engineering/.apm/skills/intent/references/tracker-projection.md`
- `github-refresh`, which already owns GitHub issue projection writes, gains the confirmed
  create path — `packs/github/.apm/skills/github-refresh/`
- A GitHub projection renders ADR-0127's range as issues and sub-issues
  carrying a back-reference — `packs/github/`
- The GitHub return leg extends to shaped intent on existing issues —
  `packs/github/.apm/skills/github-refresh/`

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | Applicable — the confirmed create path lands in the skill that already owns GitHub writes | `packs/github/.apm/skills/github-refresh/SKILL.md` | this spec | the create action handled there, and `github-brief-intake` still refusing every write verb | no write verb runs without the bounded action set's confirmation |
| Reusable learning | Applicable — the vendor limits are scalars that change at source | `docs/specs/tracker-working-view-github/notes/` | this spec | a dated extract of GitHub's own sub-issue documentation carrying the nesting and per-level maxima | the implementation reads the extract rather than literals |
| Maintainer procedure | Applicable — the GitHub adapter supplies its column under the shared classification contract | `packs/product-engineering/.apm/skills/intent/references/tracker-projection.md` | this spec | the column resolves against a real GitHub render | the render matches every row |
| Release history | Applicable — the GitHub adapter and product-engineering profile change | `docs/product/changelog.d/<fragment>.md` | this spec | one entry | the fragment names both changed packs |
| Current architecture | Not applicable — the pattern document is the Jira Software slice's output and this slice conforms to it | — | — | — | — |

## Agent Rules

The three-tier guard that keeps an implementing agent inside the lines.
*Always do* applies without asking; *Ask first* requires human sign-off
before proceeding; *Never do* is a hard rule, even under time pressure.

### Always do

- Satisfy ADR-0127 D1 and D3: where the tree is deeper than GitHub can nest,
  collapse the surplus rungs onto the carrier the GitHub profile declares and
  keep the rollup resolvable.
- Carry the canonical identity on every projected issue and the issue identity
  where a repository reader can find it.
- Derive the stable projection key from the verified canonical source. Use a remote back-reference to find candidates and verify them against the local mapping or pending reservation.
- Route every mutation through the bounded action set in
  `packs/core/.apm/skills/work-intake/scripts/refresh.py`, under the
  confirmation contract that file already enforces.

### Ask first

- Projecting a rung whose children would exceed GitHub's per-level sub-issue
  maximum, which is a capacity limit rather than a depth one.
- Any use of a write verb outside the bounded action set.

### Never do

- Violate ADR-0019 D5 as ADR-0077 D6-D12 refine it, by letting anything read
  off the tracker acquire authority over canonical intent.
- Violate ADR-0127 D4 by projecting an agent-internal unit as a managed item,
  or D4a by projecting a same-repository delivery brief.
- Violate ADR-0127 D3 by truncating a rung GitHub cannot nest. Depth is a
  collapse case, never a refusal.
- Violate CAP-0004's no-new-runtime guardrail.
- Re-decide a variation point the Jira Software slice's pattern already settles.
- Add a write verb to `github-brief-intake`. That skill reads; `github-refresh`
  owns issue projection writes. The existing PR coordinator owns PR operations.
- Give a projected issue a second parent.

## Testing Strategy

- **Vendor limits: goal-based check.** The nesting depth and per-level
  sub-issue maximum are read from a recorded extract of GitHub's own
  documentation held under `notes/`, with its retrieval date, and the
  implementation reads those values rather than literals. A limit that has
  moved at source shows as a stale extract, not as a silently wrong contract.
- **Collapse behaviour: TDD.** A tree deeper than GitHub can nest collapses
  onto the pattern's carrier; the surplus rungs are asserted present, not
  absent.
- **Fan-out refusal: TDD.** Exceeding the per-level maximum is a capacity
  limit with a definite refusal.
- **Projection mapping and idempotency: TDD**, against fixtures, reusing the
  pattern slice's reference-tree shape.
- **The write path: goal-based, manual QA.** No test writes to a live GitHub; a
  recorded confirmation transcript is the evidence.

## Acceptance Criteria

- [x] Projecting the reference tree onto an empty repository yields one GitHub
      managed issue per floor identity and a resolvable carrier for each ancestor. A run yielding zero objects fails.
- [x] The rollup from the floor rung to the top rung of that projection
      resolves through each carrier the collapse selected.
- [x] A projected GitHub issue names the canonical artifact it came from.
- [x] A repository reader can determine which GitHub issue a rung was
      projected to, from the repository alone.
- [x] A tree deeper than GitHub's nesting maximum collapses its surplus rungs
      onto the pattern's carrier, and every surplus rung is still reachable in
      the rollup.
- [x] The nesting maximum and the per-level sub-issue maximum are read from the
      installed vendor extract linked from `notes/`, not from literals in the
      implementation.
- [x] A rung whose children exceed the per-level maximum is refused with the
      limit named.
- [x] No projected issue has more than one parent.
- [x] Projecting the reference tree onto a repository that already holds the
      team's issues yields no second managed object for any rung an existing
      issue already carries the back-reference for.
- [x] Where an unlinked counterpart exists and no explicit link was approved,
      the projection names the collision and refuses before mutation.
- [x] Projecting an unchanged tree a second time changes no issue count.
- [x] No write verb executes without the bounded action set's single-use,
      session-fresh confirmation.
- [x] The GitHub profile declares the create capability, and before that
      declaration lands the action refuses even though it is present in the
      shared action set.
- [x] Text placed in a GitHub issue title or body cannot select the action,
      the target, the destination, a field, the credential or the content of a
      confirmation.
- [x] A confirmation presented for a write shows the exact per-item payload and
      the protected-field set that write will not touch.
- [x] One fresh confirmation creates exactly one intended issue, and
      re-presenting it creates nothing.
- [x] `github-brief-intake` executes no write verb.
- [x] Repository scope is derived from the canonical artifact's owning
      repository and the projection target's, not from a hand-maintained list.
- [x] A delivery brief whose work stays in the canonical artifact's own
      repository produces no GitHub object.
- [x] A delivery brief whose work crosses a repository boundary produces
      exactly one managed GitHub object.
- [x] An agent-internal unit produces no GitHub object that is scheduled,
      assigned or counted.
- [x] Projection runs only when invoked and leaves no resident process.

- [x] GIVEN a linked feature issue and an equivalent inline issue, WHEN independent coordinators shape the first eligible worker, THEN both contracts identify the same outcome, schemas, targets, Non-Goals and GIVEN/WHEN/THEN examples.
- [x] GIVEN an explicitly selected existing issue, WHEN the repository and immutable issue identity are verified and its mapping is approved, THEN the first confirmed update appends a versioned projection comment and preserves the authored body byte-for-byte.
- [x] GIVEN a verified created or explicitly linked issue, WHEN approved membership is applied to the selected Project, THEN readback records the issue and Project-item identities separately, and a rerun produces exactly one issue and one membership.
- [x] GIVEN a verified issue create and an uncertain Project membership write, WHEN the coordinator resumes, THEN it reads back the issue and selected Project item separately, creates no duplicate and reports any unresolved membership.
- [x] GIVEN a human edit after preview, WHEN a confirmed update is attempted, THEN it preserves authored content and refuses a stale update. A remote back-reference without an authorized local mapping grants no write.
- [x] GIVEN an accepted prerequisite and an unrelated open worker PR, WHEN a fresh coordinator resumes, THEN only eligible work is handed off with acknowledged ownership. A missing grant yields a handoff with no remote effect.

- [x] Existing Jira creation, existing tracker refresh processors and authority-record readers retain their supported actions and receipt semantics. See the [verification ledger](notes/verification-ledger.md).

## Follow-ons

none

## Scope decision

The [GitHub delivery brief](../../product/briefs/github-intent-working-view.md) owns the sequence. Prove issue identity and Project membership separately, then verify the return edit and resumable coordinator handoff. Jira supplies the earlier design evidence. A GitHub deployment needs no Jira account or Atlassian pack.

## Return edit contract

Issue body edits expose no verified compare-and-swap contract for this workflow. A return edit publishes an attributed, versioned comment and verifies its identity and exact content. A stale preflight refuses. A concurrent body edit after preflight survives because the write adds a comment.

## Assumptions

- Whether GitHub Projects v2 board fields are needed for the rollup to be
  readable, or whether sub-issue nesting alone carries it. Community reports
  say grouping by parent issue duplicates parent rows or drops parentless
  issues; whether that degrades the rollup enough to matter is observable only
  against a real board, and an adopter settles it.

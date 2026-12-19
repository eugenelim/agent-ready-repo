# Work-loop DECIDE step

This is Step 5 of the [work-loop procedure](loop-procedure.md). It routes each implementation or reviewer discovery and holds the ladder of answers to a sustained finding.

## Step 5. DECIDE

Route each implementation or reviewer discovery by whether the accepted
intent requires it, before deciding whether it belongs in the current review
unit. The work-loop interprets the result; the reviewer keeps its narrow
Blockers / Concerns / Nits contract:

| Required? | Session decision | Disposition |
| --- | --- | --- |
| Required | Include now | Add it to the current plan or session. |
| Required | Do not include | Stop incomplete unless the owner explicitly narrows or waives the accepted intent. |
| Not required | Include now | Obtain an explicit scope change; it then becomes accepted intent. |
| Not required | Include now, ride-along eligible | Admit it only if it passes every clause of the bundled-fixes carve-out. That test decides, not this row: a change failing any clause needs the owner's scope change like any other. |
| Not required | Do not include | Exclude it with no durable follow-on by default. |
| Unclear | — | Ask the owner before acting. |

**Required** means satisfying the current intent needs it. That is the
trusted request itself; every obligation of an accepted contract — acceptance
criteria, boundaries, `Tests:`, plan tasks; the effective repository and skill
rules the work must obey; and the mandatory finish-checklist duties. A
direct-light run has no acceptance criteria and its requested outcome is
required all the same.

Required also covers any finding showing the current change is incorrect or
unsafe, whether or not anything names it. That is correctness or security
**of this change or the accepted outcome** — an unrelated nearby defect is
not required, because every nearby defect as scope is the boundary the
completion doctrine rejects. Those grounds, and a stated acceptance
criterion, are the only ones for expanding the frontier past current intent.

Ask what the intent needs, not what the procedure obliges you to do about a
finding you already have.

Everything else is not required, however much it would improve the code. Your
own judgement that a discovery fits the spirit of the work is not an
obligation; routing on it is what opens a frontier that never closes.

Only the owner may narrow or waive an accepted intent. A required discovery
may share the current review unit only when the accepted contract authorizes it
and it qualifies under the bundled-fixes carve-out. Otherwise, it is the next
independently reviewed unit in the same session: in full mode, add it to the plan as a task by a working-plan edit, so the supervisor runs it through gates and review; in light mode and pre-approval review, run GATES, REVIEW, and the human gate again.

**Execution-path check.** Before routing any finding to `apply`: confirm the fix reaches a live code path — trace the entry point or find its callers; `repository-exploration` can gather that caller evidence when one search will not settle it. A guard that no caller exercises doesn't close a finding; a test that drives a mock seam instead of the real entry point doesn't count.

Before taking a ladder answer, classify every sustained finding's cause as
`task-level` or `LLD-level`; an unresolved cause depth authorizes no repair.
For an `LLD-level` cause, take `repair-the-generator`: instances are the
tasks named in the implicated sub-section's `Owned by:` field. Traverse only
down from the LLD decision to those tasks, never tasks up to the LLD. Route a
correction by its kind, per
[delivery-contract-lifecycle.md](delivery-contract-lifecycle.md):
grounding arriving for an `implementation-discovered` seam or design means,
and each later correction, is a controller edit of the plan's `## Design (LLD)`
made as an in-envelope working-plan change, and a
settled decision the work falsified is a plan error taking controlled
amendment. The verification ledger keeps execution observations, never either.

An author answering a sustained finding walks this ladder in order. Take the
first answer that applies, then stop; do not evaluate the rest. A sustained
finding does not by itself require an edit.

### Cut

- `drop-the-claim` — the assertion is not obliged by anything, so removing it
  changes no stated outcome. It operates on an assertion, not a sentence or item,
  and applies only to an assertion no surviving contract obligation depends on.
  When the assertion is the whole obligation, removing it removes the obligation,
  and that is `cut-the-item`. When removing it reduces a surviving obligation's
  reach, that is `narrow-the-claim`.
- `cut-the-item` — the obligation itself stops existing.
- `demote-the-claim` — the obligation survives but stops being contract, moving
  to working material with a content pin. It applies when the obligation's only
  check is that a sentence exists. It is inapplicable when an adequate owner
  already exists, and when the target was never contract. Its reason records the
  destination that now owns the obligation, the pin that catches its removal, and
  the owner authority permitting the removal.
  An upstream pin may be revision-bound lifecycle invalidation at its
  destination. A downstream pin remains a content test of the destination
  that owns it.
- `narrow-the-claim` — the obligation stays contract and in place. When
  no check can reach the claimed property, only its stated reach shrinks to
  what a check reaches. When some check can reach the claimed property, do not
  narrow it; strengthen the check until it reaches the stated obligation.

### Route

- `route-to-owner` — an existing owner already covers it.
- `bound-out-of-scope` — it leaves this scope with a named follow-on owner.

### Fix

Before repairing, walk the surfaces the repair reaches and repair them in one
action. A repair's check asserts the repaired property itself, not only a
consequence of it.

- `repair-the-generator` — what produces the artifact is at fault, not this
  instance.
- `repair-the-artifact` — edit so the finding no longer holds.

### Hold

- `dismiss-and-re-present` — declined, reason recorded, and re-presented next
  round.
- `accept-as-proportionate` — left as it is, reason recorded.

Demotion versus narrowing turns on one question: should this still be an
obligation a completion gate reads? If yes and only its reach is wrong, narrow.
If no, demote. Demotion removes an accepted obligation, so it needs owner
authority and stays unresolved until that owner-authorized amendment lands; it
is never free.

Every walk starts from the cited location and expands to every other instance of
the same claim, the companion statements that describe it, and anything that pins
any of those.

Every answer walks its surfaces before it is taken, and the direction differs:
cut walks backwards to what referenced the removed thing; route walks outwards
to confirm the owner covers the whole claim, then back to remove what still
states it locally; fix walks sideways across other instances, the companions
describing them, and anything pinning those; hold walks forwards so the next
round can see the decision. Every review round closes with two traversal
instruments rather than one: a literal sweep for repeated text and named
references, and a semantic walk for paraphrased companions that share no
string. After a repair, run both instruments again, then re-run the step-8a
anchor-test sweep over every file the repair touched. Each change opens its own
frontier, so continue until the frontier is empty. What the walk finds feeds
back into the choice of rung: a claim living on many surfaces is evidence for
repairing its generator or dropping it.

- **Blockers** → include the correction the current intent requires. Re-run
  GATES and REVIEW after each fix; use the next review unit when it cannot
  safely share this one.
- **Concerns** → apply now only when authorized by the accepted contract and
  the bundled-fixes carve-out; **required** work that cannot share this unit
  moves to the next. Work that is not required does not open a next unit.
- **Nits** → never fix automatically. Defer an unacted Nit in `findings[]` with
  its citation and `status: deferred`; adjudicate only when the thread intends to
  mutate. Before any edit, promote `effective_severity` to at least Concern if
  its intended repair changes behavior, architecture, dependencies, or more than one file.
- **Excluded work** → acknowledge it in the PR's *What did you not change that
  you considered?* answer. Do not create a durable follow-on by default. If
  the owner explicitly asks to remember it, route the request through
  `work-intake`; do not create a `[backlog].open` entry or `(deferred: <slug>)`
  marker merely because this loop did not include the work.

**Scratch note.** After routing each finding: if it revealed a non-obvious trap — something that would have changed your approach — save a one-line note to your IDE's native scratch (Claude Code: memory file; Codex: `.context/` scratch). Format: `[kind] title — what triggered it`. These feed [Capture](../SKILL.md#capture).

**Route a ready-now defect in this pass, not at Capture.** A scratch note
naming a specific, real defect that can be finished this session without a
decision nobody present will make is loop work, and this pass is where its
route is settled, because a route taken in-session needs a loop that is still
open. [Capture](../SKILL.md#capture) maps where a note goes; it does not reopen one.

### Review verdict record

Emit exactly one fenced `json review-verdict.v1` block per review unit; full mode copies the pre-human-decision block byte-identical into the PR `Review verdict` section. States are `BLOCKED` → `CHANGES_REQUIRED` → `READY_WITH_RESIDUAL_RISK` → `READY`; no score is a gate; it never replaces the human merge decision. Load schema, state precedence, and residual-eligibility from [`references/review-verdict-record.md`](review-verdict-record.md).

**Completion handoff:** produce the bounded evidence [record](delivery-contract-lifecycle.md); it never performs closeout or grants authority.

When gates are green and the mode's review requirements are satisfied → proceed to [Finish checklist](finish-checklist.md).

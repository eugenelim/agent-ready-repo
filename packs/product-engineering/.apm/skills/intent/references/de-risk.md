# de-risk mode

Stage: `de-risk`, an `intent` mode. On the short route it is step 2 of 3 (after `frame`, before `decompose`); on the longer route it is the validate step, step 4 of 6 (after `diverge-solutions`, before `place-bet`); on the supervised route `discovery-loop` calls it at G1.

Test whether a framed `intent`'s bet holds before you build it out. The flow:
**reversibility triage → riskiest assumption → predeclared kill condition →
prototype-approach → survive/kill verdict.** It operates on *this* intent at
*its* level — the kind of assumption that dominates follows the level:
**product-level** (`product-vision` / `product-strategy`) → **market-existence**;
**capability** → architectural / adoption; **feature** → **desirability**. The
predeclared kill condition is the load-bearing guard against validation theatre.

**`market-existence` — the product-level kind.** At `product-vision` /
`product-strategy` the bet is not "do users want this feature" but
**market-existence**: *will anyone want this at all* (market desirability) **and**
*can this be a business* (viability). It is **categorically distinct** from
feature-level `desirability` — a different token for a different question, named so
the viability half cannot quietly drop out — and it is tested **once at the top**,
not re-litigated per sibling feature. It reuses the existing pre-PMF **qualitative
bar** in `references/kill-condition.md` (no new mechanism): predeclare a clear
qualitative line, in 0-to-1 terms, before you probe.

Key–value / one record — For a single record's fields, use an aligned key: value list, not a two-row table.

## When to invoke

In tracker-owned mode, read the current issue and record the test and verdict
there. In reconciled mode, compare the fields before applying the verdict.
Follow [Tracker intents](tracker-intents.md) for both modes.

Before de-risking, confirm:

1. The intent is **framed** (outcome + opportunity + assumptions seeded by
   `intent frame`). If not, frame it first — you can't de-risk a bet you haven't
   stated.
2. There is a **riskiest assumption worth testing** — one that, if wrong, sinks
   the bet. If every assumption is low-risk and cheap to reverse, say so and go
   straight to `intent decompose`; ceremony on a safe bet is waste.

## Procedure

1. **Reversibility triage.** Classify the bet: a **one-way door** (expensive or
   irreversible — a public API, a data migration, a contract many teams depend
   on) or a **two-way door** (cheap to undo — behind a flag, a small cohort).
   The full triage is in `references/reversibility-triage.md`. This sets the
   *default* prototype-approach (step 4) — it does not lock it.

2. **Name the riskiest assumption — "what would have to be true".** From the
   intent's assumptions, pick the one with the highest risk × least evidence.
   Front it with *what would have to be true* for the bet to pay off, then
   restate the single riskiest condition as the test target. When the riskiest
   assumption is feasibility — can this be built on what exists — ground it
   against a reachable current-architecture artifact and cite it in the test
   target. When no such artifact exists, check your available-skills roster for
   `architect-assess` and offer it as the cheap probe. If it is not in the
   roster, continue with this skill's own behaviour and say nothing about it: no
   mention, no note, and no error.

3. **Predeclare the kill condition — in the test's own currency.** Write down,
   **before** running anything, what result would kill the bet — a number where
   you have traffic (an MDE / conversion line), a **qualitative bar** where you
   don't ("proceed only if ≥ 4 of 6 target users do X"). See
   `references/kill-condition.md`. Declaring the line *before* the result is what
   separates real validation from theatre.

4. **Choose the prototype-approach and run it.** This is the choosable, per-intent
   mode — defaulted by the triage, overridable — and it changes how you work
   (`references/prototype-approach.md`):
   - **`validate-first`** (default for one-way / outcome-led): the kill condition
     is set; build the cheapest probe that tests it; take the result.
   - **`prototype-led`** (default for two-way / taste-led): build a cheap
     prototype early and let what it reveals **drive** refinement — the build *is*
     the test. Feed findings back into the intent as you go.

5. **Verdict — survive or kill.** Compare the result to the predeclared line.
   **Survived** → the intent is ready for `intent decompose`. **Killed** → record
   what you learned, and either reframe the intent (`intent frame`) or, if this is
   a child intent, let the kill bubble up to its parent. Either way, fold what the
   prototype revealed back into the intent.

## The validation-hook field — desk-grounding is not validation

The predeclared kill condition answers *what result would kill the bet*; a
**validation hook** pairs it with **the real-world activity that would confirm or
enrich it** — the interview, diary study, Wizard-of-Oz pilot, or usability test a
human would run. Carry it as a **validation-hook field** on the de-risked intent:

```
validation_hook:
  assumption: <the riskiest assumption, restated>
  kill_condition: <the predeclared line, in the test's own currency>
  activity: <the real-world activity that confirms or enriches it>
```

This is the field `plan-validation` consumes to build the validation plan, and the
field the discovery loop's provisional spine (G2) reads to label each node
**grounded** / **surfaced** / **to-validate** — making *converged ≠ validated* a
structural property, not a footnote. **Running the activity is out of charter** —
`intent de-risk` *names* the hook; a human (or `plan-validation` scaffolding)
runs it. A surviving bet whose only evidence is desk-grounding still carries a
`to-validate` hook: desk-grounding is not validation.

## Anti-patterns to refuse

- **Declaring the kill condition after seeing the result.** Post-hoc thresholds
  rationalize whatever happened. The line is set *before* the test, full stop.
- **Dispatching `adversarial-reviewer` to find the risk for you.** The de-risk
  mode never dispatches `adversarial-reviewer`. Naming the riskiest assumption and predeclaring its kill
  condition is the whole of the work here; a reviewer that handed you a
  validation hook would be doing the part you are accountable for, and you would
  be marking its homework rather than taking a verdict. If an upstream review
  already produced hooks, treat them as input to your own choice, not as the
  choice.
- **Testing the cheapest assumption instead of the riskiest.** Comfort-testing
  produces a green light that wouldn't have changed the decision. Test the one
  that sinks the bet.
- **A number where you have no traffic.** In 0-to-1, a fabricated conversion
  threshold is fake rigor; use a qualitative bar and say so.
- **Prototype as theatre.** A prototype that can't fail tells you nothing — if it
  doesn't sting when the bet is wrong, it isn't a test. (`prototype-led` still has
  a predeclared bar; the build being the test doesn't mean the test is skipped.)
- **Formal assumption-testing on a cheap, reversible bet.** If the build *is* the
  test and reversal is free, ship the probe — don't manufacture an experiment.

## Next

When `discovery-loop` or its `discovery-lead` agent called this mode, control returns to the loop's next gate and no offer is made.

Otherwise the outcome is the verdict. Offer at most three options as questions to the user, and start none of them yourself.

- **Survive.** Offer the next stage for each route, each labelled with its route: `intent decompose` (short route) and `place-bet` (longer route). Recommend the one for the route the conversation shows, unless the next paragraph applies. When the conversation shows no route, recommend neither and ask which route applies. The next paragraph never overrides that, because it acts only on the short route.

  On the short route, check your available-skills roster for `architect-design` and offer it as a third option, labelled short route, when § Architecture before the cut in the skill calls for it, at the scope that section picks. When you offer it, recommend `architect-design` instead of `intent decompose`. If it is not in the roster, continue with this skill's own behaviour and say nothing about it: no mention, no note, and no error.
- **Kill.** Offer `intent frame` to reframe the intent, recommended. If this is a child intent, the kill bubbles up to its parent instead.

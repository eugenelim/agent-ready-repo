---
title: How to run a discovery end-to-end
summary: Run the complete divergence-to-validation discovery loop and obtain a ratified, build-ready decision brief.
pack: product-engineering
kind: how-to
---

# How to run a discovery end-to-end

**Use this when:** You have a raw product idea and want a ratified, build-ready decision brief by running the full discovery loop through three consent gates — without skipping the divergence, lensing, and validation steps.
**Prerequisites:** `product-engineering` pack installed; a harness that supports human-in-the-loop gate pauses with an append-only verdict store.
**Result:** A ratified decision brief with a validated spine, ordered dependency-aware backlog, and validation plan, handed off through `work-intake` at G3.

:::note
**Diátaxis: how-to.** A goal-oriented walk through the discovery loop. For *why* it is shaped this way, see the explanation [*The discovery loop*](../explanation/the-discovery-loop.md); for a fully worked example, the tutorial [*Walk a discovery end-to-end*](../tutorials/walk-a-discovery-end-to-end.md); for the slots and roster, the reference [*The discovery sidecar and roster*](../reference/discovery-sidecar-and-roster.md).
:::

You have a raw product idea and you want a ratified, build-ready decision brief — without skipping the thinking. Install the `product-engineering` pack, then:

```text
Run a discovery for a household assistant that drafts meal plans and vendor tasks for approval.
```

This guide belongs to the [robust shaping path](../explanation/the-intent-tree.md#light-and-robust-shaping-paths).

## The one-prompt form (recommended start)

You do **not** need to break the idea into pieces up front. Name it and ask `discovery-lead` to scaffold it:

> *Use the discovery-loop to scaffold the product vision for a household executive-assistant AI — diverge on the product shape first, then converge to a decision brief, and flag what needs validation.*

That single prompt exercises the whole arc: the loop **diverges** into candidate shapes, **surfaces the altitude bet** to you at G1.5, **converges** the one you pick, and **emits a provisional spine** with validation hooks. You answer at three gates; the loop does the rest.

## Answer at the three consent gates

- **G0 (the value seed)** — confirm the outcome is worth pursuing.
- **G1.5 (altitude / MVP)** — this is the load-bearing call: pick the altitude (the narrow slice, or the whole domain) and the MVP boundary, with the candidate shapes as your referent.
- **G2 (the "what")** — ratify the decision brief and adjudicate any value conflict the lenses surfaced (security says no, product says ship).

Your answer is a **typed verdict**, not just yes/no — you can `approve`, `approve-with-constraint` (a scope cut), `redirect`, `explore-alternatives` (reopen divergence), `park`, `abandon`, or `extend` (past a bound). Any answer that would invalidate work **shows you the blast radius first** and waits for your confirmation.

At G1.5, keep the conceptual domain sketch in the domain framing artifact. When ownership and rules need a release baseline, [build the living domain model](model-a-domain.md).

## Targeted phase prompts (redo or deepen one stage)

> - *Diverge only: give me 4–5 candidate product shapes across altitude × mechanic, each with its riskiest assumption — don't converge yet.*
> - *Take the chosen spine to a decision brief, and emit the validation plan (each assumption → kill condition → the real-world activity that would confirm it).*

## Recurse into a sub-idea

A sub-idea is a **node on the same tree**, not a separate project:

> *Recurse into a sub-idea: run a full divergence walk on **recipe integration** as a sub-idea of the household assistant — it becomes a resumable node, not a new discovery.*

The loop walks it depth-first under the same gate ladder and the same outer cap. Park it (`park`) and it persists in the sub-idea index, resumable later.

## Resume — the loop checks before it starts

On a *start* request, `discovery-lead`'s first action is to **scan for in-progress or parked discoveries and offer to resume** before scaffolding a new tree:

> **You:** *Start a discovery for a household assistant.*
> **Loop:** *You have 1 discovery in progress (`household-assistant`, paused at G2) and 2 parked sub-ideas. Resume one, or start new?*

To resume directly: *Resume the `household-assistant` discovery.* The loop loads the workspace, re-runs the connectedness lint, and drops you back where you left off.

## Fold in existing requirements

If you already have a BRD / PRD / SRS for a multi-slice or cross-repository outcome, **seed the loop with it** rather than starting from scratch: hand it to `author-delivery-brief create` + `intent frame`'s brownfield ingest. The loop then validates and enriches it — `frame-domain` grounds it, the lenses add the journey/architecture the doc lacks, `intent de-risk` surfaces the assumptions it states as fact. A single-feature document skips the loop and goes to `new-spec`. The **traceability slot serves as your RTM**. Where governance needs a formal BRD/SRS/RTM with sign-off back out, the loop projects its brief + traceability matrix through the converters (md-to-office) path — not a discovery skill. Full crosswalk: the discovery-loop skill's `references/requirements-crosswalk.md`.

## Prepare requirements for release sign-off

At discovery handoff, give the agent the agreed release scope and a dated requirements export. Include any available design and test records. For example, ask:

```text
Use discovery-loop in release-handoff mode to prepare the handoff for our notification release. Identify the release owner and approver. For each functional or quality requirement, show the primary and supporting components, interfaces, data, rules, tests and validation level. Keep the latency target even though it has no parent feature. Flag missing evidence and pending tests.
```

The release owner gets one row per requirement and a list of gaps to reconcile with architects and testers during delivery. For the matching component inventory and flows, see [Design the architecture](../../architect/how-to/shape-an-architecture-concept.md#specify-a-release).

### Worked example: hand off a receipt requirement

Suppose the product owner includes `REQ-7` under the notification feature and says, “After a notification is sent, issue a receipt.” The tester identifies `TEST-4` as the integration test and says it is awaiting execution. After architecture confirms the participants, the handoff row reads:

| Requirement | Primary component | Supporting component | Interface | Validation |
|---|---|---|---|---|
| REQ-7 | Receipt worker | Notification service | IF-2 | TEST-4 · integration · pending |

The tester owns the missing execution result. The release owner can review the design link immediately and return to the same row when the result arrives.

## Open the release review as HTML

After checking the Markdown draft, ask:

```text
Use release-handoff mode with HTML output. Save a standalone HTML copy beside the Markdown, using the same release records and review status.
```

Open the HTML file locally. This screenshot shows the shipped layout with the synthetic receipt example.

![Notifications release-handoff review with draft status and the receipt example’s evidence tables.](images/release-handoff.png)

## When it hands off

At **G3** the brief decomposes into an ordered, dependency-aware backlog (parked sub-ideas carried as first-class entries); the confirmed handoff is submitted through `work-intake`, which is the route into delivery; the plan's `Depends on:` order sequences it; `work-loop` pulls one item at a time. The brief carries a **required success-metrics / North-Star slot** — it cannot reach G3 without a done-criterion the build loop can iterate against.

## What you have now

- A ratified decision brief with a validated spine, ordered backlog, and validation plan after the required consent gates.
- At G3, submit the approved delivery item through `work-intake`; unresolved validation remains visible rather than silently accepted.

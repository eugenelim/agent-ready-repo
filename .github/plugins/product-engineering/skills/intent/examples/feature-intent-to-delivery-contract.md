# Example — a feature intent that becomes a delivery contract (app scale)

> **This is an example, not a schema.** It demonstrates the *shape* of an
> app-scale feature intent and how its leaf becomes a delivery contract for
> `new-spec`.
> Your intent will look different; copy the *moves*, not the wording.

A solo developer on a single-repo SaaS app runs `intent frame`. Intake infers
**Scale: app** (one repo, app code present) and asks greenfield/brownfield — the
login flow already exists, so **Maturity: brownfield**.

## The intent

```
# Intent: people who forget their password get back in on their own

Today, a person who forgets their password has to email support and wait hours
to get back in. This work lets them reset it themselves in a few minutes. It
cuts about 120 support tickets a week without making accounts easier to break
into.

- **Slug:** self-serve-password-reset
- **Level:** feature
- **Owner:** Product lead, accounts
- **Status:** Draft
- **Scale:** app
- **Maturity:** brownfield

## Outcome
- **Input (steerable):** the share of password resets people finish on their
  own, with no help from support staff, rises from 0% to 80%.
- **Outcome (lagging):** password-reset support tickets fall from about 120 a
  week to under 30.
- **Guardrail:** accounts broken into by someone other than the owner must not
  rise.

## Opportunity
People who forget their password need to get back in quickly without help.

- **Functional job:** get back into my account right now, on my own.
- **Emotional job:** feel safe that nobody else can do the same.
- **Social job:** not look careless in front of support staff.
- **Struggling moment:** locked out before a deadline, waiting hours for an
  email reply.

## Assumptions
- People will trust a reset link sent by email enough to click it. This is the
  riskiest one: if they don't, nobody uses the feature.
- Our current email system can send the reset link within seconds.

## Decomposition
This is small enough to build and ship as one piece. It goes next to the team
that writes the build spec.
```

## De-risking it

`intent de-risk` triages reversibility: shipping behind a flag to 5% of users is
a **two-way door**, so it picks `prototype-led` — build a thin reset flow for an
internal cohort and watch completion. The predeclared kill condition (qualitative
bar, low traffic): *"proceed only if ≥ 4 of 6 test users complete reset unaided
and none report feeling unsafe."* The cohort hits 5 of 6 → **survived**.

## The leaf becomes a delivery contract

This is one independently shippable feature in one repository, so
`intent decompose` emits a `delivery contract` for the `new-spec` gate rather
than a delivery brief. The contract carries the outcome, success metrics (from
the input, lagging and guardrail lines), boundaries, non-goals, dependencies,
design context and open delivery questions as attributed context. `new-spec`
then `work-loop` carry it to delivery. The detailed reset-token contract is
pinned at the spec stage, not here.

A delivery brief would be right only if the outcome needed several specs or
crossed repositories, for example if reset also had to change a separate
identity service owned by another team. Then `intent decompose` emits a
coordinating brief for `author-delivery-brief continue`.

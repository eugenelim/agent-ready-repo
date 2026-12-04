# Deliver an intent-backed working view in Jira Align

- **Slug:** jira-align-intent-working-view
- **Level:** feature
- **Status:** Draft
- **Owner:** Atlassian pack maintainers
- **Decomposed:** 2026-12-04 brief
- **Parent intent:** capability:external-tracker-projection
- **Related intents:** intent:intent-backed-working-view, intent:delivery-state-and-flow-visibility

## Outcome

A team using Jira Align can locate one canonical feature or cross-repository delivery brief in its own tracker and recover the exact managed object after a retry. The working view binds the selected Align instance, portfolio, program and feature to the repository source and preserves human-authored fields.

## Delivery and proof

The [provider brief](../briefs/jira-align-intent-working-view.md) owns one [implementation slice](../../specs/tracker-working-view-jira-align/spec.md). Its managed unit follows the repository's counting floor. An agent's internal wave or retry creates no independently managed work.

Exercise a populated synthetic deployment, attach an existing object, preview a create, and simulate an interrupted response. A second attempt must read back the original identity or park the unknown outcome. Test exact scope using Align instance, program and portfolio IDs, enabled hierarchy levels and work-item identity. A program can reuse a feature in an existing portfolio hierarchy. The same display name in another program must never select a parent. Verify the enabled hierarchy and authorized write surface on the selected instance.

## Admission boundary

This is separately scheduled provider work. No adopter or delivery date is committed. Establish the mapping and deployment capabilities before approving writes. Another organization's Jira Software or GitHub installation supplies no credentials, identity or evidence of delivery here. The first brief covers the working view. This intent also owns the decision on Jira Align delivery observations and single-unit forecast support for that organization. Before admitting a reporting slice, demonstrate program, portfolio and feature history, a reliable commitment and first acceptance, and the managed counting floor. Verify scopes with insufficient evidence produce an explicit unavailable result. A future adapter can supply the existing strategic review envelope to product-engineering. Story assistance requires explicit tag evidence. Neither the working-view slice nor another provider’s report proves this follow-on delivered.

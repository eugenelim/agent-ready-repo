# See which Jira stories used AI and what changed in delivery

- **Slug:** `jira-ai-assistance-and-delivery-impact`
- **Status:** Fulfilled
- **Fulfilled:** 2026-12-03 — the [implementation contract](../../specs/jira-ai-assistance-and-delivery-impact/spec.md) records the shipped criteria and verification.
- **Accepted:** 2026-12-03 by the repository owner, following synthetic fixture validation. Live pilot measurements are a separate follow-up.
- **Level:** feature
- **Owner:** Atlassian pack maintainer
- **Decomposed:** 2026-12-03 spec
- **Parent intent:** capability:external-tracker-projection

## Outcome

A delivery lead can select an epic, a team or a value team and see which stories had recorded AI help, what each story delivered, and how observed delivery measures varied. Every total traces to its included stories. A team can tell how much of its work has usable evidence before acting on the comparison.

## Non-goals

Individual productivity scoring, causal attribution and automated ticket closure are outside this feature.

## Existing capability

[Flow metrics](../../../packs/atlassian/.apm/skills/flow-metrics/SKILL.md) reads Jira history, supports project and team filters, extra JQL, Jira Align program and portfolio scope, and per-issue cohort flags. [AI adoption report](../../../packs/atlassian/.apm/skills/ai-adoption-report/SKILL.md) compares two windows, compares a cohort with its complement in one window, or rolls up scope snapshots. Its existing [labeling convention](../../../guides/atlassian/reference/ai-adoption-report-reference.md) uses the unlabeled population for comparison. That population can include unrecorded assistance.

The [Jira reporting contract](../../architecture/unattended-delivery-runner/06b-jira-session-delivery.md#delivery-reporting-from-the-same-issues) defines the snapshot boundary. The proposed delivery mode extends the offline AI adoption report. Story rows show the configured literal tag (for example, `ai-assisted`), its presence or absence, and the interpreted assistance state.

## Implementation slices

1. **Record and read one story.** Reuse the site's agreed assistance definition and its configured label or field. A confirmed update preserves unrelated labels and verifies the result. A session can propose the indication when work reaches the agreed threshold. Show the key, assistance state, source and available delivery or outcome evidence. Distinguish confirmed assistance, explicitly recorded unassisted work and unknown. A missing label, a launch, or a linked PR alone leaves assistance unknown. Verify a retry and a concurrent human label change.
2. **Select and reconcile the stories.** Resolve an epic through its configured Jira parent relationship, a team through its configured team identifier, and a value team through an explicit mapping of member teams. Show the scope definition, reporting window, membership basis and missing mappings. Count distinct site and issue identities. Show shared membership when looking across teams. Prove the same story appears once in the combined total and that missing or stale mappings produce a partial result with the affected scope named.
3. **Compare delivery and inspect impact.** Reuse the two report skills and the [flow distribution rules](FEAT-0012-delivery-state-and-flow-visibility.md). Show coverage, sample sizes, completed-story throughput, cycle time and rework where available. For each Epic within a team and value team, show completed and total stories, work in progress, blockers and snapshot time. Keep open work visible outside the completed sample. For each story, show observed facts and link any separately recorded impact measure with baseline, later reading, unit and source. Render missing evidence explicitly. A cohort difference describes an association. Estimated hours saved or causal gains require independent evidence. Keep existing baseline, cohort and program reports usable.

## Validation

Use a recorded fixture containing five eligible stories with two confirmed assisted, one explicitly unassisted and two unknown. One story belongs to two selected groups and one remains open. Across the groups the report must show five unique stories, 3/5 with known assistance and four completed. Report both assisted shares with their denominators (2/5 of eligible stories and 2/3 of classified stories). A drill-down must reproduce the totals for each epic, team and value team. With this small sample the report must state the limits on distributional claims. A story can have a measured cycle time while its business impact still reads “nothing recorded.”

## Riskiest assumption

Teams can map value-team membership and record assistance consistently enough to make a comparison useful. Test with one team and a fixed window. Have the lead reconcile the issue list and explain every unknown. If historical membership or classification cannot be recovered, show coverage and the available story evidence and withhold the affected comparison.

## Fixture validation and remaining evidence

The [five-story snapshot](../research/jira-report-validation/stories.json) and [independent executable check](../research/jira-report-validation/check_fixture.py) exercise the expected counts without a live Jira site. Run `python3 docs/product/research/jira-report-validation/check_fixture.py` from the repository root.

The fixture reconciled six team memberships to five distinct stories. Four completed. Three had a known classification and two were assisted, giving 40% of all stories and 66.7% of classified stories. The current binary cohort flag cannot establish explicit unassisted work. The adopting team still needs to supply its reporting window, membership basis and classification source for the live reconciliation.

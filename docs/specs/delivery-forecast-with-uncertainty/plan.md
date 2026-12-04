# Plan: delivery forecast with uncertainty

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done <!-- Drafting | Approved | Executing | Done -->
- **Repository anchors:** the FEAT-0012 delivery_report.py and
  delivery_observation.py modules in each provider's reporting skill,
  docs/architecture/delivery-observations.md and the existing provider
  agreement tests in tests/roster/.


> **Plan contract:** this is the implementation strategy. It may change
> substantively only while its Status is `Drafting`, before approval records its
> baseline. After approval, `spec.md` and `plan.md` are pinned in substance;
> only lifecycle bookkeeping is permitted, and execution observations belong in
> `docs/specs/<feature>/notes/verification-ledger.md` (or the adopter's
> equivalent). A genuine artifact error follows the controlled-amendment path.
>
> **Not every field is contract.** `Touches`, `Tests` and `Done when` are what a
> completion gate reads, and they are pinned. `Design`, `Approach`, `Grounding`
> and `Risks` are working material that an implementer corrects in place only
> before approval: approval hashes the whole plan. After approval, grounding for
> a seam recorded as `no stub (implementation-discovered)` goes to the
> verification ledger; a settled design decision that execution falsified is a
> plan error that follows the controlled-amendment procedure. Treating them as
> contract is how a review spends a round on prose no gate consumes — the
> measured share is over half the plan's lines. `Grounding` stays *recorded*,
> because a per-task resolution that nobody wrote is not grounding; what it stops
> being is a claim a reviewer holds the plan to.

<!-- Existing plans without this field remain valid. Treat its absence as a
named assurance gap during structural review, not a universal lint failure. -->

## Approach

Validate one provider report and an explicit one-unit target. Derive a
nearest-rank p50–p75 range from comparable full-cycle history, anchored at
the target's start. Keep as-of-start and planned-start scenarios explicit.
Unavailable results preserve observations and state what evidence is missing.

Verification mode is TDD for implementation and goal-based for this design
reconciliation. The reconciled design is checked against shipped report
fields and receives independent review before implementation approval.

## Constraints

ADR-0127 D4 owns the counting floor. FEAT-0012 owns observations and the
sample-support ladder. CAP-0004 requires on-demand execution. Each
provider remains independently installable.

## Design (LLD)

### Reused interfaces

Jira emits report JSON through python -m flow_metrics delivery-report.
GitHub emits it through python intake_adapter.py delivery-report.
Reuse each installed skill's delivery_report.py, delivery_observation.py,
bounded readers, safe errors, timestamp validation and HTML escaping.

The proposed entry points are python -m flow_metrics forecast and
python intake_adapter.py forecast. Each takes --report FILE --target FILE
and --format json|html. The forecast reads saved artifacts without acquiring
or mutating tracker data.

### Input contract

Report input contains scope, acquired_at, window_start, window_end,
intent_only, coverage_gaps, rows and excluded. Row fields include id,
canonical_id, state, item_kind, value_team, team, disposition, intent_backed,
started_at, completed_at, cycle_days and completed_in_window.

Recompute duration and eligibility from source timestamps. A top-level
aggregate may combine item kinds and cannot supply the comparison sample.
A reopened item's independently evidenced accepted delivery remains a valid
historical event. Current state alone cannot manufacture a completion.

Target input contains target_id, remaining_units (positive integer; a value above one yields multiple_units), matching scope, value_team,
team, item_kind, disposition, intent_backed, active_start_at, planned_start_at,
comparison_class, comparable_ids and request_kind. The declaration supplies
all class member IDs in the window and a reason for each exclusion. Require
an explicit completeness assertion. Membership gaps prevent forecasting.
The comparison class is the caller's description of why the listed historical units apply.
All comparable_ids resolve to report identities. Unknown, contradictory
or cross-scope identities fail validation.

Resolve target_id against the report row and corroborate complete scope,
value_team, team, item_kind, disposition and intent backing. For as_of_start,
active_start_at must equal its observed started_at after UTC normalization.

request_kind is as_of_start, planned_start or remaining_time. The first requires an
evidenced commitment anchor with history ending at or before that anchor.
A later acquired_at is permitted and preserves the retrospective label.
The second requires a matching unstarted report row and a separate
planned_start_at anchor at or after acquisition. It carries a conditional
planned-start label. remaining_time includes an offset-aware as_of_at and
returns in_progress_requires_residual_model for an in-flight target.
The optional fixed_business_date is a validated ISO calendar date and an
independent business constraint. Anchor fields are conditional on request_kind.
All result consumers validate envelope_version=1 before reading fields.

### Output contract

Output contains envelope_version=1, status (available or unavailable),
target_id, value_team, team, item_kind, complete provider selection scope,
request_kind, acquired_at, window_start, window_end, rendered_at,
intent_only, included_ids, excluded, n, required_n=11, comparison_class,
assumptions, coverage_gaps and optional fixed_business_date.

Available results add the selected anchor (active_start_at or
planned_start_at), p50_days, p75_days, earlier_at,
later_at and method=single-unit-empirical-nearest-rank-p50-p75.
Unavailable results add reason and remedy with endpoint fields absent.
Reasons include insufficient_sample, missing_start,
in_progress_requires_residual_model, multiple_units, unknown_grouping
and incompatible_history. Invalid schemas and contradictory events are
command failures.

The 95% support explanation travels with both output formats. It describes
tail sampling support, while p50 and p75 describe historical ranks.
Neither value is presented as validated future delivery probability.

### Derivation

Deduplicate identities and preserve four dispositions. Select eligible
accepted completions from comparable_ids, then require matching provider,
organization, known value team, team and item kind. Compute full calendar
durations with timestamps, sort, and take ceil(n*p)-1 for p=.50 and .75.
Require n>=11 for the pair. Add duration seconds to the normalized UTC
anchor. Preserve exact identities and excluded reasons for audit.

No aggregation across units or subtraction of elapsed work supplies a
forecast. Missing completeness assertions, omitted matching class members and
gaps affecting membership, acceptance, start or comparability
produce an unavailable result with their remedy.

### Independence and time

Each provider owns its runtime. A roster test compares semantic results
with provider identity and rendered_at normalized. The strategic review
reads the artifact and has no provider dependency. A later render keeps
the original evidence time, start anchor and dated range.

## Tasks

### T1 — validate history and derive one unit's range

**Verification mode:** TDD.

**Depends on:** spec:flow-distribution-sample-honest

**Touches:** provider reporting scripts and their owning tests.

**Tests:** reverse-ordered distinct durations at n=0,4,5,10,11,28,29.
The n=11 July 1 anchor yields July 7 and July 10 UTC. Include fractional
days, offsets, duplicates, all dispositions, intent filtering, missing
durations, reopened accepted delivery and team/kind boundaries.

**Done when:** exact identity and endpoint assertions pass in each engine
and all unsupported requests return stable reason/remedy objects.

### T2 — wire the normal command and render evidence

**Verification mode:** TDD and goal-based rendered-output checks.

**Depends on:** T1

**Touches:** Jira flow_metrics/__init__.py, GitHub intake_adapter.py,
each provider's reporting scripts and owning tests.

**Tests:** independently installed forecast commands emit JSON and HTML.
Cover malformed files, changed scope, unknown comparison IDs, missing
start, in-flight requests, multiple units, inadequate samples, incomplete
evidence, history after anchor and prospective scenarios. Rerender later.

**Done when:** available and unavailable results retain evidence times,
window, counts, assumptions and gaps. Unavailable results omit endpoints.
The first forecast-bearing HTML content carries a full range or refusal.
Untrusted values stay escaped and fixed deadlines have their own label.

### T3 — prove provider agreement and publish examples

**Verification mode:** TDD for agreement and visual for examples.

**Depends on:** T2

**Touches:** roster tests, current Jira and GitHub reporting guides and
screenshots, changed pack versions and release fragments.

**Tests:** separately install both packs and invoke forecast over equivalent
synthetic report files. Compare semantic results. Assert independence,
read-only operation, guide metadata, rendered site links and offline HTML.

**Done when:** normal commands agree, both example states have checked
screenshots, release metadata validates and the guide site build passes.

## Rollout

Each provider exposes its mode independently. T3 verifies the complete public
path. The sibling review accepts an unavailable artifact and retains its
outcome answer when history is thin.

## Risks

A one-unit cycle range cannot answer whole-initiative or in-flight remaining
time. The target contract and unavailable cases enforce that boundary.
Changes in item size and execution context can invalidate comparable history.
The comparison declaration remains visible in the review.

## Changelog

- 2026-09-24 — plan drafted.
- 2026-12-04 — design reconciled with FEAT-0012 report fields, explicit
  one-unit start anchors and unavailable states.

- 2026-12-04 — installed commands and output verified in the [delivery evidence](../progress-review-two-answers/notes/verification-ledger.md).

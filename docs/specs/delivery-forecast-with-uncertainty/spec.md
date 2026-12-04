# Spec: delivery forecast with uncertainty

- **Status:** Shipped <!-- Draft | Approved | Implementing | Shipped | Archived -->
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0127
- **Brief:** brief:timeline-and-strategic-progress-review
- **Discovery:** none
- **Contract:** none
- **Shape:** integration
- **Depends on:** spec:flow-distribution-sample-honest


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

A team sees a dated empirical completion range for one comparable managed unit
from its evidenced active start. The range carries the history, assumptions
and sample behind it. An unsupported request returns an explicit unavailable
result with the evidence needed.

## What Changes

Each provider adds an invoked forecast mode over its own FEAT-0012 report
JSON. The forecast supplies portable JSON and offline HTML for the strategic
review. An organization installs Jira or GitHub independently.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | Applicable | each provider reporting skill | this spec | invocation and failure contract | separately installed entry points verified |
| User promise | Applicable | existing provider reporting guides | this spec | range and unavailable examples | rendered examples and screenshots checked |
| Release history | Applicable | docs/product/changelog.d/ | this spec | changed pack release entries | release validation passes |
| Current architecture | Applicable | docs/architecture/delivery-observations.md | this spec | model and result boundary | independent design review completed |

## Agent Rules

### Always do

- Consume one provider's FEAT-0012 JSON with its original acquisition,
  historical window, scope, rows, exclusions and gaps. Validate its row
  timestamps and counting dispositions at this boundary.
- Require a target with stable identity, exactly one managed unit, known
  value team and team, item kind, the anchor appropriate to the request kind and an
  explicit caller declaration of comparable historical identities. The
  comparison-class description is a recorded assumption. Corroborate target
  identity, scope, grouping, kind, floor and any observed start against its
  report row. The comparison declaration names every matching class member
  in the historical window and explains each exclusion. Equal issue types
  or a shared epic alone do not establish comparability.
- Select distinct accepted completions with a known start and an accepted end inside the
  historical half-open completion window, with matching organization,
  provider selection, known value team, team and item kind. The historical
  window ends at or before the target's start anchor to prevent later
  observations entering an as-of-start forecast.
- Preserve FEAT-0012's four dispositions. Admit native and at-or-above.
  Exclude below and unresolved with reasons. Resolve intent linkage in the
  declared provider bridge. Apply the intent filter to target and history.
- Sort full calendar-day cycle times. For n values, p50 is the element at
  zero-based index ceil(0.50*n)-1 and p75 at ceil(0.75*n)-1. Add each
  duration to the anchor using elapsed seconds in UTC. Preserve fractional
  days and emit offset-aware UTC endpoint instants.
- Require eleven distinct measurable comparable completions for this fixed
  p50–p75 pair. Show both ranks and n. Explain the inherited 95% rule as
  support for sampling a tail at least once. Future delivery coverage and
  forecast calibration remain unvalidated.
- Label a range anchored to an evidenced start as an as-of-start forecast.
  A later acquisition or render preserves its anchor and endpoints.
  A separately requested future planned_start_at is a conditional
  planned-start scenario with its own label and a matching unstarted target. An explicit remaining_time request with as_of_at after active work
  began returns in_progress_requires_residual_model.
- Emit envelope_version=1 and explicit target_id, value_team, team and
  item_kind with the complete provider selection in scope. Render the full
  range or unavailable result first, alongside sample,
  original acquisition, history window, comparison assumption and coverage.
  Carry an optional fixed_business_date in its own labeled ISO calendar-date field.
- Preserve observations, counts and evidence gaps when there is no
  forecast. Return a stable reason and remedy for unavailable forecasts.
  Treat malformed files, conflicting duplicate identities, changed scope
  and invalid chronology as controlled command failures.

### Ask first

- Changing the percentile pair or admitting a model for multiple units,
  queue time or residual duration.

### Never do

- Forecast an initiative, cluster or epic containing multiple remaining
  managed units by adding or multiplying cycle percentiles.
- Subtract elapsed time from a full-cycle percentile to obtain remaining
  time. An in-flight request needs age-conditioned residual evidence.
- Infer a start from creation, deadline, session events or the render clock.
- Borrow another team's completions, combine organizations or providers,
  count projected children below the floor, or infer native origin from
  absent intent linkage.
- Claim numerical future delivery probability, a 95% prediction interval,
  validated forecast accuracy, schedule guarantee or causal AI savings.
- Share runtime code or dependencies between provider packs, mutate a
  tracker or leave a resident process.

## Testing Strategy

- **Derivation — TDD.** Distinct unsorted durations prove sorting, nearest
  ranks, UTC arithmetic, fractional days and identical-duration behavior.
- **Membership — TDD.** Exact identity assertions cover all dispositions,
  intent filtering, duplicates, kind and team boundaries, comparison
  classes, missing timestamps and accepted deliveries after reopening.
- **Unavailable states — TDD.** Cover n=0,4,5,10,11,28,29, missing starts,
  requests for in-flight remaining time, multiple units, unknown grouping
  and gaps that affect history. Assert reason, remedy and absent endpoints.
- **Public commands — TDD.** Each independently installed provider accepts
  synthetic report and target files through its normal forecast entry.
  Malformed files return controlled diagnostics without a traceback.
- **Rendering — goal-based.** Verify first forecast-bearing content,
  labeled deadline, original evidence time, explicit gaps and escaped
  untrusted strings in offline HTML. Rerendering retains dated endpoints.
- **Guides — visual.** Capture supported and unavailable HTML examples and
  verify readable desktop and narrow layouts.

## Acceptance Criteria

- [x] GIVEN comparable durations 1 through 11 days in reverse order and a
      July 1, 2026 UTC anchor, WHEN forecasting one unit, THEN p50 is 6 days
      and p75 is 9 days, yielding July 7 and July 10, 2026 at 00:00 UTC.
- [x] GIVEN equivalent offsets and fractional days, WHEN deriving endpoints,
      THEN UTC elapsed-second arithmetic preserves instants and never rounds
      an endpoint to an earlier date.
- [x] GIVEN n=5 or n=10, WHEN p75 lacks support, THEN the result names
      insufficient_sample, n and required n=11, with a remedy and absent
      endpoints. At n=11 both endpoints appear.
- [x] GIVEN four dispositions and mixed intent backing, WHEN filtering,
      THEN exact included identities match the eligible population and all
      remaining identities have exclusion reasons.
- [x] GIVEN repeated memberships, WHEN rows are deduplicated, THEN n and
      endpoints stay equal. Conflicting duplicates fail validation.
- [x] GIVEN missing start, multiple remaining units, incompatible history or
      in-flight remaining-time request, WHEN invoked, THEN each produces
      its documented unavailable reason and needed evidence.
- [x] GIVEN an as-of-start request, WHEN history ends after the anchor,
      THEN input is rejected. Later acquisition or rendering alone leaves
      the original as-of-start range unchanged and labeled.
- [x] GIVEN a prospective start scenario, WHEN rendering, THEN its
      conditional planned-start label and anchor remain visible.
- [x] GIVEN a fixed deadline, WHEN rendering, THEN it has its own label
      and the full range or unavailable result leads forecast content.
- [x] GIVEN equivalent synthetic provider reports in independent installs,
      WHEN invoking the forecast command, THEN semantic results agree
      without either provider importing or requiring the other.
- [x] GIVEN provider failures or malformed files, WHEN invoked, THEN a safe
      command diagnostic appears and no invented empty sample is returned.
- [x] GIVEN a target absent from its report or contradicted by its report
      row, WHEN validating, THEN the command fails with a safe diagnostic.
- [x] GIVEN omitted matching class members or unresolved membership gaps,
      WHEN forecasting, THEN incomplete history is unavailable with reasons.
- [x] GIVEN untrusted strings, WHEN HTML renders, THEN content stays
      escaped and the artifact needs no remote resources.
- [x] The command runs on demand and performs no tracker mutation.

## Follow-ons

An initiative forecast needs a selected throughput model, remaining scope,
dependencies and calibration. A residual forecast needs age-conditioned
history. Each requires its own design and evidence before admission here.

## Assumptions

Historical applicability requires comparable work and stable-enough context.
Empirical percentiles carry that assumption too. The caller declares
comparability, and the report preserves it. Sample support alone establishes
neither predictive accuracy nor the effect of agent assistance.

# Spec: progress review two answers

- **Status:** Shipped <!-- Draft | Approved | Implementing | Shipped | Archived -->
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0127
- **Brief:** brief:timeline-and-strategic-progress-review
- **Discovery:** none
- **Contract:** none
- **Shape:** integration
- **Depends on:** spec:delivery-forecast-with-uncertainty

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

A reviewer can recover the delivery estimate, its limits, the fixed business
date, and the evidence supplied for the intended outcome. An intent with no
supplied observation remains visible with an explicit absence.

## What Changes

The product-engineering pack provides an on-demand review skill. It composes a
closed intent scope, a provider-independent forecast result, declared scope and
risks, and optional outcome observations. The intent's complete `## Outcome`
section stays visible as declared text.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | Applicable | `packs/product-engineering/` | this spec | skill and versioned review-input example | invocation, missing inputs and failure handling documented |
| User promise | Applicable | established product-engineering user guide | this spec | synthetic review with present and absent observations | full HTML report screenshot and instructions verified |
| Release history | Applicable | `docs/product/changelog.d/<fragment>.md` | this spec | one product-engineering entry | validated fragment |
| Current architecture | Applicable | `docs/architecture/delivery-observations.md` | this spec | links to forecasting and review ownership | architecture reflects the supplied-input boundary |

## Agent Rules

### Always do

- Resolve the intent tree using the configured `[product] output_dir` and the
  existing intent skill's anchoring semantics.
- Require an explicit, unique list of intent slugs. State that scope and render
  every member, including a missing or malformed member with its reason.
- Render each available intent's complete `## Outcome` text verbatim, labeled
  "Declared outcome". HTML escapes the text and preserves its content.
- Accept an optional, explicit outcome observation for each scoped slug. Each
  record carries `measure`, `baseline`, `observed_value`, `source`,
  `observed_at` and `owner`. Text values are nonempty strings.
  `observed_at` is an offset-aware ISO-8601 instant no later than review time.
  The source is displayed as supplied evidence and is never fetched.
- Render a valid supplied record under "Supplied outcome observation" with all
  fields and its date. Render "No outcome observation supplied" for a scoped
  slug without a record, even if its declared text discusses results.
- Keep the delivery answer and outcome answer in separately labeled parts.
  A review-level scope description, fixed business date and known risks
  accompany the delivery answer. An omitted date says "No fixed date supplied".
  Omitted risks say "No risks supplied".
- Consume the forecast slice's machine-readable result as supplied local input.
  Preserve its subject, provider selection, team, unit, sample count, sample
  window, acquisition time, percentile endpoints, reference start and method.
  Preserve a refusal and its reason. Label a supplied fixed business date
  separately from the forecast range. Reject conflicting supplied deadlines.
- Bind both the forecast target identity and full provider selection to the supplied delivery scope and each observation
  to exactly one scoped intent. Reject duplicate or out-of-scope observation
  keys and a mismatched forecast subject. An unavailable delivery input stays
  visible while the outcome part renders.
- State the review generation time and retain the original acquisition and
  observation times. Render supplied labels and evidence as escaped text.
- Validate local input with bounded confined regular-file reads. Missing,
  oversized, linked, malformed or unsupported-version input yields a controlled
  diagnostic. A path selected by the caller is confined to its declared input
  root. No remote document or source link is resolved during rendering.

### Ask first

- Adding a new source acquisition integration or an outcome grading policy.

### Never do

- Infer an observation from the prose in `## Outcome`, a completion count, an
  assistance tag or an agent's assertion of success.
- Write a reading representation into the intent template or edit source
  intents while rendering a review.
- Grade or score a supplied observation, judge causality, or label an intent
  "checked" from the presence of a record.
- Drop a scoped intent because its declaration or observation is unavailable.
- Call a delivery-system skill, add a provider-pack dependency, write to a
  tracker, or leave a resident process.

## Testing Strategy

- **Scope and observation rendering, TDD.** Synthetic fixtures contain three
  explicitly scoped intents with present, absent and malformed evidence. Each
  appears exactly once. Deleting any member fails the assertion.
- **Verbatim declarations, goal-based check.** Extract rendered declared text
  and compare it with each source section, including punctuation, markup,
  non-ASCII text and HTML metacharacters. A paraphrase fails.
- **Delivery composition, TDD.** Supplied forecast, refusal, missing forecast
  and mismatched subject cover all delivery states. Fixed date labels and
  original acquisition time survive each valid composition.
- **Observation input, TDD.** Accept a complete record and reject missing
  fields, invalid or future timestamps, duplicate keys and out-of-scope slugs.
  A declaration that mentions a measurement without a supplied record still
  renders the explicit absence.
- **Paths and safety, TDD.** Exercise configured relative and absolute
  `output_dir`, absent configuration, missing files, malformed sections,
  unsupported input versions, symlinks, hardlinks and oversized input.
- **Rendered guide, visual check.** Open synthetic HTML showing one observed
  intent and one absent observation. Verify distinct answers, visible scope,
  risks, fixed date and forecast/refusal, complete text, and readable output
  without horizontal overflow at narrow and desktop widths.

## Acceptance Criteria

- [x] GIVEN a v1 result from either provider WHEN its full selection and target ID match THEN both answers render. A changed selection, target ID or unsupported result version yields an explicit delivery-input diagnostic with the outcome section preserved. Conflicting fixed business dates fail the review input before output.

- [x] GIVEN three explicit scope members WHEN the review renders THEN all three
      identities appear exactly once, including any missing or malformed intent.
- [x] GIVEN an available outcome section WHEN rendered THEN its full text is
      reproduced verbatim under "Declared outcome".
- [x] GIVEN a complete supplied observation WHEN its scoped intent renders THEN
      measure, baseline, observed value, source, observation time and owner appear.
- [x] GIVEN no record for a scoped intent WHEN its section renders THEN "No outcome
      observation supplied" appears, regardless of claims in the declaration.
- [x] GIVEN duplicate keys, an out-of-scope slug, an incomplete record or a
      future observation WHEN input is validated THEN a controlled diagnostic
      identifies the invalid input and no successful review is emitted.
- [x] GIVEN a matching forecast WHEN composed THEN its scope, sample,
      uncertainty, method and original evidence time remain visible.
- [x] GIVEN a refusal or missing forecast WHEN composed THEN the delivery part
      states that condition while every scoped outcome remains visible.
- [x] GIVEN a forecast for another delivery subject WHEN composed THEN the
      delivery input is rejected with an explicit mismatch.
- [x] GIVEN a fixed date and forecast WHEN rendered THEN "Fixed business date"
      and "Forecast range" identify their respective values in distinct fields.
- [x] GIVEN supplied scope and risks WHEN rendered THEN both appear alongside
      the delivery answer, with explicit absence labels for omitted fields.
- [x] GIVEN escaped markup in any supplied text WHEN HTML renders THEN it stays
      text and source links cause no requests.
- [x] GIVEN configuration and file-boundary cases WHEN invoked THEN resolution
      follows the intent skill and invalid inputs return controlled diagnostics.
- [x] GIVEN an independently installed product-engineering pack WHEN the review
      runs THEN it needs no provider pack and leaves no resident process.
- [x] GIVEN the synthetic guide example WHEN opened THEN both answers and the
      absent observation are readable at narrow and desktop widths.

## Follow-ons

Outcome acquisition integrations and judging whether a measurement is persuasive
require their own accepted scope.

## Assumptions

The caller chooses the outcome measure and supplies evidence it can account for.
A complete record establishes what was supplied. Its accuracy and causal meaning
remain a review judgement.

# Plan: progress review two answers

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done <!-- Drafting | Approved | Executing | Done -->
- **Repository anchors:**
  `packs/product-engineering/.apm/skills/intent/references/frame.md` (the
  `[product] output_dir` resolution, anchored to the layout file's own
  location, and the compose-if-present degrade-if-absent pattern this follows);
  `packs/product-engineering/.apm/skills/intent/assets/intent-template.md`
  (the `## Outcome` section this reads);
  `docs/specs/delivery-forecast-with-uncertainty/` (the forecast this takes as
  input). Named deviation: this skill renders a review, and no existing
  `product-engineering` skill renders a composed artifact from two sources.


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

## Approach

The review reads local repository intent declarations and an explicit review
input. The input carries the delivery result and any outcome observations the
caller supplies. This permits a useful absence label without interpreting
free-form prose inside the declaration.

Reuse the configured intent lookup from the intent skill and the confined file
helpers used by installed pack scripts. Keep the command in product-engineering.
The Jira and GitHub packs independently produce the same forecast-result shape
owned by the [forecast slice](../delivery-forecast-with-uncertainty/spec.md).
Neither provider is required to render a review.

## Constraints

- ADR-0127 D4 owns the managed-unit floor for the supplied delivery statistic.
- CAP-0004 permits on-demand execution with local files.
- The intent model owns the declared `## Outcome` section.
- The forecast slice owns forecast arithmetic and refusal reasons.
- This slice owns validation and display of explicit supplied observations.
- The JSON input contract is versioned and fixtures use synthetic identities.

## Construction tests

Synthetic cases cover three scoped intents, a valid observation, absent
observations, absent or malformed declarations, a successful forecast, a refusal,
a mismatched subject and an absent forecast. Assert exact scope membership and
verbatim declaration text. Invalid observations must fail before a successful
review is written.

## Durable-output map

| Output | Task | Evidence |
| --- | --- | --- |
| Configured scope and input resolution | T1 | bounded-file and path cases |
| Declared and supplied outcome text | T2 | complete, absent and invalid evidence cases |
| Forecast, fixed date, scope and risks | T3 | matching, refused, missing and mismatch cases |
| Installed review and public guide | T4 | independent install, HTML screenshot and guide validation |

## Design (LLD)

### Design decisions

A declaration and a supplied observation have separate owners. The review
reproduces the complete declaration. It validates an optional observation's
structure and displays it with its source and time. The presence of a record
does not produce a success score.

The scope is an explicit list of intent slugs. Every listed slug renders.
Failure to read an intent is a visible per-member condition. Invalid review
input fails the invocation, which prevents an ambiguous partial record from
looking complete.

### Data & schema

The review input is a JSON object with these fields.

| Field | Contract |
| --- | --- |
| `version` | Integer `1` |
| `intent_slugs` | Required nonempty unique string array, the closed intent scope |
| `delivery_scope` | Required object with provider selection in `scope` and stable `target_id`, matched by exact equality |
| `forecast` | Optional forecast-result object defined by the sibling slice, whose `scope` and `target_id` both match `delivery_scope` |
| `fixed_business_date` | Optional ISO-8601 calendar date, displayed under its own label |
| `risks` | Optional array of nonempty supplied text |
| `observations` | Optional object keyed by a subset of `intent_slugs` |

Each observation is an object with six required nonempty string fields,
`measure`, `baseline`, `observed_value`, `source`, `observed_at` and
`owner`. The timestamp includes an offset and is at or before generation.
Baseline and observed values remain text, so units and qualitative evidence can
be preserved. Duplicate JSON keys are rejected at parse time. Unknown fields
and versions are rejected rather than silently losing evidence.

An absent `observations` object is equivalent to an empty object.
Each scope member without a record renders "No outcome observation supplied".
The declaration text never controls that branch.

### Interfaces & contracts

The installed review script accepts a repository root, a local review-input
file and `--format json|html`. Its skill documents the concrete invocation
chosen during implementation. Resolve the product directory using the intent
skill's configured layout semantics. Absent configuration produces a diagnostic
with the missing configuration name and no successful empty review.

The forecast object is consumed using the sibling's result version and field
contract. Retain forecast evidence times. A supplied fixed business date must agree with any date in the forecast. A disagreement is a controlled input error. A rejected or unavailable forecast
produces a delivery-unavailable reason while the intent scope remains visible.
A malformed top-level review input is an invocation failure.

### Component / module decomposition

Place the skill, its script, review-input example and renderer in
`packs/product-engineering/`. Choose final script names during implementation
after the bounded reuse search. Use its existing install mechanisms and the
blessed confined file helper. JSON and HTML share one validated review model.

### State & control flow

1. Validate the input root, bounded JSON, version and unique intent scope.
2. Validate observation membership, required fields and evidence times.
3. Resolve declarations and retain missing or malformed member conditions.
4. Validate the supplied forecast subject and retain its result or refusal.
5. Render scope, generation time, the delivery answer and every outcome member.

The command writes only the explicitly requested local output. It leaves no
persistent process or tracker change.

### Failure, edge cases & resilience

A malformed or missing declared outcome appears under its scoped identity.
A missing forecast yields "Delivery forecast unavailable". A supplied refusal
retains the reason. A forecast subject mismatch is a rejected delivery input
with a visible reason. The review does not fill unavailable forecast fields
from story counts or other scopes.

The script never follows a source URL. All input text is escaped in HTML.
Confine reads to their declared roots and reject linked, oversized or changing
files through the repository's blessed helper. A safe diagnostic names the
failed input class without echoing whole source records.

### Quality attributes (NFRs)

Every selected intent is recoverable from the report. A reader can identify a
business deadline, forecast uncertainty and an absent outcome observation
without reading implementation details. Large declarations retain their text
and wrap within the viewport.

### Dependencies & integration

The product-engineering pack needs no provider pack. Forecast acquisition runs
independently in the provider chosen by an organization. The review accepts its
local result. Install-time helper packaging follows existing pack conventions.

## Tasks

### T1: resolve and validate the supplied scope

**Depends on:** none

**Verification mode:** TDD

**Tests:** Configured relative and absolute product paths, absent configuration,
unique scope, duplicate JSON keys, unsupported version, missing and linked input,
hardlinks and byte limits. All cases use temporary synthetic roots.

**Approach:** Reuse configured intent lookup semantics and confined reads after
one bounded search of the owning pack.

**Done when:** valid scope resolves and invalid review inputs fail with a
controlled diagnostic before output.

**Touches:** `packs/product-engineering/.apm/skills/`, owning pack tests.

### T2: show declarations, supplied observations and their absence

**Depends on:** T1

**Verification mode:** TDD

**Tests:** Three-member scope with complete, absent and malformed declarations,
one complete observation and two absent records. Delete each expected member
in turn to prove the completeness assertion. Check exact declared text,
HTML escaping and absent-record behavior even when declaration prose mentions
a measurement. Reject incomplete records, out-of-scope slugs, invalid and
future timestamps.

**Approach:** Build one validated review model and render the full declaration
alongside an explicitly supplied record or its absence label.

**Done when:** every member renders exactly once and all six observation
fields survive a JSON and HTML round trip.

**Touches:** `packs/product-engineering/.apm/skills/`, owning pack tests.

### T3: compose delivery scope, forecast or refusal, risks and fixed date

**Depends on:** T1

**Verification mode:** TDD

**Tests:** Equivalent synthetic Jira and GitHub forecast envelopes, refusal,
missing forecast, subject mismatch, fixed date and missing risks. Assert sample
membership, method, acquisition time and endpoint labels survive. Verify
completion and AI tags never populate outcome observations.

**Approach:** Consume the sibling forecast result contract without provider
imports or source acquisition. Show separate business-date and forecast labels.

**Done when:** a matching result retains its evidence, unavailable delivery
retains its reason, and each scoped outcome remains visible.

**Touches:** `packs/product-engineering/.apm/skills/`, owning pack tests.

### T4: verify installed output and document the review

**Depends on:** T2, T3

**Verification mode:** goal-based and visual

**Tests:** Independently install product-engineering, run its documented command
with a synthetic observed-and-absent example and a refusal example. Inspect
JSON and full HTML, including narrow and desktop widths. Validate guide links.

**Done when:** the command works without provider packs, the guide contains
the complete invocation and input example, a real HTML screenshot shows both
answers and the absence label, and the pack's release metadata and changelog
fragment pass owning gates.

**Touches:** `packs/product-engineering/`, established product-engineering
guide, `docs/product/changelog.d/`, architecture documentation.

## Rollout

T2 and T3 can execute after T1. T4 proves the whole installed journey. The
implementation uses synthetic inputs and requires no human evidence collection
to pass its construction gates.

## Risks

Supplied observations can contain weak or inaccurate evidence. Showing the
source, time and owner enables review, while assessment remains with the
organization. Forecast/result versions can drift, so both slices share explicit
contract fixtures and reject unknown versions.

## Changelog

- 2026-09-24 — plan drafted.
- 2026-12-04 — design reconciled with supplied observations and the independent
  provider report boundary.

- 2026-12-04 — installed commands and output verified in the [delivery evidence](../progress-review-two-answers/notes/verification-ledger.md).

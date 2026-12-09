# Reference: folding in traditional requirements capture

Depth for [`SKILL.md`](../SKILL.md). Many enterprises still do classic
requirements work — a BRD, a PRD, an SRS/FRD, use cases, a requirements-traceability
matrix (RTM) — and often refine requirements at several levels at different times.
This loop does **not** replace that and adds **no requirements pillar of its own**;
it *maps* those artifacts onto what it already produces, **ingests** multi-slice
ones as input, and can **emit** in their format for sign-off.

## The crosswalk

| Traditional artifact | Maps to in this loop |
| --- | --- |
| **BRD** (the *why*; business objectives; success metrics) | a product-vision / strategy **`intent`** + the outcomes/metrics fields |
| **PRD** (product requirements, each traceable to a BRD outcome) | capability / feature **`intent`** slots + the **decision brief** |
| **FRD / FRS** ("the system shall…", functional behaviour) | the **journey + service-blueprint + screen-flow** slots, then the **spec ACs** (post-G3) |
| **SRS** (functional + NFR + use cases, system level) | the convergence outputs + the **architecture lens** + the spec |
| **Non-functional requirements** (perf, security, reliability, compliance) | the **discovery reviewers** (`discovery-threat-reviewer` / `discovery-reliability-reviewer`) + the architecture lens + spec ACs |
| **Use cases** | journey steps / screen flows |
| **Requirements Traceability Matrix (RTM)** | the **traceability slot** — a near-direct mapping; the loop already produces outcome→…→component traceability, which *is* an RTM, with the traceability lint as its completeness check |
| **IEEE 29148 quality attributes** (unambiguous, complete, consistent, testable, traceable) | what the **self-coverage gate + traceability lint + discovery reviewers** already enforce |

## Three integration directions (reuse-first)

- **Requirements as input (ingest).** An existing BRD/PRD/SRS for a multi-slice
  or cross-repository outcome *seeds* the loop instead of being authored from
  scratch: **`author-delivery-brief create`** (core) + **`intent frame`**
  brownfield current-state inputs ingest it at G0/G1.5; the loop then
  **validates and enriches** it — `frame-domain` grounds it, the lenses add
  the journey/architecture a requirements doc usually lacks, `intent de-risk`
  surfaces the assumptions it states as fact, and the self-coverage gate covers
  completeness / ambiguity / scenario-variation. *Net-new: at most a thin
  `author-delivery-brief create` extension* that recognizes the requirements-doc shapes — **not** a
  new skill. A single-feature document skips the loop and goes to **`new-spec`**
  (core).
- **Refinement at various levels / different times.** Enterprises that refine
  business → system → functional over time map directly onto the **recursive
  plan-tree**: each level is a node at its altitude, refined when reached and
  **resumable** later — the loop is built for exactly this staggered, multi-level
  refinement, not a single upfront capture.
- **Requirements as output (emit for sign-off).** Where governance *requires* a
  formal BRD/SRS/RTM with sign-off, the loop **projects** its decision brief +
  traceability matrix + spec ACs into that format — a **formatting/projection
  adapter** (the converters / md-to-office path), **not** a discovery
  skill; the decision-log + the security & integrity controls supply the auditable
  sign-off trail.

## What this is not

Do **not** add a requirements writing / validation / enrichment pillar — the loop
already authors the equivalents, and the self-coverage gate + traceability lint
already validate them against the IEEE-29148-style quality attributes. Fold
traditional requirements in via this **crosswalk** (guidance here),
**`author-delivery-brief create` / `intent frame` ingest** for a multi-slice outcome (a thin extension at
most) or **`new-spec`** for a single feature, the
**traceability slot as the RTM**, and a **projection adapter** to emit the
enterprise format. This is a reuse-first *integration* recommendation — **not** a
new decision.

## Handoff for a release-level application specification

Start by showing the proposed increment and included requirement keys. Ask the product owner to resolve scope differences against the brief. Next, show one functional row and, when present, one quality row. Ask who accepts each outcome and which evidence would establish it. Carry the answers into the remaining rows. End with a Markdown handoff containing the boundary, snapshot provenance, trace rows and open decisions with owners. The release owner can pass it to architecture or resume it when evidence arrives.

At discovery handoff, identify the release owner, acceptance authority, requirement keys and known evidence gaps. During delivery, the release owner reconciles the following evidence with architects and testers as contracts and execution results become available. Take dated review snapshots of features, functional requirements, test executions and unresolved risks, assumptions, issues, decisions and dependencies. Give each snapshot its source, saved selection, capture time with zone, record keys, status and source links. Include owners for open work. Keep acceptance criteria and live execution state with their owners.

For each quality requirement, record a metric, threshold and measurement conditions. Consider latency percentiles, throughput, availability, growth, security, privacy, accessibility and operability. Agree with architecture on component budgets and with testers on the validation level.

Maintain one trace row per distinct functional or quality requirement. Include its parent feature when applicable, primary implementing component, supporting participants, interfaces, data, business rules, test cases and validation level (integration, user acceptance or performance). Use full individual keys and explain inapplicable relationships. Flag missing evidence as open work. Keep structural ownership and interface endpoints in the architecture inventory. Derive review views from these records.

Before sign-off compare the set of requirement keys with the trace rows and check uniqueness. Resolve every feature, technical and test key against its owner. Record who checked the release and when. The discovery traceability lint covers its own discovery links. These release checks require the architecture inventory and test evidence too.

When a quality target affects hosting, isolation, recovery or capacity, pass its key, conditions, accountable owner and release revision to the platform design review. Record the returned architecture revision in the handoff. Architecture owns the resource and control choices.

# Delivery observations

A reporting window belongs to one organization and one provider selection. Store the acquisition time with that selection. A later render or cache hit keeps the original time. A second organization can use the same definitions without sharing a project, identities or credentials.

| Reading | Meaning | Positive example | Negative or unknown example |
| --- | --- | --- | --- |
| State | The observed lifecycle of the selected deliverable at acquisition. | The deliverable itself has been accepted as complete. | A worker change merged while the feature remains open. |
| Assignment | The people explicitly assigned responsibility for the selected item. | Two assigned people appear on one item. | An empty owner list is unassigned. An inaccessible list is unknown. |
| Blocking | Evidence that an unsatisfied dependency prevents work. | A required predecessor remains open. | A waiting note alone is attributed as reported waiting. |
| Elapsed time | Time from an evidenced start of active work to completion or acquisition. | Work started Monday and completed Wednesday. | Creation on Monday alone does not establish a start. |
| Throughput | Unique eligible deliverables completed during one half-open window, including its start and excluding its end. | A completed feature appears twice in a board and counts once. | A membership, internal retry or worker change adds no completion. |
| Cycle time | Elapsed active-work interval for a completed deliverable with both timestamps known. | A completion with start and end contributes one duration. | A missing start still permits a completion count. |
| AI assistance | Explicit assistance-tag evidence available for a story at acquisition. | A visible tag identifies a tagged story. | A readable label set lacking the tag means untagged. Unreadable labels mean unknown. |

A provider-native deliverable and a projected unit at or above its resolved counting floor are eligible. A projected unit below the floor is excluded. An unresolved origin or floor is excluded with its identity and reason. Missing intent linkage alone cannot establish native origin. The optional intent filter uses evidence supplied by the provider's bridge.

A value team contains teams, and each team can report an epic. Missing grouping fields stay visible. AI cohorts describe observed tagged, untagged and unknown work. They support sample-qualified cycle-time comparisons within one window. They cannot establish time saved or causal productivity gains.

## Evidence and time

Report the provider and selection, issue lifecycle, board status, and known blocker evidence separately. An unavailable board field creates a coverage gap. The issue remains observable. A note retains its own evidence timestamp; acquisition dates the observation, not the underlying transition.

Measure calendar time, including waits, from the first evidenced commitment to the first accepted delivery. Reopening changes the current state. It does not add a second first delivery. Current elapsed time for open work runs to acquisition. A missing boundary leaves duration unknown. A reversed or future event contradicts the observation and invalidates the input. Historical throughput requires a dated delivery event on the unit itself.

## Distribution

For percentile p and confidence g = 0.95, the minimum sample is the ceiling of log(1 − g) / log(p). This is the chance of sampling the tail at least once, rather than a precision guarantee for the estimate. The sample size counts distinct completed units with valid durations in the selected team, cohort and window. Disclose completions with missing durations. Suppress percentiles across multiple or unknown teams. Show nearest-rank percentiles with their sample size. For small samples, show count and range. No throughput trend is computed.

## Strategic progress review

FEAT-0013 adds two on-demand readers. A provider pack owns the forecast because it already understands the identity, acquisition scope and counting floor of its delivery report. Product-engineering owns the review because it can resolve the repository’s intent declarations.

Organizations can run either provider independently. Moving the result between readers requires no credentials.

| Boundary | Input | Result |
| --- | --- | --- |
| Provider forecast | One FEAT-0012 selection, one team, one comparable unit kind, an identified target and its observed commitment or explicitly planned start | A dated historical reference range as of commitment, a separately labeled conditional range for a planned start, or a refusal with the reason. Preserve scope, sample identity and acquisition time. |
| Strategic review | Explicit intent scope, declarations, optional provider result, known risks, optional fixed date and supplied outcome readings | Two independently readable answers covering delivery and observed outcomes. Keep the deadline visible when the forecast is unavailable. |

A percentile of completed cycle times describes a unit from commitment. It cannot give the remaining lifetime of an already active issue or the finish date of several issues running in parallel.

The forecast selects usable rows before applying the sample floor. A business date, blockers and assistance labels may inform a discussion without changing the derived dates. The [forecast contract](../specs/delivery-forecast-with-uncertainty/spec.md) owns the selection rules and arithmetic.

A declaration describes the intended change. An optional sourced observation supplies the baseline and reading for that intent. Preserve the declaration when a reading is missing, and show exactly which evidence was supplied.

The review treats all input text as data and never follows an evidence link to generate a reading. The [review contract](../specs/progress-review-two-answers/spec.md) owns the transport fields and failure cases.

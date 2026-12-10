# Tracker projection

This table describes outbound projection from repository-owned artifacts. For
tracker-owned and reconciled shaping, use [Tracker intents](tracker-intents.md).

A team uses its organization's selected tracker to coordinate work. The canonical
intent and brief determine the meaning of that work. The profile maps each
canonical level to the representation its tracker supports.

## The profiles

Each provider cell has the form `classification:object`. `managed` represents
an item the team schedules, assigns or counts. `trace` represents a readable
reference that is outside those measures. `none:none` suppresses projection.
Object names are stable lowercase tokens. A label preserves a higher rung's
identity and its relationship to the managed item carrying it.

| Canonical | none | Linear | Jira Align | Jira Software | GitHub Issues + Projects |
| --- | --- | --- | --- | --- | --- |
| product-vision | managed:markdown | trace:label | managed:theme | trace:description | trace:link |
| product-strategy | managed:markdown | trace:label | managed:theme | trace:description | trace:link |
| capability | managed:markdown | managed:initiative | managed:epic | trace:description | trace:link |
| feature | managed:markdown | managed:project | managed:feature | managed:epic | managed:issue |
| intervening-intent | managed:markdown | trace:label | managed:capability | trace:description | trace:link |
| cross-repository-brief | managed:markdown | managed:issue | managed:story | managed:epic | managed:issue |
| spec | trace:link | trace:link | trace:link | trace:link | trace:link |
| plan | trace:link | trace:link | trace:link | trace:link | trace:link |
| wave | trace:link | trace:link | trace:link | trace:link | trace:link |
| task | trace:link | trace:link | trace:link | trace:link | trace:link |
| retry | trace:link | trace:link | trace:link | trace:link | trace:link |
| story-as-trace | trace:link | trace:link | trace:link | trace:link | trace:link |

The managed floor is the feature when the work stays within its repository.
A delivery brief crossing repository boundaries is the component team's managed
coordination item. A same-repository brief has no tracker representation.
Specs, plans, waves, tasks and retries remain links or local records. A story
used to inspect one of these is a trace and is excluded from scheduling,
assignment, work in progress and flow statistics.

Above the floor, preserve every canonical ancestor through native hierarchy or
readable references with resolvable parent relationships. Extra intervening intents use the
declared carrier. An unknown level requires an explicit mapping before export.

`none` retains the canonical Markdown record locally. Linear carries capability
and feature through Initiative and Project. Jira Align carries them through Epic
and Feature, with Theme and Capability available at the higher and intervening tiers.
Jira Software uses an Epic for each managed floor and its description for
higher levels unless a separately verified site profile supplies more depth.
The Jira Align and Jira Software columns describe independent tracker choices.

## Validate a profile

Run `python scripts/check_projection_profiles.py` from this skill directory to
check the shipped table. Run with `--self-test` to exercise malformed cells,
object drift, missing carriers and a managed item below the floor. The runner
discovers provider columns from the table, so a new column must classify every
row. It checks the declared mapping. Each adapter still verifies its site's
actual object and hierarchy capabilities before sending a write.

Publishing an item uses the selected provider's approved write path. Keep the
canonical identity, admitted revision and known remote identity in the durable
mapping. A projection does not grant credentials or authorize a remote effect.

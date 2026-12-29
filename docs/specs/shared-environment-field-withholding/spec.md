# Spec: Shared environment per-read field withholding

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** shared-environment-session-prefix, shared-environment-capture-hardening
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, persistent-representation, structural-interface

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Boundary, Follow-ons and Assumptions are
> working material.
>
> **Draft:** the body is written against the recommended defaults in
> `## Open decisions`. A criterion that rests on an open decision names it as
> `(D<n>)`; an owner answer that differs rewrites those criteria before
> approval.

## Outcome

An environment owner names, in the tracked profile, the fields each read must never put into sealed evidence, and `capture.py run` replaces them with a fixed marker in memory before any write, refusing the call and stopping the run when it cannot find them for certain. The chain records which fields were withheld, by path and count, and `capture_verify.py --profile` rechecks a run against the profile.

## What Changes

- Tracked-only profile key `withhold_field` and a separate `withhold_errors` report — `scripts/envlib.py` `parse_profile`; `scripts/preflight.py` reports the errors.
- `capture.py run`: the step refusal `query-with-withholding`; withholding between decode and the `e.redact_text` call; the refusal `unwithholdable-output` — `scripts/capture.py`, a pure walker in `scripts/envlib.py`.
- Chain fields `call.withheld` and `begin.withhold_sha256`. The seal carries them by sealing the chain; `SEAL.json` gains no field.
- `capture_verify.py`: both new refusals invalidate a run; `--profile` rechecks withholding.
- `tag_coverage.py` knows the marker: it refuses it as a required value and reports withheld tags apart from missing ones. `session_match.py` refuses an event whose scope fields hold it.
- `references/formats.md` defines every key, form, field, refusal reason and the scope statement once; `SKILL.md`, `references/observe.md` and `references/review.md` name the setting and check, and `review.md` states the tag-check limit.
- Published docs for 1.2.1 to 1.4.0 (issue #1815): the how-to, a new profile reference page, the pack `README.md` and `JOURNEY.md`, two `web/` pages, and the regenerated `docs-site`.
- Pack version 1.4.0 and a changelog fragment.

## Boundary

- Withholding applies to each call's stdout only. `plan.json` and each call's `argv` are written as the plan gives them and are outside its scope; a value the owner puts in a plan is the owner's own text.
- A capture whose `Tags` are withheld keeps every tag key but no tag value, so `tag_coverage.py` cannot judge lanes from it. A lane check needs a capture of a read whose `Tags` are not withheld (AC40).
- No names file and no kept tag values in 1.4.0 (see Follow-ons).

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | Profile key, error report, path grammar, tag form, chain fields, refusal reasons, scope statement | `references/formats.md` § `Profile` → `### Withheld fields`; § `Capture run folder` | platform-engineering pack | AC38 | Each is defined once in `formats.md` |
| Agent guidance | Observer and reviewer steps, tag-check limit | `SKILL.md`, `references/observe.md`, `references/review.md` | platform-engineering pack | AC39, AC40 | Each names the setting or check; `review.md` states the limit |
| User-facing promise | What the pack can do, 1.2.1 to 1.4.0 | `guides/platform-engineering/how-to/operate-a-shared-environment.md`; new `guides/platform-engineering/reference/shared-environment-profile.md`; pack `README.md`, `JOURNEY.md`; `web/src/content/journeys/platform-engineering.md`, `web/src/content/packs/platform-engineering.md`; `docs-site` | platform-engineering pack | AC41–AC44 | Lints pass; the how-to stays a job page |
| Release history | A minor release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.4.0 | platform-engineering pack | AC45, AC46 | Fragment names 1.4.0 |

## Agent Rules

### Always do

- Withhold before redaction and before any write, in memory.
- Fail closed: a read with withheld paths whose output cannot be walked for certain is refused and stops the run.
- Keep a run with no `withhold_field` identical in chain fields and output to 1.3.x; every existing capture test passes unchanged.

### Ask first

- Letting the local profile, an environment variable or a CLI flag set or change `withhold_field`.
- Extending withholding to `redact.py`, `redaction_scan.py` or `seal_write.py` (D7).
- Any marker, path syntax, tag form or record field other than the decided ones.

### Never do

- Ship any adopter's field list or read assignments in the pack.
- Write a withheld value, or a fragment of one, to any output file, chain row, seal field, error, warning or log line.
- Add a third-party dependency or a new tool script.

## Testing Strategy

- Profile parsing and the error report: TDD through `parse_profile` and `preflight.py` on synthetic tracked and local profiles.
- Walk, reach, fail-closed and tag form: TDD through the pure walker with exact JSON inputs.
- Step refusal, run refusals, chain fields and leaks: TDD through `capture.py run` with a fake executor, using the capture-hardening leak check.
- Verifier: TDD through `capture_verify.py`, with tampered chains and outputs and a differing profile.
- `session_match.py` and the marker: TDD through the session-accounting harness with a withheld request field and a withheld issuer.
- `tag_coverage.py` and the marker: TDD through its `main` with rows holding the marker as a value, as a `Name`, as the whole tag set, and beside a wrong value.
- Records, skill text and docs: content pins; the guide, title, journey-parity and site-scope lints.
- Release wiring: changelog validator, roster version pin, lint gates.

## Acceptance Criteria

### Profile

- [x] AC1 — `parse_profile` returns `withhold` as a mapping from the read key `"<service> <verb>"` to a sorted, de-duplicated list of paths, built from tracked lines `- withhold_field: <service> <verb> <path>` (D1, D2).
- [x] AC2 — When the local profile matches the environment, a `withhold_field` line in it is listed in `ignored_local_keys` and changes nothing.
- [x] AC3 — `withhold_errors` lists every tracked `withhold_field` line whose read is not in the capture allow-list (D2); whose path fails the `formats.md` path grammar, including a key holding `.`, `[`, `]` or `>` (D3); or whose path is a proper segment prefix of another listed path for the same read, or has one, comparing paths with their `[]` segments left out (D3); or whose path puts `[]` right after `Tags`, `TagSet`, `TagList` or `tags`.
- [x] AC4 — While `withhold_errors` is not empty, `capture.py run` refuses every plan before any call, including a plan whose only read differs from every bad line's (D9).
- [x] AC5 — The refusal from `capture.py run` under AC4 and the output of `preflight.py` each list every `withhold_errors` entry.
- [x] AC6 — While `withhold_errors` is not empty, `capture_verify.py --profile` refuses (D9).
- [x] AC7 — Every tool except `capture.py run`, `capture_verify.py --profile` and `preflight.py`'s listing under AC5 behaves as in 1.3.x with `withhold_field` lines, valid or not (D7, D9).
- [x] AC47 — `withhold_errors` entries never add to `missing_required` (D9).

### Step check

- [x] AC8 — A step whose read has withheld paths and whose args carry `--query`, or any prefix of it from `--q` up, with or without `=value`, is refused as `query-with-withholding` before any call for it.
- [x] AC9 — For a read with no withheld paths, a `--query` step runs and output that is not JSON is not refused by withholding, as in 1.3.x (D6).
- [x] AC10 — After a `query-with-withholding` or `unwithholdable-output` refusal no later step runs.
- [x] AC49 — A run with a `query-with-withholding` or `unwithholdable-output` refusal ends `invalid`.

### Withholding walk

- [x] AC11 — `Reservations[].Instances[].Description` replaces that value in every instance with the marker `"<withheld>"` and keeps the key (D4).
- [x] AC12 — A `>` hop over a JSON string (`Events[].CloudTrailEvent>requestParameters.description`) withholds the listed value inside it (D3).
- [x] AC13 — A `>` hop over a percent-encoded JSON string withholds the listed value inside it (D3).
- [x] AC14 — A path that ends at an object, including a tag map, or at a list that is not in tag form, replaces the whole value with the marker (D3).
- [x] AC15 — A path that ends at a list in tag form keeps each entry's `Key` and replaces every `Value` with the marker, `count` being the number of values replaced; an empty list is kept as it is and counts 0.
- [x] AC16 — A listed path that is absent, meets `null` on the way, or ends at `null` counts 0, leaves the `null` as it is, and is not a refusal (D6).
- [x] AC17 — When every path of a call counts 0, its written output equals 1.3.x for the same stdout.
- [x] AC18 — Every value not at or under a listed path's end is JSON-equal to the input, a `>` hop string compared by its decoded value.

### Fail closed

- [x] AC19 — For a read with withheld paths, UTF-8 non-empty stdout that is not one JSON value, or holds a repeated object key at any depth (a `>` hop's string included), whatever the exit code, is refused as `unwithholdable-output`.
- [x] AC20 — A `>` hop over a string that parses as one JSON value neither as it is nor after unquoting is refused as `unwithholdable-output`.
- [x] AC21 — A `>` hop over a value that is not a string and not `null` is refused as `unwithholdable-output`.
- [x] AC22 — A key segment applied to a list or a non-null scalar, at any position in the path, is refused as `unwithholdable-output`.
- [x] AC23 — A `[]` segment applied to a value that is not a list, not an object and not `null` is refused as `unwithholdable-output`.
- [x] AC52 — A `[]` segment followed by a key, applied to an object, walks it as a one-item list and leaves it an object: `Statement[].Condition` over an output whose `Statement` is one object withholds that object's `Condition` with count 1, and `capture_verify.py --profile` accepts the run. The same segment is refused as `unwithholdable-output` when it ends the path, when `[]` or `>` follows it, or when the key names a member below the object's top level. It is also refused when the object is a flat map holding the key, one whose values, that key's included, are all scalars; at the read-back a key already holding the marker does not make the object flat. An object whose members hold no such key is walked as one item, so a map of scalars under a list-style path counts 0, and `references/formats.md` states that limit.
- [x] AC53 — A `>` hop over a percent-encoded string whose rewritten string, once unquoted, would not parse to the withheld document, or would parse as JSON without unquoting, is refused as `unwithholdable-output`.
- [x] AC24 — No output file is written for a call refused as `unwithholdable-output`.
- [x] AC25 — `capture_verify.py` accepts a chain holding a `query-with-withholding` or `unwithholdable-output` refusal as well formed, with no error, and reports `end.status` `invalid`; the same chain with `end.status` set to `valid` is refused.
- [x] AC26 — For empty stdout, whatever the exit code, the call is not refused and its output file equals 1.3.x.
- [x] AC27 — The row for an empty-stdout call of a read with withheld paths lists every path with count 0.
- [x] AC28 — A call with a non-zero exit code and non-empty JSON stdout is withheld as a successful one is.
- [x] AC48 — For a read with withheld paths, stdout that is not UTF-8 is refused as `unredactable-output`, not `unwithholdable-output`.

### Leaks and order

- [x] AC29 — With a fixture whose withheld values share no 4-character run with any other byte the run or seal writes, no 4-character run of a withheld value appears in: any file of the run folder, the chain included; any file of the seal folder, `SEAL.json` included; the `errors` and `warnings` the run returns; or the stdout and stderr of `capture.py run`, `capture.py seal` and `capture_verify.py --profile`.
- [x] AC30 — A withheld value that holds a credential becomes the marker, with no redaction token in its place, and withheld values are not counted in `redactions`.

### Chain

- [x] AC31 — Each `call` row of a read with withheld paths carries `withheld`, a list of `{path, count}` sorted by path, one entry per path; a read without withheld paths carries no `withheld`.
- [x] AC32 — `begin` carries `withhold_sha256`, the SHA-256 of the canonical JSON of the `withhold` mapping, when any `withhold_field` is set, and no such field otherwise.

### Verifier

- [x] AC33 — `capture_verify.py --profile P` refuses a chain whose `withhold_sha256` differs from P's, is absent while P sets `withhold_field`, or is present while P sets none.
- [x] AC34 — It refuses a `call` row whose `withheld` paths differ from P's paths for that row's read.
- [x] AC35 — It refuses an output holding, at a listed path, anything other than the marker, `null`, or a tag-form list whose every `Value` is the marker (an empty list included).
- [x] AC36 — It refuses a row whose `count` differs from the number of markers found at that path in its output.
- [x] AC37 — It lists, as a warning, each listed path of a read the run called at least once whose summed `count` across the run is 0 (D6).
- [x] AC50 — It accepts an empty output file whose row lists every path with count 0.
- [x] AC51 — It refuses a row carrying `withheld` whose output is non-empty and is not one JSON value, or cannot be walked along a listed path under AC19–AC23.

### Records and guidance

- [x] AC38 — `references/formats.md` defines once each: `withhold_field`; `withhold_errors`; the path grammar; tag form (a list whose every item is an object with string `Key` and `Value`; an empty list is in tag form; a list with any other item is withheld whole); `withheld` with its `count`; "matched" as a summed `count` above 0; `withhold_sha256`; `query-with-withholding`; `unwithholdable-output`; and the statement that `plan.json`, `argv` and the `identity` rows are written as given, outside withholding. Its `unwithholdable-output` definition names the AC53 read-back refusal.
- [x] AC39 — `SKILL.md` and `references/observe.md` name `withhold_field`, and `references/review.md` names `capture_verify.py --profile` as the withholding check (D7).
- [x] AC40 — `references/review.md` states that `tag_coverage.py` cannot judge lanes or the tracking tag from a capture whose `Tags` are withheld, and that either check needs a capture of a read whose `Tags` are not withheld.
- [x] AC54 — `tag_coverage.py` given the marker as a `--tag` value or as `--environment` prints `invalid usage` and exits 2, and a row whose `id` or `type` is the marker gives `invalid input` and exit 1.
- [x] AC55 — A row that carries every required tag key, whose required values and `Name` prefix match except where a value is the marker, is listed under `info.withheld` and not `info.missing`; a row whose `tags` is the marker itself is listed the same way. Either gives the error `withheld tags` and exit 1. A row that fails on a value other than the marker is listed under `missing` only.
- [x] AC56 — `session_match.py` prints `invalid input` and exits 1 when an event's ID, name, time, resources, request or response parameters, or session issuer hold the withheld marker, plain or percent-encoded to any depth, or text still changing after 16 percent-decodings, instead of counting the event out of scope; `references/formats.md` states that session accounting needs a `lookup-events` capture without those fields withheld, and `references/owner.md` names that cause for an `invalid input` exit.

### Published docs

- [x] AC41 — `guides/platform-engineering/how-to/operate-a-shared-environment.md` has the H2 headings `Account for Session Manager sessions` and `Withhold fields from captures`, and links `../reference/shared-environment-profile.md`.
- [x] AC42 — `guides/platform-engineering/reference/shared-environment-profile.md` has these H2 headings, each section naming its settings: `Lanes` (`lane`, `isolation`, `budget`, `budget_period`); `Spend cap` (`cap`, `cap_window`); `Kept session prefix` (`keep_session_prefix`); `Records bucket` (`records_bucket`); `Inventory age` (`inventory_max_age_hours`); `Session accounting` (booking `expected_events`); `Listed values file` (`--listed-values-file`); `Withheld fields` (`withhold_field`).
- [x] AC43 — The shared-environment entries in the pack `README.md`, `JOURNEY.md`, `web/src/content/journeys/platform-engineering.md` and `web/src/content/packs/platform-engineering.md` name session accounting and field withholding.
- [x] AC44 — `python3 tools/build-site.py`, `validate_guides.py`, `check-guide-index.py`, `lint-guide-titles.py`, `lint-web-journey-parity.py` and `lint-site-scope-parity.py` exit 0.

### Release

- [x] AC45 — `pack.toml` and `.claude-plugin/plugin.json` carry `1.4.0`, and the roster pin passes.
- [x] AC46 — `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Decisions

The owner approved each default below, with Diagnostics' agreement.

- **D1 Profile key shape.** Default: repeated tracked line `- withhold_field: <service> <verb> <path>`, tracked-only. Why: one fact per line diffs cleanly, and a local file must not narrow what is withheld.
- **D2 How a read is named.** Default: the plan step's exact `"<service> <verb>"`, no wildcards; a read outside the capture allow-list is an error. Why: the error catches a typo that would withhold nothing.
- **D3 Field-path syntax.** Default: dot-separated exact, case-sensitive keys; `[]` for every list item; `>` into a JSON string or a percent-encoded JSON string; a path ending at an object or a non-tag list withholds it whole; a tag list keeps its keys and loses its values; keys holding `.`, `[`, `]` or `>` are errors. The case risk (`Tags`, `TagSet`, `TagList`) is covered by the zero-match warning.
- **D4 Marker.** Default: the value becomes `"<withheld>"` and the key stays.
- **D6 What "cannot parse" means.** Default: AC19–AC23 refuse only for reads with withheld paths, and a repeated object key counts as unparseable because a parser keeps one copy and the other could hold the value; an absent path, or one that meets or ends at `null`, counts 0; the verifier warns about paths that matched 0 times; a failed call with non-empty stdout is withheld or refused, never written raw.
- **D7 Which tools apply it.** Default: `capture.py run` only in 1.4.0; the reviewer checks with `capture_verify.py --profile`.
- **D9 Where a bad setting is reported.** Default: `withhold_errors`, separate from `missing_required`; while it is non-empty every `capture.py run` and `capture_verify.py --profile` refuses, preflight reports it, and every other tool works. It comes only from tracked lines, so a reviewer reproduces it from the tracked profile alone.

## Follow-ons

- eugenelim: names file and kept tag values — #1818.
- eugenelim: keep-only (allow-list) withholding for free-text blocks such as `CloudTrailEvent>requestParameters` — #1823.
- eugenelim: withholding a path only where a sibling value matches — #1824.
- eugenelim: a map-key wildcard for paths into attribute maps — #1825.
- eugenelim: refusing a withheld key that differs from a present key only by case — #1826.
- eugenelim: withholding for owner-sealed outputs through `redact.py`, if D7's default holds.
- eugenelim: the `UserName=` name-pair rule takes the backslash of an escaped quote inside a JSON string, so the stored output is no longer valid JSON and `capture_verify.py --profile` refuses it. This fails closed and leaks nothing; the fix is to stop the value before a backslash.

## Assumptions

- Technical: AWS returns some policy documents as percent-encoded JSON strings (the raw IAM API does; `policy_diff.py` accepts both encoded and decoded forms), while the AWS CLI may decode them into objects. AC13 uses a synthetic encoded string; whether a given read's CLI output is encoded is for the owner's path choice. Settled when the first owner path uses `>` on an encoded field.
- Technical: this work depends on `shared-environment-capture-hardening` (PR #1816) being merged first, for its run-folder leak-check helper (`distinct()` and the 4-character run check in `test_capture_hardening.py`), which AC29 reuses. If it is not merged, the helper moves here. Owner: eugenelim.

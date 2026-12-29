---
title: Shared environment profile
summary: Profile settings for lanes, spend caps, session names, records, inventory age, session accounting, listed values and withheld fields.
pack: platform-engineering
kind: reference
---

# Shared environment profile

The profile is a Markdown file of `- key: value` lines that the `shared-environment` skill reads as data. This page lists the optional settings beyond the account facts; [Operate a shared environment](../how-to/operate-a-shared-environment.md) shows the job. A setting marked tracked counts only in the repository's profile: a local profile cannot set or change it.

## Lanes

Lanes let several people share one environment, each with a spend ceiling and private records.

- `lane`: `- lane: <id> | <ceiling>`, one line per lane. The id is 2 to 16 lowercase letters, digits or hyphens, starting with a letter. The ceiling is above 0, in the profile currency. A local profile names the one lane its session uses.
- `isolation`: `convention` (default) or `abac`. Under `convention` the reviewer checks lane tags and the `<environment>-<lane>-` name prefix afterwards. Under `abac` a tag-based IAM policy also stops cross-lane change calls on the services it covers; reads stay unchecked.
- `budget`: a total the lane ceilings must not exceed.
- `budget_period`: `month`, the period `budget` covers.

A lane profile needs `cap_window: booking`.

## Spend cap

- `cap`: the spend ceiling in the profile currency. A local `cap` may lower it, never raise it.
- `cap_window`: `all-time` sums all spend against `cap`; `booking` caps each booked window by its own booking row.

## Kept session prefix

- `keep_session_prefix`: tracked only. A fixed prefix, such as `lab-`, that your session names start with and that never carries a person's name. Redaction keeps session names with that prefix and still redacts every other name. A Session Manager session ID is never kept.

## Records bucket

- `records_bucket`: an S3 bucket that holds each sealed journal, so a hidden or missing chain shows up. Related keys are `records_credential_ref`, `records_region` and `records_identity`. A steward creates the bucket; the tools only write new objects and read them.

## Inventory age

- `inventory_max_age_hours`: a number above 0 and at most 744. The journal then refuses a change until a sealed inventory sweep is that recent.

## Session accounting

- `expected_events`: a field of a booking row, not a profile line. It holds `resources`, `expected` and `voids` (each entry a whole word of the booking question) and `session_kinds` (`user`, `owner`, `copy`). Two optional lists clear writes nobody journalled: `session_callers` (role names whose Session Manager sessions may clear writes) and `expected_writes` (a subset of `UpdateInstanceInformation`, `RegisterManagedInstance`). `session_match.py` reports each CloudTrail event in the window as matched, unmatched, void or out of scope, and exits 1 if any is unmatched or void. The session ledger stores only the suffix of each session ID.

## Listed values file

- `--listed-values-file`: a file passed to `redact.py`, `redaction_scan.py` or `seal_write.py`, with one IP address per line (IPv4 or IPv6; blank lines and `#` comments are skipped). Those values are redacted wherever they appear. Any other line refuses. Pass the file, never the address.

## Withheld fields

- `withhold_field`: tracked only and repeatable. `- withhold_field: <service> <verb> <path>` names a read and a field that `capture.py run` replaces with `<withheld>` before any write.

The read is the plan step's exact `<service> <verb>` and must be one a capture may call. A path is parts joined by `>`; items in a part are joined by `.`; an item is a key followed by any number of `[]`. A key is case-sensitive and holds no whitespace, control character, `.`, `[`, `]` or `>`. `[]` steps into every list item, and into a single object as if it were a one-item list (a policy's `Statement` can be one object); it refuses an object it cannot walk for certain. That includes an object whose values are all scalars and that holds the next key: a path such as `Statement[].Resource` into a one-object `Statement` of scalars refuses, so withhold the whole `Statement`. `>` steps into a string that holds JSON, plain or percent-encoded. Only a part's first item may be a bare `[]`. End a tag path at the tag field (`Tags`, `TagSet`, `TagList` or `tags`); a path that continues past it with `[]` is a bad line, and a key step past it picks only the member of that name. A tag map under another name, such as `TagsToAdd`, is not known as a tag field: a `[]` path through it counts 0 and warns when its key is absent.

A path that ends at an object or a plain list withholds it whole, a tag map included. A path that ends at a tag list (every item an object with string `Key` and `Value`) keeps each `Key` and withholds each `Value`. An absent or `null` path counts 0.

The run refuses a step with `--query` for such a read (`query-with-withholding`) and stops when output is not one JSON value or a path cannot be followed (`unwithholdable-output`); both leave an invalid run. A bad line, such as an unlisted read, a path outside the grammar, a path that follows a tag field with `[]` or a path that contains another listed path, stops every capture run and `capture_verify.py --profile` until you fix it; `preflight.py` lists it. The chain records each path and count per call, and a digest of the setting on its first line. `capture_verify.py --profile` rechecks the markers and counts and warns about a path that matched nothing in a read the run called.

Withholding covers each call's output only. `plan.json`, each call's arguments and the runner's own identity check are written as given. Session accounting needs a `lookup-events` capture whose request, response, resource and issuer fields are not withheld.

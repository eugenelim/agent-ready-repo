# Plan: Shared environment kept session prefix and downstream sync

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, portable content, pack tests); the shared-environment plan's conformance constraints (Python 3.9 compatible, ruff clean, `noqa` with a reason where a fix would raise the floor).

## Approach

Thread one optional value, the kept prefix, from the parsed profile into the redaction matcher. Redaction stays a pure function of `(text, listed, keep_prefix)`; no module state, no environment variable.

## Constraints

- Python 3.9 compatible, standard library only.
- No change to any record format other than the new profile key.

## Design (LLD)

- **Reach: session-name positions only.** In `envlib._matches`, the name loop skips a match only for `SESSION_ARN`, `PRINCIPAL_TEXT`, `PRINCIPAL_FIELD` whose value is a role principal (`AROA…:name`, or `<redacted-principal>:name` in a later pass), and `NAME_FIELD` or `NAME_PAIR` whose key is `role_session_name` or `session_name` in any spelling the patterns accept. User names, display names, subjects, IAM user resources and user ARNs are never kept. The principal ID in `AROA…:name` is a separate pattern and stays redacted.
- **Kept value shape.** A name is kept only when it fully matches the prefix followed by 1 to 47 of `[A-Za-z0-9-]`, so a prefixed name carrying `@`, `.`, `_`, `=`, `,`, `+` or a space is redacted.
- **Escapes.** In the normalised pass a name is kept only when the raw text under its span equals the decoded value, so an escaped name is redacted. The kept-value shape excludes a backslash, so neither pass can keep an escaped name.
- **Validation at every entry.** `envlib.check_keep_prefix(value)` returns `None` or a valid prefix and raises `ValueError` otherwise; `scan_text`, `redact_text`, `write_seal` and `redact_file` call it, so no caller can pass `""` or an unchecked profile string. Grammar (defined once, in `formats.md` § `Kept session prefix`): lower case, 3 to 17 characters, ending in a hyphen, so a prefix cannot match a bare word stem and a one-letter prefix cannot exempt most names.
- **Tracked only.** `parse_profile` counts the tracked file's `keep_session_prefix` lines before any local merge. One valid line sets the value; anything else gives `None`, and a present-but-invalid or repeated key adds `keep_session_prefix` to `missing_required`. A local line in a local profile of the same environment is listed in `ignored_local_keys`, even when the tracked value is `<local>`, because a kept prefix relaxes a privacy control and belongs under team review.
- **Threading.** `capture.run_capture` refuses when `keep_session_prefix` is in `missing_required` and otherwise passes the value. CLIs with a new optional `--profile` call `envlib.kept_prefix(profile_path)`, which parses the profile, raises when `keep_session_prefix` is in `missing_required`, and ignores other missing keys, so a reviewer holding a tracked profile with unfilled `<local>` keys can still scan.
- **Seal record.** `write_seal` adds `kept_session_prefix` and `profile_sha256` to `SEAL.json` when a prefix is applied; `verify_seal` reports them in `info` and rejects a malformed value. Older verifiers ignore unknown fields, so the seal format stays 1. This is the answer to an arbitrary `--profile` path: the seal shows which prefix and which profile bytes it was written under, so a reviewer compares them with the tracked profile.
- **Fail-safe direction.** A tool run without `--profile` keeps no prefix, so it redacts or refuses more, never less.

## Construction tests

New tests go in a new `test_session_prefix.py` (AC1–AC12, AC14), reusing the suite's existing fixtures and `run_tool` style. The ported sync tests go in `test_lanes.py` and `test_iam_user.py` at the places the source put them.

## Durable-output map

- `formats.md` profile and seal sections, SKILL.md, aws.md, owner.md, review.md: T2. Release history: T3.

## Tasks

### T1 — Downstream sync to 7ea62be9

- **Spec mapping:** Outcome (sync); AC13.
- **Verification mode:** Behavior pin (the source's tests at `7ea62be9`).
- **Depends on:** none
- **Tests:** the ported `test_lanes` and `test_iam_user` changes; `test_harvest_parity.py` gains the one new source ID and its count and commit move to the source at `7ea62be9`.
- **Done when:** Tests pass.

### T2 — Kept session prefix

- **Spec mapping:** AC1–AC12, AC14.
- **Verification mode:** TDD.
- **Depends on:** T1
- **Tests:** the construction tests above, red before the change; the existing suite unchanged and green.
- **Done when:** Tests pass and `formats.md` defines the key.

### T3 — Release 1.2.1

- **Spec mapping:** AC15–AC17.
- **Verification mode:** goal-based.
- **Depends on:** T2
- **Tests:** version pins, changelog validate, lint gates, roster version pin.
- **Done when:** All exit 0.

## Changelog

- Drafted for owner-approved design: profile option, default off (owner decision recorded in the verification ledger).

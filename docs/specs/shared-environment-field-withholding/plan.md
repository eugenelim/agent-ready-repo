# Plan: Shared environment per-read field withholding

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests); `guides/AGENTS.md` (job pages, guide lints); the shared-environment plan's conformance constraints (Python 3.9, ruff clean, standard library only).

## Approach

Withholding is one pure step in `capture.py run`, between decode and `redact_text`, so the existing write path and leak checks cover it unchanged. The profile carries the setting. The chain carries only a digest of the setting, paths and counts, so the verifier can recheck a run against the profile without any value.

## Design (LLD)

- **Output is one JSON value.** `aws_adapter.build_argv` always adds `--output json` and `GLOBAL_DENY` stops a plan setting `--output`, so a successful capture is one JSON value. `--query` reshapes it, which is why AC8 refuses it for reads with withheld paths.
- **Where it hooks.** `capture.py run` decodes `stdout`, then calls `e.redact_text`. The new step runs just before that call: `withhold_output(text, paths) -> (text, withheld)`. It raises a dedicated `ValueError` subclass for AC19–AC23's cases. UTF-8 decoding runs first, so non-UTF-8 stdout keeps `unredactable-output`, caught before the existing `except (ValueError, UnicodeError)` so the reason becomes `unwithholdable-output`.
- **Step refusal.** `query-with-withholding` is checked in the run loop next to `aws.check_step`, because only the run knows the profile; `check_step` stays profile-free. The existing `check_step` refusal uses `continue`, so the new check must `break` instead: it stops the run and marks it invalid, as an unredactable refusal does: the skipped step's evidence is missing, so the run cannot be complete.
- **Re-serialisation.** Only a document that held a listed path is re-emitted: the top level with `json.dumps(..., indent=4, ensure_ascii=False)`, a JSON-string hop compactly, a percent-encoded hop with `urllib.parse.quote(..., safe=<the ASCII punctuation the original kept raw>)`, refused unless the result reads back, after unquoting only, to the withheld document (AC53). Every other document stays byte-identical (AC17). A `>` hop is tried as JSON first and then as `urllib.parse.unquote`; whichever parsed is the form re-emitted.
- **Tag form.** A tag list is a list whose every item is an object with string `Key` and `Value`. Keys stay so the entry shape survives; `count` is the number of values replaced. A tag map is an object and is withheld whole (AC14).
- **`null`.** A path that meets or ends at `null` leaves it as it is and counts 0: there is nothing to hide, and refusing would stop runs on normal empty fields.
- **Why a digest of the setting.** `withhold_sha256` binds a run to the exact paths without copying them into the chain. It digests the canonical setting, unlike `profile_sha256` in `SEAL.json`, which digests the whole profile file.
- **Why the verifier needs `--profile`.** The paths live in the profile, not in the chain; with the profile, the verifier checks paths per row, markers and counts in `out/`, and zero-match paths.
- **`withhold_errors`.** Built only from tracked lines, so a reviewer reproduces it from the tracked profile. `capture.py run` and `preflight.py` print its entries; they hold the read and path text the owner wrote, never a captured value.
- **`count`.** Defined once in `formats.md`: the number of values replaced with the marker at that path in that call.
- **Where definitions live.** Each key, form, field, reason and the plan-text scope statement is defined once in `formats.md`; `aws.md`, the skill text and the guides link to it.

## Tasks

### T1 — Profile key and error report

- **Spec mapping:** AC1–AC7, AC47.
- **Verification mode:** TDD.
- **Depends on:** none
- **Tests:** `parse_profile` cases for tracked, local-ignored, unknown-read, bad-path, overlapping-path and repeated lines; every plan refused while `withhold_errors` is not empty, including one for a different allowed read, with the entries in the message; `preflight.py` output; the verifier refusing; `missing_required` unchanged by bad lines; the other owner tools unaffected.
- **Done when:** Tests pass.

### T2 — Walker

- **Spec mapping:** AC11–AC23, AC52, AC53.
- **Verification mode:** TDD, plus mutation proof on each hop kind, each refusal case and the tag form.
- **Depends on:** T1
- **Tests:** pure-function cases for nested lists, JSON-string and percent-encoded hops, whole-value withholding of objects, tag maps and non-tag lists, tag lists, absent and `null` paths, empty and non-conforming tag lists, overlapping paths, byte-identity and decoded JSON-equality, each AC19–AC23 refusal including a `>` hop on a number and a key segment on a scalar; a single-object `Statement` walked and rechecked by `withheld_counts`; a list of statements; each AC52 refusal, including a map of items whose key sits one level deeper.
- **Done when:** Tests pass.

### T3 — Capture integration, chain and verifier

- **Spec mapping:** AC8–AC10, AC24–AC37, AC48–AC51.
- **Verification mode:** TDD through `capture.py run`, `capture.py seal` and `capture_verify.py`, using the capture-hardening leak check; mutation proof on each verifier rule.
- **Depends on:** T2
- **Tests:** the `--query` refusal, the stop after it and its allowed case; a non-JSON refusal leaving no output file and stopping the run, for exit 0 and non-zero; empty-stdout rows for both; a failed call with JSON stdout withheld; leak checks over the run folder, the seal folder, the returned messages and the CLI streams; withhold-before-redact and the `redactions` count; chain fields present and absent; tampered, absent and unexpected digests, paths, markers and counts; a relabelled `valid` end; a tag list with raw `Value`s at count 0 refused; an empty output at count 0 accepted and an unwalkable one refused; non-UTF-8 stdout keeping `unredactable-output`; `null` accepted; zero-match warnings only for called reads; both refusals well formed and `invalid`; every existing capture test unchanged.
- **Done when:** Tests pass.

### T4 — Records and skill text

- **Spec mapping:** AC38–AC40, AC54–AC56.
- **Verification mode:** Content pins in the suite.
- **Depends on:** T3
- **Tests:** a pin that each defining sentence appears once in `formats.md`; pins that `SKILL.md`, `observe.md` and `review.md` name or state as AC39 and AC40 say; `tag_coverage.py main` refusing the marker as a required value and listing withheld rows apart from missing ones; a capture-level run of a single-object `Statement` that `capture_verify.py --profile` accepts; `session_match.py` refusing a withheld request field and a withheld issuer.
- **Done when:** Tests pass.

### T5 — Published docs (issue #1815)

- **Spec mapping:** AC41–AC44.
- **Verification mode:** Goal-based: the guide lints and `build-site.py`.
- **Depends on:** T4
- **Tests:** heading and link pins for the how-to and the reference page; `validate_guides.py`, `check-guide-index.py`, `lint-guide-titles.py`, `lint-web-journey-parity.py`, `lint-site-scope-parity.py`, `build-site.py`.
- **Done when:** All exit 0 and the regenerated `docs-site` is committed.

### T6 — Release

- **Spec mapping:** AC45, AC46.
- **Verification mode:** Goal-based.
- **Depends on:** T5
- **Tests:** version pins, roster test, changelog validator, lint pair, precheck, the suite under Python 3.9.
- **Done when:** All pass.

## Changelog

- Drafted for owner decisions D1–D4, D6, D7 and D9; names file and kept tag values moved to #1818.
- 2026-12-22: approved by the owner with defaults D1–D4, D6, D7 and D9; shaping review clean.
- 2026-12-23: AC19 and D6 amended during implementation review to refuse a repeated object key (fail closed; a parser keeps one copy and the other could hold the withheld value).
- 2026-12-23: amended after Diagnostics' fit check, before merge: AC23 and AC52 walk a single-object `Statement`; AC53 states the encoded-hop read-back refusal the implementation review added; AC38 adds the identity rows to the scope statement; AC40, AC54 and AC55 make `tag_coverage.py` know the marker; AC56 makes `session_match.py` refuse a withheld field scope rests on.
- 2026-12-23: amended after Diagnostics' review of the amendment, by the owner's choice to refuse tag paths and flat matches: AC3 refuses a tag field followed by `[]` and compares overlaps without `[]` segments; AC52 refuses a flat map holding the key; AC54 refuses a marker row `id` or `type`; AC56 reads a percent-encoded marker.

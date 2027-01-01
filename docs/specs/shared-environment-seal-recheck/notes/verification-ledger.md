# Verification ledger: shared-environment seal-time re-check

Issue: #1837. Mode: full (security-boundary). Owner decision (2026-12-29): the seal keeps capture's rule that a lone object is walked as a one-item list.

## Spec reviews

### Round 1 (2026-12-29)

- Security (spec stage): 1 Blocker, 1 Concern, 3 Nits. Blocker: a seal without a profile, or with another environment's profile, skipped the withheld check (fail-closed gap). Concern: the checks read a folder its writer controls; the Outcome overclaimed against tampering. Nits: chain text in messages unchecked; decoded scan covers address kinds only, unstated; non-UTF-8 files unpinned. All sustained. Disposition: AC3 makes the profile required and checks environment and digest both ways; the Outcome and AC9 state the threat model; AC6 restricts names to fixed shapes; AC9 names the kinds; AC5 refuses non-UTF-8. Recording the profile digest in every seal and anchoring the plan outside the folder are Ask-first.
- Shaping: 3 Major, 3 Minor. AC6 line numbers for AC1–AC3 undefined and the check aborted on the first row; "no byte" untestable; no example reds without the still-encoded rule; AC9 misstated `--allow-unscanned`; AC1 restated the withheld rules; Rollout missed the `capture_verify` effect. All sustained. Disposition: AC6 names each check's place and a 12-character-substring test; AC1 cites `formats.md` and reports every failing row; AC5 adds `8%252E8%252E8%252E8`; AC8 adds the case check and still-encoded mutants; AC9 says both scans; Rollout updated.

### Round 2 (2026-12-29)

- Security: round-1 findings resolved; 2 Nits from the repairs. A failing withheld row could return the same `None` as a pass for count or path-list mismatches; AC9 understated `--allow-unscanned` (it skips the whole raw redaction scan). Both sustained (`envwrite.py:87`). Disposition: the plan's row check returns a message on every failure and `None` only on a pass; AC1 adds count and path-list mismatch examples; AC9 states the whole raw scan is skipped.
- Shaping: round-1 findings resolved; 1 Major, 2 Minor from the repairs. The non-UTF-8 refusal had no line, step or kind for AC6 and an unclear `--allow-unscanned` rule; Construction tests still described the old AC6 check; the withheld message always printed a path. All sustained. Disposition: the UTF-8 refusal moved to AC4, runs with or without `--allow-unscanned`, names the file alone, and AC9 lists it as never skipped; Construction tests name the 12-character check; the message has a no-path form.

### Round 3 (2026-12-29)

- Security: Clean — ready to commit.
- Shaping: round-2 findings resolved; 1 Minor: `verify_capture` decodes the chain and listed outputs first, so a non-UTF-8 file there gave `invalid input`, not the named refusal. Sustained. Disposition: the UTF-8 check runs on every sealed file before `verify_capture`; a test covers a listed read's non-UTF-8 output.
- Shaping round 4: 1 Minor — `load_plan` runs before `verify_capture`, so a non-UTF-8 `plan.json` still gave `invalid input`. Sustained. Disposition: the UTF-8 check runs first in `seal_capture`; tests cover `plan.json`.
- Shaping round 5: Clean — ready to commit.

## Implementation reviews

### Round 1 (2027-01-01)

- Security: Clean — ready to commit.
- Quality: 4 Concerns, 4 Nits. One allow-list message for four faults; rewrite and profile helpers copied a third time; AC6 leak check passed no values in decoding tests; allow-list tests counted errors without checking which; dead setup; a test name claiming an unrun case; missing types; cross-module use of `envlib._json_value`. All sustained.
- Adversarial: 1 Blocker, 4 Concerns, 2 Nits. AC8 mutants not in the ledger (closeout item, recorded below after the fixes); AC6 helper passed no values for AC3–AC5; the no-profile refusal named no place; `html.unescape` decodes legacy named entities without `;`, so single-encoded `a%3D1%26region%3Dus-east-1` refused as still encoded (reproduced); spec status still Approved (closeout item); changelog missed the still-encoded and UTF-8 refusals; dead setup. All sustained. The session_match fixtures that now seal unscanned are deliberately two or more times encoded, the accepted double-encoding risk.
- Disposition: each allow-list fault has its own message; the no-profile refusal names `chain.jsonl line 1`; the HTML step decodes numeric references with or without `;` and named references ending in `;` only, with `a%3D1%26region%3Dus-east-1` and `a=1&copy=2` as sealing examples and `&#56.8.8.8` refusing (a decoding-rule refinement inside AC5's "HTML character references", recorded here, no scope change); every refusal test passes its values to the leak helper; shared chain-rewrite and profile helpers; types, public `json_value`; changelog and formats.md updated.
- Quality round 2: round-1 findings resolved; 2 Nits: the `_call_errors` and `_html_unescape` docstrings misstated the code. Sustained; both docstrings corrected.
- Security round 2: 1 Nit: named references need `;`, so a second HTML layer written `&amp#56;` passed the still-encoded rule. Sustained. Disposition: `&amp` right before `#` is decoded; `&amp#56;.8.8.8` refuses as still-encoded (new test; mutant removing the rule reds it); formats.md states it; `a=1&copy=2` and `a%3D1%26region%3Dus-east-1` still seal.
- Adversarial round 2: Clean — ready to commit.
- Security round 3: 1 Nit: upper-case `&AMP` before `#` still passed the still-encoded rule. Sustained. Disposition: `&amp` and `&AMP` before `#` are both decoded (the only legacy spellings of `&`); the test covers both; formats.md says so.
- Security round 4: Clean — ready to commit. All three implementation reviewers are clean.

## AC8 mutation proof (2027-01-01)

Each mutant applied to the source, `test_seal_recheck.py` run, source restored. Test IDs are `test_seal_recheck.py::<class>::<test>`.

| Disabled | Tests that fail |
| --- | --- |
| Withheld check | `LetterCaseTests::test_a_key_that_differs_only_in_letter_case_is_refused_by_the_seal_and_the_verifier`; `WithheldCheckTests::test_a_count_or_path_list_that_differs_from_the_output_is_refused`, `::test_a_repeated_key_or_nan_in_the_stored_output_is_refused`, `::test_a_string_hop_that_is_not_json_is_refused`, `::test_a_value_at_a_listed_path_that_is_not_the_marker_is_refused`, `::test_every_failing_row_is_reported` |
| Letter-case check | `LetterCaseTests::test_a_key_that_differs_only_in_letter_case_is_refused_by_the_seal_and_the_verifier` |
| Profile required | `ProfileTests::test_no_profile_is_refused` |
| Profile environment | `ProfileTests::test_a_profile_for_another_environment_is_refused` |
| Profile digest | `ProfileTests::test_a_profile_that_sets_withhold_field_for_a_run_that_has_none_is_refused`, `::test_a_profile_whose_withhold_digest_differs_is_refused`, `::test_a_profile_with_none_for_a_run_that_withheld_is_refused` |
| Allow-list check | `AllowListTests::test_a_call_row_for_a_read_off_the_allow_list_is_refused_with_its_line`, `::test_a_missing_or_unusable_step_is_refused`, `::test_a_plan_step_that_fails_the_plan_check_is_refused`, `::test_a_read_that_is_not_a_name_is_shown_as_a_placeholder`, `::test_a_step_that_names_another_read_is_refused`, `::test_an_off_list_read_is_refused_with_and_without_allow_unscanned` |
| Decoding scan | `DecodingTests::test_a_line_that_one_more_pass_would_still_change_is_refused_as_still_encoded`, `::test_allow_unscanned_skips_the_decoded_scan_and_the_scan_finds_it_without`, `::test_an_encoded_public_address_is_refused_at_its_decoding_step` |
| Still-encoded rule | `DecodingTests::test_a_line_that_one_more_pass_would_still_change_is_refused_as_still_encoded`; both subtests of `DecodingTests::test_a_second_html_layer_written_with_amp_before_a_hash_is_still_encoded` |
| Withheld-read `--query` check | `AllowListTests::test_a_withheld_read_planned_with_query_is_refused` (both subtests) |
| Recorded-command check | `AllowListTests::test_a_recorded_command_that_differs_from_its_plan_step_is_refused` (all five cases) |
| Recorded credential and region check | both subtests of `AllowListTests::test_a_recorded_credential_or_region_other_than_the_profiles_is_refused` |
| `<local>` rule in the credential and region check | `AllowListTests::test_an_unfilled_local_credential_is_refused_even_when_the_row_records_it` |
| UTF-8 check (decode failure read as empty text) | both subtests of `EncodingTests::test_a_file_that_is_not_utf_8_is_refused_even_with_the_waiver` |
| Legacy-name skip (`html.unescape` used directly) | `DecodingTests::test_text_that_decodes_to_no_public_address_seals` |
| `&amp` before `#` (and, separately, `&AMP`) | `DecodingTests::test_a_second_html_layer_written_with_amp_before_a_hash_is_still_encoded` (the `&AMP` subtest for the second) |

The tests were written after the production code; these mutants are the red evidence.

## Final gates (2027-01-01)

- `test_seal_recheck.py` on Python 3.11: 31 passed, 35 subtests.
- Shared-environment, roster and `tools/test_build_gate_chain.py`: 822 passed, 1,038 subtests, 130 s.
- `make lint-ruff lint-mypy` exit 0; `python3 tools/changelog.py validate` exit 0.
- `make precheck PRECHECK_ARGS="--with-tests --base origin/main"` exit 0 (7,049 passed, 1,018 subtests, 319 s).
- The gate chain's pack-test shape check refused a `__main__` guard in the new test module; it was removed.

AC1–AC7 rest on `test_seal_recheck.py` and the existing seal, verify and withholding suites; AC8 on the mutant table above; AC9 on the `test_skill_text.py` pin; AC10 on the eval query; AC11 on the gates above.

## PR review (2027-01-01)

- Downstream adversarial review of head `6bcf256eb`: 1 Blocker, 2 Concerns, 1 Nit; leak scan clean. Blocker: a withheld read planned with `--query` sealed its value, because the reshaped output made the withheld path match nothing and `_call_errors` checked only `check_step`. Concern: a call row's recorded `argv` was never checked, so a chain recording a denied read under an allowed `service`/`verb` sealed. Concern: Testing Strategy said red first while the tests came after the code. Nit: the still-encoded mutant's red list was incomplete. All sustained. Disposition: `_call_errors` refuses a withheld read whose plan step carries `--query` or a prefix, and a row whose `argv` is not the command the runner builds from its plan step; AC4 and AC8 amended, and the Outcome widened to a call not made as its plan step and the profile's credential and region say (owner approval of the amendment recorded in the plan's Changelog); Testing Strategy records the tests-after-code mode with mutants as the red evidence; mutant table completed. The local count in the PR body was 822 with `tools/test_build_gate_chain.py` included; the reviewer's 821 plus 1 skipped is the same set.
- Security round 5 (PR fixes): Clean — ready to commit.
- Gates after the PR fixes (2027-01-01): `test_seal_recheck.py` 33 passed, 41 subtests (also on Python 3.11); shared-environment, roster and gate-chain 824 passed, 1,044 subtests, 132 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,051 passed, 1,024 subtests, 317 s).

### PR review round 2 (2027-01-01)

- Downstream re-review of head `a0ba40998`: 0 Blockers, 2 Concerns, 2 Nits. Concern: the recorded credential (`argv[2]`) and region (`argv[4]`) were not compared with the profile. Concern: Testing Strategy, AC4 and AC8 changed after approval with no recorded owner approval. Nits: T1's verification mode and the plan's allow-list design were stale. All sustained. Disposition: `_call_errors` refuses a recorded credential or region other than the profile's `observer_credential_ref` and `region` (or `<local>`); seal profiles in tests carry both keys; plan design and T1 corrected; the amendment went through a fresh shaping review and the security reviewer, and the owner approved it on 2027-01-01 (plan Changelog).
- Security round 6 (credential and region delta): Clean — ready to commit.
- Shaping review of the amendment: 1 Major, 2 Minor. AC8 ticked with no mutant for the credential and region check or the UTF-8 check; the Outcome did not cover the new refusals; the Rollout missed the profile-match refusal. All sustained. Disposition: both mutants run and recorded above; AC8 names the UTF-8 check; Outcome widened; Rollout states the same-profile rule.
- Shaping review of the amendment, round 2 (2027-01-01): Clean — ready to commit.
- Gates after PR review round 2 (2027-01-01): `test_seal_recheck.py` 34 passed, 43 subtests (also on Python 3.11); shared-environment, roster and gate-chain 825 passed, 1,046 subtests, 131 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,052 passed, 1,026 subtests, 316 s); spec lints clean.

### PR review round 3 (2027-01-01)

- Downstream re-review of head `a9ed32dcc`: 0 Blockers, 1 Concern, 3 Nits; bypass probe of the credential and region check found nothing. Concern: formats.md and the Rollout sent the owner to a new live capture for profile, credential or region refusals that sealing with the right profile fixes. Nits: the `<local>` rule had no test; the ledger did not record the clean amendment shaping round; formats.md's chain paragraph still said the seal checks the chain only, and the PR body's Upgrading list missed the profile case. All sustained. Disposition: formats.md, the Rollout and the PR body say a profile, credential or region refusal is fixed by sealing with the capture's profile, local overlay included, and only the other refusals need a new capture; a test pins the `<local>` rule (mutant reds it); the ledger records the clean round; the chain paragraph says the seal does not need the lane inputs.
- Gates after PR review round 3 (2027-01-01): `test_seal_recheck.py` 35 passed, 43 subtests (also on Python 3.11); shared-environment, roster and gate-chain 826 passed, 1,046 subtests, 132 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,053 passed, 1,026 subtests, 307 s).

### PR review round 4 (2027-01-01)

- Downstream re-review of head `c33cadd5d`: 1 Blocker, 1 Nit (the reviewer noted the blocker came partly from its own round-3 wording). Blocker: the repair advice told the owner to re-seal with the capture-time profile for any profile-check refusal, including a `withhold_field` digest mismatch, so re-sealing under an older profile could seal a value the current profile withholds. Nit: bare `invalid input` refusals were not classified. Both sustained. Disposition: formats.md lists the remedy per refusal — re-seal with the current tracked profile and the capture's overlay for a missing profile, another environment, or a differing credential or region; a new capture under the current profile for a `withhold_field` digest refusal (re-seal only when the wrong file was passed), with a rule never to re-seal under an older profile; a new capture for every other refusal and a bare `invalid input`, unless the profile path was wrong. The Rollout and PR body match; `test_skill_text.py` pins the remedy sentences.
- Gates after PR review round 4 (2027-01-01): shared-environment, roster and gate-chain 826 passed, 1,046 subtests, 132 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,053 passed, 1,026 subtests, 307 s).

### PR review round 5 (2027-01-01)

- Downstream re-review of head `e5254f437`: 1 Blocker, 3 Concerns, 1 Nit. Blocker: "seal again with the current tracked profile" looped when the tracked region or credential changed after capture, while other lines still said to seal with the capture-time profile. Concerns: the pins matched only generic phrases, so a reverted remedy stayed green; `--dest` faults and a malformed profile line were sent to a new capture; "unless the profile path given was wrong" left the right profile unnamed, so a dropped session prefix could be bypassed with an older profile. Nit: the Rollout and PR body repeated the remedies partially. All sustained. Disposition: one rule — always seal with the current tracked profile, never an older one; formats.md lists the only no-new-capture fixes (missing or wrong profile file, missing local overlay, existing or parentless `--dest`, malformed profile line) and sends every other refusal, including a changed environment, region or `withhold_field`, to a new capture; the profile bullets say "the current tracked profile"; each remedy bullet is pinned by its own sentence in `test_skill_text.py`; the Rollout and PR body point to formats.md instead of repeating it.
- Gates after PR review round 5 (2027-01-01): shared-environment, roster and gate-chain 826 passed, 1,046 subtests, 136 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,053 passed, 1,026 subtests, 316 s). Rewriting the wrong-file, `--dest` or every-other remedy each reds `test_skill_text.py`.

### PR review round 6 (2027-01-01)

- Downstream re-review of head `bdd545ee5`: 0 Blockers, 3 Concerns, 2 Nits; no remedy found unsafe. Concerns and nits: the per-refusal remedy list still had edge cases (a refusal sent to the wrong fix), the pins did not hold each remedy's full text, and the command-line note did not say a missing `--profile` prints `invalid usage` and exits 2. All sustained. Disposition: the owner chose one cautious rule over the list — a refusal about the seal command's own arguments is fixed by sealing again with the right arguments; every other refusal means a new capture under the current tracked profile; a broken profile or overlay is fixed for what it should say from now on; never seal with an older profile. `test_skill_text.py` pins the whole paragraph by exact text; the profile bullet names the `invalid usage` exit; the Rollout and PR body point to formats.md.
- Gates after PR review round 6 (2027-01-01): `test_skill_text.py` 10 passed, 53 subtests; widening the pinned paragraph by one word reds it. Shared-environment, roster and gate-chain 827 passed, 1,046 subtests, 213 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,054 passed, 1,026 subtests, 587 s).

### PR review round 7 (2027-01-01)

- Downstream re-review of head `0943f2fb0`: 0 Blockers, 1 Concern, 3 Nits; every classification under the one rule is safe. Concern: a refusal the account data writes again (a decoded address or `still-encoded` value; a withheld path that differs from the output key only in letter case) went to a new capture with nothing to change, so it refused the same way; formats.md and observe.md gave two answers on a local-only `--allow-unscanned` seal; the plan's Risks said the cost is a re-capture. Nits: the seal `--profile` help and the `seal_capture` docstring could be read as the capture-time profile; the pin's docstring overstated its reach; the PR body's counts were from an older head. All sustained. Disposition: the remedy paragraph says to change the cause first — narrow the step's filters for an address or `still-encoded` value (until then `--allow-unscanned` seals only a local original, never shared) and fix a path's letter case in the profile; the `--allow-unscanned` line says its seal is a local original only; the Risks entry names the real cost; the help and docstring say the current tracked profile; the pin docstring states its reach and the test asserts the marker appears once; the PR body's counts match this head.
- Gates after PR review round 7 (2027-01-01): shared-environment, roster and gate-chain 827 passed, 1,046 subtests, 160 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,054 passed, 1,026 subtests, 366 s). Dropping the filter-narrowing clause from the remedy reds `test_skill_text.py`.

### PR review round 8 (2027-01-01)

- Downstream re-review of head `2d362d389`: 0 Blockers, 2 Concerns, 3 Nits; no path lets a withheld value or credential into a shareable seal. Concerns: the letter-case remedy looped when the object holds both spellings (no "matched nothing" warning, and `_walk` refuses any path into such an object); a redacted copy of a run refused for a decoded address could still be shared through `seal_write.py`, and the detector's Limits bullet said percent and HTML references pass unread for every seal. Nits: the seal `--profile` help listed only some of the fields it checks; the `--allow-unscanned` local-only sentence was not pinned; the plan's Risks restated part of the remedy. All sustained. Disposition: the remedy fixes the path's case only when the warning appears and otherwise withholds the enclosing field or narrows the step's filters; it says a `seal_write.py` redacted copy of such a run is not shared either; the Limits bullet scopes the unread encodings to the raw scan, `redact.py` and `seal_write.py`; the help names the current tracked profile and points to formats.md; `test_skill_text.py` pins the local-only sentence; Risks points to formats.md. Dropping the both-spellings sentence or rewording the local-only sentence each reds `test_skill_text.py`.
- Gates after PR review round 8 (2027-01-01): shared-environment, roster and gate-chain 827 passed, 1,046 subtests, 156 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,054 passed, 1,026 subtests, 346 s).

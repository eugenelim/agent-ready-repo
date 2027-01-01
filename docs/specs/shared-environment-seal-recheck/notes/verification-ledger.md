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

### PR review round 9 and amendment 2 (2027-01-01)

- Downstream re-review of head `aa6b7d698`: 0 Blockers, 2 Concerns, 4 Nits. Concerns: the `seal_write.py` copy ban covered only the address refusal; no security-reviewer pass since round 6. Nits: the Limits fix was not pinned; the Limits `\u` clause was unscoped; the profile bullet heading and changelog said "the run's tracked profile"; the letter-case wording assumed both spellings sit in one object. All sustained. Disposition: one remedy sentence says no seal of a refused run or any copy of it is shared, including `--allow-unscanned` and `seal_write.py` seals; the Limits bullet scopes every unread encoding to the raw scan, `redact.py` and `seal_write.py` and is pinned; the heading and changelog say the current tracked profile (pinned); the letter-case wording says the refusal does not name its cause and "some object on the path holds the other spelling".
- Security review of the final remedy text: 1 Concern, 1 Nit. Concern: `records_push.py` pushes a seal marked unscanned (a warning only). Nit: a raw redaction scan hit refuses with a bare `invalid input`, the same as a taken `--dest`. Disposition: the owner chose to fix the push gap in this PR (amendment 2); formats.md lists the raw scan refusal and its message (pinned).
- Amendment 2 (owner request 2027-01-01): AC12–AC22 add the unscanned push refusal, the `verify_seal` other-value rejection, the pull warning, `write_seal` clean-up (AC15–AC18) and two `observer_parity.py` fixes (AC19, AC20) with a `review.md` pin (AC21) and mutants (AC22). Spec reviews: shaping 7, 5, 2, 0 findings, then 1 on the security-driven delta (a hard-link test, fixed); security 5, 0, 1, 1 findings (the dropped names-it-wrote rule restored as AC17 and an Always-do rule; a hard-link test added).
- T3 red-first evidence (2027-01-01): against the unchanged code, the unscanned push, other-value and pull-warning tests in `test_records.py` failed (3); in `test_seal_sharing.py` 9 of 13 failed (non-JSON subject, link swap, real-folder swap, foreign entries, plain refusal, failed clean-up step, over-1 MiB events file, size cap, no-match tag). Guards that passed before and after: plain push, existing destination, good seal, file at the cap, no-match with no call or identity row. `test_capture.py`'s `test_parity` now expects `no event matches the observer tag` for an untagged run (AC20 makes it an error).

| AC22 mutant | Tests it reds |
| --- | --- |
| unscanned refusal | `test_push_refuses_an_unscanned_seal_before_any_provider_call` |
| other-value rejection | `test_verify_seal_fails_an_unscanned_value_other_than_true` |
| pull warning | `test_pull_warns_for_each_unscanned_seal_it_fetches` |
| folder clean-up | link swap, real-folder swap, failed clean-up step, plain refusal, non-JSON subject, foreign entries (6) |
| folder-identity check | `test_a_destination_swapped_for_another_real_folder_stays` |
| names it wrote only | `test_entries_added_inside_the_folder_are_never_removed` |
| raised events limit | `test_an_events_file_over_one_mebibyte_gives_a_report` |
| events size cap | `test_a_file_over_the_size_cap_is_refused_before_parsing` |
| no-match error | `test_a_tag_that_matches_no_event_is_refused` |
- T3 implementation review round 1 (2027-01-01): security 1 Concern (a destination swapped between `mkdir` and open could be chmodded or removed); adversarial 1 Concern (the link-swap test could not catch a chmod that follows the link), 2 Nits (`aws.md` did not name the push refusal or pull warning; nothing said what `seal folder may remain` means); quality 1 Concern (no test for a write error after a file was written), 4 Nits (a test relying on `Path.rmdir` internals, the size check by path, missing docstrings and types, nested `try` levels) and a suite failure (a `__main__` guard in the new test module). All sustained. Disposition: `write_seal` opens the parent, makes the folder with `dir_fd`, refuses with `seal folder may remain` and changes nothing when the opened folder is not a new empty owner-only folder, writes and chmods every file through descriptors, and removes the folder with `dir_fd` after an identity check; the outside folder in the link-swap test is `0o750` and checked; a write-error test; the clean-up-failure test patches the `os.rmdir` call `_discard` makes; `observer_parity` reads through one descriptor and never past the cap; docstrings and types; `write_seal` split into build and write stages; the guard removed; `aws.md` and `formats.md` state the new messages (pinned). A repository-wide formatter run by the implementer was reverted (41 unrelated files restored by the owner; formatting hunks in task files removed by hand).

| AC22 mutant (round 1 additions) | Tests it reds |
| --- | --- |
| inner write handler removed | `test_a_write_error_after_a_file_was_written_removes_the_folder` |
| chmod by path | `test_a_destination_swapped_for_a_link_leaves_the_linked_folder_alone` |
| swap check after `mkdir` dropped | `test_a_destination_swapped_right_after_mkdir_is_not_touched` (superseded by the three `test_a_swapped_folder_*` tests in the AC23 table below) |
| events size cap (both guards) | `test_a_file_over_the_size_cap_is_refused_before_parsing` |
- T3 implementation review round 2 (2027-01-01): security Clean; quality Clean; adversarial 2 Concerns, 1 Nit. Concerns: the new-folder check refuses every seal on a drive that reports fixed owners or modes; AC15 did not list that refusal and the plan's clean-up bullet was stale. Nit: three of four new-folder guards had no red test. All sustained. Disposition: the owner chose to keep the check (owner, mode bits, empty; the link-count guard dropped) and state the local-disk rule (amendment: AC15 lists AC23, AC23 the refusal with `destination is not a new private folder: write seals on a local disk`, AC24 the `formats.md` rule; shaping 3, 1, 0 findings; security clean). Red-first: the three AC23 swap tests and the AC24 pin failed before the change. The round-1 "swap check after `mkdir`" test is replaced by the three below.

| AC22 mutant (AC23 checks) | Tests it reds |
| --- | --- |
| owner guard removed | `test_a_swapped_folder_of_another_owner_is_not_touched` |
| mode guard removed | `test_a_swapped_folder_open_to_the_group_is_not_touched` |
| empty guard removed | `test_a_swapped_folder_that_is_not_empty_is_not_touched` |
- T3 implementation review round 3 (2027-01-01): adversarial 1 Nit (the changelog did not warn about the AC23 refusal); fixed in the fragment.
- Gates after T3 implementation review (2027-01-01, on the merge of main `96e84bd4e`): shared-environment, roster and gate-chain 852 passed, 1,048 subtests, 239 s; lint and changelog validate exit 0; `make precheck` with tests exit 0 (7,079 passed, 1,028 subtests, 505 s).
- Downstream review of the two requested tool fixes at head `112e4acba` (2027-01-01): 2 Blockers, 2 Concerns, 1 Nit. Blockers: `observer_parity.py`, `capture.py` and `capture_verify.py` use `X | None` annotations without `from __future__ import annotations`, so they fail to import on Python 3.9, which the skill supports (confirmed: `observer_parity.py --help` exits 1 under Python 3.9.6). Concerns: the observer tag matched as a substring; `verify_seal` reads the new seal by path. Nit: an `OSError` reading the new folder skipped clean-up. Disposition: the future import added to the three scripts and a test (`Python39Tests`) fails any script with a `|` annotation and no future import (red on the old code for the three scripts; all scripts' `--help` exit 0 under Python 3.9.6); the tag must be a whole path segment (`test_a_tag_that_is_only_part_of_the_role_name_matches_nothing`, red on the old substring match); an `OSError` reading the new folder says `seal folder may remain` (`test_an_error_reading_the_new_folder_says_it_may_remain`, red on the old code). The by-path `verify_seal` read is the accepted same-user residual the security review recorded; no change.
- Downstream review round 10 at head `112e4acba` (2027-01-01): 0 Blockers, 1 Concern, 5 Nits. Concern: the observer tag matched as a substring (already fixed above: a whole path segment, tested). Nits: the read loop's bound for a file that grows after the size check was untested; a link or file swapped in right after `mkdir` refused without the AC23 message; a ledger row named a replaced test; `aws.md` and `formats.md` did not say every verification fails another `unscanned` value; the `seal_capture` docstring said no folder is made on a refusal. All sustained. Disposition: `test_a_file_that_grows_after_the_size_check_is_never_read_past_the_cap` (red on the unbounded-loop mutant); a link or file swapped in is refused with both AC23 messages (`test_a_link_or_file_swapped_in_after_mkdir_is_not_the_new_folder`, red on the old branch); the ledger row marked superseded; `formats.md` § Seal (folder) lists the `unscanned` rule and `aws.md` points to it; the docstring says a refusal leaves no folder unless it says `seal folder may remain`. The `test_seal_sharing.py` loader uses the script map that `lint-pack-test-boundary.py` accepts (the CI failure at `112e4acba`).
- Gates after downstream round 10 (2027-01-01): shared-environment, roster and gate-chain 857 passed, 1,079 subtests, 214 s; lint, changelog validate and `lint-pack-test-boundary.py` exit 0; `make precheck` with tests exit 0 (7,084 passed, 1,059 subtests, 485 s).

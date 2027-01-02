# Plan: Shared environment seal-time re-check

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, eval harness, test cost); ADR-0071 (tests under `packs/platform-engineering/tests/`); `capture.seal_capture`; `capture_verify.verify_capture` and `check_withheld_row`; `envlib._walk`, `_confirm`, `withheld_counts`, `scan_text`; `aws_adapter.ALLOW`, `DENY_NOTES`, `check_step`; `envwrite.write_seal`.

## Approach

One code task with three checks, then docs and release. The withheld re-walk already exists behind `verify_capture(profile=...)`; the seal starts passing the profile and the walk gains a case check and a reportable failure. The allow-list and decoding checks are new and run in `seal_capture` after `verify_capture` and before `write_seal`.

## Constraints

- ADR-0071: tests live in `packs/platform-engineering/tests/skills/shared-environment/`.
- Standard library only (`html.unescape`, `urllib.parse.unquote`).
- Shipped pack text cites no internal records.

## Design (LLD)

- **Profile.** `seal_capture` refuses with no profile, then parses it and compares its `environment` with the `begin` line's; the CLI's `--profile` becomes required. It passes the parsed profile to `verify_capture(..., sealing=True, profile=...)`, whose existing digest comparison refuses a mismatch in either direction; that comparison reports `chain.jsonl line 1: withhold_field setting differs from the run's`.
- **Withheld re-walk.** `_walk` in confirm mode (`leaf is _confirm`) raises `UnwithholdableOutput` at a key step when the object holds a key that differs from the step only in case (`k != head and k.casefold() == head.casefold()`); capture mode is unchanged. `check_withheld_row` returns an error message for a failing row (naming the path when one is known, else `count or path list`) and `None` only for a pass, instead of raising, and `verify_capture` keeps walking the remaining rows, adding one error per failed row: `chain.jsonl line <seq> (<file>, <read>): withheld path <path> not withheld`, or `... : withheld fields not withheld` when no path is known. Other structural faults keep the single `invalid input` error.
- **Allow-list check.** `capture._call_errors(rows, plan, profile)` walks each `call` row through one `elif` chain, so a row gets at most one message, prefixed `chain.jsonl line <seq>: `:
  - `(service, verb)` not in `aws_adapter.ALLOW`: `call to a read a capture never makes`, with ` (<read>)` only when both parts match `[a-z0-9-]{2,40}`;
  - `step` not an int in range: `call has no valid plan step`;
  - plan step names another read: `plan step names another read`;
  - plan step fails `aws_adapter.check_step`: `plan step fails the plan check`;
  - the profile withholds fields from the read and the plan step carries `--query` or a prefix (`has_query_flag`, the runner's own test): `a read with withheld fields is planned with --query`;
  - `argv` is not `aws --profile <x> --region <y> <service> <verb> <args> --output json` for the plan step (`_ran_as_planned`): `recorded command differs from its plan step`;
  - `argv[2]` or `argv[4]` differs from the profile's `observer_credential_ref` or `region`, or either is `<local>`: `recorded credential or region differs from the profile's`.
- **Decoding scan.** `envlib.decoded_address_hits(text)` returns `(line, step, kind)` for each line: `json-escape` replaces `\uXXXX` (a high surrogate followed by `\uDC00`–`\uDFFF` joins into one character; a lone surrogate is left as text), `html` is `html.unescape`, `percent` is `urllib.parse.unquote`. A step's result is scanned with `scan_text` only when it differs from its input (the raw text is already scanned by `write_seal`), keeping `public-ip`, `public-ipv6` and `ec2-dns` hits. After the third step, one more pass of all three that changes the line yields `(line, "still-encoded", None)`. Lines are split on `\n` of the stored text, so line numbers match the file.
- **Names in messages.** One helper renders a file name (`<digits>.json`, `chain.jsonl`, `plan.json`, else `<file>`) and a read (both parts `[a-z0-9-]{2,40}`, else `<read>`); every message goes through it. A withhold path comes from the tracked profile and is shown as written.
- **Encoding.** `seal_capture` first checks every file it will seal (`chain.jsonl`, `plan.json` and each output file) for UTF-8, before `load_plan` and `verify_capture`, so a non-UTF-8 file refuses as `<file>: not UTF-8` rather than `invalid input`, whether or not `--allow-unscanned` is given. Tests cover `plan.json` and a listed read's output file that are not UTF-8.
- **Tests that seal without a profile.** Existing `seal_capture` calls without one gain the fixture's profile.
- **Refusal.** `seal_capture` collects every error from the three checks and returns them before calling `write_seal`, so no folder is created.
- **Unscanned seals.** `verify_seal` puts `unscanned: true` in its report's `info` when `SEAL.json` carries it, keeps its warning, and raises (seal invalid) when the key holds any other value. `records.push` refuses `seal unscanned` when that `info` flag is set, after `verify_seal` and before `check_cli`, its first provider call. `records.pull` adds `unscanned seal: <name>` to its warnings for each fetched seal whose verification sets the flag.
- **Seal clean-up.** `write_seal` opens the destination's parent with `O_DIRECTORY`, makes the folder with `mkdir(name, 0o700, dir_fd=parent)` and opens it with `O_NOFOLLOW` through the parent descriptor. If the opened folder is not an empty directory owned by the caller with no group or other mode bits, it refuses (AC23) and touches nothing. Every seal file is created through the folder descriptor and made read-only with `fchmod` on its own descriptor; the folder is set to `0o500` with `fchmod`. Each written file's device and inode are recorded and the file is closed, so a seal holds one file open at a time. On a refusal, when it wrote files, it `fchmod`s the folder to `0o700` and unlinks each written name with `dir_fd` only while the name, opened with `O_NOFOLLOW`, is a regular file with the recorded device and inode, a single name and exactly the bytes written, keeping any other (AC17); on a file system that reuses freed inode numbers, the byte check keeps a later file under the same name unless it holds exactly the written bytes, a case the spec's race Assumption names; it then removes the folder with `rmdir(name, dir_fd=parent)` only when `stat(name, dir_fd=parent, follow_symlinks=False)` shows the kept device and inode. A write error inside `_exclusive_at` removes the file being written only under the same `_still_ours` rule, using the bytes written so far. A listing error removes an empty folder the same way without any mode change. An open failing with `ELOOP` or `ENOTDIR` also adds the AC23 message. Any failed step or kept name adds `seal folder may remain` (AC15). No `shutil.rmtree`, no chmod or write by path. An empty, same-user, private folder swapped in between `mkdir` and open, or between the final `stat` and `rmdir`, cannot be told apart; the code comments say so.
- **Parity limit.** `parity` checks the events file's size against `e.CAPTURE_FILE_LIMIT` before reading and refuses `events file too large`; it passes `limit=e.CAPTURE_FILE_LIMIT + len(b'{"data":}')` to `load_json_line`, so the wrapper does not count. After the loop, when `names` is not empty and no event matched the tag, it adds the error `no event matches the observer tag`.
- **Evidence.** `html.unescape` and `unquote` leave `100%` and `a=1&b=2` unchanged, and `unquote("x%2541")` gives `x%41`, which the still-encoded rule refuses; `%2538.8.8.8` is refused by the raw scan already (it holds `38.8.8.8`), so the still-encoded example is `8%252E8%252E8%252E8` (probe, not committed).

## Construction tests

A new `test_seal_recheck.py` builds runs with the fake executor and profile helpers `test_capture_withholding.py` uses (moved to `conftest.py` only if both modules need them). AC4 rewrites a `call` row's `service` or `verb` and re-links `prev` hashes and the `end` row so `verify_capture` still passes. AC6's shared helper asserts that `json.dumps(result)` holds neither the captured value nor any 12-character substring of it, and that the destination does not exist. AC2's capture-verify half calls `verify_capture` with the profile.

## Durable-output map

| Spec output | Task |
| --- | --- |
| Operations (`formats.md`) | T2 |
| Skill evaluation | T2 |
| Release history | T2 |
| Operations (`review.md`) | T3 |

## Tasks

### T1 — Seal-time checks and tests

- **Depends on:** none
- **Spec mapping:** AC1–AC8.
- **Verification mode:** tests after code, with the AC8 mutation proof as each check's red evidence.
- **Tests:** `test_seal_recheck.py` (AC6's 12-character check is one shared helper); the existing `test_capture*.py`, `test_field_withholding.py` and `test_withholding_docs.py` stay green; the mutation proofs for AC8.
- **Done when:** those pass and lint is clean.

### T2 — Docs, eval and release

- **Depends on:** T1, T3
- **Spec mapping:** AC9–AC11.
- **Verification mode:** goal-based.
- **Tests:** the `formats.md` content pin; changelog validate; roster pin; `make lint-ruff lint-mypy`; `make precheck PRECHECK_ARGS="--with-tests --base origin/main"`.
- **Done when:** those exit 0.

### T3 — Seal-sharing and parity tool fixes

- **Depends on:** none
- **Spec mapping:** AC12–AC24.
- **Verification mode:** TDD for the red-first cases the spec's Testing Strategy names; regression guards for the plain push and the existing destination; then the AC22 mutants.
- **Tests:** `test_records.py`: a push of an `--allow-unscanned` seal refuses `seal unscanned` with no provider call; a seal rewritten to `"unscanned": 1` (with matching `SHA256SUMS`) fails `verify_seal`; a pull of an unscanned seal warns. A `write_seal` test: a plain-text subject refuses and the destination does not exist; a patched final check that swaps the destination for a link to an outside folder holding same-named files leaves those files and their modes unchanged and the refusal says `seal folder may remain`; a patched final check that renames the created folder away and puts an empty real folder at the destination leaves that folder in place and says `seal folder may remain` (the test that reds the folder-identity mutant); a patched final check that adds a foreign file, a link and a hard link to an outside file inside the created folder leaves all three names and their modes unchanged, and the outside file's content, mode and link count unchanged, keeps the folder and says `seal folder may remain` (the test that reds the names-it-wrote mutant); a swap right after `mkdir` to an owner-held, empty folder with a group or other bit set (`0o750`), to a non-empty owner-only folder, and to a folder owned by another user (via a patched `os.getuid`) each refuse with both AC23 messages and leave that folder unchanged; a write error after one file was written removes the folder without `seal folder may remain`; an existing destination is untouched; a `formats.md` pin for the local-disk rule. An `observer_parity` test: a valid events file just over 1 MiB gives a report; a file over a patched size cap refuses `events file too large`; a tag that matches nothing refuses. A `review.md` content pin for the tag (AC21).
- **Done when:** those pass and the AC22 mutants are recorded.

## Rollout

Patch release 1.5.3. A run that sealed before may now refuse: one that withholds fields sealed without `--profile`, or one whose stored text holds an encoded public address. A seal without `--profile` refuses. `capture_verify.py --profile` can newly fail on an existing run folder whose output holds a key that differs from a listed path only in case. What the owner does about a refusal is stated once, in `formats.md` § Seal-time checks. `records_push.py` refuses a seal made with `--allow-unscanned`, which only the docs forbade before. `verify_seal`, and so `seal_verify.py` and `records_pull.py`, fails a seal whose `unscanned` value is not `true`. A seal written on a drive that reports fixed owners or modes (FAT, exFAT, many network or remapped container mounts) now refuses with `destination is not a new private folder: write seals on a local disk`; `formats.md` states the local-disk rule. `observer_parity.py` now fails a run whose events match no observer tag, where it passed before: a wrong tag or an events window fetched too early (`review.md` says what to do).

## Risks

- Percent and HTML decoding of ordinary text can expose digits that read as a public address; the seal then refuses a run that held no address. The seal fails closed; what the owner does then is in `formats.md` § Seal-time checks.
- A field whose value is legitimately double-encoded refuses as still encoded.

## Changelog
- 2026-12-29: owner approved the spec after spec reviews (security 5, 2, 0 findings; shaping 6, 3, 1, 1, 0).
- 2027-01-01: owner approved the amendment after downstream PR review: AC4 adds the withheld-read `--query`, recorded-command and recorded credential and region refusals; AC8 adds their mutants and the UTF-8 check; Testing Strategy records tests after code with mutants as red evidence; Outcome and Rollout widened to match (shaping 3, 0 findings; security clean).
- 2027-01-01: owner approved amendment 2 (AC12–AC22: unscanned push refusal, `verify_seal` other-value rejection, pull warning, `write_seal` clean-up, `observer_parity.py` limit, size cap and no-match error, `review.md` pin, mutants) after spec reviews (shaping 7, 5, 2, 0, 1; security 5, 0, 1, 1; the last findings fixed in the plan's T3 tests).
- 2027-01-01: owner chose to keep the new-folder check (owner, mode bits, empty) and state the local-disk rule: AC15 lists the AC23 case, AC23 (refusal) and AC24 (local-disk doc rule) are added, after downstream and implementation review.
- 2027-01-01: owner approved amending AC15 to list "the new folder cannot be opened or read" among the refusals that say `seal folder may remain` (the code cannot prove such a folder is its own, so it leaves it), after PR review look 12.
- 2027-01-01: owner approved scoping AC15 ("refuses after it created, opened and read the destination folder") and AC23 ("when `write_seal` can open and read the folder right after making it") to the cases where the folder could be opened and read, after PR review look 13.
- 2027-01-01: owner approved a further AC15, AC17 and AC23 amendment after the spec-stage review of the look-13 amendment: AC15 covers only a folder that passes the AC23 checks and adds the listing-error removal; AC17 covers a file put in place of one this call wrote; AC23 names the swap-only open-failure message; an Assumption records the same-user check-to-delete race as outside the threat model.
- 2027-01-01: owner approved naming, in the same-user race Assumption, a byte-identical file that gets a reused inode number in place of a written file, after PR review look 16.
- 2027-01-01: owner approved amending AC17 and the clean-up Agent Rule to state the one exception the race Assumption names (a byte-identical file given the written file's reused inode number is removed as the written one) and the check clean-up applies (same device, inode, single name and bytes), after PR review look 17.
- 2027-01-01: owner approved amending AC15 so its no-folder promise also needs every written file unchanged, and its phrase list adds a written name kept because it no longer shows the file this call wrote (other bytes or another name), after PR review look 18.

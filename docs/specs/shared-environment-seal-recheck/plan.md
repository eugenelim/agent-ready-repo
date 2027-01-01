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
- **Evidence.** `html.unescape` and `unquote` leave `100%` and `a=1&b=2` unchanged, and `unquote("x%2541")` gives `x%41`, which the still-encoded rule refuses; `%2538.8.8.8` is refused by the raw scan already (it holds `38.8.8.8`), so the still-encoded example is `8%252E8%252E8%252E8` (probe, not committed).

## Construction tests

A new `test_seal_recheck.py` builds runs with the fake executor and profile helpers `test_capture_withholding.py` uses (moved to `conftest.py` only if both modules need them). AC4 rewrites a `call` row's `service` or `verb` and re-links `prev` hashes and the `end` row so `verify_capture` still passes. AC6's shared helper asserts that `json.dumps(result)` holds neither the captured value nor any 12-character substring of it, and that the destination does not exist. AC2's capture-verify half calls `verify_capture` with the profile.

## Durable-output map

| Spec output | Task |
| --- | --- |
| Operations (`formats.md`) | T2 |
| Skill evaluation | T2 |
| Release history | T2 |

## Tasks

### T1 — Seal-time checks and tests

- **Depends on:** none
- **Spec mapping:** AC1–AC8.
- **Verification mode:** tests after code, with the AC8 mutation proof as each check's red evidence.
- **Tests:** `test_seal_recheck.py` (AC6's 12-character check is one shared helper); the existing `test_capture*.py`, `test_field_withholding.py` and `test_withholding_docs.py` stay green; the mutation proofs for AC8.
- **Done when:** those pass and lint is clean.

### T2 — Docs, eval and release

- **Depends on:** T1
- **Spec mapping:** AC9–AC11.
- **Verification mode:** goal-based.
- **Tests:** the `formats.md` content pin; changelog validate; roster pin; `make lint-ruff lint-mypy`; `make precheck PRECHECK_ARGS="--with-tests --base origin/main"`.
- **Done when:** those exit 0.

## Rollout

Patch release 1.5.3. A run that sealed before may now refuse: one that withholds fields sealed without `--profile`, or one whose stored text holds an encoded public address. A seal without `--profile` refuses. `capture_verify.py --profile` can newly fail on an existing run folder whose output holds a key that differs from a listed path only in case. A seal must use the same profile, local overlay included, that the run was captured with; a run recorded under another credential or region, or sealed after the tracked `region` changed, refuses. A missing profile, another environment, or a recorded credential or region that differs is fixed by sealing again with the current tracked profile and the capture's local overlay. A `withhold_field` digest refusal needs a new capture under the current tracked profile (unless the wrong file was passed); re-sealing with an older profile must never narrow what is withheld. The other refusals, and a bare `invalid input`, cannot be repaired in place; the owner corrects the withhold path or the plan and re-captures.

## Risks

- Percent and HTML decoding of ordinary text can expose digits that read as a public address; the seal then refuses a run that held no address. The cost is a re-capture, which is the safe direction.
- A field whose value is legitimately double-encoded refuses as still encoded.

## Changelog
- 2026-12-29: owner approved the spec after spec reviews (security 5, 2, 0 findings; shaping 6, 3, 1, 1, 0).
- 2027-01-01: owner approved the amendment after downstream PR review: AC4 adds the withheld-read `--query`, recorded-command and recorded credential and region refusals; AC8 adds their mutants and the UTF-8 check; Testing Strategy records tests after code with mutants as red evidence; Outcome and Rollout widened to match (shaping 3, 0 findings; security clean).

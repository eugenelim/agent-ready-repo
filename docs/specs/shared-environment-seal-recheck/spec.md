# Spec: Shared environment seal-time re-check

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

`capture.py seal` refuses to seal a capture run whose stored output still holds a withheld value, whose chain records a call to a read the skill never captures or a call not made as its plan step and the profile's credential and region say, or whose stored text holds a public IPv4 address, public IPv6 address or public EC2 DNS name behind up to three decoding steps (JSON `\u` escapes, HTML character references, percent-encoding). Each refusal names the file, line and check, and never a captured value. The checks read the run folder as written, so they catch a faulty runner, an older run or a changed profile; they do not stop someone who can rewrite the folder, chain and plan together, who could share the raw files without a seal anyway.

Beside the seal, the tools that write, share or check seals and captures close gaps that would otherwise undercut it. `records_push.py` refuses a seal marked unscanned, and `records_pull.py` warns about one it fetches. `seal_write.py` leaves no folder behind when it refuses. `observer_parity.py` reads a CloudTrail events file as large as a capture output file and refuses when no event matches its observer tag.

## What Changes

- `capture.py`: `seal_capture` runs the three checks before it writes a seal.
- `capture_verify.py` and `envlib.py`: the withheld-field re-walk gains a letter-case check and reports which call failed; a decoding scan for public addresses.
- `references/formats.md`: one section that states the seal-time checks.
- `records.py` and `envlib.verify_seal`: `push` refuses a seal marked unscanned, `pull` warns about one, and a seal with another `unscanned` value fails verification.
- `envwrite.py`: `write_seal` removes what it created when it refuses after making the destination folder.
- `observer_parity.py`: reads events files up to the capture file limit; refuses an oversize file and a tag that matches no event. `references/review.md` says what the tag is.
- Eval query, patch release 1.5.3, roster pin, changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Operations | Owners seal capture runs and must know what refuses | `references/formats.md` § Seal-time checks | platform-engineering pack | AC9, AC24 | The section states the three checks, the profile rule and the local-disk rule |
| Operations | Reviewers run `observer_parity.py` and must pass the right tag | `references/review.md` | platform-engineering pack | AC21 | It says the tag is the observer role name |
| Skill evaluation | Non-cosmetic pack change | `.apm/skills/shared-environment/evals/eval_queries.json` | platform-engineering pack | AC10 | A query covers it |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.5.3 | platform-engineering pack | AC11 | Fragment names 1.5.3 |

## Agent Rules

### Always do

- Fail closed: a check that cannot decide refuses the seal.
- Keep every refusal message free of captured output; it may name a file, a line number, a withhold path from the profile, a read name that matches `[a-z0-9-]{2,40}`, a decoding step and a detector kind.
- Use made-up values or well-known public service addresses in tests; never a value taken from a real capture.
- When `write_seal` cleans up after a refusal, remove only the names that call wrote, while each still shows the file it wrote (same device, inode, single name and bytes), and its folder only when empty, and change the mode of nothing else.

### Ask first

- Recording the profile's digest in every seal, or anchoring the plan outside the run folder.
- Rechecking detector kinds other than the address kinds after decoding.
- Refusing a lone object where a withhold path expects a list (capture reads it as a one-item list; the seal keeps that rule).
- Adding a profile key, or decoding any encoding beyond the three named.

### Never do

- Add a module, a dependency or a profile key.
- Change what `capture.py run` writes, or the seal format (`SEAL.json`, `SHA256SUMS`).
- Copy any real address, host name, account number or capture value into the repository.
- Change the records bucket layout, or what `records_pull.py` accepts beyond AC13's rejection of an `unscanned` value other than `true`.

## Testing Strategy

- AC1–AC6: refusal tests in a new test module beside `test_capture_withholding.py`, building runs through the existing fake-executor helpers and, for AC4, rewriting a chain row and re-linking the hashes. The tests were written after the code, so each check's red evidence is its AC8 mutant rather than a red-first run.
- AC7: regression guard — the existing seal, verify and withholding suites stay green, plus one clean run through every check.
- AC8: mutation proof — each check disabled in turn reds at least one AC1–AC5 test; recorded in the verification ledger.
- AC12–AC20, AC23: test-driven — the unscanned refusal, the other-value rejection, the pull warning, the clean-up after the folder is made, the replaced-destination cases, the added-entry case, the AC23 swap cases, the file over 1 MiB, the size cap and the no-match error are each written first and shown red against the current code, in `test_records.py` (AC12–AC14), a `write_seal` test (AC15–AC18, AC23) and an `observer_parity` test (AC19, AC20). The plain push (AC12) and the existing destination (AC18) are regression guards that pass before and after.
- AC22: mutation proof, recorded in the verification ledger.
- Docs, eval and release (AC9–AC11, AC21, AC24): goal-based — a content pin, the changelog validator, the roster version pin, lint and `make precheck`.

## Acceptance Criteria

- [x] AC1 — `seal_capture` refuses a run in which a `call` row of a read the profile's `withhold_field` lists fails the withheld-field check `formats.md` § Withheld fields states (the check `capture_verify.py --profile` runs), for example a value at a listed path that is not the marker, a repeated key or `NaN` in the stored output, a `>` string that is JSON neither as stored nor after percent-decoding, a row whose `withheld` count differs from the markers found, or a row whose `withheld` paths differ from the profile's; every failing row is reported, not only the first.
- [x] AC2 — that check, in both `seal_capture` and `capture_verify.py --profile`, refuses when an object reached on a listed path holds a key that equals the path's next key only when letter case is ignored (`password` or `PASSWORD` for the path key `Password`).
- [x] AC3 — `seal_capture` refuses without a profile; with a profile whose `environment` differs from the `begin` line's; with a profile whose `withhold_field` digest differs from the `begin` line's `withhold_sha256`; and with a profile that sets `withhold_field` when the `begin` line has no `withhold_sha256`, or the reverse. `capture.py seal --profile` is required.
- [x] AC4 — `seal_capture` refuses a run that holds a `call` row whose `<service> <verb>` is not on the skill's capture allow-list (a read `aws.md` lists as refused on purpose, a denied credential or content read, or any unlisted read), whose `step` is missing, or whose plan step at that index is missing, names another read, or fails the plan step check; a row of a read the profile's `withhold_field` lists whose plan step carries `--query` or a prefix of it; a row whose recorded `argv` is not the command the runner builds from its plan step (`aws`, the credential and region options, the step's read and args, `--output json`); and a row whose recorded credential or region is not the profile's `observer_credential_ref` and `region`. It does so whether or not `plan-check` ran. It also refuses, with or without `--allow-unscanned`, when a file it seals is not UTF-8.
- [x] AC5 — without `--allow-unscanned`, `seal_capture` decodes each line of every file it seals through JSON `\u` escapes (a surrogate pair becomes one character), then HTML character references, then percent-encoding, scans each step's result that differs from the step before, and refuses when a step yields a `public-ip`, `public-ipv6` or `ec2-dns` hit (`%38.%38.%38.%38`, `&#56;.8.8.8`, `&#x38;&#x2e;8.8.8`), when running the three decoders once more over the last result would still change it (`8%252E8%252E8%252E8`, refused at the `still-encoded` step). `100%`, `a=1&b=2`, `\ud83d\ude00` and a line with no escape seal.
- [x] AC6 — every AC1–AC5 refusal is a line in the result's `errors` that names its place: for AC1 and AC2 the `chain.jsonl` line of the call row, its output file, the read and the failing path when known; for AC3 `chain.jsonl` line 1; for AC4 the `chain.jsonl` line, or the file alone when it is not UTF-8; for AC5 the file, line, decoding step and kind. A file name appears only as `<digits>.json`, `chain.jsonl` or `plan.json`, and a read only when both parts match `[a-z0-9-]{2,40}`, with a fixed placeholder otherwise. For each test's captured value, `json.dumps(result)` holds neither the value nor any 12-character substring of it, and no seal folder is left behind.
- [x] AC7 — a run with withheld fields, allowed reads and encoded text that decodes to no public address seals with its profile, and the seal verifies; the existing seal, verify and withholding tests stay green.
- [x] AC8 — each of these disabled in turn makes at least one AC1–AC5 test fail: the withheld check, the letter-case check, the profile check, the allow-list check, the withheld-read `--query` check, the recorded-command check, the recorded credential and region check, the UTF-8 check, the decoding scan and the `still-encoded` rule; the verification ledger records each mutant and the tests it reds.
- [x] AC9 — `references/formats.md` § Seal-time checks states the three checks, that the seal needs the run's tracked profile, the decoding order, that only the address kinds are rechecked after decoding, that `--allow-unscanned` skips the whole raw redaction scan and the decoded address scan and never the profile, withheld, allow-list or UTF-8 check, and that the checks do not stop someone who can rewrite the whole run folder; a content pin checks it.
- [x] AC10 — `evals/eval_queries.json` holds a query that should trigger the skill about why a capture run will not seal.
- [x] AC11 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.5.3`, the roster pin passes, and `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck PRECHECK_ARGS="--with-tests --base origin/main"` exit 0.
- [x] AC12 — `records.push` (`records_push.py`) refuses a seal whose `SEAL.json` carries `"unscanned": true` with the error `seal unscanned`, after the seal verifies and before its first provider call; a seal without the key pushes as before.
- [x] AC13 — `verify_seal` (and so `seal_verify.py`, `records_push.py` and `records_pull.py`) fails a seal whose `SEAL.json` holds `unscanned` with any value other than `true`.
- [x] AC14 — `records.pull` (`records_pull.py`) adds the warning `unscanned seal: <name>` for each seal it fetches whose `SEAL.json` carries `"unscanned": true`; apart from a seal AC13 fails, what it fetches and accepts is unchanged.
- [x] AC15 — when `write_seal` (`seal_write.py`, and `capture.py seal` through it) refuses after it created, opened and read the destination folder and found it an empty directory owned by the caller with no group or other mode bits, including when its final seal check fails (for example a subject that is not JSON lines), and the destination still names the folder this call created with nothing else added to it and every written file unchanged, and every clean-up step succeeds, the destination does not exist afterwards and the refusal does not say `seal folder may remain`; when listing that new folder fails, the destination still names it, empty, and every clean-up step succeeds, the destination likewise does not exist afterwards and the refusal does not say that phrase; the phrase appears exactly in the AC16, AC17 and AC23 cases, when the new folder cannot be opened or its details read, when a written name is kept because it no longer shows the file this call wrote (other bytes or another name), or when a clean-up step fails.
- [x] AC16 — when the created folder is moved away after `write_seal` opened it and before clean-up and the destination path then names a link to another folder, or another real folder, that folder, its files and their modes are unchanged afterwards, and the refusal says `seal folder may remain`.
- [x] AC17 — when another entry (a file, a link or a hard link) is added inside the created folder, or put in place of a file this call wrote, before clean-up, that entry and its mode are unchanged afterwards, the folder remains, and the refusal says `seal folder may remain`; the one exception, under the same-user race Assumption, is a file with no other name, holding exactly the written bytes, that a file system gives the written file's reused inode number, which counts as the written file.
- [x] AC18 — `write_seal` refuses a destination that already exists and leaves it as it was.
- [x] AC19 — `observer_parity.py` reads an events file of up to `CAPTURE_FILE_LIMIT` bytes (a valid file over 1 MiB gives a report, not `invalid input`) and refuses a larger file as `events file too large` before parsing it.
- [x] AC20 — `observer_parity.py` refuses with the error `no event matches the observer tag` when the run's chain holds a `call` or `identity` row and no event in the file matches `--observer-tag`.
- [x] AC21 — `references/review.md` says the `--observer-tag` value is the observer role name as it appears after `assumed-role/` in the principal ARN, not an AWS CLI profile name, and that `no event matches the observer tag` is fixed by the right tag or a later events window; a content pin checks it.
- [x] AC22 — each of these disabled in turn makes at least one AC12–AC20 or AC23 test fail: the unscanned refusal, the rejection of another `unscanned` value, the pull warning, the folder clean-up, the clean-up's folder-identity check, the clean-up's restriction to names it wrote, the raised events limit, the events size cap, the no-match error and each AC23 check (owner, mode bits, empty); the verification ledger records each mutant and the tests it reds.
- [x] AC23 — when `write_seal` can open and read the folder right after making it, and it is not an empty directory owned by the caller with no group or other mode bits, `write_seal` writes nothing into it, changes nothing, and refuses with `seal folder may remain` and `destination is not a new private folder: write seals on a local disk`. When opening the new folder fails because a link or file was swapped in for it, the refusal carries the same two messages; any other failure to open it carries only `seal folder may remain`.
- [x] AC24 — `references/formats.md` says seals are written on a local disk, and that a drive reporting fixed owners or modes refuses with `destination is not a new private folder`; a content pin checks it.

## Assumptions

- Process: no profile key adds blocked reads; the allow-list fixed in the skill is the only source — default: as stated; if wrong: a later change adds a profile key.
- Technical: a run captured without a `step` field on its call rows cannot be sealed — default: refuse, since every runner version writes `step`; if wrong: older runs need a re-capture.
- Technical: a same-user process that swaps `write_seal`'s destination name between `mkdir` and opening it, or swaps a name in or at the folder between an identity check and the step that follows it, or, on a file system that reuses freed inode numbers, puts a file with exactly the written bytes in place of a written file and gets its inode number, is outside the threat model — default: at worst an empty folder, a swapped-in name or a byte-identical copy of a written file is removed, which that process could delete directly anyway; if wrong: a later change needs a platform with descriptor-relative delete-if-identity, and, for the reused inode number, a value recorded at write time that a new file cannot share (such as birth time).
- Process: an unscanned seal can still be shared by hand copy, and seals pushed by older copies of the skill stay in the write-once bucket — default: the docs forbid sharing a folder whose `SEAL.json` carries `"unscanned": true`, and `records_pull.py` warns about each one it fetches; if wrong: a later change refuses them on pull.

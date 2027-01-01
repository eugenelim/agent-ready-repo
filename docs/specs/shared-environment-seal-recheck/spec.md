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

## What Changes

- `capture.py`: `seal_capture` runs the three checks before it writes a seal.
- `capture_verify.py` and `envlib.py`: the withheld-field re-walk gains a letter-case check and reports which call failed; a decoding scan for public addresses.
- `references/formats.md`: one section that states the seal-time checks.
- Eval query, patch release 1.5.3, roster pin, changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Operations | Owners seal capture runs and must know what refuses | `references/formats.md` § Seal-time checks | platform-engineering pack | AC9 | The section states the three checks and the profile rule |
| Skill evaluation | Non-cosmetic pack change | `.apm/skills/shared-environment/evals/eval_queries.json` | platform-engineering pack | AC10 | A query covers it |
| Release history | A patch release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.5.3 | platform-engineering pack | AC11 | Fragment names 1.5.3 |

## Agent Rules

### Always do

- Fail closed: a check that cannot decide refuses the seal.
- Keep every refusal message free of captured output; it may name a file, a line number, a withhold path from the profile, a read name that matches `[a-z0-9-]{2,40}`, a decoding step and a detector kind.
- Use made-up values or well-known public service addresses in tests; never a value taken from a real capture.

### Ask first

- Recording the profile's digest in every seal, or anchoring the plan outside the run folder.
- Rechecking detector kinds other than the address kinds after decoding.
- Refusing a lone object where a withhold path expects a list (capture reads it as a one-item list; the seal keeps that rule).
- Adding a profile key, or decoding any encoding beyond the three named.

### Never do

- Add a module, a dependency or a profile key.
- Change what `capture.py run` writes, or the seal format (`SEAL.json`, `SHA256SUMS`).
- Copy any real address, host name, account number or capture value into the repository.

## Testing Strategy

- AC1–AC6: refusal tests in a new test module beside `test_capture_withholding.py`, building runs through the existing fake-executor helpers and, for AC4, rewriting a chain row and re-linking the hashes. The tests were written after the code, so each check's red evidence is its AC8 mutant rather than a red-first run.
- AC7: regression guard — the existing seal, verify and withholding suites stay green, plus one clean run through every check.
- AC8: mutation proof — each check disabled in turn reds at least one AC1–AC5 test; recorded in the verification ledger.
- Docs, eval and release: goal-based — a content pin, the changelog validator, the roster version pin, lint and `make precheck`.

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

## Assumptions

- Process: no profile key adds blocked reads; the allow-list fixed in the skill is the only source — default: as stated; if wrong: a later change adds a profile key.
- Technical: a run captured without a `step` field on its call rows cannot be sealed — default: refuse, since every runner version writes `step`; if wrong: older runs need a re-capture.

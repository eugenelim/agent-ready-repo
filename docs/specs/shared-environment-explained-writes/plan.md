# Plan: Shared environment explained writes

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (version bump, pack tests, eval harness, test cost); ADR-0071 (tests under `packs/platform-engineering/tests/`); analogues `envappend.py` `_check_explain` (reads a sealed report) and `MatchTests` / `ExplainTests` in `test_session_accounting.py`; the output byte pin in `test_review_scale.py`.

## Approach

Three steps, in order. First, `session_match.py` gains the two match bases and writes format 2, and `envlib` checks the two booking lists. Second, the `explain` conditions move into one shared helper, and `unexplained_events.py --rebuild` uses it, rebuilds each report and clears writes on those bases. Third come the docs, evals and release. The riskiest part is the rebuild: it must refuse on any mismatch rather than fall back, so each refusal gets its own test, reached only through its own guard.

## Constraints

- ADR-0071: tests live in `packs/platform-engineering/tests/skills/shared-environment/`.
- Python 3.9, standard library only, ruff clean; scripts reconfigure stdout and stderr to UTF-8 (they already do).
- Shipped pack text cites no internal records, and no downstream repository is named anywhere.

## Construction tests

Each task's `Tests:` names its suite. Fixtures use the existing `event()` helper with made-up IDs (`i-0aaaaaaaaaaaaaaaa`, account `111111111111`, the test profile's region), extended with `identity`, `source` and inner `readOnly` arguments.

## Durable-output map

| Spec output | Task |
| --- | --- |
| Interface compatibility (`formats.md`, `aws.md`) | T3 |
| Maintainer procedure (`owner.md`, `review.md`) | T3 |
| User promise (profile guide) | T3 |
| Skill evaluation (`eval_queries.json`) | T3 |
| Release history | T3 |

## Design (LLD)

### Data & schema

- **Report format 2.** The keys are format 1's, with `format: 2`, and each event entry gains `basis`. `report_bytes` stays canonical JSON plus a newline, so a rebuild reproduces it byte for byte.
- **Booking lists.** `_check_expected_events` accepts the four keys plus optional `session_callers` and `expected_writes`, each non-empty under the existing `names()` rule. `expected_writes` must be a subset of `AGENT_WRITES = ("UpdateInstanceInformation", "RegisterManagedInstance")`, without repeats, and disjoint from `expected` and `voids`. Older tools compare the key set exactly, so they refuse a decisions record holding either list.

### Behavior & rules

- **Session events.** `SESSION_EVENTS` gains `CreateDataChannel` and `OpenDataChannel`. Both carry `requestParameters.sessionId`, which `_facts` turns into the suffix, and they come into scope through the `started` suffix set. The ledger status rule is unchanged.
- **Session basis.** `_facts` also returns the issuer's `type`, the StartSession `target`, and the `inScopeOf` instance ID. The basis is set in two passes:
  1. A matched StartSession, ResumeSession or TerminateSession whose issuer is a `Role` named in `session_callers`, and whose `userIdentity` has no `inScopeOf` key and no `sessionContext.ec2RoleDelivery`, is caller-ok. Its own CloudTrail caller is the evidence, and instance credentials never qualify.
  2. A StartSession that is caller-ok and whose `target` is a `resources` entry marks its suffix as called, with its target. A Resume or Terminate gets `session` when it is caller-ok and its suffix is called. A CreateDataChannel gets `session` when its suffix is called and its `inScopeOf` passes the host-basis issuer-type, ARN and region rules with the instance ID equal to the target. One parse function serves both rules. An OpenDataChannel gets `session` when its suffix is called. Every other matched session event gets `ledger`.

  The ledger only narrows the span.
- **Host basis.** For a name in `expected_writes`, read `eventSource` and `userIdentity.inScopeOf` from the inner event. It matches when:
  - the source is `ssm.amazonaws.com`;
  - `issuerType` is `AWS::EC2::Instance`;
  - `credentialsIssuedTo` fully matches `arn:[a-z-]+:ec2:([a-z0-9-]+):[0-9]{12}:instance/(i-[0-9a-f]+)`, with the first group equal to the profile region and the second a `resources` entry.

  Anything else is unmatched. Role and session names are not used, because a capture may withhold or replace them. Only in-scope events reach this check, and scope is unchanged.
- **Withheld marker.** `inScopeOf` joins the percent-decoding marker scan `_facts` already runs, for an `expected_writes` event and for a StartSession, ResumeSession, TerminateSession or CreateDataChannel; a hit refuses. `sessionIssuer` is already scanned. Other `userIdentity` fields stay out of the scan, so a profile that withholds `userIdentity.arn` keeps working.
- **Shared `explain` helper.** `envlib.check_explain(row, open_before, journal_bytes, decisions_path, seals_root)` returns `(report, seal_path)` or raises `ValueError`. It carries every check `envappend._check_explain` makes, and refuses when `open_before` is true.
  - `envappend` passes `checked.info["in_doubt"]` from its own verified journal, as today, so `ExplainTests.check_direct` stays valid.
  - `unexplained_events.py` passes the `in_doubt` of `verify_journal_bytes` run on the journal bytes before the line.
  - Both callers pass `profile["seals_dir"]` exactly as `parse_profile` returns it (with `~` expanded).
  - Each caller passes the decisions path it already resolves: `envappend` as given; `unexplained_events.py` relative to the profile's folder, the same path its journal check uses.
- **Rebuild.** `--rebuild` needs `--capture`. Every `explain` line runs through `check_explain`, whatever its format and window. For a format-2 report whose window lies inside `--start`..`--end`, the rebuild then:
  1. Finds the ledger in the same seal, as the file whose digest is `ledger_sha256`. The digest of empty bytes means an empty ledger.
  2. Maps each report `files` folder name to the one `--capture` folder with that base name. A repeated base name among `--capture` refuses.
  3. Calls `session_match.match` with those folders, the profile, the ledger, the resolved decisions path, and the report's booking row and window.
  4. Compares the rebuilt digest with `report_sha256`.
  5. Records, for each entry with basis `session` or `host`, its ID, name, basis and the line's digest, keeping the first line in journal order.

  The rebuild reads only `--capture` folders, which the run already pins through `capture_seals`. So the swept event and the matched event of one ID come from the same observer evidence; `unique_events` refuses two differing rows with one ID.
- **Clearing.** In the classification loop, a write whose ID is recorded, and whose swept name equals the recorded name, goes to `explain_writes`. The lane-forbidden IAM branch still runs first. Reads keep `explain_only`. The `explain_writes` key is added to `info` only under `--rebuild`.

### Failure, edge cases & resilience

- Every refusal goes through the existing `except` path and prints `invalid input`; no partial report is printed.
- A ledger that grew after the report does not break the rebuild, because the sealed copy is used.
- A booking whose window is not inside the review window is checked but not rebuilt; the reviewer runs once per cited booking window.
- `--rebuild` also refuses when the profile has no decisions path or no observer identity, since it can neither check a line nor rebuild a report without them.
- Three helper guards cannot be reached through the CLI (the journal verifier or `match` refuses first, or the window cannot be captured), so their tests call `check_explain` directly.

## Tasks

### T1 — Report format 2, the two bases and the booking lists

- **Spec mapping:** AC1–AC9.
- **Verification mode:** TDD, with mutation proofs: drop the caller check and see the other-caller test fail; drop the `resources` membership and see the other-instance test fail.
- **Depends on:** none
- **Touches:** `scripts/session_match.py`, `scripts/envlib.py`, `test_session_accounting.py`.
- **Tests:**
  - `MatchTests` covers:
    - basis per event;
    - data-channel events inside and outside a session's span;
    - StartSession by a listed role, an unlisted role, an IAM-user issuer with a listed name, and with no `session_callers`;
    - StartSession by a listed role carrying `inScopeOf` with `credentialsIssuedTo`, an empty `inScopeOf`, or only `ec2RoleDelivery` — each with a mutation proof that dropping its sign clears it;
    - StartSession by a listed role whose `target` is an unbooked instance brought into scope by a booked ID in another request field;
    - ResumeSession and TerminateSession by an unlisted caller under a called StartSession, and by a listed caller under an uncalled StartSession;
    - CreateDataChannel issued to another instance, and with a malformed or other-region ARN;
    - OpenDataChannel under an uncalled StartSession;
    - an `expected_writes` event with a booked instance, another instance, another region, another issuer type, another source, or no `inScopeOf`;
    - a withheld `inScopeOf` on an agent write, a StartSession and a CreateDataChannel, and a withheld `sessionIssuer`;
    - a withheld `userIdentity.arn` that still matches.
  - `BookingTests` covers both lists accepted, and refused when empty, holding a non-token, a name outside the fixed set, a repeat, an overlap with `expected` or `voids`, or 201 entries.
- **Done when:** the listed tests pass, the existing `MatchTests` pass with format expectations moved to 2, and `test_match_joins_agent_events_to_a_26_character_session` moves its data-channel events to `matched` and its exit code from 1 to 0.

### T2 — Shared `explain` checks, rebuild and clearing

- **Spec mapping:** AC10–AC16.
- **Verification mode:** TDD, each refusal red before its guard.
- **Depends on:** T1
- **Touches:** `scripts/unexplained_events.py`, `scripts/envlib.py`, `scripts/envappend.py`, `test_session_accounting.py`, `test_review_scale.py`. The stale comments in `unexplained_events.py` and `envappend.py` go with the moved checks.
- **Tests:**
  - Before any code change, add a `--capture` byte pin with an `explain` line and no `--rebuild` to `test_review_scale.py`. It pins all output except `capture_seals`, as the existing capture test does.
  - `ExplainedWriteTests` shares `ExplainTests`' fixture through a mixin base, so no inherited test runs twice. It drives the CLI with `--capture` on the sealed capture.
  - A forged case uses a test helper that rewrites or inserts journal lines and renumbers every later `seq` and `prev`, as an owner editing the journal could. Each case builds whatever decisions rows it needs, so the journal check passes and only the guard under test can refuse. Which cases need extra rows is `implementation-discovered`.
  - Clearing:
    - a session write cleared, with its entry fields;
    - the same write outside the session span stays a finding;
    - a session from an unlisted caller stays a finding;
    - a host write from another instance stays a finding;
    - a write named only in `expected` stays a finding;
    - a write whose swept name differs from the report entry stays a finding;
    - a report window outside the review window leaves its writes as findings;
    - two lines clearing one write give one entry, with the first line's digest;
    - an empty ledger rebuilds and clears a host write with no ledger file in the seal.
  - Refusals, each through a forged case:
    - a `before` open at the line;
    - a wrong `decision_row`;
    - a booking row recorded too late;
    - a `before` older than the booking row;
    - a booking row without `expected_events`;
    - a seal outside `session-reports`, created before the window end, or failing verification;
    - a seal holding no file, or two files, with the line's digest;
    - unmatched events, and void events, in the report;
    - a wrong `decision_row` on a line citing a format-1 report, and on a line whose report window is outside the review window;
    - `event_ids` not equal to the matched set;
    - a ledger missing from the seal;
    - a capture not passed;
    - a repeated base name.
  - The rebuild-digest refusal: an altered report is resealed and the line's `report_sha256` is set to its digest, so only the rebuild comparison refuses.
  - A relative `decisions_path` and a `~` `seals_dir`, run from another working directory, rebuild and clear.
  - A read stays `explain_only`.
  - No `--rebuild`, and a format-1 report, leave writes as findings.
  - `--rebuild` without `--capture` exits 2.
- **Done when:** the listed tests pass, `ExplainTests` passes unchanged, and both byte pins in `test_review_scale.py` pass.

### T3 — Docs, evals and release

- **Spec mapping:** AC17–AC21.
- **Verification mode:** goal-based.
- **Depends on:** T1, T2
- **Touches:** `references/formats.md`, `references/owner.md`, `references/review.md`, `references/aws.md`, `guides/platform-engineering/reference/shared-environment-profile.md`, `evals/eval_queries.json`, `pack.toml`, `.claude-plugin/plugin.json`, `docs/product/changelog.d/`, `tests/roster/test_repo_governance_rename_completeness.py`.
- **Tests:** a content-pin test in `test_session_accounting.py` checks four things:
  - `formats.md`, `owner.md` and `review.md` name `session_callers`, `expected_writes`, `basis` and `--rebuild`;
  - no file under `SKILL.md`, `references/` or `scripts/` holds a phrase AC18 lists, matched after collapsing each run of whitespace and comment markers (`#`) to one space, so a wrapped docstring or comment is caught;
  - `formats.md` § Withheld fields names `inScopeOf`;
  - `eval_queries.json` holds a triggering query that names `--rebuild` or an explained write.

  Then run the roster version pin, `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy`, `make precheck` and `make build-self`.
- **Done when:** those exit 0.

## Rollout

- **Delivery:** one minor release, 1.5.0. Every lane sharing a decisions record moves to 1.5.0 before the first booking row with either list.

## Risks

- A later capture may show another `inScopeOf` or `sessionIssuer` shape; the checks then fail to match, which fails closed.
- A shared single-sign-on role named in `session_callers` admits every person using that role; `formats.md` says the caller check names a role, not a person.

## Changelog

- 2026-12-25: owner chose clearing session and host-agent writes after a rebuilt report; CreateGrant split to #1832; a missing `inScopeOf` is unmatched.
- 2026-12-26: owner approved the spec after six review rounds (27, 22, 14, 8, 3, 0 findings).

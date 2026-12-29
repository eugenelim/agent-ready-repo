# Spec: Shared environment explained writes

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** spec:shared-environment-session-accounting
- **Contract:** none
- **Shape:** service
- **Risk triggers:** security-boundary, structural-interface, persistent-representation

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

A reviewer checking a booked window in which people used Session Manager gets a clean `unexplained_events.py` result when every in-scope write nobody journalled is either a session write whose CloudTrail caller is a role the booking named, or a Systems Manager agent write made with credentials AWS issued to a booked instance (issue #1831). The tool clears such a write only after it rechecks every condition an `explain` line was appended under and rebuilds the cited `session_match.py` report byte for byte from the observer captures it was given; every other unjournalled write, including any write the journal rules require a `before` for, stays a finding.

## What Changes

- `session_match.py` writes report format 2: each event carries a `basis`, and CreateDataChannel and OpenDataChannel join the ledger-matched session events — `scripts/`.
- A booking's `expected_events` takes two optional lists: `session_callers` (role names whose sessions may clear writes) and `expected_writes` (a subset of a fixed set of agent writes) — `scripts/envlib.py`.
- The `explain`-line conditions move into one read-only helper that the append check and the reviewer's rebuild both run — `scripts/envlib.py`, `scripts/envappend.py`.
- `unexplained_events.py --rebuild` rechecks each `explain` line, rebuilds each format-2 report whose window lies inside the review window, and clears the writes it matched with basis `session` or `host` — `scripts/`.
- The owner seals the ledger, as `session_match.py` read it, in the same seal as the report — `references/owner.md`.
- The format, the owner's and reviewer's procedures, `aws.md`, the adopter guide, the eval queries, pack version 1.5.0 and a changelog fragment.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | Report format 2, the two booking lists and `--rebuild` are read by other tools and by adopters | `references/formats.md` § Rules the tools enforce; `references/aws.md` § Reviewer inputs, Out-of-journal events | platform-engineering pack | AC1–AC15, AC17, AC18 | Each rule is stated once, in `formats.md`, and no AC18 phrase remains |
| Maintainer procedure | The owner's booking question and seal, and the reviewer's checks change | `references/owner.md` § Session accounting; `references/review.md` § Unexplained events, § Explain lines | platform-engineering pack | AC18, AC19 | Both procedures match the tools |
| User promise | Adopters write booking rows | `guides/platform-engineering/reference/shared-environment-profile.md` | platform-engineering pack | AC19 | The `expected_events` entry names both lists |
| Skill evaluation | The skill gains a review behaviour | `.apm/skills/shared-environment/evals/eval_queries.json` | platform-engineering pack | AC20 | A query covers it |
| Release history | A minor release | `docs/product/changelog.d/`; `pack.toml`, `plugin.json` at 1.5.0 | platform-engineering pack | AC21 | Fragment names 1.5.0 |

## Agent Rules

### Always do

- Fail closed: an input the tools cannot judge refuses or leaves the event a finding; it never clears one.
- Keep the tools offline, read-only and standard-library only.
- Keep the loose `--events` mode and a `--capture` run without `--rebuild` byte-identical to before.

### Ask first

- Adding an event name to the fixed agent-write set, or clearing a write on any basis this spec does not name, such as the EC2-invoked CreateGrant (#1832).
- Changing what makes an event in scope for a booking.

### Never do

- Add a module, a dependency or a profile key.
- Clear a write on an event's name alone, or on owner-written text alone (journal text, ledger rows, decisions text): a CloudTrail-written field — a caller's `sessionIssuer`, or `inScopeOf.credentialsIssuedTo` — must also match. The only booking fields that can make a write cleared are `resources`, `session_kinds`, `session_callers` and `expected_writes`; the other checks read more fields only to refuse.
- Copy real account facts or event values from any capture into the repository; fixtures use made-up values.

## Testing Strategy

- Report format 2, the two match bases and the caller and issued-to checks: TDD — `MatchTests` in `test_session_accounting.py`, red before green, with mutation proofs on the caller check, the instance-credential exclusion and the issued-to check.
- The booking lists: TDD — `BookingTests`.
- The shared `explain` conditions and the rebuild: TDD — a new `ExplainedWriteTests` class driving `unexplained_events.py` on sealed fixtures, one test per guard, each reached only through its own guard and red without it; `ExplainTests` keeps the append path green on the shared helper.
- Unchanged output without `--rebuild`: behavior pin — the existing `--events` byte pin in `test_review_scale.py`, plus a `--capture` byte pin with an `explain` line on all output except the clock-dependent `capture_seals`, recorded before the change.
- Docs, evals and release wiring: goal-based — content pins, changelog validator, roster version pin, lint gates and `make precheck`.

## Acceptance Criteria

- [x] AC1 — `session_match.py` prints a report with `format` 2 in which every listed event carries `basis`: `session` or `ledger` for a session event matched through the ledger, `host` for a matched `expected_writes` name, `expected` for a matched `expected` name, and `null` for an unmatched or void event.
- [x] AC2 — the session events are StartSession, ResumeSession, TerminateSession, CreateDataChannel and OpenDataChannel; one is matched only when its session suffix names a closed ledger row of a booked `session_kinds` kind whose `start_utc`..`end_utc` holds the event time.
- [x] AC3 — a matched StartSession, ResumeSession or TerminateSession has basis `session` only when its own `userIdentity.sessionContext.sessionIssuer` has `type` `Role` and a `userName` that is an entry of the booking's `session_callers`, and its `userIdentity` shows no sign of instance credentials — no `inScopeOf` key, whatever its value, and no `sessionContext.ec2RoleDelivery`; a StartSession also needs its `requestParameters.target` to be an entry of the booking's `resources`, and a ResumeSession or TerminateSession needs the report to hold a StartSession with the same suffix and basis `session`.
- [x] AC4 — a matched CreateDataChannel has basis `session` only when the report holds a StartSession with the same suffix and basis `session`, its `userIdentity.inScopeOf` passes the issuer-type, ARN-shape and region rules of AC8, and the ARN's instance ID is that StartSession's `requestParameters.target`; a matched OpenDataChannel has basis `session` only when the report holds a StartSession with the same suffix and basis `session`.
- [x] AC5 — every other matched session event has basis `ledger`.
- [x] AC6 — a booking row may carry `expected_events.session_callers`: a non-empty list of at most 200 role names, each a whole token of the verbatim question; `decisions_append.py` and `decisions_check.py` refuse any other shape.
- [x] AC7 — a booking row may carry `expected_events.expected_writes`: a non-empty list, without repeats, of names from the fixed set `UpdateInstanceInformation`, `RegisterManagedInstance`, each a whole token of the verbatim question and sharing nothing with `expected` or `voids`; `decisions_append.py` and `decisions_check.py` refuse any other shape.
- [x] AC8 — an event named in `expected_writes` is matched only when its `eventSource` is `ssm.amazonaws.com`, its `userIdentity.inScopeOf.issuerType` is `AWS::EC2::Instance`, and its `userIdentity.inScopeOf.credentialsIssuedTo` is an EC2 instance ARN whose region is the profile's `region` and whose instance ID is an entry of the booking's `resources`; any other value, or a missing field, leaves it unmatched.
- [x] AC9 — `session_match.py` refuses with `invalid input` when an event named in `expected_writes`, or a CreateDataChannel, carries the withheld marker anywhere in its `userIdentity.inScopeOf`, or a StartSession, ResumeSession or TerminateSession carries it in its `sessionIssuer` or its `inScopeOf`; it still matches a StartSession whose `userIdentity.arn` alone is withheld.
- [x] AC10 — `unexplained_events.py --capture ... --rebuild` reports no finding for an in-scope write when an `explain` line lists its event ID, that line's report window lies inside `--start`..`--end`, the rebuilt format-2 report marks the event `matched` with basis `session` or `host`, and the swept event of that ID has the report entry's name; it lists the write once under `explain_writes` with its `event_id`, `event_name`, `basis` and the `report_sha256` of the first such line in journal order.
- [x] AC11 — with `--rebuild`, a write the rebuilt report marks `matched` with basis `ledger` or `expected`, that no rebuilt report marks `matched`, or that only a line whose report window is not inside `--start`..`--end` lists, is still reported as a finding.
- [x] AC12 — with `--rebuild`, `unexplained_events.py` refuses with `invalid input` when any `explain` line, whatever its report format or window, fails a condition the append check enforces: no `before` is open at the line's position in the journal, judged from the journal before that line; its `decision_row` is the report's booking row; that row carries `expected_events` and was recorded before the booking's `starts_utc` and before the window's first `before`; the report seal lies under the seals root's `session-reports/`, verifies, was created after the window end and holds exactly one file with the line's `report_sha256`; the report has no unmatched or void event; and the line's `event_ids` equal the report's matched events. The decisions record and seals root are the ones the run resolved from the profile.
- [x] AC13 — with `--rebuild`, `unexplained_events.py` refuses with `invalid input` when, for an `explain` line whose format-2 report window lies inside `--start`..`--end`, the seal holds no file whose SHA-256 is the report's `ledger_sha256` (an empty ledger excepted), a capture folder the report names is not among the `--capture` folders by base name, two `--capture` folders share a base name, or the rebuilt report's SHA-256 differs from the line's `report_sha256`.
- [x] AC14 — a read-only event an `explain` line lists is reported under `explain_only`, with and without `--rebuild`.
- [x] AC15 — without `--rebuild`, and with `--rebuild` for an `explain` line whose report format is not 2, a write an `explain` line lists is reported as a finding; the output has no `explain_writes` key without `--rebuild`; and `--rebuild` without `--capture` exits 2 with `invalid usage`.
- [x] AC16 — `journal_append.py --kind explain` accepts and refuses exactly as before on the shared helper: `ExplainTests` passes unchanged.
- [x] AC17 — `references/formats.md` states report format 2 and its `basis` values; the two booking lists and the fixed agent-write set; the caller, data-channel and issued-to rules; the `--rebuild` clearing rule, its window rule and its `explain_writes` output; that a write the journal rules require a `before` for is never cleared; that tools before 1.5.0 refuse a decisions record holding either list; that a booking's `expected` entry for CreateDataChannel or OpenDataChannel has no effect from 1.5.0; that any change to the report bytes for the same inputs raises the report format; that a caller check names a role, not a person; that the host basis proves where credentials were issued, not where they were used; and, in § Withheld fields, that a withheld `inScopeOf` on an `expected_writes` event, a StartSession, ResumeSession, TerminateSession or CreateDataChannel makes `session_match.py` refuse.
- [x] AC18 — the **Explaining events** rule under `formats.md` § Rules the tools enforce states the `--rebuild` rule, and none of these phrases remains in `SKILL.md`, `references/` or `scripts/`: "explains only reads", "a write cited only by an `explain` line is still a finding", "a write still needs its own `after` or `resolve`", "still reports such a write", "no `after` or `resolve` line explains", "checks only that an event ID is cited", "without checking its report", "rests on the reviewer's rerun", "this tool does not recheck".
- [x] AC19 — `references/owner.md` asks the booking question for both lists, makes the report window the booking's `starts_utc`..`ends_utc` with every capture step inside it, and seals the ledger with the report; `references/review.md` runs `--rebuild` once per cited report with that report's `window` as `--start`..`--end`, labels a cleared session write's span `[owner]` and its caller CloudTrail-attested, reruns a format-2 report by hand on the sealed ledger copy, and checks a format-1 report with a pre-1.5.0 copy of `session_match.py` or else labels the reads it lists `[owner]`; the profile guide names both lists.
- [x] AC20 — `evals/eval_queries.json` holds a query that should trigger the skill for clearing session or agent writes in a review.
- [x] AC21 — `pack.toml` and `.claude-plugin/plugin.json` carry version `1.5.0`, the roster pin passes, and `python3 tools/changelog.py validate`, `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Follow-ons

- eugenelim: #1832 — tie an EC2-invoked KMS CreateGrant to the owner's journalled launch; until then it stays a finding the reviewer explains by hand.

## Assumptions

- Technical: AWS does not document `userIdentity.inScopeOf`; the host basis and the CreateDataChannel rule rest on its shape in one masked capture — if AWS changes or drops it, those writes stay findings (fail closed) and AC4 and AC8 need the new shape (settled by: the next sealed probe capture).
- Technical: the masked shapes come from one capture taken with the pre-1.4 capture tool, with no TerminateSession or ResumeSession — their caller shape is unconfirmed, and a TerminateSession AWS makes itself stays `ledger` (settled by: the next sealed probe capture).

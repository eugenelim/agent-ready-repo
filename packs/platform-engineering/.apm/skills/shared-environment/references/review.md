# Review mode

Bound role: independent reviewer. No provider calls; no writes except a `hold` line. Run scripts as `python3 -I -B scripts/<name>.py`. If the profile is missing or lacks a required field, return CANNOT-REVIEW and name it.

## Floors
- Run `observer_parity.py` and `capture_verify.py` before CLEAN (in a lane, `capture_verify.py --lane L --decisions D --journal J`, with the journal covering the capture's start time: a lane capture without a verified observer binding row is `[owner]`-grade); an observer seal without a matching chain is `[owner]`-grade.
- `observer_parity.py --observer-tag` takes the observer role name as it appears after `assumed-role/` in the principal ARN, never an AWS CLI profile name. `no event matches the observer tag` is fixed by passing the right tag or fetching a later events window, not by dropping the check.
- When the tracked profile sets `withhold_field`, run `capture_verify.py --profile P` on every capture as well: it is the withholding check (`formats.md` § `Withheld fields`). A refusal, or a warning that a listed path matched nothing in a read the run called, is a finding until the owner explains it (a mistyped key's case is the usual cause). Without `--profile`, the check does not look at withholding, so a pass without it says nothing about withheld fields.
- Label every claim `[me]` (recomputed from raw files), `[obs]` (observer seal) or `[owner]` (owner's word). Never CLEAN on `[owner]` alone. No `[obs]` seal taken after the change means no CLEAN.
- Never quote a scanned string. Report file, line and kind only.
- The verdict states what was **not** verified. Format: `verdict.md`.

## Load context
`AGENTS.md`, the `AGENT_RULES.md` row for shared-environment work, the profile, `references/formats.md`, `references/aws.md`, `references/verdict.md`. Run `date -u` and name passed deadlines.

## Verify one change
Run every check below, in order, for each change.

### Brief pin
The brief or plan file hash matches its pin.

### The user's go
The user's go is a row in the decisions record: `decisions_check.py --live D --seal SEALDIR`. Read the verbatim question and answer; it precedes the first provider call. A relay is not a go. The record is written by the owner, so the row alone is `[owner]`. Confirm each cited row against the owner session's own transcript (through the host's session reader, or its session file): the question-tool result or the user's direct turn, timestamped before the `before` line. Label the check `[me]` only after that match.

### Seals
`seal_verify.py --seal S --live FILE` for the before and after seals and for the journal and decisions seals. Pin each verdict to the printed `seal_sha256`.

### Policy changes
`policy_diff.py` for policy text: counts and every changed statement; widening is a finding.

### Journal chain
`journal_verify.py --journal J --decisions D --environment E [--lane L]` (in a lane profile pass the lane the reviewer was told to expect; `decisions_check.py` takes `--lane` too): chain, epochs, no in-doubt entry, every cited decision row exists. Each done entry carries event and request IDs. Compare the journal head with the seal's `subject_head_sha256`; entries after it are unsealed.

### Lane tags
`tag_coverage.py`: every created resource, including snapshots and volumes, carries the run's tracking tag (`--tag`). In a lane profile run it with `--environment E --lane L`, on sealed describe output that covers every ID the journal records as created or adopted (an `adopt` or a `create` on an existing ID grants modify and delete rights, and no tool checks that the ID is this lane's): each resource must carry the tags `environment` and `lane` with those values and a `Name` starting `E-L-`. An ID with no sealed describe output, or one tagged for another lane, is a finding. For an ID created and deleted inside the change no describe output can exist: name the seal (the `before` seal or the delete's read-back) that shows its tags. If none does, the lane check for that ID is `[owner]`-grade, which never gives CLEAN alone, so CLEAN needs another check that shows the ID's tags or the change's finding stays open.

`tag_coverage.py` cannot judge lanes or the tracking tag from a capture whose `Tags` are withheld: it keeps every tag key and no tag value, and the tool lists those IDs under `withheld`. A lane check or a tracking-tag check needs a capture of a read whose `Tags` are not withheld; without one, that check for those IDs is `[owner]`-grade.

### Lane isolation
Isolation mode (printed by preflight as `isolation`; read it from the profile if the owner's output is not sealed). `convention`: nothing stops a cross-lane call, so every modify and delete ID in the journal must be one this lane created or adopted, and any write event whose caller is this lane's session (name the principal from the sealed identity) on another lane's resource is a finding. If lanes share one principal and the caller cannot be told apart, only the journal-ID rule applies and the item is `[owner]`, never enough for CLEAN alone. `abac`: also check the sealed principal-tags output (`environment` and `lane` equal this lane's) and read the attached policy statement by statement against the `aws.md` template (it lives in Markdown, so `policy_diff.py` cannot take it as `before`; for a later change to the lane policy, run `policy_diff.py` between the sealed before and after policy text). A statement that drops a condition, widens `Resource` or adds an unconditioned allow is a finding. The template requires `lane` and `environment` at create time; the tracking tag and the `E-L-` `Name` prefix stay review-only (see Lane tags above). An `abac` profile run without the tag file is a finding. Also from sealed evidence: the sealed role is the issuer of the lane's write events (the tag output names no role, so tie it by the `iam get-role` seal and the events' principal); its full policy set and permission boundary grant nothing beyond the template; no lane principal can set principal tags (`sts:TagSession`, `iam:TagRole`, `iam:UntagRole`); and every create statement lists only new resource types, with each existing resource the verb touches under a same-lane condition. A create allow with `Resource: "*"` is a finding. If the seal cannot show one of these, label it `[owner]` and never rely on it for CLEAN.

### Unexplained events
`unexplained_events.py --observer-tag T --profile P`, with each sealed capture of the run's `lookup-events` steps passed as its own `--capture` and the run's window as `--start` and `--end`. It refuses a capture taken by another observer, for another environment, or in another region than `P`; and it refuses when the steps leave a second of the window unread, when the steps that began after the settling delay do not cover the window by themselves, or when a step lies wholly outside it. The tool does not check the window against the run: confirm that `--start` is at or before the run's first journal line and `--end` at or after its last. Pin the result to the `capture_seals` it prints. With a lane profile, an IAM user-create or user-credential event is a finding even when the journal cites it, because a lane uses roles and the sweep cannot see IAM users. It reports provider write events no `after` or `resolve` line clears, plus sensitive reads no line explains. Reads cited only by an `explain` line are listed under `explain_only`; check them under `Explain lines` below. In either mode only an `after` or `resolve` citation is taken at its word; a write an `explain` line cites clears only under `--rebuild`. Add `--rebuild` once per cited report (the window rule is in `formats.md`): it rechecks every `explain` line, rebuilds each format-2 report inside the window from the captures and the sealed ledger, and lists the session and agent writes it cleared under `explain_writes` (`formats.md` § `Rules the tools enforce`). Also read each cited event yourself: its name and resource must match the line's `op` and `ids`, so a copied ID from another action is caught. A KMS `CreateGrant` cited on a launch or volume-create `after` is checked under `EC2-invoked KMS grants` below instead.

### EC2-invoked KMS grants
Every KMS `CreateGrant` cited on the `after` of a launch or volume create: its `userIdentity.invokedBy` is `ec2-frontend-api.amazonaws.com`, its caller is the role that made the action, its time lies between the `before` and the `after`, and the volume its `aws:ebs:id` names is one the action created: the volume ID is in the `ids` of the `before` that `after` closes, or sealed describe output shows the volume's `Attachments[].InstanceId` is an instance in those `ids`. Otherwise it is a finding, and so is a `CreateGrant` cited on any other `after`. Label a passing grant by the evidence that tied its volume: the describe seal's label for the attachment check, `[owner]` for the `before`'s `ids`, because the journal is the owner's own record.

### Absence claims from LookupEvents
A plan that uses `cloudtrail lookup-events` to show that something did not happen must repeat it after a settling delay and again after the window (`aws.md` § `API gotchas`). One early lookup is not evidence of absence: label the claim `[owner]` and do not give CLEAN on it.

### Free-modify lines
Every free-modify `before` (`op: modify`, `spend` 0, no booking window): the cited decisions row has scope `iam`, `modify` or `delete`; its verbatim question names the exact IDs, the change, and "no cost"; the CloudTrail event the `after` cites is that change and no other; and the row served one free modify. The tool checks the IDs appear in the question, not the cost. Otherwise label the claim `[owner]`.

### Explain lines
Every `explain` line: run `session_match.py` with no `--report` (it prints the report) on the capture seals the report names and compare the SHA-256 of that output with the line's `report_sha256`. Check that the line's `event_ids` equal the rerun report's `matched` events, that its `decision_row` is the report's booking row and was recorded before the booking's `starts_utc` and before the window's first `before`, that the report seal under `seals_dir/session-reports/` was created after the window end and lists the report's digest, and that each input digest in the report matches a file of an observer seal. A matched event may be a write the journal rules require a `before` and `after` for (the run's own journalled writes are listed in `expected`): check that each such write also has its own `before` and an `after` or `resolve` line citing its event ID or request ID (`formats.md` § `Rules the tools enforce`); `--rebuild` never clears it. Read each cleared write's `basis` against the booking: `session` needs a role in the booking's `session_callers`, `host` needs a name in its `expected_writes`. A cleared session write's span is `[owner]`, because the session ledger is the owner's own record, and its caller is CloudTrail-attested: the event's own `sessionIssuer` names a role the booking listed. A cleared host write rests on CloudTrail's own `inScopeOf` and shows where the credentials were issued, not where they were used. To rerun a format-2 report by hand, run `session_match.py` on the sealed ledger copy in the report's seal, not the owner's live ledger. Check a format-1 report with a pre-1.5.0 copy of `session_match.py`; without one, label the reads it lists `[owner]`. The tools read management events in the profile region only, so the verdict names other regions and data events (for example S3 object reads) as not verified.

### Redaction
`redaction_scan.py --profile P` on every shared file, with the tracked profile. A seal that carries `kept_session_prefix` must name the tracked profile's prefix, and its `profile_sha256` must match a tracked revision of that profile.

### Observer seal after the change
An observer seal taken after the change exists. Each citation contains the claim it supports.

### Epoch and binding attestation
Every `epoch` line and every role-binding row is `[owner]`-attested: label each `[owner]`-attested, and never treat it as enough for CLEAN alone. Check the printed `owner_attested.epoch_lines`, `bindings` and `role_binding_rows`; each epoch cites an owner binding granting that epoch. For a subagent label (`<owner>#<role>-<n>`), open the journal line the last `owner_attested.epoch_lines` entry names, read its `decision_row`, and confirm it is the highest owner key in `bindings` from `decisions_check.py` and that the label's prefix equals that row's `binding` (read that text from the decisions record row itself: `decisions_check.py` prints no binding text, and its keys are JSON strings, so compare row numbers as numbers) (`formats.md` § `Role-binding rows`); matching epoch values alone is not enough, and a label naming an owner a later owner row replaced fails.

### Residual cost after teardown
Residual cost after a teardown: root volumes by exact ID (expect NotFound), DB snapshots and automated backups, and log-group storage that was kept. Tags alone miss untagged orphans.

### Capture pins
Pin both `capture_plan_sha256` and `expectations_sha256` from each observer seal. Missing pins prevent CLEAN for the capture. If a field lies outside the observer's allowlist (for example DB snapshots, an image's own state, SSM document content) and the `[me]` evidence is complete, state "CLEAN with an observer limit: <field>" instead of blocking.

### Chain continuity
In a lane profile, chain continuity: each journal's line-1 `archive_sha256` equals the sha256 of the newest earlier sealed chain of this environment and lane, and no unsealed earlier chain exists (`formats.md` § `Lanes`). The start guards check only the profile paths and `seals_dir`, so an owner-hidden chain is a finding you must look for; label what you could not see `[owner]`. When the profile sets `records_bucket`, pull the bucket with `records_pull.py` and compare its sealed journals with the chain you were given: a bucket seal the owner did not present is a finding. `capture_verify` derives `request_ids_missing` from the exit code and the request IDs; a non-zero count means those calls cannot be joined to CloudTrail, so list them as not joined.

### Inventory
Inventory: rerun `inventory_diff.py` on each sealed sweep of the window (`--sweep`, `--journal`, `--environment`, `--lane`, one `--other-journal` per other lane, `--never-touch` per profile value) and compare its bytes with the sealed `inventory.json`. Every `ghost`, `derived`, `deleted-but-present` and `unexplained` ID is a finding unless a later row in the journal explains it. Label a sweep `[obs]`, the diff `[me]`; a `not-covered` ID needs another `[obs]` call. Read `families` in `inventory.json` and state which families the sweep did not list; each sweep seal named in `sweep_seal_sha256` must be present and `[obs]`.

Check delete provenance: only successful creates closed by `after` with `result: ok`, and explicit `adopt` lines, grant it. The profile requires `cap`, `currency` and `observer_identity`; a local profile with a missing or different `environment` contributes no values.

## Booking caps
For each window report (including the cost of deletes, which no cap stops): the journal spend against the latest booking row's cap, every cap change for that window, any `cap_below_estimate`, the `unpriced` items, and the price age (`price_as_of`) at booking time. The row is written by the owner; compare it with the owner transcript as for any gate row. `ends_utc` is not yet in preflight's deadline list: read it from the row. The offline `journal_verify` cannot check the profile ceiling or the caps; compare each booking `cap` with the profile `cap` yourself.

## Verdict-gated holds
Place a hold that must wait for your verdict with `hold_append.py --needs-verdict`. The journal then refuses its `release` unless the line cites `verdict_sha256` (the sealed verdict) or an `after_utc` already passed. Seal the verdict in `seals_dir/verdicts/<scope>-<n>` (or `<scope>`) after the hold. The release tool checks that `verdict_sha256` is the `seal_sha256` of a valid seal there, created after the hold, and that `after_utc` equals a profile `deadline`. A seal records no author, so the owner could seal any file as a verdict: treat the release as `[owner]`-attested and read the verdict file against the PR or the message you sent before you accept the release.

## Deliver a verdict
A reviewer subagent ends when it returns its verdict, so it posts the verdict itself on the pull request with the full head SHA; with no pull request its final message is the verdict, the owner seals that text verbatim, and the user, whose direct go lifts any verdict-gated hold, reads the same text in the owner's session. The sealed file is then `[owner]`-grade: no reviewer is left to compare it. Post it on the pull request with the full head SHA, or send it through the host's messaging to the session that holds the owner role binding, named by role. Seal it and pass the file's SHA-256 as `verdict_sha256`. Observer replies come back through the owner or the user, never by an observer writing to the journal.

## Who sends the reviewer and which format governs
The owner session spawns or messages the reviewer. The reviewer gives no verdict until the user has bound its session in a decisions row (`scope: role-binding`, `role: reviewer`, `binding` = the session's name or ID as the host shows it, or for a fresh subagent the owner starts `<owner binding>#reviewer-<n>` per `formats.md`; the row is written after the session exists and before it acts; for a subagent label, once the owner has chosen n and before the subagent starts). The reviewer's verdict uses this skill's format (`verdict.md`: CLEAN, FINDINGS or CANNOT-REVIEW). It wins over the generic adversarial-reviewer sentinel (`Clean — ready to commit.`); a generic agent's sentinel is context, never the environment verdict.

## Take over the reviewer role
Read the last handoff, the open verdict-gated items and the deadline list. Verify the seals the old reviewer relied on. This is read-only preparation. Announce yourself to peers by role name and say you are waiting for the binding. The owner session asks the user and records the `role: reviewer` row; you do not ask or record it. Give no verdict until that row names your session, and confirm the row against the owner's transcript before you act.

## Tools (`scripts/`, stdlib Python)
see SKILL.md.

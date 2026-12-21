# Owner mode

Bound role: the one session that holds write credentials and the current epoch token. Run scripts as `python3 -I -B scripts/<name>.py`.

## Load context
1. `AGENTS.md`, then the `AGENT_RULES.md` row for shared-environment work. It names the profile.
2. `preflight.py --profile P`. It names missing profile fields (a `<local>` placeholder counts as missing), a missing local profile, holds, in-doubt entries and passed deadlines. In a lane profile it also prints `isolation`; with `isolation: abac` pass `--principal-tags F`, sealed `iam list-role-tags` output for the role you named, and it refuses unless the tags `environment` and `lane` equal this lane's (the file shows what the role carries, not that your session holds it). If it fails, stop and say what is missing.
3. Read `references/formats.md` and `references/aws.md`.

## Start a journal (once per environment)
`journal_start.py --journal NEW --environment E [--archive OLD [--archive-decisions OLD_DECISIONS]]` for a non-lane environment, or `journal_start.py --profile P [--archive OLD [--archive-decisions OLD_DECISIONS]]` in a lane profile (the environment, lane and journal path come from the profile, `--lane` alone is a usage error, and the new journal starts at the profile's `journal_path`, so seal the old journal and the old decisions record under `seals_dir` and give `OLD` and `OLD_DECISIONS` as those sealed copies' paths (a sealed copy is what a later start without `--archive` can see; the profile paths must be free). The guards do not stop deliberate acts: deleting both records unsealed, moving the current chain away unsealed, passing a truncated copy as `--archive`, or passing an older own-lane archive while the current chain is moved away unsealed; `formats.md` § `Lanes` lists them and `review.md` § `Chain continuity` is the check; without `--archive` it refuses when an earlier chain exists) verifies an old journal in archive mode, records its hash on line 1 and never edits it. It reports `legacy_intents`: the new chain cannot close a legacy intent and no tool blocks a `before` on one. Before the first `before`, check each open legacy intent against the real resources, record the outcome and the user's answer with `decisions_append.py` (scope `legacy`), and keep a `hold` until that is done. In a profile with `records_bucket`, pass `--records-check` to `journal_start.py`, and pull the shared-lane journal with `records_pull.py --lane shared` shortly before each `preflight.py` and give the folder as `--shared-pull` (`aws.md` § `Records bucket`). If the profile sets `inventory_max_age_hours`, ask the observer for a sweep, run `inventory_diff.py` on it for planning (its result is `[owner]`), and seal `inventory.json` into `seals_dir` before the first `before` and again after each teardown and at booking close; `journal_append.py` refuses a `before` while the newest inventory seal is too old (`aws.md` § `Sweep families`). Record the user's answers with `decisions_append.py`.

## Take over the owner role
1. `takeover.py report --journal J`: head, epoch, in-doubt entries, holds, spend. Verify the journal, the decisions record and the latest seals (`journal_verify`, `decisions_check`, `seal_verify --live`).
2. Ask the user to confirm the role binding by role name. Record the answer with `decisions_append.py --scope role-binding --role owner --binding HOST_SESSION --epoch N`, naming the session as the host shows it and the epoch being granted. A role-binding row needs no token, so it cannot prove the user said it; it is `[owner]`-attested.
3. `takeover.py claim --token-out PATH --decision-row N`. Keep `PATH` private and **outside** the journal folder; never print or share the token. The journal records only its hash. In-doubt entries are listed on the epoch line.
4. Resolve each in-doubt entry at the new epoch: read provider state, then `journal_append.py --kind resolve`. Ask the user if the state is unclear.
5. Tell peers by role name. Write a handoff note before you stop.
Fencing stops a stale session that retries with a new number; it is cooperative among sessions of one account, not a defence against a hostile local process.

## Run one gated action
1. Estimate the booking. A costed teardown of resources from before the journal still needs a booked window: book a `teardown-<date>` window for it, never record the cost as spend 0. The teardown booking and the delete go may be one question and one decisions row (`scope: booking`, window `teardown-<date>`): show the estimate and the exact IDs to delete, and cite that row as the delete's `decision_row`. Build `estimate_items` from the plan (resource type, count, hours, unit price; read prices from the provider pricing API, the repo price table or the user, and never from memory: an unknown price goes in `unpriced`). Check the estimate against the profile ceiling `cap`. For a live run, rehearse it end to end without spend and compare the rehearsal to the plan before you ask for the go.
2. Ask the user through the question tool in this session: exact action, exact IDs, the estimate with its breakdown, what is unpriced, "the plan would stop at about <cap>", deadline, who reviews. The user approves or adjusts the cap. Record the answer with `decisions_append.py --scope booking --booking-file F`; the cap is the number the user settled on.
3. `decisions_append.py` records question, options and answer verbatim. Seal the record: `seal_write.py --profile P --subject`.
4. `journal_append.py --kind before --op ... --decision-row N --ids ... --spend X [--window W] --client-token T --token-file PATH`.
5. Act, in the background with a time guard. One try; no silent retry.
6. `journal_append.py --kind after --ref SEQ --result ... --event-ids ...` (and `--request-ids`).
7. Redact (`redact.py --profile P --listed-values-file F`), re-scan (`redaction_scan.py --profile P`), then `seal_write.py --profile P`.
8. Ask the observer role for a read-back. An observer subagent needs its own row too: ask the user (question tool, this session) to bind it in a `role-binding` row with `role: observer` and `binding` `<your binding>#observer-<n>` before it acts, and give the observer that row number for `capture.py run --binding-row` (the tool refuses a lane capture without a row that is an observer binding). Tell the reviewer by role name, and ask the user (question tool, this session) to bind the reviewer in a `role-binding` row with `role: reviewer` (for a fresh subagent you start, `binding` is `<your binding>#reviewer-<n>`, see `formats.md`; give the subagent that row number and label in its brief, and never write its verdict or edit what it reviews); the reviewer gives no verdict before that row exists (`references/review.md` § `Who sends the reviewer and which format governs`).

## Holds
Any session that has this lane's journal locally may write a `hold` into it (it can only stop work). Until the account-wide `shared`-lane hold exists, a hold stops only the lane whose journal it is written into: another lane cannot stop you directly. The owner honours it before the next action. Lifting it needs the user's direct go and a `release` line.

## Delete provenance
Delete only IDs from a `before` with `op: create` closed by an `after` with `result: ok`, or from an `adopt` line. Notes, unclosed creates and resolutions grant no delete provenance. For resources that existed before the journal, use `journal_append.py --kind adopt --ids IDS --decision-row N --note REASON --token-file PATH`. Adoption needs the current epoch token and no active hold; in-doubt entries do not block it. The profile supplies `cap`, `currency` and `observer_identity`; a local profile must carry the tracked `environment` or all its values are ignored.

## Tools (`scripts/`, stdlib Python; each prints `--help`; exit 1 = finding or refusal, stop and read it)
`preflight`, `journal_start`, `takeover`, `journal_append`, `journal_verify`, `decisions_append`, `decisions_check`, `seal_write`, `seal_verify`, `redact`, `redaction_scan`.

## Never
Act on a relay. Widen a go. Delete by tag. Pass the operator IP or a token on the command line. Print keys, tokens or the scanned string. Rewrite a seal.

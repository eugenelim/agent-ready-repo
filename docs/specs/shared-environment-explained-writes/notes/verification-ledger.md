# Verification ledger: shared-environment-explained-writes

## Spec-stage review

Review round 1 (subject: uncommitted draft on 0d36ba17e): 27 supported (shaping 7, security 6, adversarial 14; overlaps counted per reviewer). All accepted, all draft-origin. Dispositions, folded into the rewritten spec and plan:

- Rebuild skipped the append-time explain conditions (shaping 1, security 2, adversarial 2): shared `check_explain` helper; AC10.
- Session basis rested on the owner's ledger (security 1, adversarial 6): `session_callers` and the StartSession issuer check; AC3, AC4; `[owner]` label for the span in AC17.
- Host basis could clear journal-required writes or any named verb (adversarial 1, security 3, shaping 2): fixed agent-write set plus `eventSource`; AC5, AC6; AC16 states the journal rule holds.
- `explain_writes` fields and home (security 4, shaping 4): AC8, AC16.
- Version rule not checkable (shaping 5, adversarial 3): format rises on any byte change; non-2 formats do not clear; AC13, AC16.
- `inScopeOf` uncited (shaping 6): recorded as an Assumption (AWS does not document it; fails closed).
- Empty lists (shaping 7): non-empty; AC4, AC5.
- Region and account (security 5): AC6.
- Repeated base names (security 6, adversarial 14): AC11.
- Output keys without `--rebuild` (adversarial 4): AC13; `test_review_scale.py` pin in T2.
- Data-channel names in `expected` (adversarial 5): AC16 documents no effect from 1.5.0.
- Review window vs report window (adversarial 7): `--report-capture`; AC11, AC17.
- Format-1 seal under `--rebuild` (adversarial 8): every line checked whatever its format; AC10.
- Outcome over-promise (adversarial 9): Outcome says in-scope.
- T1 status change, manual rerun ledger, test subclassing, T2 test placement (adversarial 10–13): plan T1, AC17, T2 mixin, withheld case kept in T1 only.

Evidence: masked event shapes from one sealed capture (kept in ignored `.context/reviews/explained-writes/event-shapes.md`; no values copied into the repository).

Round 1 addendum: shaping 3 (verdict grade of a ledger-cleared write) is closed by the `[owner]` span label in the reviewer procedure (now AC19).

Review round 2 (subject: rewritten draft on 0d36ba17e): 22 supported (shaping 6, security 5, adversarial 11). All accepted; origin prior-round-repair for `--report-capture` (security 1, adversarial 3, 9), the shared helper's paths and open-`before` gap (security 4, adversarial 1, 2) and the session caller inheritance (security 2, adversarial 4); draft-origin for the rest. Dispositions:

- Forged report captures (security 1): `--report-capture` dropped; rebuild reads only `--capture` folders and only reports whose window lies inside the review window; swept name must equal the report entry; AC10, AC11, AC13.
- Session events cleared through the suffix whoever called them (security 2, adversarial 4): each StartSession, ResumeSession and TerminateSession checks its own issuer; CreateDataChannel's issued-to instance equals the StartSession target; AC3–AC5.
- Issuer type (security 3): `type` `Role`; AC3. Account check binds nothing (security 5): dropped from AC8.
- Paths (security 4, adversarial 2): helper takes resolved paths; AC12 and a relative-path test.
- Open `before` not rechecked (adversarial 1): judged at the line's position; AC12.
- Repeated folder across options, `--report-capture` limits (adversarial 3, 9; shaping 5): gone with the option.
- Stale shipped sentences (adversarial 5; shaping 3 of round 2): AC18 and a content pin that fails while any remains.
- Format-1 reports under 1.5.0 (adversarial 6; shaping 1): AC19.
- Re-chained forged fixtures and the digest-only case (adversarial 7): T2.
- Duplicate clearing lines (adversarial 8): AC10, first line in journal order.
- T1 vs AC16 (adversarial 10): T1 no longer moves `ExplainTests`; the 26-character test's exit moves to 0.
- Capture-mode byte pin (adversarial 11; shaping 4): T2, recorded before the change.
- Never-do wording (shaping 2): reworded with the readable booking fields.
- Evals and `aws.md` without criteria (shaping 3): AC18, AC20, Durable Outputs.
- Ledger gap (shaping 6): addendum above.

Review round 3 (subject: second rewrite on 0d36ba17e, delta review): 14 supported (shaping 5, security 4, adversarial 5). All accepted. Dispositions:

- Session into an unbooked instance (security 1, prior-round-repair): StartSession `target` must be a `resources` entry; AC3; MatchTests case.
- Instance-credential caller (security 2, draft-origin): no `inScopeOf.credentialsIssuedTo` on a caller-checked event; withheld `inScopeOf` refuses; AC3, AC9.
- CreateDataChannel ARN rules (security 3, prior-round-repair): AC4 uses AC8's rules; one parse function.
- Seals path resolution (security 4, prior-round-repair): both callers pass `parse_profile`'s `seals_dir`.
- Open-`before` breaks `ExplainTests.check_direct` (adversarial 1, prior-round-repair): helper takes `open_before`; append passes its own, rebuild computes from the prefix.
- Stale sentences unpinned (adversarial 2; shaping 3): AC18 points to one rule; T3 pin lists eight stale phrases and checks a pointer per section.
- Report window vs booking window (adversarial 3; shaping 1): owner makes the report window the booking window with captures inside it; reviewer runs per report window; AC19.
- Re-chain helper reach (adversarial 4): inserts and renumbers `seq`; cases build their own decisions rows.
- Capture byte pin clock (adversarial 5): pin excludes `capture_seals`.
- Never-do field list (shaping 2): limits only fields that can make a write cleared.
- Missing T2 guard cases (shaping 4): added.
- `aws.md` section name (shaping 5): fixed.

Trend: 27, 22, 14 — not stalled.

Review round 4 (subject: round-3 edits, delta review): 8 supported (shaping 2, security 1, adversarial 5). All accepted. Dispositions:

- Instance-credential exclusion fails open on an empty `inScopeOf` (security 1, prior-round-repair): any `inScopeOf` key or `ec2RoleDelivery` excludes; AC3; T1 cases with mutation proofs.
- AC18 pass condition in the plan; pointer target not a heading (shaping 2, adversarial 2): AC18 lists the phrases itself and drops the per-section pointer; scope adds `scripts/`.
- Stale code comments (adversarial 5): in AC18's phrase list; T2 removes them.
- § Withheld fields stale (adversarial 1): AC17.
- Untested clauses (shaping 1, adversarial 3, 4): T1 Resume/Terminate under an uncalled StartSession and withheld CreateDataChannel `inScopeOf`; T2 refusals on a format-1 line and an out-of-window line.

Trend: 27, 22, 14, 8.

Review round 5 (subject: round-4 edits, delta review): 3 supported (security 0 — Clean; shaping 2; adversarial 1). All accepted:

- AC17 and AC9 named different event sets for the withheld-`inScopeOf` refusal (shaping 1): AC17 and the plan now name AC9's set.
- Durable Outputs closeout outlived its check (shaping 2): closes on one rule in `formats.md` and no AC18 phrase remaining.
- `envappend.py` docstring escaped the pin (adversarial 1): the phrase is now "rests on the reviewer's rerun", which matches it (the T3 pin collapses whitespace and comment markers before matching).

Trend: 27, 22, 14, 8, 3.

Review round 6 (subject: round-5 edits, delta review): 0 supported. Security Clean (round 5), adversarial `Clean — ready to commit.`, shaping Clean.

Deletion pass over review-added items: every addition (`session_callers`, the fixed agent-write set, the booked-target rule, the instance-credential exclusion, the open-`before` recheck, the per-report rebuild window) traces to a security or correctness finding and narrows clearing; none contradicts a non-goal. They are scope narrowings for the owner to see at approval.

## Implementation

- T1 (2026-12-26): `session_match.py` format 2 and the two bases; `envlib` booking lists. Shared-environment suite 686 passed, 273 subtests, 216 s; `make lint-ruff lint-mypy` exit 0. Mutation proofs red: caller check, booked target, instance-credential exclusion, CreateDataChannel issued-to, host `resources` membership.
- T2 (2026-12-26): `envlib.check_explain`, `--rebuild` and clearing. Capture-mode byte pin added and green on unchanged code first. Suite 715 passed, 273 subtests, 153 s; lint exit 0; `ExplainTests` unchanged. Mutation runs: 23 of 25 guards red through their own tests. Two guards (ledger missing from the seal; a report-named capture not passed) are shadowed by later refusals (digest mismatch; except path), so their tests pin the refusal without isolating the guard. Three guards (booking row without `expected_events`, seal made before the window end, seal outside `session-reports/`) cannot be reached through the CLI and are tested on `check_explain` directly, red under mutation.
- T3 (2026-12-26): docs, eval query, 1.5.0 and roster pin. `DocsTests` pins for AC17–AC19 and the AC18 phrase sweep green; changelog validate exit 0; self-host `--write --force` exit 0 with no projection change.
- Controller review of the T1 and T2 diffs: matches § Design (LLD). `--rebuild` also refuses with no decisions path or no observer identity in the profile (fail-closed addition).

## Implementation review

Review round 1 (subject: uncommitted T1–T3 on 0d36ba17e): 16 supported (quality 8, adversarial 4, security 1 Nit; overlaps counted per reviewer), 2 declined:

- Accepted, fixed in one pass: report-window start bound untested (quality 1); forged refusal tests without a passing control (quality 2); in-process sweep for test cost (quality 4); one shared SHA256SUMS lookup (quality 5); named basis fields keyed on event ID (quality 6); keyword-only `rebuild_cleared` (quality 7); hard-coded fixture path (quality 8); wrong `review.md` sentence (adversarial 1); per-report `--rebuild` captures, window and settlement stated once in `formats.md` (adversarial 2); two shadowed guards removed, refusal kept through the except path, so Testing Strategy holds (adversarial 3); T3 evidence and closeout (adversarial 4) at closeout.
- Declined, outside the frontier: a refusal names no failing line (quality 3) — the skill's refusals are uniformly `invalid input`; naming the line changes that convention beyond this spec. Quadratic `--rebuild` cost from repeated `explain` lines (security Nit) — it clears nothing extra, a killed run fails closed, and only the owner's own review slows.

Review round 2 (subject: the round-1 fix pass, uncommitted): security clean; adversarial clean; quality one Nit (report-building loop read `Fact` fields by position), fixed by naming the fields, report bytes unchanged. No new defect from the repairs. Added in the fix pass: start-bound window test, red under mutation with the `start` comparison removed.

## Final gates (2026-12-26, after the round-2 Nit)

- `packs/platform-engineering/tests/skills/shared-environment/` plus the two roster suites: 729 passed, 625 subtests, 123 s.
- Whole `packs/platform-engineering/tests/` (before the Nit, a field rename): 7001 passed, 625 subtests, 452 s.
- `make lint-ruff lint-mypy` exit 0; `python3 tools/changelog.py validate` exit 0.
- `make precheck PRECHECK_ARGS="--with-tests --base origin/main"` exit 0, including bandit on the changed scripts and the pack tests (6992 passed, 609 subtests, 275 s).

AC1–AC9 rest on T1's `MatchTests` and `BookingTests`; AC10–AC15 on `ExplainedWriteTests` and `CaptureCoverageTests`; AC16 on `ExplainTests` unchanged; AC17–AC20 on `DocsTests`; AC21 on the gates above.

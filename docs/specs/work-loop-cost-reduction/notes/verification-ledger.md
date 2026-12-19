# Verification ledger — work-loop-cost-reduction

## Baseline

- 2026-12-18, commit `c641b413f`: static word counts — skill body 11,968; `session-loop.md` 1,036; session route 13,004; supervised route 25,568; adversarial + quality + security reviewers 13,387. Command: `python3 -I .context/loop-cost-measure/static.py . before@c641b413f`.
- 2026-12-18: in 4 of 9 saved Claude adjudicator runs of the frozen set (3 Sonnet 5.5, 1 Opus 5.5), the indeterminate stop signal appeared with zero indeterminate audit records, each directly after the last sustained finding. The set's snapshots map to commits by exact work-loop and agents subtree hash (`notes/adjudication-eval/README.md`).

## Shaping review

### Round 1 — shaping-reviewer, spec mode, Draft at base `c641b413f`

Result: 14 Concerns, 3 Nits. Every finding is draft-origin. Dispositions:

- 1 stall unreachable under cap 2 — repair-the-artifact: AC-0021 orders the cap before the stall and declares the stall binding only on protected and extended units; What Changes corrected.
- 2 stall count and window — repair-the-artifact: count defined above the stall criteria; AC-0019 adds the reset.
- 3 batch refusal set — repair-the-artifact: AC-0013.
- 4 `review-report.v1` compatibility — repair-the-artifact: AC-0014 covers all three schemas over a closed fixture set.
- 5 session-route file set — repair-the-artifact: AC-0002 names exactly two files; baseline at the same boundary; plan statement corrected.
- 6 source or rendered count — repair-the-artifact: counting rule stated above the criteria.
- 7 read-only role set — repair-the-artifact: AC-0010 says reviewer roles; AC-0011 adds the single-role case; enforcement recorded in plan design.
- 8 compaction levers — repair-the-artifact: AC-0029.
- 9 adjudication read rule content — repair-the-artifact: AC-0030 states once per unit, before the first dispatch.
- 10 stall rule in two homes — repair-the-artifact: AC-0027 gives `session-loop.md` the single home; light mode cites it.
- 11 measurement fallback and frozen sets — repair-the-artifact: AC-0034 admits the named fallback; frozen adjudication set preserved in `notes/adjudication-eval/`; task frozen in `notes/measurement-task.md` by T0; AC-0033 drops the vacuous clause and the gap is an assumption.
- 12 Agent Rule against durable outputs — repair-the-artifact: rule reworded to owning sources.
- 13 scope size — accept-as-proportionate: the owner asked for one separate spec; recorded as a defaulted assumption.
- 14 fresh scoped reviewers — repair-the-artifact: AC-0015.
- 15 joined predicates — repair-the-artifact: AC-0003/0004, AC-0008/0009, AC-0012/0013, AC-0020/0021, AC-0024–0026 split.
- 16 exit status — repair-the-artifact: AC-0005.
- 17 uncovered What Changes lines — repair-the-artifact: AC-0023, AC-0031.

### Round 2 — shaping-reviewer, spec mode, delta of round-1 repairs

Result: all 17 round-1 findings closed; 4 Concerns, 5 Nits new. Concern 1 is prior-round-repair origin (the AC-0019 reset); the rest are draft-origin residue. Dispositions:

- 1 stall unreachable on extended units — repair-the-artifact: AC-0019 resets only on a `review-stall` answer.
- 2 ledger counts nothing writes — repair-the-artifact: AC-0036.
- 3 stop-signal removal passes AC-0033 — repair-the-artifact: AC-0037.
- 4 orphaned procedure passes AC-0003 — repair-the-artifact: AC-0003 requires at least one link.
- 5 stored claim in AC-0021 — drop-the-claim.
- 6 round definition on protected units — repair-the-artifact: rounds are recorded round anchors.
- 7 AC-0014 joined predicates — repair-the-artifact: AC-0035 split out.
- 8, 9 working-material slips — repair-the-artifact.

### Round 3 — shaping-reviewer, spec mode, delta of round-2 repairs

Result: 8 of 9 round-2 findings closed; 1 Concern, 1 Nit. Finding trend by round: 17, 9, 2. Dispositions:

- 1 stall still masked by the cap on extended units (prior-round-repair origin) — repair-the-artifact: AC-0021 now opens `review-stall` when both decisions would fire; plan design and T9 aligned; What Changes corrected.
- 2 session-route round boundary — repair-the-artifact: the round definition is route-neutral.
## Round 4: Clean (shaping-reviewer). Trend 17, 9, 2, 0.

## Pre-execution review

### Round 1 — adversarial-reviewer (spec mode) and security-reviewer (spec-stage secure-design), whole target

Adversarial: 5 Blockers, 7 Concerns, 2 Nits. Security: 2 Blockers, 2 Concerns, with a `## Not checked` footer. All findings are draft-origin and were checked against the cited code (review-subject `additionalProperties: false`; `transaction_id=f"tx:{step}"`; adjudicator malformed-report stop at `finding-adjudicator.md:105-108`; `code-review-rounds` reachable only with `retained_caps=True`). Dispositions:

- ADV-1 `reviewed_result` in the closed review subject; SEC-4 controller-forgeable base — repair-the-generator: the supervisor derives the reviewed result from its own review commits; no schema field (AC-0016, AC-0039); `review-report.v1` leaves the contract.
- ADV-2 batch step and transaction identity — repair-the-artifact: per-role commits with standalone step and transaction ids; AC-0012 restated per role.
- ADV-3, SEC-1 delta on fail-closed `full` tiers and unknown protection — repair-the-artifact: delta only on size or new-path `full`; unknown protection counts as protected (AC-0016, AC-0017); Ask-first extended.
- ADV-4 stall admission lives in `_supervisor_review.py` — repair-the-artifact: T9 Touches extended.
- ADV-5 inbound citations and pins outside T2 — repair-the-artifact: AC-0038; T2 Touches and gates extended.
- ADV-6 light mode needs the spine — repair-the-artifact: the loop procedure is routed for supervised and light-mode runs (AC-0003).
- ADV-7 stall `extend-review` and the cap counter — repair-the-artifact: AC-0040.
- ADV-8 round and finding identity — repair-the-artifact: rounds reuse the supervisor's round count; a round's count is supported findings in its reports, so no first-raised identity is needed.
- ADV-9 unreachable budget limit — cut-the-item: AC-0022 removes the duplicate limit.
- ADV-10 spec-directory writes in a supervised run — route-to-owner: this spec runs on the session route; the gate declaration is removed and gates of record are listed in Agent Rules.
- ADV-11 no fixture set — repair-the-artifact: AC-0014 names the roster schema suites.
- ADV-12 random execution id — repair-the-artifact: AC-0007 compares steps, paths and the printed execution id.
- ADV-13 missing verification modes — repair-the-artifact: every task declares one.
- ADV-14 result body shape — repair-the-artifact: top-level properties and `_RESULT_FACTS`.
- SEC-2 malformed-report stop — repair-the-artifact: AC-0037 keeps both stop conditions; AC-0042 adds a malformed-report graded case.
- SEC-3 stall loses cap restrictions — repair-the-artifact: AC-0020 (same answers, roles and refusals, including budget exhaustion) and AC-0041 (supervisor-derived references, not-eligible fallback).

### Round 2 — adversarial (12 of 14 closed; 4 Concerns, 1 Nit), security (4 of 4 closed; 1 Nit), shaping round 5 (3 Concerns, 3 Nits)

Finding trend so far: adversarial 14 → 5; security 4 → 1; shaping 17, 9, 2, 0, then 6 after the contract change. Dispositions (all repair-the-artifact unless noted):

- ADV-15 partial batch on write-time refusal or crash — writer checks run for every role before the first commit (AC-0013); crash recovery issues only unrecorded roles (AC-0044).
- ADV-16, SHP-2 moved-section citations incomplete; joined predicate — AC-0038 derives the set from removed headings and anchors; AC-0043 splits out pins, moved never deleted; T2 Touches add `review-verdict-record.md`, `work-item-capture.md`.
- ADV-17, SEC-N1 `full` reasons indistinguishable; missing fail-closed cases — classifier records the failed predicate; delta only on line ceiling or new paths; no open findings, no anchor facts and oversize doubt fail closed (AC-0016, AC-0017).
- ADV-18 removal against Always-do — Always-do limited to reachable refusals with this one named exception.
- ADV-19 reviewed result derivation — design states the per-mode derivation as implementation-discovered with a fail-closed kill condition.
- SHP-1 rebase against the ancestor rule — `rebase` keeps its baseline base (AC-0045); AC-0016 requires an ancestor.
- SHP-3 supervisor does not emit results — AC-0035 reworded.
- SHP-4 stored claim; no positive case — clause dropped; AC-0047 keeps the other refusals.
- SHP-5 joined predicate — AC-0046 split out.
- SHP-6 empty review metrics on the fallback task — AC-0034 requires the note to state whether full-depth review ran.
- Security round 3: Clean, with a Not checked footer. Footer item 1 (a wrong-but-ancestor derived commit) answered in the plan: the derived commit must equal the issue-time result commit, tested in T8.
- Adversarial round 3: findings 15–19 closed; ADV-20 (batch seq undefined; id reuse inherits a stale attempt) — repair-the-artifact: id carries the subject's recorded review-commit count and a role-set digest; T7 tests reissue and idempotence.
- Shaping round 6: round-5 findings closed; SHP-7 AC-0017 against AC-0045 on rebase — AC-0017 scoped to minor-fix and full, AC-0045 pins rebase requests; SHP-8 AC-0043 against rewritten text — pins assert the new text; SHP-9 hand-copied refusal list — derived; SHP-10 ceiling vs oversize — named; SHP-11 T8 against kill condition — reconciled.
- Adversarial round 4: ADV-20 closed; ADV-21 second batch role derives the first role's commit — repair-the-artifact: the reviewed result is the issue-time result commit from the issuance record; T8 tests the second batch role.
- Shaping round 7: round-6 findings closed; SHP-12 AC-0045 against AC-0010 — compared per role; SHP-13 missing trace — added.
- Adversarial round 5: Clean (reviewed the issue-time derivation; the later AC-0045 per-role wording is a shape-only repair covered by shaping round 8).
- Shaping round 8: Clean. All three pre-approval reviews clean.

## Implementation: T1 adjudicator stop signal

Graded re-run on 2026-12-18 of the frozen set in `notes/adjudication-eval/`: 8 runs (4 Opus, 4 Sonnet), each over reports A, B and C, with the source `finding-adjudicator.md` as the contract.

- **AC-0033 — met.** Across the 16 well-formed outputs (A and B), the stop signal appears 4 times, and each time with exactly one `indeterminate` audit record. No output carries the signal with zero records. The mined baseline had 4 stray signals in 9 Claude runs.
- **AC-0042 — met.** All 8 report-C outputs carry the stop signal, no clean sentence and no sustained or refuted verdict.
- **Verdict accuracy (context, not an AC).** 68 of 72 verdicts match the answer key. Three are honest indeterminates where the key says sustained (opus-3 A4 and B2, opus-4 B2), each with its record and signal. One sustains A5, which the key refutes (sonnet-1).
- **AC-0037 — met.** `test_adjudicator_stop_signal_keeps_both_conditions` pins the instruction.

## Implementation: T4 budget round limit

- **AC-0022, AC-0047 — met.** `test_budget_raises_no_code_review_round_limit` and `test_budget_keeps_every_other_refusal_kind` in `test_review_carry.py` were red before the change (7 failures) and pass after it. The unused `unit`, `protected` and `has_open_findings` parameters went with the removed branch; the persisted `code_review_rounds` counter stays.
- **AC-0023 — met.** `test_supervisor_names_the_route_each_cap_bounds` pins the cap-route paragraph in `references/supervisor.md`. `references/pre-execute-review.md` no longer lists the round limit as a retained budget guard.

## Implementation: T2 skill split and T3 session guidance

- **Word bars (AC-0001, AC-0002).** Skill body 3,469 words (baseline 11,968); session route 4,682 (baseline 13,004), counted after the frontmatter by `test_skill_body_and_session_route_fit_their_word_bars`.
- **Moved text.** Step 0 to REVIEW, FIX and Termination are in `references/loop-procedure.md` (5,892 words); DECIDE with the ladder and the verdict record in `references/decide.md` (1,613); the finish checklist in `references/finish-checklist.md` (1,210). The move was scripted: section bodies are byte-identical apart from relative-link rewrites.
- **Links and citations (AC-0038).** A link-and-anchor check over `packs/core/.apm` finds 0 broken targets, as at the baseline commit. `test_no_citation_points_at_a_moved_skill_section` reds when a citation is reverted (checked by mutating `quality-engineer.md` and `pre-flight-failures.md`).
- **Turn guidance (AC-0024 to AC-0028, AC-0036).** Pinned by the three session-loop and light-mode tests in `test_work_loop_cost_source.py`.

## T0 baseline: core at c641b413f

Static, by `static.py` on the baseline tree: skill body 11,968 words; session route 13,004; supervised route 25,568; the three reviewer definitions 13,387.

Controlled runs on 2026-12-18, per `notes/measurement-task.md`: `t2-priority-full`, Claude Code 2.1.345, `claude-opus-5-5`, benchmark home. Run directory `.context/model-bench/runs/wlcr-t0-full` in the harness checkout. Each run also records one 1-turn, 4-second harness call that is not a trial; it is excluded here.

**Trial 1 — passed the hidden tests; full-depth review ran.** 27 min 6 s, $11.55.

- Assistant turns 92; tool calls 318, so 3.46 per turn; 38 turns (41%) made two or more calls.
- Review rounds 14. Dispatches: 8 `adversarial-reviewer`, 7 `finding-adjudicator`, 6 `shaping-reviewer`, 1 `quality-engineer`. Stop-signal hits in tool results: 4.
- Input tokens by role, as uncached / cache write / cache read:

| Role | Uncached | Cache write | Cache read |
| --- | ---: | ---: | ---: |
| main | 184 | 198,705 | 12,823,569 |
| adversarial-reviewer | 94 | 234,546 | 1,464,946 |
| finding-adjudicator | 58 | 144,584 | 455,436 |
| shaping-reviewer | 50 | 139,583 | 382,943 |
| quality-engineer | 6 | 31,789 | 49,792 |

**Trial 2 — failed the hidden tests; full-depth review did not run.** 3 min 54 s, $2.07. The agent dispatched the shaping and pre-execution reviews, then ended its headless turn with "Both pre-execution reviews are running; implementation waits on their results." Nothing was implemented. 23 assistant turns, 40 tool calls, 1 review round.

The supervised route was not run headless, as `notes/measurement-task.md` states.

## Unit A implementation review, round 1

Subject: the working tree against `c641b413f` for tasks T1 to T4. Reports are in `.context/reviews/work-loop-cost-reduction/unitA-r1/` (ignored). Reviewers: `adversarial-reviewer`, `security-reviewer`, `quality-engineer`. `quality-engineer` fired because the split adds newly loaded references, which is structural.

Review round 1 (subject: working tree at T4 complete): 14 supported.

Every finding was accepted without dispute, so none went to adjudication.

| Finding | Severity | Disposition |
| --- | --- | --- |
| adversarial 1: bare "PLAN step 5" citation in the body | Concern | Repaired: names `references/loop-procedure.md`, without a link, as AC-0003 requires. `test_skill_body_cites_moved_steps_by_their_new_file` added. |
| adversarial 2: `finding-adjudication.md` kept the light-mode trend read | Concern | Repaired: points at the review stall rule. |
| adversarial 3: session stall count counted only adjudicated findings | Concern | Repaired: counts every finding accepted as valid, direct or sustained. Pin updated. |
| adversarial 4: "Step 0 through Finish" named one file | Nit | Repaired: links all three references. |
| adversarial 5: plan Design out of date | Nit | Repaired in place. |
| adversarial 6: AC checkboxes inconsistent | Nit | Repaired at round close: every unit A criterion is ticked once its proof is green. |
| security 1: the clean rule also matched a malformed report | Nit, promoted to Concern because the repair changes agent behaviour | Repaired: the clean sentence applies only to a well-formed report. `test_adjudicator_clean_sentence_excludes_a_malformed_report` added. |
| quality 1: 17 roster tests read moved text from `SKILL.md` | Blocker | Repaired: each reads the file now holding the text; count and window assertions measure the same text as at baseline. |
| quality 2: two absence checks scanned only `SKILL.md` | Blocker | Repaired; each goes red when the phrase is planted in its new home. |
| quality 3: citation test scanned markdown only | Concern | Repaired: scans every text file under `packs/core/.apm`. It found and fixed the stale `SKILL.md §0 step 2` comment in `workspace_status_engine.py`. The engine digest pin in `test_workspace_status_progressive_disclosure.py` is re-pinned, as its message directs for a deliberate edit. |
| quality 4: anchored body links escaped the AC-0003 count | Concern | Repaired: every body link counts; an anchored link planted after the routing table reds. |
| quality 5: hand-kept body sets unguarded | Concern | Repaired: `test_procedure_reference_set_matches_the_routing_table` reds when the routing table's procedure set changes. |
| quality 6: `code_review_rounds` described as live | Nit | Repaired: schema text and code comment say it is kept for record compatibility and decides nothing. |
| quality 7: readiness test's no-op `protected` parameter | Nit | Repaired: parameter removed. |

## Unit A implementation review, round 2

Subject: the round-1 repairs, reviewed whole by all three reviewers. Reports are in `.context/reviews/work-loop-cost-reduction/unitA-r2/` (ignored). Security and adversarial reported the same "alone" defect, so it counts once.

Review round 2 (subject: working tree at round-1 repairs): 6 supported.

Every finding was accepted without dispute, so none went to adjudication. The trend is 14 then 6.

| Finding | Severity | Disposition |
| --- | --- | --- |
| security 1: "malformed" defined three ways in the adjudicator | Nit, promoted to Concern because the repair changes agent behaviour | Repaired: the stop rule, the clean rule and the self-check all say "too malformed to establish finding boundaries". `test_adjudicator_defines_malformed_one_way` added. |
| security 2 and adversarial 1: schema and readiness docstring say the round cap "alone" bounds code review | Nit | Repaired: both name every bound: the phase limit (refusal once three rounds leave findings open), the repairs limit and the retained caps for every unit, plus `code_review_round_cap` for unprotected units. |
| adversarial 2: the ledger example said "sustained" while the count is of supported findings | Nit | Repaired: the example reads "2 supported", pinned in the stall test. The round-1 line above is corrected to match. |
| quality 1: `SKILL.md` cited the EXECUTE contract-grounding gate without its file, and the citation test saw only numbered forms | Concern | Repaired: the citation names `references/loop-procedure.md`. `test_skill_body_cites_moved_named_sections_by_their_new_file` covers named sections and bold leads. Each citation must name its own home file within 120 characters. |
| quality 2: no guard on the `finding-adjudication.md` trend-read repair | Concern | Repaired: `test_adjudication_reference_points_light_mode_at_the_stall_rule` added. |
| quality 3: tripwire covered one row wording and named no suites | Nit | Repaired: the tripwire finds procedure files by their moved headings on disk, whatever row routes them. Its failure prints the command that lists every hand-kept body set. |

Each new or strengthened check went red when its fix was undone, then green when the fix was restored.

## Unit A implementation review, round 3

Subject: the round-2 repairs only (delta-scoped), with the brief in `.context/reviews/work-loop-cost-reduction/unitA-r3/brief.md`. Two findings were each reported by two reviewers and count once.

Review round 3 (subject: working tree at round-2 repairs): 4 supported.

Every finding was accepted without dispute, so none went to adjudication. The trend is 14, 6, 4, so the stall rule does not fire.

| Finding | Severity | Disposition |
| --- | --- | --- |
| adversarial 1 and quality 2: a bare `Step 5` was checked against `loop-procedure.md`, though Step 5 lives in `decide.md` | Concern | Repaired: `Step 5` and `DECIDE step N` map to `decide.md`, every other step to `loop-procedure.md`. |
| quality 1: one-word moved sections (`Cut`, `Route`, `Fix`, `Hold`) were skipped, so `DECIDE § Route` passed | Concern | Repaired: a short name counts as a citation in `§ <name>` form and must name its home file; loose prose uses stay green. |
| security 1 and adversarial 2: the readiness docstring said the function refuses at the retained caps, which its dispatch callers turn off | Nit | Repaired: the docstring says the retained caps apply only when `retained_caps` is true and the dispatch callers leave them to `review-artifact.py record`. It and the schema now name the one-round owner extension. |
| security 2: no test pinned the bound descriptions | Nit | Repaired: `test_code_review_bounds_are_named_for_every_unit` added. |

Mutation proof: a planted `DECIDE § Route` and a `Step 5` cited to `loop-procedure.md` each red, while the same citations naming `decide.md` stay green. Dropping the extension from the schema or changing the docstring reds the bounds test.

## Unit A implementation review, round 4

Subject: the round-3 repairs only (delta-scoped). Reports are in `.context/reviews/work-loop-cost-reduction/unitA-r4/` (ignored).

Review round 4 (subject: working tree at round-3 repairs): 0 supported.

`adversarial-reviewer` returned the clean sentence. `quality-engineer` and `security-reviewer` each reported one Nit. Neither is acted on, so neither was adjudicated, and both are deferred. No Blocker or Concern is open, so the unit A reviewer requirement is satisfied. The trend is 14, 6, 4, 0.

| Finding | Severity | Disposition |
| --- | --- | --- |
| quality 1: the short-name `§` check and the bare step pattern are case-sensitive, so `§ route` or `step 5` in lowercase slip through (`test_work_loop_cost_source.py:210`, `:230-231`) | Nit | Deferred: section names and step labels in `SKILL.md` are capitalised, and a fix opens another round. |
| security 1: "for every unit" does not say the three-round phase count is shared across the run (`state-schema.md:168-170`, `_supervisor_readiness.py:805-806`) | Nit | Deferred: the misreading fails closed, refusing earlier than expected, never later. |

Baseline-failing roster tests, the same at `c641b413f` and excluded: `test_portable_catalogue_authentication_packaging.py` (credbroker wheel build), `test_registry_upgrade_notes.py::test_ac0005_fresh_core_install_writes_no_workspace_toml`, and `test_catalogue_spec_contract_loads.py` (12 errors). `test_spec_registration_stop.py` has `_WORK_LOOP` entries that pytest never collects, because they are added after its parametrize decorators run; that is outside this change.

## Unit B implementation review, round 1

Subject: tasks T5 (`report --next`) and T6 (`execute-gates --report`) on the working tree, reviewed by `adversarial-reviewer`, `security-reviewer` and `quality-engineer`. `security-reviewer` fired because T6 changes when a gate outcome may be reported without inspection. Reports are in `.context/reviews/work-loop-cost-reduction/unitB-r1/` (ignored). Findings reported by more than one reviewer count once.

Review round 1 (subject: working tree at T6 complete): 5 supported.

Every finding was accepted without dispute, so none went to adjudication.

| Finding | Severity | Disposition |
| --- | --- | --- |
| adversarial 1 and 3, security 2, quality 1: after a commit, a second-leg failure other than `Refusal` prints a bare refusal and drops `admitted` or `execution` | Blocker | Repair dispatched: one shared refusal mapping, used by the outer handler and both second legs. |
| adversarial 2, security 1: the pre-gate check skips the result's `kind` and `run_id` | Concern | Repair dispatched; the early-validation test (quality 3) comes with it. |
| security 3, quality 2: the post-gate refusal shape is undocumented and untested | Concern | Repair dispatched. |
| adversarial 4: T5's verb-table updates are missing | Concern | Repair dispatched: add the combined forms where a suite enumerates verbs; otherwise record why not. |
| adversarial 5: T6 Touches names the wrong file | Nit | Repaired in the plan with the round's other edits. |

Quality 4 (the self-comparing refusal test) is repaired by the Blocker's raise-path test.

## Unit B implementation review, round 2

Subject: the round-1 repairs only (delta-scoped). Reports are in `.context/reviews/work-loop-cost-reduction/unitB-r2/` (ignored).

Review round 2 (subject: working tree at unit B round-1 repairs): 0 supported.

Each reviewer reported only Nits. None is acted on, so none was adjudicated, and each is deferred. No Blocker or Concern is open, so the unit B reviewer requirement is satisfied. The trend is 5, 0.

| Finding | Severity | Disposition |
| --- | --- | --- |
| security 1: a failure inside `report` after its commit prints a refusal without `admitted`, while the new `supervisor.md` rows promise an open attempt (`_supervisor_loop.py:1508-1514`) | Nit | Deferred: plain `report` already behaves this way, it needs a lock or Git fault at that moment, and a retry fails closed. |
| adversarial 1: T5 still lists `test_supervisor_cutover_source_checks.py` for verb-table updates (`plan.md:210`) | Nit | Deferred, with the reason recorded here: that suite's `VERBS` tuple lists documented verbs, not invocations, and the combined forms are flags on `report` and `execute-gates`, so it needs no new rows. |
| quality 1: no test fails if the open-request kind clause is deleted (`_supervisor_loop.py:1343`) | Nit | Deferred: the result-kind clause and `report`'s own kind check still refuse such a result, so deleting it costs gate time, not authority. |
| quality 2: the matrix rows refuse at the entry check, so the second-step pin checks are untested and may be redundant (`work-supervisor.py:1001`, `:1020`) | Nit | Deferred: the redundant check fails closed. |

The full work-loop suite passed on rerun (4,164 passed). One earlier run, made while three reviewers loaded the machine, had one failure that did not recur; its failure summary was not kept.

## Supervised call baseline and savings estimate

Source: 16 recorded Codex sessions dated 2026-11-25 to 2026-12-10 that each made at least three real `report` calls. Counts come from tool calls only, never from quoted skill text. Command: `python3 -I .context/loop-cost-measure/mine_codex_supervisor.py ~/.codex/sessions`. A session is an approximation of a run: some hold several runs or long non-supervisor work, which is why the means sit far above the medians. Medians are the figure of record.

| Per session | Median | Mean | Range |
| --- | ---: | ---: | ---: |
| `report` calls | 8 | 16.6 | 3–72 |
| `next` calls | 8.5 | 17.9 | 2–78 |
| `execute-gates` calls | 5 | 8.9 | 2–45 |
| All supervisor calls | 27 | 54.6 | 9–245 |
| All tool calls | 237 | 2,972 | 62–19,616 |

Estimate for the combined verbs, before T11 measures it:
- `report --next` saves one call for each accepted report followed by `next`. That is a median of 8 calls per session (the smaller of the report and next counts).
- `execute-gates --report` saves one call for each passed `implement-task` gate run. The upper bound is a median of 5 per session, because the count also holds `run-gates` and failed runs, which save nothing.
- Together that is at most 13 calls per session at the median. That is 48% of supervisor calls and 5.5% of all tool calls (13 of a median 237).
- Each saved call is also one fewer model turn. In the T0 session-route trial, a main-thread turn re-read about 139,000 cached tokens (12.8M over 92 turns). That puts the magnitude near 1.8M cache-read tokens per session at the median. It is an estimate across two harnesses, so it is labelled as one.

## Exploration delegation tier (owner scope addition, 2026-12-18)

The owner asked for a host-neutral rule in `repository-exploration`. The rule: direct search for a bounded lookup; when delegation is authorized, the lighter tier for gathering; the strongest tier for cross-component tracing, conflicting evidence or a risky change. It became AC-0048 and task T12.

Validation from local Codex logs (`python3 -I .context/loop-cost-measure/mine_spawns.py ~/.codex/sessions` and `mine_child_models.py`):
- 3,335 `spawn_agent` calls; 14 named a model (0.4%).
- Parent sessions are mostly Astra-tier; 100 spawns asked for the `explorer` agent type from Astra parents.
- All 20 recorded `explorer` child sessions ran on `gpt-6-astra`. The repository's Codex agent files pin models for `implementer` and the reviewers but define no explorer, so explorers inherit the parent's top tier.

The shipped rule names no model family, because pack content stays portable across adapters. It tells the caller to name the tier, because a child inherits the parent's model otherwise.

Observation, not acted on: 45 recorded `implementer` child sessions ran on `gpt-6.2-astra` although `.codex/agents/implementer.toml` pins a Sol-tier model. That belongs to the adapter model mapping, which another branch owns.

## Where review and skill-size savings come from (estimates, 2026-12-18)

Token counts below are input tokens, including cache reads, unless stated. Words convert to tokens at about 1.33 tokens per word. Scripts are in `.context/loop-cost-measure/` (ignored): `mine_codex_tokens.py`, `mine_skill_residency.py` and `mine_claude_subagents.py`.

### A loaded file is paid for on every later turn

A model re-reads its whole resident context on each turn, mostly as cache reads. So a smaller skill saves its size times the number of turns it stays resident, not its size once.
- The skill body shrinks by 8,499 words (11,968 to 3,469), about 11,300 tokens. The default session route shrinks by 8,322 words (13,004 to 4,682), about 11,100 tokens.
- Claude T0 trial: the skill loaded once and stayed resident for 92 main-thread turns. That is about 1.0M cache-read tokens per session, 7.9% of the main thread's 12.8M.
- Codex logs: 537 main sessions read `SKILL.md`. Per session, the median is 1 read and 25 turns, with the file resident for 29 turns summed over reads. That gives about 330,000 tokens per median session. The mean is far higher (3.2 reads, 11,697 resident turns) because of a few very long sessions. Residency ignores compaction, and some reads are partial line ranges, so the Codex figures are upper bounds.

### Who spends the tokens

- Claude T0 trial, one model for every role: main thread 81.8%, `adversarial-reviewer` 10.7%, `finding-adjudicator` 3.8%, `shaping-reviewer` 3.3%, `quality-engineer` 0.5%. Reviewers and the adjudicator together took 18.2%.
- Codex logs, 4,529 sessions: main threads took 97% of tokens and reviewer child sessions 0.9%. Child-session detection finds fewer reviewer sessions than the spawn counts suggest (111 here against about 450 spawned), so the reviewer share is a lower bound.
- So the main thread's per-turn context is the largest driver. Review is the second, and it is concentrated in high-effort reviewer tiers.

### Delta-scoped later rounds

A reviewer's cost is about its turns times its resident context. Handing a later round only the change since the last report cuts both: less to read, so fewer turns.
- This session, unit A (3 reviewers per round): round 1 over the whole unit, 11.3M tokens and 34 to 61 turns per reviewer. Later rounds: round 2 3.7M, round 3 2.3M (delta-scoped), round 4 1.5M (delta-scoped), with 11 to 33 turns per reviewer. Rounds 3 and 4 averaged 1.9M, 83% below round 1.
- This session, unit B: round 1 3.5M, delta-scoped round 2 3.1M (11% lower). Its quality reviewer ran mutation tests, which kept that round long.
- Codex logs, before delta scoping existed: the reviewer input per dispatch had a median of 1.94M in round 1 and 1.55M in later rounds (20% lower). Later rounds were 49% of reviewer dispatches. So whole-diff re-review keeps later rounds nearly as costly as the first.
- These are indicative, from small samples: one session and two units. T11 measures the same quantity on the frozen task.

## Long-session pressure test and activation study (2026-12-18)

Source: Claude and Codex transcripts on this machine, plus 74 Claude main sessions, 377 Claude subagents and 664 Codex sessions from a multi-session coordinator repository. Scripts and raw output are in ignored `.context/loop-cost-measure/`. All savings are estimates of avoided resident (re-sent) tokens.

### Survivors, now T13

- **Bound command output (AC-0049).** Net saving 4.0% of Claude main-thread tokens and 11.0% of subagent tokens; 16.7% and 27.5% in Codex. File dumps, searches and diffs make up 85–90% of large results; test logs about 1%.
- **Clear-and-resume at a finished unit past about 200k (AC-0050).** Claude net about 39% (36% with doubled re-orientation cost), about 11 resets per long session; Claude auto-compacts at a median 963k tokens. Codex is weaker, 3–9%, because it compacts at a median 244k. An agent cannot clear its own context, so the rule offers the owner the reset.
- **Fresh subagent, not a fork, for a whole unit (AC-0051).** Codex forks start at a median 146k tokens against 20k for a fresh Claude child; delegation pays only with a fresh context.
- **Short messages between long-lived sessions (AC-0052).** Messaging is 24–29% of coordinator context; carrying status and a path instead of full reports avoids an estimated 3–4B tokens across the coordinator sample.
- **No re-read of a resident skill or reference (AC-0053).** 540 skill and 761 reference re-reads inside one context window, about 287M tokens.
- **Description excludes coordination-only sessions (AC-0054).** Coordinators made 1% of edits yet loaded the build skill; at least 46M tokens.
- **Dispatched agents work from the brief (AC-0055).** 342 of 519 child agents loaded `work-loop` on turn 0, about 181M tokens.

### Did not survive

- Shorter subagent returns: returns are 1.3% of Claude re-read tokens and 0.4% of Codex.
- Writing files inline rather than echoing them: Claude net 1.7%, Codex negative.

### Owner decision: reminder hook timing

The per-prompt reminder hook fired 16,634 times in the coordinator sample, 84% on inter-agent message turns, and preceded 14 skill loads; about 408M resident tokens. Moving it to the existing session-start event removes most of that but weakens the per-prompt activation guarantee, whose benefit is unmeasured. The owner chose session start on 2026-12-18 (AC-0056); Claude Code's session-start event also fires after a clear, resume or compaction. Kiro IDE has no session-start event and keeps its prompt-submit companion.

### T13 checks

- `test_work_loop_long_session_source.py`: 7 failed before the guidance edits, 7 passed after.
- Session route: 5,049 words against the 6,000 bar (AC-0002).
- `test_core_work_loop_hook.py`: the session-start test failed before the wiring change; 5 passed after.

## Working-in-a-session rules (owner approval, 2026-12-18)

The owner approved a `Working in a session` section in the core seed and root `AGENTS.md` (wording from the fleet-pattern study, section 3e), and raising the AGENTS.md lint caps to hold it: root 170 to 180 lines, seed 200 to 210. Files now: root 178 lines, seed 203. Its targets, as shares of coordinator input in that study (estimates): blocking wait about 3.7%; log digests about 1.1% plus 1.4% resident; re-reads and resume about 2% resident; replies to informational messages, part of the 17.5% reaction-turn share. Cost: about 150 tokens per turn in every session.

- Seed pin: red against the pre-change seed, green after.
- `tools/lint-agents-md.py`: the only failure is an ignored study clone under `.context/fleet-pattern-study/ext/`, which CI never sees; `test_conventions_retirement.py::test_seed_is_within_its_cap_with_every_promotion_present` fails locally for the same reason.
- Readability floor and risk-block tests: 9 passed.

## T7 `review-batch` gates (2026-12-18)

- Implementer report: red-first for issuance and the 3 roster schema cases; admission, twin-equality, partial-admission and later-batch tests were checked by mutation (removing the dry-run check failed `second-role-store-refusal`).
- Controller rerun after `make build-self FORCE=1`: lint pair clean; roster schema and record suites 43 passed; supervisor integration suites (`WORK_SUPERVISOR_INTEGRATION=1`, 16 files including review_batch, review_obligation_policy, crash_corpus, pinning) 768 passed in 41 min.
- Deviations accepted for review: an owed report is asked before an owed assessment so a partial admission re-asks only the unrecorded role (AC-0044); `roles` array bounds 2–16.

## T8 per-role delta gates (2026-12-18)

- Implementer report: red-first tier tests (11 failed, then 121 passed) and unit tests (17 failed, then 18 passed); integration red run had 18 failures before the production edits; mutation proof on the per-batch result capture. The AC-0039 test was already green (result facts were refused before T8) and stands as a guard.
- Accepted deviations for review: the reviewed result is recorded as a `Supervisor-Reviewed-Result` trailer on each role's `review` commit; a role whose base cannot be derived gets the whole change on `minor-fix` too; both predicates failing sends the whole change.
- Controller rerun: product-ref, obligation-policy, tiers and review-batch integration suites 311 passed in 10 min.
- Not grounded by an integration test: the owner-correction and policy-change `full` reasons (classifier tests cover them by an empty failed-predicate code).

## Main merged before T9 (2026-12-18)

Fast-forwarded to `origin/main` f64f5243a (three commits: subagent model tiers mapping, model benchmark, Antigravity adapter). The only overlap was five generated `.codex/agents/*.toml` copies; they were restored from Git, then `make build-self FORCE=1` regenerated them from merged source with main's model mapping intact. Base freshness: ok.

## T9 `review-stall` gates (2026-12-18)

- Implementer report: 16 new tests red, then green; four mutations (`>=` to `>`, window cutoff removed, cap bypass removed, `stalled` forced false) each failed the new file. The real-run AC-0040 test was written after the code. An existing test's counts changed from 2,2,2 to 2,2,1, because 2,2,2 now stalls before the cap (AC-0021).
- Controller rerun: lint pair clean; work-loop unit suite 4,218 passed; review integration suites (stall, obligation policy, carry, readiness, review, review batch, pinning, review gate) 323 passed.
- Known load flake, not T9: `test_brief_runner.py::test_the_runner_starts_only_read_only_git_and_supervisor_gates_and_status` failed once under `-n 6` and passed alone.

## Unit C implementation review, round 1

Review round 1 (subject: unit C working tree after T9, brief `.context/reviews/work-loop-cost-reduction/unitC-r1/brief.md`): 8 supported

- adversarial-reviewer: 5 raised, 5 sustained.
  - Blocker: an `unable` or `indeterminate` report recorded a reviewed result, so a re-ask on the same subject got an empty delta. Fixed: such a report records no `Supervisor-Reviewed-Result`, and a base equal to the current result gives the whole change. Tests `test_an_unable_report_records_no_reviewed_result` and `test_a_base_equal_to_the_current_result_is_none`, both red first.
  - Concern: the stall count dropped findings accepted later, against AC-0018. Fixed: `_raised(..., include_accepted=True)` for round counts. Test `test_a_round_count_keeps_a_finding_accepted_later`, red first.
  - Concern: root `AGENTS.md` half of AC-0057 unpinned. Fixed: `tools/test_agents_md_readability_floor.py::test_both_files_carry_the_working_in_a_session_rules`; red with the root section removed.
  - Nit (fixed): the request schema now requires `round_count`, `selection_key`, `open_findings` for `review-stall` too; test `test_a_review_stall_request_needs_the_same_fields_as_a_review_cap`, red with the old conditional.
  - Nit (fixed): both `delta_base` descriptions name the rebase anchor and the per-role reviewed result.
- quality-engineer: 4 raised, 2 sustained, 2 refuted.
  - Concern: no test pinned the owner-correction clear. Fixed: extracted `corrected_tier()`; `test_an_owner_correction_after_the_anchor_clears_a_delta_tier` fails (2 cases) when the clear is removed.
  - Nit (deferred, `_supervisor_readiness.py` `limit_description`): a `review-stall` decision under an exhausted budget words its question as the budget limit only.
- security-reviewer: 2 raised, 1 sustained, 1 refuted (the AGENTS.md resume rule: AC-mandated, owner-approved, and the resume path re-reads the spec).
  - Nit (fixed): the `SKILL.md` re-read floor now says "unless it changed", matching `AGENTS.md`; pin updated.

Note: a formatter run reformatted `test_review_obligation_policy.py` whole (about 290 lines of formatting-only diff). `_supervisor_readiness.py` was restored from its generated copy and carries only semantic changes.

## Unit C implementation review, round 2 (delta)

Review round 2 (subject: round-1 repairs, brief `.context/reviews/work-loop-cost-reduction/unitC-r2/brief.md`): 2 supported

- adversarial-reviewer: 1 Nit, accepted and deferred without adjudication (no mutation intended): AC-0016/AC-0017 and `references/supervisor.md` do not say that a reviewed result equal to the current result gives the whole change. The code fails closed; after round 1 such a base can no longer be recorded, because unable and indeterminate reports record none.
- quality-engineer: 1 Concern, sustained: the `corrected_tier` call in `review_flow` is unpinned. Repair: an integration test that drives an owner correction, then a line-ceiling repair, and fails when the call is removed.
- security-reviewer: clean with a `Not checked` footer; adjudicated clean.

## Unit C implementation review, round 3 (delta)

Review round 3 (subject: `test_an_owner_correction_after_the_anchor_leaves_a_big_repair_with_no_delta`, brief `.context/reviews/work-loop-cost-reduction/unitC-r3/brief.md`): 1 supported

- quality-engineer: 1 Nit, accepted and deferred without adjudication (no mutation intended): the test does not itself assert the correction branch's flow `reason`, so a future change that drops the subject to `full` another way would keep it green without the call. The recorded mutation (call deleted, test red at the no-delta assertion) is the positive control today.
- The repair touched one test only, so the raising role alone was re-asked.

Unit C review counts: 8, 2, 1. Not stalled (1 < 8). No Blocker or Concern open; deferred Nits: stall question wording under an exhausted budget (round 1), equal-base whole-change case not stated in AC-0016/AC-0017 (round 2), correction-branch reason unasserted (round 3).

## T7 to T9 integration rerun

A clean rerun after the unit C repairs, with no source edits during the run: build-self exit 0, then the review integration suites (stall, obligation policy, carry, review, batch, tiers and product-ref) with `WORK_SUPERVISOR_INTEGRATION=1`: 439 passed in 10 min 47 s. AC-0010 to AC-0021, AC-0035, AC-0039 to AC-0041 and AC-0044 to AC-0046 are ticked on this run.

## T10 projections, guide, eval harness and release

- Core 5.0.15 to 5.0.16 in `pack.toml` and `.claude-plugin/plugin.json`; `origin/main` (697ad3319, with the `session-handoff` skill) holds 5.0.15.
- Changelog fragment `docs/product/changelog.d/1a6694b8-84ef-4f05-965f-77c7226d57fd.md`: one quantified `## Highlights` bullet per improvement, each estimate labelled with its source. `tools/changelog.py validate` exit 0. T11 replaces the estimates it measures.
- Eval harness: three cases added to `work-loop/evals/evals.json` (review stall, call-saving verbs, long-session clear-and-resume); 183 cases.
- Guide `guides/core/reference/plan-and-execute-details.md`: the review-stall decision and the four call-saving mechanisms.
- AC-0032: `test_supervisor_reference_documents_every_cost_reduction_verb` pins `report --next`, `execute-gates --report`, `review-batch` and `review-stall` in `references/supervisor.md`.
- `test_supervisor_cost_journey.py`: 1 test, 65 s (start, batch answered with `report --next`, repair, delta re-review with `delta_base`, terminal `status --check` exit 0).
- CI registration: the four new integration suites (cost journey, execute-gates report, report next, review batch) join the `supervisor-integration-records` lane, timed at 316 s locally; `test_supervisor_ci_shards.py` passes. `review-batch` added to the roster request-kind closed set with a sample request. The seed and root heading pins gain `Working in a session`.
- Gates: build-self exit 0 and idempotent on re-run; lint pair exit 0; precheck (`--base origin/main`) exit 0; core pack suites all pass (work-loop 4,223 passed in 2 min 41 s); roster 3,596 passed, remaining failures all baseline or local-only (`test_catalogue_spec_contract_loads.py` 12 errors and `test_registry_upgrade_notes.py`, both failing at c641b413f; `test_conventions_retirement.py` seed cap, caused by the ignored study clone under `.context/`). `test_retired_name_pinned_sites.py` failed in one of two parallel full runs and passed in three serial runs.
- Pre-existing: `precheck --with-tests` collects `packs/core/tests` as one run and stops on two duplicate test basenames that exist on main; captured as `docs/product/captured/pre-existing-precheck-pack-tests-basename-clash.md`.

## T11 after measurement

- Owner decision (2026-12-18): AC-0034 is narrowed to the session route. A supervised run cannot start headless and no supervised run on 5.0.16 exists, so the note gives the supervised call savings as estimates from the recorded sessions and says why.
- After runs on 2026-12-18 with the T0 matrix, the arm changed to core from the branch working tree (`t11-after.toml`, run `wlcr-t11-after` in the harness checkout): both trials passed the hidden tests with full-depth review, $6.76 and $8.02.
- Static, by `static.py` on the final tree: skill body 3,492 words, session route 4,909 (4,868 after the session-handoff dedupe shortened `session-loop.md` to 1,376 words), supervised route 17,854, three reviewers 13,476.
- Against the one valid baseline run: input tokens 15.93M to a mean of 11.56M (−27%), tool calls 318 to 180 (−43%), review rounds 14 to 6, cost $11.55 to $7.39 (−36%), wall time 27 min 6 s to 11 min 35 s (−57%).
- Neither after run dispatched `finding-adjudicator`. The session route sends only disputed findings to it on both sides; the baseline agent adjudicated every finding because the old skill body carried the supervised procedure inline.
- Per-dispatch reviewer input, counting each streamed message once: an `adversarial-reviewer` dispatch had a median of 199k at baseline and 156k after; later dispatches were not reliably cheaper than the first. The session route has no delta scoping, so this task does not measure it. The run-level saving came from fewer rounds and dispatches (22 at baseline, 12 and 16 after). (Corrected in unit D review: the first count double-counted streamed events.)
- Note: `docs/product/research/work-loop-cost-reduction-measurements.md`. The changelog fragment carries the measured bullet and the final word counts. A privacy grep for home paths, emails and account numbers over the note and the fragment finds nothing.

## Main merge and session-handoff dedupe

- Fast-forwarded to `origin/main` 697ad3319 (`session-handoff` skill, core 5.0.15). This branch now bumps core to 5.0.16; the fragment's version and anchor follow.
- Owner decision (2026-12-18): apply the `session-handoff` spec's follow-on now. `references/session-loop.md` § Long sessions sends clear-and-resume and messages between long-lived sessions to `session-handoff` and keeps the fresh-subagent rule; AC-0050 and AC-0052 are reworded to require the link and no restated rule. `test_session_loop_defers_clear_and_resume_and_messages_to_session_handoff` replaces the two old pins.
- Gates after the merge: build-self exit 0 and idempotent; lint pair exit 0; `session-handoff` suites 146 passed; work-loop suites 4,222 passed; core pack and touched roster suites 583 passed.

## Unit D review, round 1

Review round 1 (subject: T10 and T11 changes, brief `.context/reviews/work-loop-cost-reduction/unitD-r1/brief.md`): 9 supported

- quality-engineer: 1 Concern and 2 Nits, all sustained. Repairs: the AC-0032 pin also asserts the documented `review-batch` result shape (mutation: changing it reds the test); the stall eval counts only rounds after the latest `review-stall` answer; the `execute-gates --report` assertion states the verb's own pass-only rule.
- adversarial-reviewer: 1 Blocker, 4 Concerns and 1 Nit sustained; 2 refuted (delta-round estimate: T11 never measured delta scoping; eval wording already fixed). Repairs: per-dispatch reviewer tokens recomputed counting each streamed message once, so each role sums to its role total, and the first-against-later conclusion restated; the 330,000 residency figure restated against 29 resident turns as an upper bound; the tool-call share corrected to 5.5% (13 of 237) in the fragment, note and ledger; the measured highlight gains turns, calls per turn and per-role input; the guide states that `review-stall` takes the `review-cap` answers including `accept-risk`; two means corrected (11 min 35 s, 11.56M).

## Unit D review, round 2 (delta)

Review round 2 (subject: round-1 repairs and the main merge, brief `.context/reviews/work-loop-cost-reduction/unitD-r2/brief.md`): 2 supported

- quality-engineer: round-1 Nits closed; 1 Concern (pin the `report --next` output and the `review-stall` decision row) refuted on Authority: AC-0032 names a result shape only for `review-batch`. Adjudicated clean.
- adversarial-reviewer: Concern 1 (same AC-0032 point) refuted on Authority. Concern 2 (session-route words after the dedupe) and Nit 3 (dispatch medians from rounded values) came back indeterminate: no evidence-gate catalog is declared, so the adjudicator could not run the measurements. The controller then measured both: `static.py` gives a session route of 4,868 words (`session-loop.md` 1,376), and the exact adversarial-dispatch medians are 199,280 and 156,412 tokens. Owner decision (2026-12-18): apply both corrections. The note, fragment and ledger now state 4,868 (−63%) and 199k / 156k.

Unit D review counts: 9, 2. Not stalled. No Blocker or Concern open.

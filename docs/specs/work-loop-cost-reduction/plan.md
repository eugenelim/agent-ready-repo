# Plan: Work-loop cost reduction

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `docs/adr/0144-work-loop-supervisor-owns-procedure.md` and `docs/adr/0187-work-loop-session-default.md` (supervisor owns procedure; session is the default route); analogous implementations: `scripts/_supervisor_concurrent.py` (several units held as one attempt, one request, one result) and the `minor-fix`/`rebase` tiers in `scripts/_review_tiers.py` (`delta_base` already issued); tests: `packs/core/tests/skills/work-loop/test_supervisor_execution.py`, `test_review_tiers.py`, `test_review_obligation_policy.py`, `test_supervisor_cutover_source_checks.py`, construction through `supervisor_harness.py`; deviation: `review-batch` records one commit per role inside one report call, where `run-concurrent` records none.

> **Plan contract:** this is the implementation strategy. After approval, a
> change needs an **amendment** only when it touches the spec's protected
> sections (contract, scope and non-goals, durable outputs, agent rules, testing
> strategy, acceptance criteria, accepted risk) or its `Terminal Intent`. A change
> to tasks, tests, stubs, design, or approach needs none: the controller makes it
> as an in-envelope working-plan change while no execution attempt is open.
> Execution observations belong in `docs/specs/work-loop-cost-reduction/notes/verification-ledger.md`.
>
> **Not every field is contract.** `Touches`, `Tests` and `Done when` are what a
> completion gate reads. `Design`, `Approach`, `Grounding` and `Risks` are working
> material the controller corrects in place while no attempt is open.

All paths below are relative to `packs/core/.apm/skills/work-loop/` unless they start with `packs/`, `contracts/`, `docs/` or `guides/`. Tests live under `packs/core/tests/skills/work-loop/`.

## Approach

This spec runs on the session route at full depth, so no supervisor run, gate declaration or protected spec directory applies to its own tasks. Measure first, then land three review units in dependency order, then measure again. The baseline (T0) runs on `origin/main` before any source edit. Unit A covers guidance and small fixes: the adjudicator prompt (T1), the skill split (T2), session-loop and light-mode text (T3) and the duplicate budget limit (T4). Unit B covers the two combined verbs (T5, T6). Unit C covers the review protocol: batch requests (T7), per-role delta (T8) and the stall decision (T9). T10 regenerates projections, documents and releases. T11 takes the after measurement. Unit C is the riskiest, because batch recording, delta selection and the stall decision change what readiness and decision admission read. It lands last, on a supervisor whose verbs are already settled.

## Constraints

- ADR-0144: the supervisor owns procedure. A combined verb performs the same checks as the verbs it combines and never moves a decision to the controller.
- ADR-0187: session execution is the default, and the session route stays free of supervisor records.
- ADR-0014: rigor scales with risk. No change lowers the reviewer roster a risk trigger selects, and every fail-closed `full` tier keeps whole-change review.
- `packs/AGENTS.md`: every non-cosmetic `.apm/` change bumps `pack.toml` and `.claude-plugin/plugin.json` to the next patch above fetched `main`. It also updates the pack's eval harness and ships no internal-governance citations.
- `make build-self` regenerates projections. They are never edited by hand.
- Branch `fix/adapter-model-mapping` owns the adapter model mapping (`contracts/adapter.toml`, model identifiers, catalogue release), which is out of bounds here.

## Construction tests

**Integration tests:** one supervisor-harness journey in `test_supervisor_cost_journey.py` (AC-0005, AC-0010, AC-0016) drives a run through these steps:

1. `start`, then a two-role review answered with `report --next` and `review-batch`.
2. A repair, then a delta re-review.
3. A terminal `status --check` that exits 0.

**Manual verification:** the measurement runs in T0 and T11.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Maintainer procedure — `references/supervisor.md`, `session-loop.md`, `light-mode.md`, loop-procedure, DECIDE and Finish references | T2, T3, T5–T10 | Source-check tests; references read whole | Each new verb, kind and reason documented; moved-text citations resolve |
| Interface compatibility — `contracts/delivery/execution-*.v1` | T7 | Roster schema suites | Old records validate |
| Public reference — `guides/core/reference/plan-and-execute-details.md` | T10 | Guide diff read whole | No contradiction with shipped behaviour |
| Release history — `pack.toml`, `plugin.json`, changelog fragment | T10 | `make precheck` | Next patch above fetched `main` |
| Reusable learning — `docs/product/research/work-loop-cost-reduction-measurements.md` | T0, T11 | Note with both sides | Same commands both sides; no personal data |

## Design (LLD)

### Design decisions

- **Skill split by route, shared parts by need.**
  - **Stays in the body:** the contract, output rendering, input authority, execution selection, risk triggers, freshness check, Capture, context hygiene, anti-patterns and the routing table.
  - **Moves to `references/loop-procedure.md`:** Step 0 to Step 4 with the finding-adjudication gateway, Termination and FIX. The supervisor route and legacy light-mode artifacts both load it, because light mode runs the same spine.
  - **Moves to their own references:** DECIDE goes to `references/decide.md` and the Finish checklist to `references/finish-checklist.md`. The loop procedure, the reviewer agents, `new-spec`, `author-delivery-brief` and `intake-intent` cite them, and the routing table reaches them under the supervised or light-mode condition. The session loop carries its own decide and finish rules and links neither, so neither counts toward the session route.
  - **Other citations follow the text:** the universal contract-grounding gate stays reachable from the session loop's existing contract-acquisition step. The bundled-fixes carve-out keeps its four-site sync, with the loop procedure taking the body's place.
  - Rests on: the session route reads none of Step 0 to Finish today. Traces to: AC-0001–AC-0004, AC-0029, AC-0030, AC-0038, AC-0043. Owned by: T2.
- **`report --next` composes; it does not merge.** It runs `report`. When the report is admitted, it runs the `next` path in the same process, with fresh state, and prints `{"admitted": …, "next": {request|terminal|refusal}}`. Its exit status follows the `next` part, exactly as running both calls would. Rests on: `next` is idempotent while state is unchanged. Traces to: AC-0005, AC-0006. Owned by: T5.
- **`execute-gates --report` validates first and reports only on a pass.** Before running any gate, it reads the result file through the existing `report` reader, with the same size and locator checks. It then checks that the envelope's `request_id` and kind (`implement-task`) match the open issuance, so a bad file costs no gate time. On `passed` it calls the `report` path; on any other outcome it prints only the execution record. Rests on: a passed outcome satisfies the duty to inspect the outcome first. Traces to: AC-0007, AC-0008, AC-0009, AC-0031. Owned by: T6.
- **A batch is one attempt with per-role commits.** It mirrors `run-concurrent`, with one request id `review-batch:<subject fp24>:<n>:<roles8>`, one issuance and one result. `<n>` is the number of `review:` commits already recorded on that subject in the run, and `<roles8>` is the first 8 hex characters of the SHA-256 of the sorted role names. A partial admission or a later batch on the same subject therefore always yields a new id, which supersedes the open attempt; an unchanged state re-issues the same id, which keeps `next` idempotent.
  - **Admission is all or nothing up to the first commit.** It runs every check the writer performs (envelope, subject equality, policy, evidence-store authority, content safety and transaction reuse) for every role before the first commit, then records each role in roster order as its own `review` commit. A crash between per-role commits leaves the recorded roles reported, and readiness issues a request for only the rest. Each commit uses the step `review:<role>:<fp24>:<seq>` and transaction `tx:<that step>` that the role's standalone report would use. So `_subject_span`, transaction ids, disposition ids and `_anchor_line` read it exactly as they read separate reports.
  - **Assessments follow recording.** Assess requests for any role's findings are issued after the batch is recorded.
  - **The guard keeps reviewers read-only.** No file declares the read-only property; only prose says it (`references/supervisor-mode.md:20`). The open-attempt guard enforces it, because a changed trusted path refuses the attempt, so one writing reviewer refuses the whole batch.
  - Rests on: the commit layer accepts several commits under one lock. Traces to: AC-0010–AC-0015, AC-0035, AC-0044. Owned by: T7.
- **The supervisor derives the reviewed result from its own records.** A role's last reviewed result is the result commit its latest admitted request was issued against: the `result_lineage` value when `next` issued that `review-role` or `review-batch` request, which the issuance manifest records. Every role in one batch therefore shares the batch's issue-time commit, and the supervisor's own review commits, which move the product ref, never shift it. The record that holds it is `implementation-discovered`; discovery predicate: the issuance manifest, or a supervisor record written at issue, holds the issue-time result commit in each result-authority mode. Kill condition: a mode with no such record fails closed to the whole change under AC-0017. The classifier records which predicate failed instead of one shared reason. The per-role delta applies on `minor-fix` and on `full` when the only failed predicate is the line ceiling or paths outside the anchor set. `rebase` keeps its existing anchor-based base. Every other `full` reason sends the whole change: owner correction, unknown protection, policy or selection change, explicit full-set selection, a reanchor that is not a rebase, no open findings, no anchor facts, and classifier oversize, doubt or error. So does a base that cannot be resolved or is not an ancestor. A unit whose protection is unknown counts as protected for this purpose. Traces to: AC-0016, AC-0017, AC-0039, AC-0045. Owned by: T8.
- **The stall sits before the cap and inherits its restrictions.**
  - **Rounds and counts:** round boundaries reuse `_rounds`. A round's count is the number of supported findings in that round's reports.
  - **Order:** the check runs immediately before the cap check. When both would fire, the stall decision opens; the cap decision opens only when no stall holds.
  - **What the decision carries:** it is built by the same builder as `review-cap`, with the same `cap_ref` finding references and the same `budget_reason`. So `accept-risk` keeps its budget-exhaustion refusal, and the not-eligible fallback applies when a finding cannot be tied to its report.
  - **Admission:** `_REASON_DECISIONS` admits `review-stall` with the cap's answer set.
  - **Answers:** the cap's answer counter counts a stall answer, so `extend-review` raises the cap as it does today. A `review-stall` answer starts a fresh stall window. A `review-cap` answer does not.
  - Rests on: every finding has an assessment before the next round is issued. Traces to: AC-0018–AC-0021, AC-0027, AC-0036, AC-0040, AC-0041, AC-0046. Owned by: T9.
- **Remove the unreachable budget limit.** The `code-review-rounds` branch fires only with a unit and `retained_caps=True`, and no production caller passes both. Removing it leaves `code_review_round_cap` as the one limit for supervised code review. Traces to: AC-0022, AC-0023, AC-0047. Owned by: T4.

Owned by: T2, T4, T5, T6, T7, T8, T9.

### Interfaces & contracts

- `execution-request.v1`: `kind` gains `review-batch`. A batch request carries top-level `roles[]`. Each entry has `role`, `review_subject_fingerprint`, `review_subject`, an optional `delta_base` and optional `repair_finding_ids`.
- `execution-result.v1`: `kind` gains `review-batch`. A batch result carries top-level `reports[]`, each a `review-role` `report` object plus `role`. The supervisor's `_RESULT_FACTS` table gains the kind.
- The human decision reason `review-stall` joins `review-cap`, with the same answer set and restrictions.
- CLI: `report <spec> <result> [--next]` and `execute-gates <spec> --request <id> [--report <result>]`.

Traces to: AC-0005–AC-0015, AC-0020, AC-0035.

Owned by: T5, T6, T7, T9.

### Failure, edge cases & resilience

- A batch result that is missing a role, carries an extra role, or fails one report's validation is refused whole. Nothing is recorded and the attempt stays open.
- Suppose `report --next` admits a report and then crashes before `next` prints. The next call to `next` returns the same request, because issuance is idempotent.
- In-flight runs on an older install already refuse with `supervisor-changed`, so no run state needs migrating.

Owned by: T6, T7.

## Tasks

### T0: Baseline numbers recorded on `origin/main`

**Depends on:** none

**Verification mode:** Measurement

**Touches:** `docs/specs/work-loop-cost-reduction/notes/measurement-task.md`, `docs/specs/work-loop-cost-reduction/notes/verification-ledger.md`

**Tests:**
- Write `notes/measurement-task.md`. It holds the frozen full-mode task, which is a small change whose spec and plan the supervisor can run at the baseline commit, and the exact headless commands.
- Static: run `python3 -I .context/loop-cost-measure/static.py . before@<sha>` on the baseline commit (AC-0034).
- Controlled runs use the local model-benchmark harness, which sits outside this repository (AC-0034):
  - **Task:** one frozen full-mode task from a private tasks root. The fallback is the harness's `t2-priority` task; the note records for each run whether full-depth review ran.
  - **Arms:** two agentbundle arms, pointed at the baseline commit and at this branch.
  - **Runs:** 2 headless Claude runs per arm on the session route, and 2 on the supervised route.
  - **Metrics:** turns, tool calls per turn, multi-call turns, review rounds, and input tokens by role, split into uncached, cache-write and cache-read.
- The preferred instrument is the harness's own report columns for those metrics, with arms pinned by git ref.
  - Discovery predicate: those columns and the ref pin have landed in the harness.
  - Until they land, the scratch miner reads the harness's per-attempt streams. It splits tokens per subagent by mapping each message's `parent_tool_use_id` to its `Agent`/`Task` `subagent_type`.
  - T0 and T11 use the same instrument.
- Discovery predicate: whether a supervised run can be driven headless with the owner's approvals supplied up front. Kill condition: if not, the supervised side re-mines one real supervised run per side, and the note names that gap.

**Done when:** the baseline numbers and commands are in the verification ledger.

### T1: Adjudicator stop signal fires on indeterminate or malformed input only

**Depends on:** none

**Verification mode:** Measurement

**Touches:** `packs/core/.apm/agents/finding-adjudicator.md`, `docs/specs/work-loop-cost-reduction/notes/adjudication-eval/`

**Tests:**
- Add `report-C.md` to the frozen set. It is a malformed reviewer report whose finding boundaries cannot be established. Record its expected result in `answer-key.json`.
- Run the graded re-run of `notes/adjudication-eval/`: 4 Opus 5.5 runs and 4 Sonnet 5.5 runs, graded by output and answer key only (AC-0033, AC-0042).
- A source-check asserts that both stop-signal conditions remain in `finding-adjudicator.md` (AC-0037).
- The existing adjudicator classification tests stay green.

**Approach:** put the condition first in the stop-signal paragraph: "When the indeterminate audit has at least one record, or the source report is too malformed to establish finding boundaries…". Add a final self-check line covering the same two conditions.

**Done when:** the graded counts are in the ledger and the source-check passes.

### T2: Skill body holds only shared rules; the loop procedure loads by route

**Depends on:** none

**Verification mode:** Goal-based check

**Touches:**
- Work-loop skill files: `SKILL.md`, and in `references/`: `loop-procedure.md`, `decide.md`, `finish-checklist.md`, `session-loop.md`, `light-mode.md`, `supervisor-mode.md`, `tdd-stubs.md`, `verification-modes.md`, `infra-verification.md`, `review-verdict-record.md` and `work-item-capture.md`.
- Agent definitions: `packs/core/.apm/agents/adversarial-reviewer.md`, `quality-engineer.md`, `security-reviewer.md` and `implementer.md`.
- The `new-spec` skill: `packs/core/.apm/skills/new-spec/SKILL.md`, `references/spec-and-plan-contract.md` and `assets/spec.md`.
- `evals/evals.json`.
- Tests and lints that pin moved text: `packs/core/tests/skills/work-loop/`, `packs/core/tests/pack/test_ride_along_admission_test.py`, `packs/core/tests/pack/test_finding_adjudication_contract.py`, `tools/test_stasis_retirement_claims.py` and `tools/lint-agents-md.py`.

**Tests:**
- `test_work_loop_cost_source.py` checks the size bars and routes:
  - It counts body and session-route words from the source files (AC-0001, AC-0002).
  - It parses the routing table. The loop-procedure link exists, and it appears only under conditions that name a supervised run or a light-mode run (AC-0003). No condition selects supervision by risk depth (AC-0004).
  - It asserts the once-per-unit read rule in both the body and the routing row (AC-0030). It also asserts the agent-side and owner-side compaction levers (AC-0029).
- A citation test builds the set of headings and named steps removed from `SKILL.md` against the baseline commit, then checks every prose citation and markdown anchor link to them in `packs/core/.apm/` resolves in the file that now holds the text (AC-0038).
- Anchor sweep: move, never delete, every pin in the suites and lints listed under Touches to the text's new home; a test compares the baseline and final pinned phrases (AC-0043).

**Done when:** these all pass: `python3 -m pytest packs/core/tests tools/test_stasis_retirement_claims.py -q`, `make lint-ruff lint-mypy` and `make precheck`.

### T3: Session-loop turn guidance and light-mode consistency

**Depends on:** T2

**Verification mode:** Goal-based check

**Touches:** `references/session-loop.md`, `references/light-mode.md`, tests

**Tests:**
- `test_work_loop_cost_source.py` pins each turn-saving direction (AC-0024, AC-0025, AC-0026).
- It asserts that `light-mode.md` names no round-numbered artifact (AC-0028). It also asserts that `session-loop.md` directs the per-round count line (AC-0036).
- Re-run AC-0002's word test after the additions.

**Done when:** the named tests pass.

### T4: The budget carries no duplicate code-review round limit

**Depends on:** none

**Verification mode:** TDD

**Touches:** `scripts/review-artifact.py`, `references/supervisor.md`, `references/reviewer-roster.md`, tests

**Tests:**
- TDD at `review_budget_refusal`: given a unit, `retained_caps=True`, open code findings and any code-review round count, no `code-review-rounds` limit is returned (AC-0022). A parametrized test over every other refusal kind the baseline budget raises still fires on its baseline input (AC-0047).
- Source-check: `references/supervisor.md` names the route each cap bounds (AC-0023).
- Update the `test_review_obligation_policy.py` and `test_review_carry.py` budget tests that assert the removed limit.

**Done when:** the named tests pass.

### T5: `report --next`

**Depends on:** none

**Verification mode:** TDD

**Touches:** `scripts/work-supervisor.py`, `scripts/_supervisor_loop.py`, `references/supervisor.md`, tests

**Tests:**
- TDD at the CLI: an admitted result prints `admitted` and a `next` equal to a separate `next` call on a twin harness. The exit status matches too, including when `next` refuses (AC-0005).
- TDD: a refused result exits 1, prints the refusal, and leaves the attempt manifest unchanged (AC-0006).
- Update the verb tables in `test_supervisor_untrusted_unsafe_host.py`, `test_supervisor_cutover_source_checks.py` and `test_supervisor_pinning.py`.

**Done when:** the named tests pass.

### T6: `execute-gates --report`

**Depends on:** T5

**Verification mode:** TDD

**Touches:** `scripts/work-supervisor.py`, `scripts/_supervisor_loop.py`, `references/supervisor.md`, tests

**Tests:**
- TDD: when `implement-task` gates pass, the combined call commits the same steps and changed paths as the two-call path on a twin harness. Its trailer equals the `execution_id` the call printed (AC-0007).
- TDD: an open `run-gates` request, and a result file with a mismatched `request_id`, each refuse while a gate-command spy records zero calls (AC-0008).
- TDD: a failed gate prints the execution record, records no report, and leaves the issuance open (AC-0009).
- Source-check: the exception to the inspect-first rule is stated in `references/supervisor.md` (AC-0031).

**Done when:** the named tests pass.

### T7: `review-batch` request and result

**Depends on:** T5

**Verification mode:** TDD

**Touches:** `scripts/_supervisor_readiness.py`, `scripts/_supervisor_loop.py`, `scripts/_supervisor_attempt.py`, `scripts/_supervisor_commit.py`, `contracts/delivery/execution-request.v1.schema.json`, `contracts/delivery/execution-result.v1.schema.json`, `tests/roster/test_execution_supervisor_records.py`, `tests/roster/test_review_gate_schemas.py`, `references/supervisor.md`, `references/loop-procedure.md`, `references/supervisor-mode.md`, tests

**Tests:**
- TDD: two due roles produce one `review-batch` naming both (AC-0010). One due role produces a `review-role` request (AC-0011).
- TDD: for each role, a batch result records the same report, dispositions, step name and transaction id as that role's standalone report on a twin harness (AC-0012).
- TDD: a result with a missing role, one with an extra role, one with an invalid report, and one whose second role the evidence store would refuse each refuse, with no evidence line and no commit (AC-0013).
- TDD: an admission stopped after the first role's commit leads `next` to issue only the unrecorded role, under a new request id that supersedes the open attempt (AC-0044).
- TDD: a second batch on the same subject after every role reported gets a new id; calling `next` twice with no state change returns the same id (AC-0010, AC-0044).
- The roster schema suites pass on their baseline records (AC-0014). New `review-batch` cases are added to them and validate (AC-0035).
- Source-check: the loop procedure directs one fresh reviewer per role (AC-0015).

**Done when:** the named tests and both roster suites pass.

### T8: Per-role delta on safe tiers

**Depends on:** T7

**Verification mode:** TDD

**Touches:** `scripts/_review_tiers.py`, `scripts/_supervisor_readiness.py`, `references/supervisor.md`, tests

**Tests:**
- TDD: after a `full`-tier repair whose only failed predicate is the line ceiling, an unprotected role's request carries `delta_base` equal to the derived reviewed result in each result-authority mode where the discovery predicate holds; in a mode where it does not, the request takes AC-0017's whole-change case (AC-0016, AC-0017).
- TDD: in each of these cases, no `delta_base` is issued (AC-0017):
  - a protected role;
  - an unknown-protection unit;
  - a role with no prior report;
  - a non-ancestor base;
  - `full` for each fail-closed reason: owner correction, policy change, explicit selection, a reanchor that is not a rebase, no open findings, no anchor facts, classifier oversize and classifier error.
- TDD: for the baseline's `rebase` fixtures, the set of requested roles and each role's `delta_base` equal those at the baseline commit, whether issued as `review-role` or `review-batch` (AC-0045).
- TDD: a result file carrying a `delta_base`-like field changes no later request (AC-0039).
- TDD: the derived reviewed result equals the result commit the role's request was issued against, for a single `review-role` request and for the second role of a `review-batch`, in each result-authority mode where the discovery predicate holds (AC-0016).
- `test_review_obligation_policy.py:471` (protected roles get the whole change) stays green.

**Done when:** the named tests pass.

### T9: `review-stall` decision

**Depends on:** T8

**Verification mode:** TDD

**Touches:** `scripts/_supervisor_readiness.py`, `scripts/_supervisor_review.py`, `scripts/_supervisor_loop.py`, `references/supervisor.md`, `references/session-loop.md`, `references/light-mode.md`, tests

**Tests:**
- TDD over round-count sequences on a protected unit (AC-0018):
  - `3,2,3` fires;
  - `2,2,2` fires;
  - `3,2,1` does not fire;
  - `1,0,1` does not fire;
  - fewer than three rounds never fires.
- TDD: after a stall answer, the next stall needs three new rounds. After a cap answer, rounds from before it still count (AC-0019).
- TDD: the stall decision accepts the same answers as the cap decision. With an exhausted budget, `accept-risk` is refused on both (AC-0020).
- TDD for the ordering against the cap (AC-0021):
  - At the cap with a stalling sequence, `review-stall` opens.
  - At the cap with a falling sequence, `review-cap` opens.
  - After one `extend-review`, a stalling sequence opens `review-stall`.
- TDD: `extend-review` on a stall raises the cap by one round, and the cap does not re-ask for the same rounds (AC-0040).
- TDD: the stall decision carries only `cap_ref` references (AC-0041). A finding that cannot be tied to its report yields `review-not-eligible` (AC-0046).
- Source-check: `session-loop.md` holds the rule and names the verification ledger. `light-mode.md` links to it and states no trend rule of its own (AC-0027).

**Done when:** the named tests pass.

### T12: Exploration delegation tier

**Depends on:** none

**Verification mode:** goal-based check

**Touches:** `packs/core/.apm/skills/repository-exploration/SKILL.md`, its `evals/evals.json`, `packs/core/tests/skills/repository-exploration/`

**Tests:**
- `test_exploration_delegation_tier.py` pins each tier rule and fails if the section names a host model family (AC-0048). Each test went red with the section removed.
- The `delegation-tier-gather-then-judge` eval case and its pin in `test_exploration_evals.py` cover the graded behaviour.

**Done when:** the repository-exploration suite passes.

### T13: Long-session and activation guidance

**Depends on:** none

**Verification mode:** goal-based check

**Touches:** `references/session-loop.md`, `SKILL.md` (context hygiene and description), `packs/core/.apm/agents/{implementer,adversarial-reviewer,quality-engineer,security-reviewer}.md`, `packs/core/tests/skills/work-loop/test_work_loop_long_session_source.py`, `packs/core/.apm/hook-wiring/work-loop-check.toml`, `packs/core/.apm/hooks/work-loop-check.py` (docstring), `tools/hooks/README.md`, `tests/roster/test_core_work_loop_hook.py`

**Tests:**
- `test_work_loop_long_session_source.py` pins each rule (AC-0049, AC-0050, AC-0051, AC-0052, AC-0053, AC-0054, AC-0055). Its tests went red before the guidance edits.
- The cost-source word-bar test still passes with the new section (AC-0002).
- `test_core_work_loop_hook.py::test_wiring_fires_once_per_session` pins the session-start binding (AC-0056); it went red before the wiring change. `make build-self` projects both session-start entries into `.claude/settings.local.json`.

**Done when:** both work-loop source suites pass.

### T14: Working-in-a-session rules in AGENTS.md

**Depends on:** none

**Verification mode:** goal-based check

**Touches:** `packs/core/seeds/AGENTS.md`, `AGENTS.md`, `tools/lint-agents-md.py` (`MAX_ROOT_LINES` 170 to 180, `MAX_SEED_LINES` 200 to 210, owner-approved), `packs/core/tests/skills/work-loop/test_work_loop_long_session_source.py`

**Tests:**
- `test_seed_agents_md_carries_the_working_in_a_session_rules` pins each rule in the seed (AC-0057); it went red against the pre-change seed.
- `tools/lint-agents-md.py` passes with the raised caps; `tools/test_agents_md_readability_floor.py` stays green.

**Done when:** the named checks pass.

### T10: Projections, guide, eval harness and release

**Depends on:** T1, T2, T3, T4, T6, T9, T12, T13, T14

**Verification mode:** Goal-based check

**Touches:** `packs/core/pack.toml`, `packs/core/.claude-plugin/plugin.json`, core changelog fragment, `evals/evals.json`, `guides/core/reference/plan-and-execute-details.md`, projections

**Tests:**
- `make build-self` leaves no diff when re-run.
- `test_supervisor_cost_journey.py` passes.
- Source-check: `references/supervisor.md` documents both verb flags, the batch kind and the stall reason (AC-0032).
- The guide and references are read whole against the shipped behaviour.
- The core changelog fragment in `docs/product/changelog.d/` lists each shipped improvement as its own bullet under `## Highlights`, and quantifies it wherever a number exists. Examples: skill body and session-route word counts before and after; calls saved per admitted report and per passed `implement-task`; the stall stop at three rounds; and the T0 against T11 turns, tool calls per turn, review rounds and input tokens per role. Every number carries its unit and its base: calls per supervised run (median, with the sample size), its share of supervisor calls and of all tool calls, and, for a per-event saving such as one call per accepted report, the per-run magnitude it adds up to. A size saving is stated as tokens times resident turns, with how often the file is loaded, not as raw words alone. The review saving is stated as input tokens per reviewer dispatch in round 1 against later rounds, with the share of dispatches that are later rounds and the reviewer share of all tokens. An estimate says it is an estimate and names its source; the verification ledger's supervised call baseline is the source until T11 replaces it with measured numbers. A bullet with no honest number says what changed, without inventing one. Numbers from T11 are written once T11 has measured them.

**Done when:** all three gates of record exit 0.

### T11: After numbers and measurement note

**Depends on:** T10

**Verification mode:** Measurement

**Touches:** `docs/product/research/work-loop-cost-reduction-measurements.md`, the T10 core changelog fragment

**Tests:**
- Run the same commands as T0 on the final branch. The note records both sides and the commands. A grep for account identifiers, emails and home paths finds none (AC-0034).
- The changelog fragment's measured bullets carry the before and after numbers from this note, and its privacy grep finds nothing either.
- The note also measures, on both sides: input tokens per reviewer dispatch by round, the share of tokens by role, and how many turns the skill body and session route stay resident after each load.

**Done when:** the note exists and the grep is empty.

## Rollout

- **Delivery:** one core patch release. The combined verbs and `review-batch` are additive, so controllers that use only the old verbs keep working.
- **Deployment sequencing:** in-flight supervised runs either finish on the prior release or restart, through the existing `supervisor-changed` refusal.
- **Review shape:** three review units, each DEEP and each gated on its own:
  - A: T1–T4.
  - B: T5–T6.
  - C: T7–T9.

  T10 and T11 close out.

## Risks

- Moving text out of `SKILL.md` breaks content pins inside and outside the work-loop suite. T2's Touches and anchor sweep list the known ones, and the gates of record run the whole core suite.
- Headless supervised runs may need live approvals. T0's kill condition covers that case.
- Per-role commits in one report call change commit grouping. T7's per-role equality test guards the identities readiness reads.

## Changelog

- 2026-12-18: spec approved by eugenelim
- 2026-12-18: plan approved by eugenelim

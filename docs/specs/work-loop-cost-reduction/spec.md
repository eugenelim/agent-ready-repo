# Spec: Work-loop cost reduction

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0014; ADR-0144; ADR-0187
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** [`contracts/delivery/execution-request.v1.schema.json`](../../../contracts/delivery/execution-request.v1.schema.json), [`contracts/delivery/execution-result.v1.schema.json`](../../../contracts/delivery/execution-result.v1.schema.json)
- **Shape:** mixed
- **Risk triggers:** security-boundary, structural-interface, persistent-representation, multi-feature

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` define completion. `Durable Outputs` is also protected
> after approval: changing it needs an amendment. See
> new-spec’s `references/spec-and-plan-contract.md`, “What needs an amendment
> after approval,” for the full protected-section rule. `Outcome`, `What Changes`, `Follow-ons`
> and `Assumptions` are working material: they orient a reader and an author
> corrects them in place as the work teaches, without an amendment and without a review round.
> A review finding against working material is advisory — it cannot block, because nothing
> gates the text it cites.

## Outcome

A maintainer or adopter running `work-loop` on Claude Code or Codex keeps every gate, reviewer and stop they have today, while the session route is at most 6,000 words of work-loop skill text instead of 13,004, a supervised step takes one supervisor call instead of two, and a review that has stopped converging comes to the owner instead of starting another round. Success is a before-and-after record, taken with one command on both sides, of per-route prompt size, turns per run, tool calls per turn, review rounds to convergence and input tokens per role.

## What Changes

- The Step 0 to Finish loop procedure moves out of the `work-loop` skill body into a reference loaded by supervised runs and light-mode runs, and the DECIDE answers and Finish checklist move into references their callers link — `packs/core/.apm/skills/work-loop/SKILL.md`, `references/`.
- The routing row that sends "full mode" to supervision names risk depth and execution method as separate choices — `SKILL.md` conditional-reference routing.
- `report --next` reports a result and prints the next request in the same call — `scripts/work-supervisor.py`, `scripts/_supervisor_loop.py`.
- `execute-gates --report <result>` reports an `implement-task` result in the same call when its gates pass, and reports nothing when they fail — `scripts/work-supervisor.py`, `scripts/_supervisor_execution.py`.
- A `review-batch` request carries every reviewer role due on one subject, each answered by its own fresh reviewer, held as one attempt and answered by one result — `scripts/_supervisor_readiness.py`, the two `contracts/delivery/execution-*.v1` schemas.
- A re-asked unprotected reviewer receives the change since the result it last reviewed, on the `minor-fix` tier and on a `full` tier chosen only for the line ceiling or new paths — `scripts/_review_tiers.py`, `scripts/_supervisor_readiness.py`.
- A review stall opens an owner decision on every unit, ahead of the round-cap decision when both would fire, with the cap's answer restrictions — `scripts/_supervisor_readiness.py`, `scripts/_supervisor_review.py`, `scripts/_supervisor_loop.py`, `references/supervisor.md`; the same rule, read from the verification ledger, replaces the light-mode trend read — `references/session-loop.md`, cited by `references/light-mode.md`.
- The cumulative budget's duplicate code-review round limit, which no run reaches, is removed, and each review cap names the route it bounds — `scripts/review-artifact.py`, `references/supervisor.md`.
- The session loop gives turn-saving procedure: one-call gate chains, parallel independent probes, absolute paths and inline environment — `references/session-loop.md`.
- The context-hygiene compaction lever names what an agent can do itself — `SKILL.md`.
- The adjudication reference has one read rule — `SKILL.md`.
- Repository exploration picks the cheapest route that can answer: direct search for a bounded lookup, the host's lighter agent or model tier for delegated gathering, and its strongest reasoning tier only for cross-component tracing, conflicting evidence or a risky change, named in host-neutral terms — `packs/core/.apm/skills/repository-exploration/SKILL.md`, which the work-loop references already route to.
- Long-session guidance: bound large command output before reading it; hand a whole unit to a fresh-context subagent rather than a fork; and follow the `session-handoff` skill for clear-and-resume at a finished unit past about 200k tokens and for messages between long-lived sessions — `references/session-loop.md`. The re-read floor covers resident skills and references — `SKILL.md`. The skill description excludes coordination-only sessions — `SKILL.md`. The four dispatched agents work from their brief rather than invoking `work-loop` — `packs/core/.apm/agents/`. The work-loop reminder hook fires once per session instead of on every prompt — `packs/core/.apm/hook-wiring/work-loop-check.toml`. Rules that apply to every session, which no skill would catch, live in a `Working in a session` section of the core seed and root `AGENTS.md`, with the root and seed line caps raised by ten lines to hold it — `packs/core/seeds/AGENTS.md`, `AGENTS.md`, `tools/lint-agents-md.py`.
- The adjudicator emits its stop signal for an indeterminate finding or a malformed source report, and never otherwise — `packs/core/.apm/agents/finding-adjudicator.md`.
- A before-and-after measurement note — `docs/product/research/work-loop-cost-reduction-measurements.md`.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | Loop procedure location, supervised verbs, batch review, delta rounds, stall decision and cap routes change what a controller does | `packs/core/.apm/skills/work-loop/references/supervisor.md`, `session-loop.md`, `light-mode.md`, and the new loop-procedure, DECIDE and Finish references | Core pack | Source-check and routing tests pass; references read whole | Every new verb, request kind and decision reason is documented where the controller reads it, and every inbound citation of moved text resolves |
| Interface compatibility | One request kind and one result kind are added to published schemas | `contracts/delivery/execution-request.v1.schema.json`, `execution-result.v1.schema.json` | Core pack | Roster schema suites pass with old and new records | Additions are additive within `v1`; every old record still validates |
| Public reference | The user guide states the gate and review mechanics | `guides/core/reference/plan-and-execute-details.md` | Core pack | Guide read whole; statements match the shipped verbs, caps and stall decision | No guide statement contradicts the shipped behaviour |
| Release history | `.apm/**` content changes | `packs/core/pack.toml`, `packs/core/.claude-plugin/plugin.json`, the core changelog fragment | Core pack | Version and changelog checks pass | Versions are bumped to the next patch above fetched `main` |
| Reusable learning | The outcome is a measured claim | `docs/product/research/work-loop-cost-reduction-measurements.md` | eugenelim | Before and after numbers from the same commands | The note records both sides, the commands, and no personal or account data |

Retention: every row is repository-durable. Raw transcripts and miner scripts stay in ignored local storage and are not durable outputs.

## Agent Rules

This spec runs on the session route at full depth. Its gates of record are `make lint-ruff lint-mypy`, `python3 -m pytest packs/core/tests tools/test_stasis_retirement_claims.py tests/roster/test_execution_supervisor_records.py tests/roster/test_review_gate_schemas.py -q`, and `make precheck`.

### Always do

- Keep instruction authority, locator confinement, credential and privacy rules, and every parsed report format (implementer status, reviewer findings grammar, clean sentence, adjudicator stop signal) unchanged in meaning.
- Keep every supervisor refusal a run can reach, every lock and every commit-per-step record; a combined verb performs the same checks the separate verbs perform. The one removal is the budget's unreachable `code-review-rounds` refusal (AC-0022).
- Edit owning sources, never generated projections, then regenerate projections with `make build-self`.
- Take before and after measurements with the same command, task and environment.

### Ask first

- Any change that lets a protected reviewer role, or a role on a unit whose protection is unknown, read less than the whole change.
- Any hard limit on `extend-review` answers.
- Any change to what the classifier treats as a stop, clean or invalid report.
- Folding the report into `execute-gates` for any request kind other than `implement-task`.

### Never do

- Never add a new dependency, module boundary outside `packs/core/.apm/skills/work-loop/`, or top-level directory.
- Never touch `contracts/adapter.toml`, any adapter model identifier, or the catalogue release they belong to.
- Never let a stall, cap or batch path close review with an unresolved Blocker or Concern.
- Never commit transcripts, account identifiers or personal data from measurement runs.

## Testing Strategy

- **AC-0001, AC-0002, AC-0003, AC-0004, AC-0038, AC-0043 — goal-based check.** Word counts, route links and citation targets are mechanical facts of the source files; a source-check test reads them.
- **AC-0005, AC-0006, AC-0007, AC-0008, AC-0009 — TDD.** Verb behaviour is a protocol with exact outputs, exit statuses and refusals, checked at the `work-supervisor.py` CLI boundary through the existing supervisor harness.
- **AC-0010, AC-0011, AC-0012, AC-0013, AC-0014, AC-0015, AC-0035, AC-0044 — TDD.** Batch issuance, recording, refusal and schema validity are state-machine behaviour, checked through the supervisor harness and the roster schema suites.
- **AC-0016, AC-0017, AC-0039, AC-0045 — TDD.** Delta selection is a function of the tier reason, unit protection and the supervisor's own review commits, checked at the tier and readiness boundary.
- **AC-0018, AC-0019, AC-0020, AC-0021, AC-0040, AC-0041, AC-0046 — TDD.** The stall rule is a function of per-round counts, owner answers and the cap's state, checked at the readiness and decision-admission boundaries.
- **AC-0022, AC-0047 — TDD.** The budget refusals are checked at their function boundary with a unit and retained caps supplied.
- **AC-0023, AC-0024, AC-0025, AC-0026, AC-0027, AC-0028, AC-0029, AC-0030, AC-0031, AC-0032, AC-0036, AC-0037, AC-0048, AC-0049, AC-0050, AC-0051, AC-0052, AC-0053, AC-0054, AC-0055, AC-0056, AC-0057 — goal-based check.** Guidance text is pinned by source-check tests that red when the rule's text is removed or a contradiction returns.
- **AC-0033, AC-0042 — measurement.** A graded re-run of the frozen adjudication set counts stop signals against indeterminate records and malformed reports; a prompt change has no unit oracle.
- **AC-0034 — measurement.** Baseline on `origin/main` before the first change, then the same commands on the final branch.

## Acceptance Criteria

Word counts below are whitespace-separated words in the source files under `packs/core/.apm/skills/work-loop/`, excluding `SKILL.md` front matter. The baseline is commit `c641b413f`: skill body 11,968 words, session route 13,004 words.

### Lazy loading

- [x] **AC-0001.** The `work-loop` skill body is at most 4,500 words.
- [x] **AC-0002.** The session route — exactly `SKILL.md` plus `references/session-loop.md` — is at most 6,000 words.
- [x] **AC-0003.** The skill body links the reference holding the Step 0 to Finish loop procedure at least once, and only from routing conditions that name a supervised run or a light-mode run.
- [x] **AC-0004.** The skill body's routing table has no row whose condition selects supervision by risk depth.
- [x] **AC-0038.** Every prose citation and markdown anchor link in `packs/core/.apm/` that, at the baseline commit, pointed at a heading or named step later removed from `SKILL.md` points at the file that now holds that text.
- [x] **AC-0043.** Every test or lint assertion that read moved text from `SKILL.md` at the baseline commit reads that text from the file that now holds it, asserting the text another criterion of this spec gives it where that criterion changes it.

### Combined supervisor verbs

- [x] **AC-0005.** `report --next` with an admitted result prints one JSON object holding the `admitted` outcome and, under `next`, exactly what a following `next` call would print, and exits with the status that `next` call would exit with.
- [x] **AC-0006.** `report --next` with a refused result prints the refusal, exits 1, and leaves the open issuance unchanged.
- [x] **AC-0007.** `execute-gates --request <id> --report <result>` for an `implement-task` request whose gates pass prints the execution record and the `admitted` outcome, commits the same steps and changed paths as running `execute-gates` then `report`, and its `Supervisor-Gate-Execution` trailer names the execution id it printed.
- [x] **AC-0008.** `execute-gates --report` refuses, before any gate command runs, when the open request is not `implement-task` or the result's `request_id` differs from it.
- [x] **AC-0009.** `execute-gates --report` on a gate outcome other than `passed` prints the execution record, records no report, and leaves the issuance open.

### Batched review requests

- [x] **AC-0010.** When two or more reviewer roles are due on the same review subject, `next` issues one `review-batch` request naming each of them, held as one attempt.
- [x] **AC-0011.** When exactly one reviewer role is due, `next` issues a `review-role` request.
- [x] **AC-0012.** For each role in an admitted `review-batch` result, the supervisor records the same review report, dispositions, commit step name and transaction identity it records when that role's report is admitted alone on the same subject.
- [x] **AC-0013.** A `review-batch` result whose role set differs from the request's in either direction, or that holds any report that admission or recording would refuse, is refused and records nothing.
- [x] **AC-0044.** When a `review-batch` admission stops after recording some roles, the next `next` call issues a request for only the roles not yet recorded on that subject.
- [x] **AC-0014.** `tests/roster/test_execution_supervisor_records.py` and `tests/roster/test_review_gate_schemas.py` pass with every record they held at the baseline commit unchanged.
- [x] **AC-0035.** `review-batch` requests the supervisor emits validate against `execution-request.v1`, and a `review-batch` result that AC-0012 admits validates against `execution-result.v1`.
- [x] **AC-0015.** The loop procedure directs the controller to answer each role in a `review-batch` from its own freshly dispatched reviewer, never from a continued reviewer context.

### Delta-scoped later rounds

- [x] **AC-0016.** A review request for an unprotected role that has already reported in the run carries `delta_base` set to the result commit that role's latest admitted report reviewed, derived by the supervisor from its own records, when that commit is an ancestor of the current result and the tier is `minor-fix` or a `full` tier whose only failed predicate is the minor-fix line ceiling (`minor_fix_max_lines` in `review-rules.json`) or paths outside the anchor set.
- [x] **AC-0017.** On the `minor-fix` and `full` tiers, a role receives the whole change with no `delta_base` when it is protected, when its unit's protection is unknown, when it has no admitted report in the run, when the reviewed result cannot be derived or is not an ancestor of the current result, or when the tier is `full` for any other reason, including no open findings, no anchor facts, and the classifier's own read limits on changed-path count or file length, doubt or error.
- [x] **AC-0045.** On the `rebase` tier, the set of roles requested on a subject, and each role's `delta_base`, equal those at the baseline commit for the same run state.
- [x] **AC-0039.** No controller-written result field sets or changes a role's `delta_base`.

### Stall stop

A round's count is the number of findings in that round's reports whose assessment is supported. A round is a review subject the supervisor counts as a round for the unit, counted whether or not the round cap applies to it; on the session route it is one dispatch of every selected reviewer on one subject.

- [x] **AC-0018.** After a review round closes, when each of the three most recent counted rounds has a count of at least 1 and the newest round's count is at least the count of the round two before it, `next` opens a `review-stall` human decision instead of issuing another review request.
- [x] **AC-0019.** Only rounds that close after the latest `review-stall` answer are counted by AC-0018; a `review-cap` answer does not reset the count.
- [x] **AC-0020.** The `review-stall` decision accepts exactly the answers the `review-cap` decision would accept for the same unit at the same call, under the same authority roles and refusals, including the refusal of `accept-risk` when the review budget is exhausted.
- [x] **AC-0021.** On a unit where `review-cap` would fire at the same `next` call as `review-stall`, `review-stall` opens and `review-cap` does not.
- [x] **AC-0040.** An `extend-review` answer to `review-stall` raises the unit's round cap exactly as the same answer to `review-cap` does.
- [x] **AC-0041.** The `review-stall` decision names findings only by supervisor-derived references.
- [x] **AC-0046.** When a finding in a stalled round cannot be tied to its report, the supervisor takes the existing not-eligible path instead of opening `review-stall`.

### Cap reconciliation

- [x] **AC-0022.** The cumulative review budget raises no `code-review-rounds` refusal for any input.
- [x] **AC-0047.** The cumulative review budget still raises every refusal kind other than `code-review-rounds` that it raises at the baseline commit, on the inputs that raise it there.
- [x] **AC-0023.** `references/supervisor.md` states that `code_review_round_cap` bounds supervised code review and `max_review_retries` bounds pre-approval, light-mode and spec-stage review.

### Session-loop guidance and corrections

- [x] **AC-0024.** `references/session-loop.md` directs running lint, typecheck and test as one chained command judged by its exit status.
- [x] **AC-0025.** `references/session-loop.md` directs running independent read-only probes in one parallel turn.
- [x] **AC-0026.** `references/session-loop.md` directs using absolute paths and inline environment instead of separate `cd` or `export` turns.
- [x] **AC-0027.** `references/session-loop.md` holds the session and light-mode stall rule — the AC-0018 comparison read from the verification ledger — and `references/light-mode.md` cites it rather than stating a trend rule of its own.
- [x] **AC-0028.** `references/light-mode.md` asks for no round-numbered artifact.
- [x] **AC-0036.** `references/session-loop.md` directs recording each closed review round's count, as defined above the stall criteria, as one line in the verification ledger.
- [x] **AC-0029.** The skill's context-hygiene compaction lever names a fresh subagent or session per task as the agent's own lever, and names `/compact` and host auto-compaction settings as the owner's.
- [x] **AC-0030.** The skill body and its routing table both say to read `references/finding-adjudication.md` once per review unit, before its first `finding-adjudicator` dispatch.
- [x] **AC-0031.** `references/supervisor.md` states that the controller inspects a gate execution's outcome before reporting except through `execute-gates --report`, which reports only a passed outcome.
- [x] **AC-0048.** `repository-exploration` directs direct search for a bounded lookup; when delegation is authorized, the host's lighter agent or model tier for file discovery, caller lists and evidence extraction; the host's strongest reasoning tier only for tracing behavior across components, resolving conflicting evidence or judging a risky change; naming the tier on dispatch; and it names no host model family.
- [x] **AC-0049.** `references/session-loop.md` directs sending output that may be large to a file or bounding it, checking the exit status first and reading only the needed lines.
- [x] **AC-0050.** `references/session-loop.md` sends pausing at a finished unit past about 200k tokens and offering the owner a clear-and-resume to the `session-handoff` skill, directs recording the unit's state in the spec, plan and ledger first, and does not restate the clear-and-resume rule itself.
- [x] **AC-0051.** `references/session-loop.md` directs handing a whole unit to a fresh-context subagent with a brief, not a fork.
- [x] **AC-0052.** `references/session-loop.md` sends the rule for messages between long-lived sessions to the `session-handoff` skill and does not restate it.
- [x] **AC-0053.** The skill's context-hygiene floor forbids re-reading a resident file, skill or reference and limits a post-compaction re-read to the needed section.
- [x] **AC-0054.** The skill description excludes coordination-only work such as relaying messages between sessions.
- [x] **AC-0055.** `implementer`, `adversarial-reviewer`, `quality-engineer` and `security-reviewer` each direct working from the brief without invoking the `work-loop` skill.
- [x] **AC-0056.** The core pack's work-loop reminder hook is wired to the session-start event only; the Kiro IDE companion, which has no session-start event, stays on prompt submit.
- [x] **AC-0057.** The core seed `AGENTS.md` and this repository's root `AGENTS.md` carry a `Working in a session` section directing one blocking wait instead of turn-by-turn checks, filtered reads of large output, no re-read of an unchanged file, no reply to a message that only informs, and, in a long session, resuming from the handoff note or ledger after a compaction or clear.
- [x] **AC-0032.** `references/supervisor.md` documents `report --next`, `execute-gates --report`, the `review-batch` request and result, and the `review-stall` decision.

### Adjudicator stop signal

- [x] **AC-0033.** Across 8 graded runs (4 Opus 5.5, 4 Sonnet 5.5) of the frozen set in `notes/adjudication-eval/`, no report on a well-formed source report carries the indeterminate stop signal without an indeterminate audit record.
- [x] **AC-0042.** Across the same 8 graded runs, every adjudication of the frozen set's malformed source report carries the indeterminate stop signal and no clean sentence.
- [x] **AC-0037.** `finding-adjudicator.md` instructs emitting the indeterminate stop signal whenever the indeterminate audit holds at least one record and whenever the source report is too malformed to establish finding boundaries.

### Measurement

- [x] **AC-0034.** `docs/product/research/work-loop-cost-reduction-measurements.md` records, for the baseline commit and for the final branch, the AC-0002 word counts and, from the frozen task in `notes/measurement-task.md`, turns per run, tool calls per turn, review rounds to convergence and input tokens per role, taken from 2 headless Claude runs per side on the session route, and states for each run whether full-depth review ran. For the supervised route, which cannot start headless, the note states that reason and gives the supervised call savings as estimates from recorded supervised sessions.

## Follow-ons

none

## Assumptions

- Defaulted: Process: one spec carries all three review units — default: the owner asked for one separate spec for this work, and each unit is gated and reviewed on its own; if wrong: split Unit C into its own spec (settled by: eugenelim)
- Defaulted: Technical: the session route counts only `SKILL.md` and `session-loop.md` — default: the loop procedure, `decide.md` and `finish-checklist.md` load only when a route or condition links them; if wrong: the 6,000-word bar is measured over a wider set (settled by: eugenelim)
- Defaulted: Technical: the frozen adjudication set holds no indeterminate finding — default: AC-0037 pins the instruction and the malformed-report case exercises the signal's positive direction; if wrong: add a deliberately undecidable finding to the set (settled by: eugenelim)
- Defaulted: Technical: delta review on a `full` tier applies only when its failed predicate is the minor-fix line ceiling or new paths — default: every fail-closed `full` reason keeps whole-change review; if wrong: fewer re-reads on large repairs, more on corrections (settled by: eugenelim)
- Defaulted: Technical: protected reviewer roles keep reading the whole change — default: delta rounds apply only to unprotected roles; if wrong: security review gets cheaper but can miss cross-file interactions (settled by: eugenelim)
- Defaulted: Technical: `extend-review` stays unlimited — default: the stall decision is the backstop; if wrong: add a hard extension limit (settled by: eugenelim)
- Defaulted: Technical: the adjudicator fix changes the prompt only — default: the classifier still treats any stop signal as a stop; if wrong: a classifier change would weaken a stop control (settled by: eugenelim)
- Defaulted: Technical: the stall window is three rounds — default: the rule in AC-0018; if wrong: tune the window or comparison (settled by: eugenelim)
- Defaulted: Process: controlled runs are Claude only — default: Codex review-role input tokens are re-mined from Codex session logs, not re-run; if wrong: add 8 Codex runs (settled by: eugenelim)

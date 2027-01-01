# Spec: Supervisor self-describing output

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** none
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** service
- **Risk triggers:** structural-interface

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` define completion. `Durable Outputs` is also protected
> after approval: changing it needs an amendment. `Outcome`, `What Changes`,
> `Follow-ons` and `Assumptions` are working material.

## Outcome

A controller driving a supervised work-loop run, on any model, reads its next action from the supervisor's own answer instead of interpreting reference tables. A `--json` flag after any verb, a malformed result envelope, a `status`, `next` or `report --next` answer, and an undispatchable reviewer each resolve from the output or from one pointer, with no retry and no guess.

## What Changes

- Every `work-supervisor.py` verb accepts `--json` after the verb — `scripts/work-supervisor.py`
- `status`, `next`, and the `next` part of `report --next` carry a one-line `route` naming the next action — `scripts/work-supervisor.py`
- `references/session-resumption.md` carries the routing table below row for row, held equal to the script's strings by a pin test
- `invalid-result` for a malformed result envelope names the failing field — `scripts/_supervisor_loop.py`
- The single-agent fallback section points an undispatchable reviewer role at the existing reviewer rule — `references/supervisor-mode.md`
- The reference documents describe `--json` and `route` — `references/supervisor.md`, `references/state-schema.md`
- One eval case covers the undispatchable reviewer — `evals/evals.json`
- The `core` pack ships these as one patch release — `pack.toml`, `.claude-plugin/plugin.json`, one changelog fragment

Paths above are under `packs/core/.apm/skills/work-loop/` except the release files.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface reference | `--json`, `route` and the refusal text change what a controller reads | `packs/core/.apm/skills/work-loop/references/session-resumption.md`, `supervisor.md`, `state-schema.md`, `supervisor-mode.md` | implementing task | pin tests on the four files and on the script's route strings | the four files and the script agree |
| Release history | non-cosmetic `core` pack change | `docs/product/changelog.d/` fragment | implementing task | the release checker and the fragment | the fragment names the shipped version |
| User guides | none: guides name `status --json` only as the first command, which stays true | none | none | none | none |
| Decision record | none: no decision is made or reversed | none | none | none | none |

## Agent Rules

### Always do

- Keep every refusal `code`, every exit code, and every accepted argument as it is; the only changes are refusal detail text for a malformed result envelope, the added `route` key, and `--json` accepted after every verb.
- Say what a field must be; never quote what the controller sent.

### Ask first

- Adding a verb, a refusal code, or any answer key other than `route`.
- Any change to `review-artifact.py` or `dispatch.py`.

### Never do

- Add `result_template`, `explain`, a per-code `remedy` field, a section index for `supervisor.md`, or an `ingest` command.
- Add a new module: the change stays inside the existing scripts and references.

## Testing Strategy

- **`--json`, `route`, and `status --check` (AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007)** use TDD through `main(argv)` on the supervisor test harness, because each is a deterministic answer over a run state. Git-backed cases run under `WORK_SUPERVISOR_INTEGRATION=1`; string and length checks are ungated unit tests.
- **The `invalid-result` detail (AC-0008, AC-0009)** uses TDD at `_validate_result` and `loop.report`, because the detail is a pure function of the envelope sent.
- **The routing table, the fallback pointer and the eval case (AC-0010, AC-0011, AC-0012)** use goal-based pin tests that parse `session-resumption.md`, `supervisor-mode.md` and `evals/evals.json`.
- **Release (AC-0013, AC-0014)** uses goal-based checks: `tools/check-core-release.py` and a read of the fragment's `[[packages]]` entry.

## Acceptance Criteria

### Routing table

The first matching row, top to bottom, gives the `route` string. `<code>` and `<owner>` are the refusal's own fields. "Refusal" means a non-empty top-level `refusal`; "request" means a non-null `request`.

| Order | Verb | Shape | `route` string |
| --- | --- | --- | --- |
| 1 | status | published record with `publication.status` `stale` | `Published completion is stale: bound content changed after it; nothing resumes this run.` |
| 2 | status, next | cap: `status` on a non-terminal run with no publication record and `retry_count` at or above the retry cap; `next` with the `retry-cap` human decision | `Retry cap reached: stop and surface it; no replan or approval resets it.` |
| 3 | status, next | refusal with code `recovery-leftovers` | `Remove or restore the paths the refusal detail names, then run next.` |
| 4 | status, next | any other refusal | `Refused (<code>, owner: <owner>): see supervisor.md, Refusals and their owners.` |
| 5 | status | pending regenerate step | `Run next: it commits the pending regenerate step.` |
| 6 | status, next | terminal, including a current published record | `Run status --check, then the Finish checklist and PR.` |
| 7 | status, next | any other `human-decision` request | `Read this request's reason under Human decisions in supervisor.md: a named human answers some; for the rest fix the cause, then run next.` |
| 8 | status | any other request | `Run next and answer the request it issues.` |
| 8 | next | any other request | `Do what supervisor.md, Request kinds says for this kind, then report the result with report <spec-dir> <result.json> --next.` |
| 9 | status | none of the above | `Run next.` |

### Criteria

- [x] **AC-0001.** Each of the 11 `work-supervisor.py` verbs (`start`, `park`, `gates`, `execute-gates`, `commit-record`, `correct-task`, `run-concurrent`, `next`, `report`, `status`, `resolve-effect`), given `--json` after the verb from a run state, prints the same stdout and exits with the same code as the same call without it from an identical run state.
- [x] **AC-0002.** Every `status` answer — a run view, a refused run view, a pending-step view, a published-record view, or a top-level refusal — carries the `route` the routing table gives for its shape.
- [x] **AC-0003.** Every `next` answer — a request, a `human-decision` request, a terminal answer, or a refusal — carries the `route` the routing table gives for its shape.
- [x] **AC-0004.** A `report --next` answer carries under `next` the `route` the routing table gives a `next` answer of that shape, and no top-level `route`.
- [x] **AC-0005.** No answer other than those of AC-0002, AC-0003 and AC-0004 carries a `route`: not a usage error (exit 2), and not an answer of `start`, `park`, `gates`, `execute-gates`, `commit-record`, `correct-task`, `run-concurrent`, `resolve-effect`, or `report` without `--next`, and not a `report --next` answer whose report part is refused.
- [x] **AC-0006.** Every `route` is 160 characters or fewer, and no text in it is taken from a refusal's `detail`.
- [x] **AC-0007.** `status --check` exits 0 for a terminal run or any published-record view; otherwise 3 when `retry_count` is at or above the retry cap; otherwise 1 for a refusal; otherwise 0.
- [x] **AC-0008.** `report` refuses a malformed result envelope with `invalid-result` and a detail naming the failing field and its required form, for each of: a result that is not a JSON object, a `schema_version` the check rejects (any value not equal to 1 under Python equality, so `true` and `1.0` still pass), and a `request_id`, `run_id` or `kind` that is not a non-empty string.
- [x] **AC-0009.** The AC-0008 detail contains no non-empty value the controller sent, except where that value falls inside the detail's fixed field name and required-form text.
- [x] **AC-0010.** `references/session-resumption.md` holds the routing table above, row for row, with its first-match statement.
- [x] **AC-0011.** `references/supervisor-mode.md` § Single-agent fallback sends an undispatchable reviewer role to `loop-procedure.md` § Step 4. REVIEW and the `fallback` and `mandatory_when` fields of `review-rules.json`, and contains none of `BLOCKED`, `stop readiness`, `loud blocker` or `named skip`.
- [x] **AC-0012.** `evals/evals.json` holds a case with the unique id `undispatchable-reviewer-follows-roster-rule`, a prompt with an undispatchable reviewer role, a non-empty `expected_output` and non-empty `assertions`.
- [x] **AC-0013.** The `core` version in `pack.toml` and `.claude-plugin/plugin.json` is one patch above the version `packs/core/pack.toml` carries on `origin/main` as fetched when this criterion is checked, and `tools/check-core-release.py --base origin/main` passes.
- [x] **AC-0014.** A changelog fragment under `docs/product/changelog.d/` names `core` at the version of AC-0013.

## Follow-ons

- eugenelim: `dispatch.py` Shipped-spec refusal route — needs its packaged mirror under `packages/agentbundle/` and an `agentbundle` patch, so it is its own change.

## Assumptions

- Technical: `route` reaches a model only when its tooling prints it; models often pipe `next` output into scripts. Its effect on weaker models is unmeasured (settled by: a before-and-after run on a weaker model after release).

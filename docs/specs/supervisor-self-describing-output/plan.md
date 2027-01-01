# Plan: Supervisor self-describing output

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `status` is the one verb that already takes `--json` (`work-supervisor.py` `_parser`); every verb prints through the one `_emit` function in `work-supervisor.py`; `report --next` nests the `next` answer in the `report` branch of `_main`; `_supervisor_loop.status` and `_supervisor_publication.status` build the `status` shapes; `_validate_result` builds the envelope refusal text; tests drive `main(argv)` through `tests/skills/work-loop/supervisor_harness.py`. Named uncertainty: none.

> **Plan contract:** this is the implementation strategy. After approval, a
> change needs an amendment only when it touches the spec's protected sections.
> Execution observations go in `notes/verification-ledger.md`.

## Approach

Session-route delivery in one PR. T1 (`--json`) and T2 (`invalid-result`) are small and independent. T3 carries the risk: it writes the routing table and adds `route` to every `status` and `next` output path, plus the nested `next` of `report --next`. T4 adds the reference sentences and the eval case; T5 releases the `core` patch and rebuilds the projections. No refusal code, exit code or verb changes.

## Constraints

- `packs/AGENTS.md`: `.apm/` is the source; no test under `.apm/`; bump `pack.toml` and `plugin.json` together; load skill modules in tests by pack- and skill-qualified name; shipped pack text cites no internal records; a non-cosmetic pack update also updates the eval harness.
- Root `AGENTS.md`: `make lint-ruff lint-mypy` and `make precheck` are the local gate for `packs/` changes; projections are regenerated with `make build-self`, never edited.
- Run pytest once per test directory; a single call over `packs/core/tests` fails at collection on duplicate file names.

## Construction tests

**Integration tests:** the git-backed cases run with `WORK_SUPERVISOR_INTEGRATION=1`; a result where every new case is skipped is not a pass.
**Manual verification:** run `work-supervisor.py status <spec-dir> --json` and `next <spec-dir> --json` from the rebuilt install on a scratch run and read `route`.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Interface reference | T3, T4 | pin tests on the four reference files and the script strings | the four files agree with the script |
| Release history | T5 | release checker output, fragment | the fragment names the version |

## Design (LLD)

### Behavior & rules
Traces to: AC-0002 to AC-0007, AC-0010. Owned by: T3.

**The routing table** is the one in spec § Routing table; `session-resumption.md` step 3, retitled "Route by what `status` or `next` shows", carries it row for row, and step 1 points to it instead of ranking a refusal first. Script constants hold the strings; a pin test compares them with both tables.

Why this order: rows 1 and 2 mirror `status --check`, which returns 0 for any publication view before it compares the cap, and 3 for the cap before 1 for a refusal. `next` follows `decide`'s order, so a capped run with a standing refusal gets row 2 on `status` and the refusal row on `next`. Row 8 for `next` points at § Request kinds because `implement-task`, `run-gates` and `run-concurrent` each need a verb before `report`.

Rows are decided by value, never key presence: a non-refused `status` view always carries `refusal: {}` and `request: None`. `review-cap`, `review-stall` and the other decisions reach row 7; `review-batch` and the worker kinds reach row 8. The pin refusal and the ref-storage refusal carry no `retry_count`, so row 4 is the only row they reach. A refusal built without detail uses its code as detail; row 4's `<code>` is then the same text but is taken from `code`, which AC-0006 allows.

**Where `route` is added.** `_main` records the verb in a module-level context and clears it on entry and in a `finally`, so a later in-process call never inherits it. Once the workspace exists it records `int(implementation_retry_cap)`, converted as `status --check` converts it, inside `except (LookupError, TypeError, ValueError, ArithmeticError)`: the policy loader does not check this key, so an unreadable cap leaves the cap unset and loses only row 2. `_with_route(verb, payload)` adds `route` when the verb is `status` or `next`, the payload is not a usage error, and it is a run view or carries a non-empty top-level `refusal`. `_emit` calls it with the recorded verb, covering every `status` and `next` output path, including refusals printed before the workspace exists and the generic exception handler. The `report --next` branch calls `_with_route("next", ...)` on the nested payload; the top level prints under verb `report`, so a refused report part carries nothing.

**`invalid-result` messages** from `_validate_result`: `result must be a JSON object`; `result schema_version must be 1`; `result <field> must be a non-empty string`. The check itself is unchanged.

### Interfaces & contracts
Traces to: AC-0001. Owned by: T1.

Each of the 10 verb parsers without `--json` gains it as `store_true`, read by nothing; `status` keeps its flag. The top-level parser does not take it.

## Tasks

### T1: Every verb accepts `--json` after the verb

**Depends on:** none

**Tests:**
- TDD in `test_supervisor_step_loop.py` (integration-gated): for each of the 11 verbs, one call with `--json` and one without, each on its own fresh harness repository, print equal stdout (with the repository root replaced by a placeholder) and return equal exit codes (AC-0001). On a fresh repository `gates`, `status`, `park` and `start` answer; the rest refuse, so their refusals are compared.

**Touches:** `packs/core/.apm/skills/work-loop/scripts/work-supervisor.py`, `packs/core/tests/skills/work-loop/test_supervisor_step_loop.py`

**Done when:** the Tests cases pass, not skipped, under `WORK_SUPERVISOR_INTEGRATION=1`.

### T2: `invalid-result` names the failing field

**Depends on:** none

**Tests:**
- TDD in `test_supervisor_results.py`: a non-object, a `schema_version` of `"execution-result.v1"`, `"1"`, `2` or absent, and each of `request_id`, `run_id`, `kind` absent, empty or non-string refuse `invalid-result` with the field's detail (AC-0008); a sentinel value never appears in a detail, and a sent value of `result` or `1` appears only inside the fixed text (AC-0009). A well-formed result still passes.

**Touches:** `packs/core/.apm/skills/work-loop/scripts/_supervisor_loop.py`, `packs/core/tests/skills/work-loop/test_supervisor_results.py`

**Done when:** the Tests cases pass and the rest of that file stays green.

### T3: The routing table and `route`

**Depends on:** T1

**Tests:**
- Goal-based pin in the new `test_supervisor_self_description_guidance.py`: the table in `session-resumption.md` has the spec's ten rows (order, verb, shape) as a literal, the first-match statement is present, step 1 points to the table, and each string equals its script constant (AC-0010). A pack test does not read `docs/specs/`, so the spec-to-reference comparison is a ledger check at closeout.
- TDD, ungated, in the new `test_supervisor_route.py`: `_route_for` over synthetic payloads gives each row for its shape and verb; every constant is 160 characters or fewer and a refusal's `detail` never appears in a route (AC-0006); a usage error carries none (AC-0005).
- TDD, integration-gated, in `test_supervisor_step_loop.py`: one case per row and verb on real runs, including the pin refusal, the unsupported-ref-storage refusal and a forced internal error on `status` (AC-0002, AC-0003), and the two cap cases; in `test_supervisor_publication.py`, the current and stale publication views (AC-0002); in `test_supervisor_report_next.py`, the nested `route` on an admitted and a refusing `next`, and none on a refused report (AC-0004, AC-0005); every other verb carries none, each call right after a `status` call in the same process (AC-0005); `status --check` exits as the existing cap, refusal and publication tests assert (AC-0007); with the installed cap missing, a string `int()` rejects, infinite or NaN, `park`, `next`, `report` and `status` (without `--check`) keep their exit code and one-object output and no route is row 2's (Agent Rules: exit codes unchanged).

**Touches:** `packs/core/.apm/skills/work-loop/scripts/work-supervisor.py`, `packs/core/.apm/skills/work-loop/references/session-resumption.md`, `test_supervisor_self_description_guidance.py`, `test_supervisor_route.py`, `test_supervisor_step_loop.py`, `test_supervisor_report_next.py`, `test_supervisor_publication.py`

**Done when:** the Tests cases pass, not skipped, and the existing `status`, `--check`, `report --next` and publication cases stay green.

### T4: Reference sentences and eval case

**Depends on:** T3

**Tests:**
- Goal-based pins in `test_supervisor_self_description_guidance.py`: the fallback pointer and its forbidden phrases (AC-0011); the eval case (AC-0012); `supervisor.md` says `--json` goes after every verb and that `status`, `next` and `report --next` carry `route`; `state-schema.md` lists `route`.

**Touches:** `packs/core/.apm/skills/work-loop/references/supervisor-mode.md`, `supervisor.md`, `state-schema.md`, `packs/core/.apm/skills/work-loop/evals/evals.json`, `test_supervisor_self_description_guidance.py`

**Done when:** the pins pass and every suite that reads these files (`grep -rlE 'supervisor(-mode)?\.md|state-schema\.md|session-resumption|evals\.json' packs/core/tests tests --include='test_*.py'`) stays green.

### T5: Release and projections

**Depends on:** T1, T2, T3, T4

**Tests:**
- Goal-based: `python3 tools/check-core-release.py --base origin/main` passes and the version is the next patch above fetched `origin/main` (AC-0013); the fragment's `[[packages]]` entry names `core` at that version (AC-0014); `tests/roster/test_registry_upgrade_notes.py` stays green, since its `_RELEASED` pin is a historical floor, not the current version.

**Touches:** `packs/core/pack.toml`, `packs/core/.claude-plugin/plugin.json`, `docs/product/changelog.d/`, projections written by self-host

**Done when:** the Tests checks pass, self-host leaves no drift, and `make lint-ruff lint-mypy` and `make precheck` exit 0.

## Rollout

One `core` patch release, reversible by revert. Before push, fetch `origin/main` and re-point the version if main shipped a newer `core` patch.

## Risks

- A caller compares a whole `status` or `next` object: mitigated by the additive key and unchanged existing tests.
- Main ships `core` while this is open: T5 and Rollout re-check the version.

## Changelog
- 2027-01-01: owner eugenelim settled the three output decisions (route nested under `next` for `report --next`, the stale-publication row, route only on `status`, `next` and nested `next`) and approved delivery as one change.

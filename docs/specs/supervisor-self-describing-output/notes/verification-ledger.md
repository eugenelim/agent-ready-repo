# Verification ledger: Supervisor self-describing output

Session-route delivery. Observations only; the spec and plan are the contract.

## Spec-stage review

Reviewers: `shaping-reviewer` (spec mode) and `adversarial-reviewer` (spec mode), each in a fresh context, over the working copy of `spec.md` and `plan.md`.

- Review round 1 (subject: first draft): 10 supported.
  - Shaping H1: the routing table lived only in the plan, so AC-0002, AC-0004 and AC-0011 were circular. Fixed: the table is contract in spec § Acceptance Criteria › Routing table.
  - Shaping M1: the `status --check` criterion had no baseline. Fixed: AC-0007 states the exit mapping.
  - Shaping M2: the fallback pointer and the eval case had no criterion. Fixed: AC-0011 and AC-0012.
  - Shaping L1: AC-0001 now fixes an identical starting state. Shaping L2: the unrelated Never-do line is deleted.
  - Adversarial 1: row 8 (next) ignored the verbs `implement-task`, `run-gates` and `run-concurrent` need. Fixed: the string points at `supervisor.md` § Request kinds.
  - Adversarial 2: a refused report part of `report --next` was uncovered. Fixed in AC-0005.
  - Adversarial 3: T1 now names twin fresh repositories and which verbs answer or refuse.
  - Adversarial 5, 6, 7: old AC-0003 is cut as a duplicate of the table; AC-0006 now reads "no text taken from `detail`"; AC-0008 names Python equality.
  - Adversarial 4 (unreadable cap vs `--check` double print): closed with the wrong reason. It claimed the loader checks the cap, which round 2 refuted.
- Review round 2 (subject: round-1 repairs): 2 supported.
  - Both reviewers: the policy loader range-checks only `max_concurrent_attempts`, `reprojection_bound` and `attempt_timeout_seconds` (`_supervisor_admission.py` `_POLICY_RANGES`), not `implementation_retry_cap`. Origin: prior-round repair. Fixed: the guarded `int()` read is back, with its test.
  - Shaping L-new: What Changes no longer calls the reference the table's only home.
- Review round 3 (subject: round-2 repairs): 2 supported.
  - Adversarial nits: T3 now names a string `int()` rejects as the unreadable cap, and limits the unreadable-cap `status` cases to calls without `--check`; an unreadable cap under `--check` keeps its existing output.
  - Shaping Medium (a pack test would read `docs/specs/`): refuted by `finding-adjudicator`, because plan T3 and the test file read only inside `packs/core`.
  - Stall check over rounds 1 to 3 (10, 2, 2): not stalled, since 2 is below 10.

## Decisions during delivery

- `tests/roster/test_registry_upgrade_notes.py` `_RELEASED["core"]` is not bumped. It is a `>=` historical floor, at 5.0.13 on main while core was 5.0.17.
- A pack test may not read `docs/specs/`, so the spec table's equality with the reference table is checked at closeout.

## Implementation checks

- Touched supervisor suites (`test_supervisor_step_loop.py`, `test_supervisor_report_next.py`, `test_supervisor_publication.py`, `test_supervisor_results.py`, `test_supervisor_route.py`, `test_supervisor_self_description_guidance.py`) with `WORK_SUPERVISOR_INTEGRATION=1`: 284 passed, 4 min 40 s.
- Suites that read a touched file: work-loop 994 passed (682 gated skips); pack 194 passed; new-spec 92 passed; other directories 193 passed; roster 562 passed and 1 failed.
- The roster failure, `test_conventions_retirement.py::test_seed_is_within_its_cap_with_every_promotion_present`, is environmental. `tools/lint-agents-md.py` walks untracked local folders under `.context/` (`model-bench/`, `wt-f2p/`) whose `AGENTS.md` files break its caps. A clean checkout has none.
- `make lint-ruff lint-mypy`: pass. `tools/check-core-release.py --base origin/main`: consistent.

## Implementation review

- Review round 1, `adversarial-reviewer` (subject: working tree after self-host): 2 supported.
  - Concern 1: no test held AC-0008's `true` and `1.0` acceptance or the `report`-level detail. Fixed: two tests in `test_supervisor_results.py`.
  - Concern 2: spec, plan and ledger closeout were missing. Answered at closeout, below.
- Review round 1, `quality-engineer` (same subject): 5 supported.
  - Concern 1: the unreadable-cap test compared only exit codes on a repository where row 2 was unreachable. Fixed: a whole-output comparison on a fresh repository, plus a capped, refused run where a sound cap gives row 2 and a bad cap gives the refusal row.
  - Nit 2: `--json` was compared only on an unstarted repository. Fixed: `status` and `next` are also compared on a started run.
  - Nit 3: nothing failed if the routing-context reset was removed. Fixed: a test pre-sets the context and asserts it is empty after a call.
  - Nit 4: route oracles were copied and unbounded. Fixed: one shared parser, bounded to step 3, in `supervisor_support.py`; the report-next literal is built from the script constant.
  - Nit 5: a test name claimed all `--check` branches. Renamed.
- Touched suites after these fixes: 293 passed, 3 min 46 s. Three untouched step-loop tests failed once under 8 workers and passed alone (8 of 8) and in the 6-worker run.
- Review round 2, `quality-engineer` (subject: the round-1 test fixes): Clean — ready to commit.
- Review round 2, `adversarial-reviewer` (same subject): 0 defects in the test changes; its one remaining item was this closeout.

## Closeout

- Spec routing table against `session-resumption.md` step 3: 10 of 10 rows equal (order, verb, shape, string) (AC-0010).
- `core` is 5.0.18 in `pack.toml` and `plugin.json`, one patch above fetched `origin/main` (5.0.17); `check-core-release.py --base origin/main` is consistent (AC-0013). Fragment `8a901ed5-587f-43df-8e1a-2b151ae416e0.md` names `core` 5.0.18 (AC-0014).
- AC-0001 to AC-0009, AC-0011 and AC-0012 are held by the touched suites (293 passed) and the guidance pins.
- `make precheck`: exit 0 (self-host clean, core release consistent, bandit clean). `make lint-ruff lint-mypy`: pass.

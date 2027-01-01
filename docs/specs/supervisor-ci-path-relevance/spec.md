# Spec: Supervisor suites run only when a pull request can change them

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** none
- **Brief:** none
- **Discovery:** none
- **Contract:** none
- **Shape:** integration
- **Risk triggers:** security-boundary, structural-interface

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` are what a completion gate reads, and an amendment
> changes them. `Outcome`, `What Changes`, `Durable Outputs`, `Follow-ons` and
> `Assumptions` are working material an author corrects in place.

<!-- Mode: full (work-loop). It changes which checks guard a pull request (a governance surface) and adds a tools module. -->

## Outcome

A pull request that cannot change the execution supervisor no longer waits on its supervisor test jobs: 7 Linux job definitions (9 check runs, because the crash corpus runs in 3 shards) and 12 Windows legs. On PR #1842 (two lockfiles) those jobs used 180 of 217 job-minutes. On PR #1841 (new-spec skill and docs) they used 276 of 331. One smaller saving rides along: Windows jobs skip PRs that touch only the JavaScript site.

Every push to `main` still runs the 7 Linux supervisor job definitions. It still runs the 12 Windows legs unless the push touches only `docs/**`, `Makefile` or `*.md`, as today.

## What Changes

- A new stdlib script, `tools/supervisor_ci_relevance.py`, reads the pull request's changed paths and prints `supervisor=true` or `supervisor=false`. It holds the relevance list: every path a supervisor job's commands read.
- `catalogue-tooling-ci-gates.yml` gains a `supervisor-changes` job. Its 7 Gate A-supervisor jobs skip only when that job succeeded and reported `false`.
- `build-check-windows.yml` gains the same job. Its `supervisor-windows` matrix (12 legs) skips on the same condition. The `make build-check (windows)` summary treats a skipped matrix as passing only on that condition.
- Both workflows gain a `workflow_dispatch` trigger with no inputs: a manual run on any branch runs every supervisor suite, for when a skip is in doubt.
- `build-check-windows.yml` ignores `web/**` and `docs-site/**` on `pull_request` only. Those folders hold only the JavaScript site.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Maintainer procedure | The workflow comments name the relevance script and the rule for its list | `.github/workflows/catalogue-tooling-ci-gates.yml`, `.github/workflows/build-check-windows.yml` | eugenelim | The comment names `tools/supervisor_ci_relevance.py` | The comment is present |
| Current architecture | none: the required checks and gate topology are unchanged | none | eugenelim | none | none |

## Agent Rules

### Always do

- Fail toward running. An unreadable diff, a missing SHA, a script error, or a changes job that did not succeed all run the supervisor suites.
- On any event other than `pull_request`, the changes job reports `true`. Workflow-level trigger filters on `push` stay as they are today.
- Count both sides of a rename or copy against the relevance list.
- Keep the check names, so branch rules and dashboards see the same names.

### Ask first

- Any change to the five required checks in `build-check.yml`.
- Removing a path from the relevance list.

### Never do

- Count a skipped supervisor matrix as passing unless the changes job succeeded and reported `false`.
- Add a third-party action or package for path detection.
- Splice `${{ }}` into a `run:` body of the changes job.

## Testing Strategy

- Relevance decision: TDD against a real temporary git repository, because the behavior is the script's reading of `git diff`.
- List completeness: a roster test reads every pytest path from the supervisor jobs and checks the script counts it as relevant.
- Workflow wiring: text checks in the existing roster test and the Windows-workflow audit, plus mutations that remove each skip guard's success check.
- Workflow syntax: `actionlint` and `zizmor`, locally when available and in the always-run `ci-security` workflow.
- `codeql.yml` is unchanged: `tools/test-codeql-workflow.py`, which the required gate runs, pins its trigger surface for ADR-0017.

## Acceptance Criteria

- [x] **AC1** — The script prints `supervisor=false` for a pull request whose changes lie only outside the relevance list. It prints `supervisor=true` when a changed path is under the list, including a file renamed from inside the list to outside it. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC2** — The script prints `supervisor=true` for a non-PR event, a missing base or head SHA, a diff git cannot compute, and an unexpected error. Its stdout is exactly one `supervisor=` line, even when a changed path holds a newline. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC3** — Every pytest path in the 7 Linux supervisor jobs and the Windows matrix is on the relevance list. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC4** — Each of the 7 Linux jobs and the Windows matrix needs its changes job and skips only when that job's result is `success` and its output is `false`. The changes job checks out full history with `persist-credentials: false` and passes the SHAs through `env:`. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC5** — `make build-check (windows)` fails when the matrix is skipped without a successful `false` from the changes job. Proof: `python3 tools/test-build-check-windows-workflow.py`.
- [x] **AC6** — The supervisor jobs and the Windows summary keep their current check names. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC7** — `build-check-windows.yml` ignores `web/**` and `docs-site/**` on `pull_request`. Proof: `tests/roster/test_supervisor_ci_shards.py`.
- [x] **AC8** — Both workflows declare `workflow_dispatch`, so a manual run forces every supervisor suite. Proof: `tests/roster/test_supervisor_ci_shards.py`.

## Follow-ons

- Skipping CodeQL on pull requests with no Python. ADR-0017 fixes its trigger surface (no `paths:` allowlist, pinned by `tools/test-codeql-workflow.py`), so it needs a decision under that ADR; the saving is about 2 to 3 job-minutes per pull request.
- Skipping parts of the required `gate-main` on lockfile-only pull requests. It changes a required gate, so it needs its own decision.

## Assumptions

- Accepted gap: `test_supervisor_launcher.py` searches all of `packs/core/.apm` for `fixture_launcher*`. Listing that whole tree would run the suites on every core skill edit, the case this change exists to skip. A PR adding such a file elsewhere in the core pack would be caught by the push to `main`.
- Accepted risk: the changes job runs the pull request's own copy of the script and workflows, so a PR can weaken its own skip decision. It could already delete the jobs, and none is a required check. The push to `main` runs the suites with the merged script, and the roster tests for AC1 to AC4 run in `gate-catalogue-tests` on every PR.

- Defaulted: the relevance list also holds `packages/agentbundle/**`, `packages/credbroker/**` and root `pyproject.toml`, although no supervisor suite imports them directly — default: keep them, because the jobs install them; if wrong: those pull requests run the suites needlessly.

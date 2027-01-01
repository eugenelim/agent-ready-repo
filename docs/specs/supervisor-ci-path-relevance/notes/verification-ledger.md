# Verification ledger: supervisor-ci-path-relevance

## Evidence behind the outcome

- PR #1842 head run (2026-12-31): 217 job-minutes, of which 180 were the 12 `supervisor-windows` legs and 6 the other Windows jobs. Changed files: `web/package-lock.json`, `docs-site/package-lock.json`.
- PR #1841 first push (`c88c12e9a`): 331 job-minutes, of which 219 were Windows supervisor legs and 57 the 9 Linux Gate A-supervisor checks. No changed file under the work-loop skill or its tests.
- Required checks on `main` (branch protection API): `make build-check`, `gate-main`, `gate-sast`, `gate-export-boundary`, `gate-credbroker`.

## Pre-execution review

- Shaping review round 1 (spec working tree, 2027-01-01): 9 findings (3 Major, 5 Minor, 1 Nit), all accepted and applied: relevance list gains the records job's inputs; AC3 list completeness; Linux skip requires a successful changes job; checkout and env pinned; AC5 split into AC7 and AC8; push claim narrowed; Never-do reworded; AC6 check names; self-protection recorded.
- Security review round 1 (spec working tree, 2027-01-01): 3 findings (2 Concern, 1 Nit). Renames: applied (`--no-renames`, AC1 case). Self-judging script: accepted risk, recorded in spec Assumptions. Single stdout line: applied (AC2).
- Review round 1 (subject: spec draft): 12 supported.
- Shaping review round 2: 3 findings (1 Minor, 2 Nit), all applied: Always-do narrowed to what the change controls; AC8 names the `paths-ignore` replacement; job counts use one unit.
- Security review round 2: `Clean — ready to commit.`
- Review round 2 (subject: spec revision 2): 3 supported. Editorial-only fixes; no further pre-execution round. Owner authorization to build: the request "yes" on 2027-01-01.

## Implementation review

- Security review round 1 (subject: diff at 2027-01-01): `Clean — ready to commit.`
- Quality review round 1: 4 concerns, all applied: a stderr log line per decision; `workflow_dispatch` on both workflows as the manual full-run route; the completeness test reads every path-shaped token in the jobs; each non-test input and every ancestor conftest and pytest config file is pinned (adds `tests/conftest.py`, `pytest.ini`, `tox.ini`, `setup.cfg`, `.gitattributes`).
- Adversarial review round 1: 1 blocker, 1 concern, 1 nit. Blocker sustained (`tools/test-codeql-workflow.py` exits 1 on the `paths:` allowlist, ADR-0017 posture): CodeQL change reverted, AC8 dropped, recorded as a follow-on. Concern: already fixed by the quality round. Nit: recorded as an accepted gap in spec Assumptions.
- Review round 3 (subject: implementation diff 1): 6 supported.
- Quality review round 2: 1 nit (no test pins the manual-run trigger), applied: AC8 roster test.
- Adversarial review round 2: 1 blocker, 2 concerns, all applied: `workflow_dispatch` brought into the contract (What Changes, AC8, plan T2) and moved above the Windows `permissions:` comment; plan T2 names only existing criteria; the plan points to the script for the relevance list and gains a changelog entry.
- Review round 4 (subject: implementation diff 2): 4 supported.
- Adversarial review round 3: `Clean — ready to commit.` Quality round 2 nit applied; security round 1 clean on the implementation.
- Review round 5 (subject: implementation diff 3): 0 supported.

## Final verification

- `tests/roster/test_supervisor_ci_shards.py`: 39 passed, about 5 s.
- `tools/test-build-check-windows-workflow.py`: 23 mutations caught; posture OK.
- `tools/test-codeql-workflow.py`: posture OK (codeql.yml unchanged).
- `actionlint`, `zizmor --min-severity high`, `tools/check-zizmor-excessive-permissions.py`, `make lint-ruff lint-mypy`, `make precheck`, `tools/lint-ci-parity.py`, `tools/lint-pack-test-boundary.py`: all pass.
- `tools/test-all.py`: 1 of 23 fails locally, only in the docs lint reading ignored `.context/` benchmark snapshots on this machine; not in a clean checkout.

# Plan: Supervisor suites run only when a pull request can change them

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `gate-sast`'s `Detect whether SAST-relevant files changed` step in `.github/workflows/build-check.yml` (fail-closed `git diff` relevance); `tests/roster/test_supervisor_ci_shards.py` (pins the supervisor jobs); `tools/test-build-check-windows-workflow.py` (pins the Windows summary and mutates it).

## Approach

One stdlib script owns the path list and the decision, so the two workflows cannot drift apart. A cheap Ubuntu job in each workflow runs it and exposes one output. Each supervisor job skips only when the changes job succeeded and said `false`; every other state runs the suites.

## Constraints

- `tools/` additions are pure-stdlib Python (`tools/AGENTS.md`).
- GitHub `paths` filters apply to a whole workflow, so a per-job skip needs a job-level `if:`.
- The records job also runs `tests/roster/test_concurrency_records.py`, which reads `contracts/delivery/` and collects under `tests/roster/conftest.py`.
- No new roster module: the new cases go in `tests/roster/test_supervisor_ci_shards.py`, which `gate-catalogue-tests` already collects under the required `make build-check`.

## Design (LLD)

### Behavior & rules

The relevance list lives only in `tools/supervisor_ci_relevance.py` (`RELEVANT_DIRS`, `RELEVANT_FILES`), matched as a directory prefix or an exact file. Its rule: every path a supervisor job's commands read, every `conftest.py` and root pytest config pytest loads for those tests, what the jobs install, `.gitattributes`, and the decision's own script and workflows. The roster tests derive and check that rule.

Script interface: `python3 tools/supervisor_ci_relevance.py --event EVENT --base SHA --head SHA`. It reads `git diff --name-only -z --no-renames BASE...HEAD`, so a rename lists both paths. It prints exactly one line, `supervisor=true|false`, after deciding, sends diagnostics to stderr, and always exits 0.

### Interfaces & contracts

The changes job in each workflow:

- `actions/checkout` with `fetch-depth: 0`, `filter: blob:none` and `persist-credentials: false`.
- One step with `id: decide`, env `EVENT_NAME`, `BASE_SHA`, `HEAD_SHA`, running the script with `>> "$GITHUB_OUTPUT"`.
- Job output `supervisor: ${{ steps.decide.outputs.supervisor }}`.

Each supervisor job:

```yaml
needs: supervisor-changes
if: ${{ !cancelled() && (needs.supervisor-changes.result != 'success' || needs.supervisor-changes.outputs.supervisor != 'false') }}
```

The Windows summary maps a legitimate skip to `success` in its env, leaving the pinned guard body unchanged:

```yaml
SUPERVISOR_RESULT: ${{ (needs.supervisor-windows.result == 'skipped' && needs.supervisor-changes.result == 'success' && needs.supervisor-changes.outputs.supervisor == 'false') && 'success' || needs.supervisor-windows.result }}
```

## Tasks

### T1: The relevance script decides correctly against a real git repository

- **Tests:** roster cases for AC1, AC2 and AC3 in `tests/roster/test_supervisor_ci_shards.py`, each building a temporary git repository.
- **Done when:** the cases pass, and fail against a stub that always prints `true`.
- **Depends on:** none

### T2: Both workflows skip supervisor jobs only on a successful `false`

- **Tests:** roster cases for AC4, AC6, AC7 and AC8 (manual-run trigger); the Windows-workflow audit and new mutations for AC5.
- **Done when:** `python3 -m pytest tests/roster/test_supervisor_ci_shards.py -q` and `python3 tools/test-build-check-windows-workflow.py` pass, and `actionlint` accepts the three workflows.
- **Depends on:** T1

## Risks

- A supervisor dependency outside the list would let a breaking PR merge; the push to `main` still runs every suite, so the break shows there within one run.

## Changelog

- 2027-01-01: drafted.
- 2027-01-01: CodeQL change dropped (ADR-0017 posture test); AC8 now pins the manual-run trigger; the list gains pytest config, ancestor conftests and `.gitattributes`; the plan points to the script for the list.

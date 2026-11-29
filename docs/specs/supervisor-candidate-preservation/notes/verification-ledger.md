# Verification ledger

## Scope and authority

User requested maintained work-loop fixes on 2026-11-29. Session execution, full depth:
security boundary, public interface and persistent representation. No live adopter writes.
Base freshness: skipped because remote DNS lookup failed. Knowledge provider unavailable.
Existing dispatch has no active matching contract. Grounding identifies product-ref
architecture and existing execution/attempt/pinning tests.

## Reproduction

Disposable repository probe against base 7f9f9b1d1: _freeze included both calc.py and
pre-existing plans/unrelated.md; public status unchanged. Source gate_proof derives
all frozen-vs-HEAD entries and report_task commits them. Existing pin regeneration
requires source_digests from maintained pack source at HEAD, absent in adopters.

## Reviews and verification

All implementation reviews are clean and required checks are complete.

## Pre-execution reviews, first pass

Shaping reviewer (Draft spec): Concern — migration did not constrain policy changes.
AC-4 allowed manifest replacement; unchanged counters do not prevent raised policy limits,
and ADR-0154 permits result_authority changes only through regeneration. Accepted: AC-6
now requires identical supervisor-policy.json and review-rules.json digests.

Adversarial reviewer (Draft spec/plan): Blocker — fresh per-issuance baseline loses
failed-task edits on retry. Blocker — stub and final dirty checks still reject preserved
ambient files. Accepted both: use a stable run baseline and include those consumers.

Security reviewer (Draft spec/plan): Clean — ready to commit. Not checked: implementation
security/runtime, live adopter/host enforcement, dependency CVEs/scanners. Those remain
implementation verification obligations; no live migration is authorized.

Baseline preservation checks: 3 passed in 8.92s using escalated process metadata access.
Sandbox execution cannot read process start identity; this is an environment limitation.

## Pre-execution reviews, amended design

Shaping reviewer: Clean; unchanged-policy concern resolved, retry/stub/final baseline criteria present. Grounding gaps: none.

Adversarial reviewer: Clean — ready to commit.

Security reviewer: Clean — ready to commit. Not checked: implementation/runtime, live adopter/host enforcement, dependency CVEs/scanners; these remain implementation-gate obligations.

Implementation starts under the user’s explicit request; no additional scope approval needed.


## Implementation findings and dispositions

Adversarial reviewer, T1 first pass: two blockers. An automatic red-proof issuance
for a committed stub preceded baseline creation. An approved pre-existing stub was
excluded from its own admission. Accepted both: capture the create-once baseline at
first red proof, and retain explicitly owned baseline entries for stub admission.
The two committed/uncommitted stub regressions failed before the fix (7.64s) and
passed after it (23.35s). T1 re-review: Clean — ready to commit.

Security reviewer, T2 first pass, complete report:

> Concerns
>
> 1. Replacement siblings execute before their committed bytes are checked.
> `packs/core/.apm/skills/work-loop/scripts/migrate-supervisor.py:42-55,361-366`.
> A local writer can modify `work-supervisor.py` or `_supervisor_admission.py`,
> and the owner’s migration preview imports that code before `_target` validates
> the replacement. A disposable marker probe confirmed execution before refusal.
> This is a local trust-check bypass, not an increase in OS privileges. Fix:
> validate executable sibling bytes against the committed reviewed replacement
> before importing them, retain bytecode isolation, and prove tampered siblings
> are refused without executing.
>
> Not checked
>
> - T1 candidate-selection implementation: it was still changing during this T2 review.
> - Live adopter state and host authentication: no live migration was performed.
> - Scanner findings and dependency CVEs: scanner execution remains with the implementation gates.

Accepted: validate installed files against raw committed Git blob identities before
any sibling import, then execute a private snapshot of those verified bytes. Marker
regressions cover both modified entry and admission helpers. Security review also
identified an access-time comparison that rejected fresh valid reads; validation now
compares content identity fields and excludes access time. The final re-review below confirms the fix.

Adversarial reviewer, final documentation pass: the migration section interrupted
the existing regeneration procedure, making its continuation appear to describe
migration. Accepted: moved migration after the full regeneration discussion.

## Regression evidence

The initial candidate suite produced seven failures against the old implementation
(81.08s). Fixed candidate cases cover exact/subtree Writes, absent legacy baseline,
retry, overlap refusal, stub admission, staged index preservation, executable modes,
deletions and 6,472 unrelated plans.

Frozen-source execution and TDD regression suites: 178 passed, one failed in 557.45s.
The accelerated-clock cleanup-budget test exceeded its synthetic upper bound under
load; its isolated rerun passed in 3.24s. No production change was made for that
load-sensitive result. This is not an all-pass suite claim.

Canonical Ruff and mypy passed (158 files for mypy). Initial precheck passed;
final projection regeneration and gates will run after the security fix stabilizes.
Experience review: skipped, no visual reference or user-facing visual surface.
Frontend review: not applicable. No dependency was added.


Final candidate-preservation suite: **11 passed in 86.32s**, including both stub
regressions and the 6,472-plan case. Source was frozen before launch so concurrent
migration work could not invalidate its trusted-install fixture.

Distribution smoke: version, core render, Codex repository install, drift check and
installed migration `--help` all exited 0. Expected render and install state files
exist. This proves packaging and the CLI entry point; installed-repository migration
lifecycle behavior is covered by the migration suite. Other adapters were not driven.
Canonical Ruff/mypy passed again. A later precheck detected stale generated migration
copies during a review fix; regenerate and repeat before completion.


## Final implementation security review

Reviewer: security-reviewer. Subject: maintained candidate selection/admission,
run baseline, and migration bootstrap/apply diff after the access-time correction.
Complete report:

> Clean — ready to commit.
>
> Not checked
>
> - Live adopter migration and host authentication: no live run was changed.
> - Windows runtime behavior: source review covered the boundary; probes ran on macOS.
> - Scanner findings, dependency CVEs, and the complete regression suite: these remain
>   the implementation gates. The independent tampered-sibling probes now refuse
>   before executing either sibling.

No dependency changed. Bandit at the repository medium-severity/confidence threshold
passes; it is not a claim of a dependency CVE audit. Live adopter and Windows checks
remain outside this change's runtime evidence.


Adversarial reviewer, final portability finding: direct `os.O_NOFOLLOW` and
`os.O_NONBLOCK` access fails on supported Windows legacy-boolean runs. Accepted:
use optional flags and verify the opened file's identity before reading, retaining
the after-read identity check. A missing-constants regression exercises this branch;
native Windows execution remains unverified.

Final precheck after the bootstrap/content-identity changes: passed self-host,
core release and Bandit checks. Contract alignment: zero findings, one spec checked.
Spec metadata, changed graph pointers and priority checks passed; metadata lint
reported 116 existing repository warnings outside this changed spec. Portability
fix requires a final projection refresh and precheck repeat.


## Final adversarial review and migration evidence

Reviewer: adversarial-reviewer. Subject: full current contract, plan, documentation,
candidate consumers, migration receipt/replay and bootstrap after portability fix.
Complete report:

> Clean — ready to commit.

All supported findings were accepted and fixed; none was disputed or waived.

Migration suite: **26 passed in 146.47s**. The portable-reader delta followed that
suite's start; its absent-flags regression failed first with `AttributeError`, then
**3 focused cases passed in 6.82s** (portable reader and both malicious-import cases).
There are now 27 migration cases, all covered across these runs. Standalone migration
Ruff and mypy passed; Bandit medium/high passed. Generated copies refreshed afterward.


## Final security delta review

Reviewer: security-reviewer. Subject: final optional-flag and pre-read identity check.
Complete report:

> Clean — ready to commit.
>
> Not checked
>
> - Native Windows execution: the optional-flag behavior has regression coverage,
>   but no Windows runtime was exercised.
> - Live adopter migration and host authentication: no live run was changed.
> - Scanner results and full-suite execution: those remain the implementation gates;
>   this pass reviewed the final source delta.

Final source gates: Ruff, canonical mypy and precheck passed after the portability
fix. Both generated copies match all five changed source scripts exactly. Precheck
covers self-host consistency, core 5.0.9 release consistency and Bandit at the
repository threshold. Pack-wide tests were not run; targeted suites are listed above.
Diff whitespace check passed; changed artifacts contain no personal paths or credentials.
Distribution smoke scratch removed after recording its results.


## Quality review, first implementation pass

Reviewer: quality-engineer. Subject: final maintained implementation and tests.
Complete report:

> Blockers
>
> 1. Legacy Boolean admission lacks preservation coverage.
> `packs/core/tests/skills/work-loop/test_supervisor_candidate_preservation.py:47-60`.
> These cases use observed-gate runs, so reverting the legacy branch at
> `_supervisor_tdd.py:536` to admit every changed file would leave them green despite
> AC-0003. Fix: exercise Boolean success on retained legacy pins without
> `execute-gates`, proving owned changes land while unrelated files and index entries
> remain intact.
>
> Concerns
>
> 2. Migration preservation checks can miss rewritten working files.
> `packs/core/tests/skills/work-loop/test_supervisor_migration.py:127-151`.
> Comparing porcelain status cannot detect changed bytes in the already-untracked
> plan; the complete byte comparison covers only the run store. Fix: verify exact
> ambient-file bytes and staged entries remain unchanged through preview, apply,
> and retry.

Accepted both. Added retained legacy-pin cases with and without Writes that call
report directly, assert no execution record, and check owned commit, ambient bytes,
deletions and staged entries. Both pass (5.99s). Migration happy-path test now checks
working bytes and index separately at each transition.
These are test-only changes; the production subject remains unchanged.


## Final quality review

Both test findings are resolved. The migration happy path checks exact working bytes
and staged index entries separately after preview, apply and retry (1 passed, 6.51s).
Legacy Boolean cases pass with the actual `exec-*.json` record namespace (2 passed,
5.58s). Deliberately restoring all-change legacy admission in a disposable copy
made both cases fail on the unrelated plan being committed (5.13s).

Reviewer: quality-engineer. Subject: current production diff plus strengthened
candidate and migration preservation tests. Complete report:

> Clean — ready to commit.

Final test-only Ruff and precheck passed. Canonical mypy remains passing for the
unchanged production subject. No reviewer finding remains open.


## Completion

Retained attempt and pinning regression suites: **214 passed in 1773.85s**.
The run used a frozen source copy containing the final candidate implementation;
subsequent migration-only changes are covered by the migration suite and focused tests.
All 40 new regression cases are covered across the recorded passing runs: 13 candidate
cases and 27 migration cases. The broader execution/TDD run's one timing-sensitive
failure and its passing isolated rerun remain disclosed above.

AC-0001–AC-0003 are supported by candidate, legacy Boolean, frozen-proof and retained
attempt tests. AC-0004–AC-0006 are supported by installed-adopter migration, refusal,
crash/replay, exact-byte/index preservation and tampered-import tests. AC-0007 is
supported by the documented procedure, distribution smoke and clean independent reviews.

Core 5.0.9 metadata, changelog, evals and both generated skill copies are prepared.
Spec is Shipped; plan is Done. No release was published and no live adopter was changed.
Remote base freshness and native Windows runtime remain unverified as recorded above.

Post-closeout spec metadata, contract alignment, changed graph pointers, priority
and diff whitespace checks all passed. Metadata lint retains the same 116 existing
repository warnings. Changes are reviewed. The owner subsequently authorized PR publication, CI repair
and squash merge once green. A fresh origin/main fetch confirms the implementation
base is current; this supersedes the earlier freshness limitation.


## PR CI correction

PR #1768 initially failed the concurrency-records and permutation suites. Both
reported the same missing baseline when a new run starts with concurrent tasks
and later reaches a sequential task without Writes. A clean checkout reproduced
three roster setup errors in 118.78s. The first `run-concurrent` issuance now
captures the same create-once baseline as other first worker issuances; the
legacy no-reconstruction guard remains unchanged.

Adversarial and quality delta reviews each returned the complete report:

> Clean — ready to commit.

The legacy-missing-baseline refusal regression still passes (1 case, 1.99s).
Ruff, canonical mypy and precheck pass after projection regeneration. The same
clean-checkout concurrency roster is rerunning with the one-line correction.


Security delta review, complete report:

> Clean — ready to commit.
>
> Not checked
>
> - CI suite execution and scanners: this pass reviewed the baseline-capture delta
>   and its existing authorization, locking, and replay guards; execution remains
>   the implementation gates.

The corrected clean-checkout concurrency roster passed all 3 cases in 152.10s.


A separate pack-suite failure came from the static supervisor-consumer test: its
old allowlist rejected the newly approved standalone migration consumer. A clean
checkout reproduced 1 failure in 0.10s. The test now admits only the exact migration
script path and its exact admission/commit/execution dependency set; unknown
consumers remain forbidden. This is a contract-alignment test correction, committed
separately from the production fix. The updated test passes (1 passed, 1 integration
case skipped, 0.09s). Adversarial and quality reviewers each returned:

> Clean — ready to commit.


Catalogue CI also found the release-map test still pinned to core 5.0.8 and the
new integration suites missing from CI's literal suite list. Both failures were
reproduced in the clean checkout (2 failed, 0.14s). The map now names core 5.0.9
and its fragment, and the existing integration lane runs both new suites. The
30-minute timeout is unchanged; the budget comment distinguishes local timings
from CI measurements. Both complete roster modules passed (38 cases, 13.78s).
Adversarial and quality delta reviews each returned:

> Clean — ready to commit.


## Concurrent ownership correction

The corrected permutation run reached a distinct failure: its sequential conflict
reference writes undeclared `shared.txt`, which AC-0001 correctly excludes. A clean
checkout probe reproduced the terminal `uncommitted-changes` decision. Independent
review then confirmed concurrent ingestion still admits that same undeclared path.
AC-0001 is reopened until both paths enforce the accepted ownership boundary.

Adversarial reviewer, complete report:

> Blockers
>
> 1. Concurrent admission bypasses approved Writes.
> `packs/core/.apm/skills/work-loop/scripts/_supervisor_concurrent.py:1029-1037`.
> The ingested result includes every changed path, contradicting AC-0001 and
> ADR-0156 D7’s sequential-equivalence requirement. A bounded probe declared only
> `calc.py` but also wrote `shared.txt`; output was `outcome: landed`,
> `access_defect: None`, and `committed shared.txt undeclared`. The existing conflict
> fixture therefore exposes both a production ownership gap and a stale successful-output
> assumption. Fix: refuse concurrent output outside approved Writes before holding
> or landing it, retain full attestation and interference checks, and use a valid
> conflict/reprojection fixture while preserving identical plans, run IDs, scripted
> outputs, product/verdict comparisons, and all completion orders.

Security reviewer, complete pre-implementation report:

> Concerns
>
> 1. Concurrent ingestion admits changes outside approved task ownership.
> `packs/core/.apm/skills/work-loop/scripts/_supervisor_concurrent.py:1018–1038`.
> With an approved attesting provider, a worker can change an undeclared product path
> and have it admitted because observed-write coverage does not establish task
> authorization; no shipped provider currently exposes this route. Fix: refuse the
> entire result before holding or integration when any changed path falls outside
> valid approved exact/subtree Writes. Preserve full attestation and interference
> evidence, protected-path checks, and existing failure recovery. Keep the conflict
> fixture valid by holding an authorized concurrent result across an earlier sequential
> task that changes the same authorized path, then requiring conflict and reprojection.
>
> Not checked
>
> - Runtime execution and regression suites: this was a pre-implementation source review.
> - Deployed containment providers: none was exercised.

Accepted both; implementation follows the reviewed correction in the amended plan.


Concurrent ownership regression: the real launcher changed HEAD with undeclared
output in both modes before the fix; both cases pass after fail-closed validation
(2 passed, 5.91s). Security implementation review returned:

> Clean — ready to commit.
>
> Not checked
>
> - Regression execution and scanners: this pass reviewed the ownership fix, tests,
>   conflict fixture, and portable guidance; execution remains the implementation gates.
> - Deployed containment providers: none was exercised.

Adversarial review found a missing refusal-code scenario, reproduced in 0.20s:

> Blockers
>
> 1. New refusal reason lacks its required scenario.
> `packs/core/tests/skills/work-loop/test_supervisor_reason_codes.py:375-378`.
> Adding `outside-task-writes` to `CLOSED_REASONS` breaks the existing coverage
> invariant: the targeted pytest invocation, bounded to 60 seconds, failed with
> `no scenario drives ['outside-task-writes']` (1 failed in 0.20s). Fix: cover this
> reason through the existing scenario registry and verify its status/journal
> output without weakening the coverage assertions.

Accepted; the real scenario is added. A live-source conflict run was invalidated
by a concurrent eval edit changing its pinned installation (3 setup errors,
35.30s). No production defect is inferred from that run. Subsequent tests use a
frozen copy of the current skill and tests.


The new refusal registry and status/journal scenario checks passed (2 cases,
4.74s). Final adversarial and quality implementation reviews, covering the current
ownership check and valid conflict fixture, each returned:

> Clean — ready to commit.

Canonical Ruff, mypy and precheck passed after regenerating projections.


Targeted valid-conflict proof passed (3 tests, 119.72s): the same-plan sequential
reference plus both completion orders under both concurrent modes, retaining exact
run-ID/product/verdict comparison and required reprojection. Together with the two
undeclared-output refusal cases, this closes AC-0001's correction. The full frozen
permutation corpus and broader admission/integration/launcher runs continue as
additional regression evidence; required remote CI remains a prerequisite for merge.

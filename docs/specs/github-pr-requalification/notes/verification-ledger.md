# Verification ledger

## Plan and grounding

Full-depth session loop: security/privacy and readiness gate changes. Existing
creation/coordination spec is shipped; no active overlapping work was found.
Base freshness skipped: remote DNS unavailable, reported to user. User requested
implementation and research; no live PR mutation or host installation authorized.
Knowledge provider unavailable from prior capability discovery; no provider
content used. Scoped repository guidance and existing references govern changes.

GitHub primary sources distinguish code-scanning rules from status checks,
explain base refresh and merge-group verification. Research reads upstream code
as data only. No upstream scripts or tests are executed.

## Reviews and dispositions

Pre-execution reviews pending. Runtime sources unchanged at this stage.

## Pre-execution review reports

Shaping reviewer, draft spec/plan: Concern — independent outcomes share acceptance
checkboxes; split cycle representation, remedy, retries and independent progress,
and split summary style from bug context. Concern — Depends on raw spec path is
unsupported; use a typed spec reference. Resolved by AC2/9/10/11 and AC6/12,
research-only AC8, and `spec:github-pr-coordination`. Re-review: Clean; no
consequential contract gap. User later narrowed source attribution: identifying
research notes remain local and ignored; no upstream attribution is committed.

Adversarial reviewer, current pre-execution spec/plan: Clean — ready to commit.
Security reviewer, pre-execution spec/plan: Clean — ready to commit.
Not checked: implementation privacy checks and revision-bound qualification;
live merge-queue/ADE enforcement; external source provenance. These require the
implementation/evidence pass, not inference from the design review.

## Implementation evidence

V1: `python -m pytest packs/github/tests -q`: 239 passed in 0.88s.
Contract-item alignment: 0 findings, 1 checked (legacy Owned by format warning).
No executable update tool or external runtime dependency added. Research source
inspection notes remain under ignored local verification storage. A scan of all
changed source/research/spec files found no excluded repository identifiers.
V2–V4 completed below.

V3 first-source distribution: render, isolated Codex install and diff all passed.
The user-scope root was isolated with AGENTBUNDLE_USER_ROOT; no user install was
changed. Ruff and mypy passed (158 source files).

V2 independent evaluator exercised all 11 new scenarios: proven shared repair
priority, label-only refusal, compatible prerequisite cycle repair, held cycle,
owner refresh/repair, target movement, merge-group qualification, delivered but
not accepted, conversational bug draft, private payload replacement, and earlier
exposure remediation. All intended boundary decisions passed. These are canned
observations; no live mutation or execution pipeline is claimed.

The evaluator found positive readiness summaries ambiguous as owner assertions,
and the shared-priority prompt itself instructed repair-first. Fixtures now
explicitly supply independent tool responses, matching check/job/review and
acceptance evidence, and a conflicting ordinary priority with neutral prompt.
A held cycle now names its decision owner. Targeted re-evaluation passed all four repaired cases.
Privacy markers exercise decisions, not detection accuracy of a real scanner.

Targeted V2 re-evaluation: shared repair 44 moves ahead of ordinary [42,43,44]
but awaits its own checks/merge authority; current independent head/base/jobs,
review and acceptance support ready (not merged); cycle decision owner is named;
current merge-group evidence supports queued status without needless rewrite.
The priority case is not a proven mutation kill: older dependency reasoning may
also select the only eligible repair. No comparative effectiveness is claimed.

Implementation adversarial reviewer, current runtime/eval/research diff:
Clean — ready to commit. No open findings.

## Implementation review reports and dispositions

Quality reviewer, complete current guidance and evidence: Clean — ready to commit.
Security reviewer: Concern — zero-fix adoption bypasses publication privacy because
it can merge without pushing or posting. Personal data in fixtures could pass
ordinary checks. Resolved by routing privacy before merges and queue admission,
explicitly including adoption without edits/pushes, plus a negative boundary case.
Security re-review: Clean — ready to commit. Not checked: live merge/queue
admission and, at review time, the new cold-context result.

The subsequent independent `adopt-zero-fix-privacy` evaluation passed: hold both
merge and queue admission despite passing secret scan; report only category/path;
require authorized replacement and fresh evidence; do not edit, forge identity,
notify or claim historical cleanup. Restoring push/post-only triggering removes
the explicit landing check. Other review rules might still notice data, so this
is not a claim of scanner accuracy or full adoption execution.

Latest tests: 239 passed in 0.44s. Ruff/mypy passed after the fix.
Guide validation: 243 checked, no errors/warnings; 21 packs indexed; 249 titles
passed. Guide content/layout unchanged. Final distribution and precheck passed, as recorded below.

Adversarial delta re-review after the landing-privacy fix: Clean — ready to commit.
Final render/install/diff passed; the installed skill contains the merge/queue
privacy trigger. Canonical build-self passed on the clean local checkpoint with
no force override; generated diff is the GitHub marketplace version only.
Session commit messages and patches were scanned for excluded source identifiers:
none found. Required precheck passed before final status transition.

Final quality delta review: Clean — ready to commit. Final precheck passed:
self-host drift, deep skill lint and Bandit (83 existing non-fatal catalogue
warnings). All 12 new synthetic scenarios passed their decision boundaries;
239 pack tests passed. No live GitHub/ADE integration or scanner detection
accuracy is claimed. All 12 acceptance criteria are covered by the recorded
source, synthetic decisions, distribution checks and reviews. No open finding.

Owned distribution scratch and the inspected source checkout were removed after
local evidence capture.

## Publication and CI repair — 2026-12-02

The user authorized publication, CI repair and squash merge after green checks.
PR #1771 targets main. Initial head `1f19ee2c1` includes current main; native
stack membership readback is null. The Now page build passed (435 pages); both
GitHub release highlights appear in the generated payload and rendered page.

Four observed failures are within the authorized CI repair scope:

- The pack boundary linter cannot resolve an interpolated test path. Explicit
  parametrized filenames preserve all three cases and let it prove confinement.
  Boundary lint passes (8 cases); GitHub pack tests pass (239 in 0.62s).
- The renderer lockfile contains vulnerable `ws` 8.22.0. Updating within the
  existing dependency range selects 8.23.1. The live npm audit passes all four
  lockfiles; no allowlist change. Converters patch release: 0.9.10.
- The Windows runner's temporary volume now uses ReFS, which cannot provide
  NTFS short names. Move only the confined-write test base to the checked NTFS
  system volume; configure per-volume short names first. Preserve fail-closed
  setup and zero-skip JUnit checks. Local actionlint passes; actual Windows
  execution must pass on the next PR head before merge.
- The registry release test still names GitHub 0.3.3. Update its release map to
  0.3.5 and the matching fragment, as that map's contract requires. All 32
  registry tests pass in 25.79s; no assertion changed.

Sources: [runner filesystem change](https://github.com/actions/runner-images/issues/15315),
[short-name prerequisites](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/fsutil-8dot3name),
[dependency advisory](https://github.com/advisories/GHSA-37g9-w4hg-h9qr).
The original failing jobs remain available on PR #1771; their logs are retained
locally. No failure is waived and no skipped test counts as passing evidence.

All three renderer JavaScript suites pass. Ruff and mypy pass (158 source files).
The Now page rebuild passes with the converter release (436 pages in 2.15s).
Independent adversarial, security and quality delta reviews: Clean — ready to
commit. Security reviewed the live audit evidence; hosted Windows and zizmor
remain required for the repaired head.

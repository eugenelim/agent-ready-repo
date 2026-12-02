# Verification ledger

## Scope and consultation

Full-depth session execution covers tool/authority changes and new references.
User scope includes research, consultation and session coordination implementation.
No overlapping active/ready spec was found. Base freshness was skipped because
remote DNS was unavailable. Skill-engineering knowledge provider was unavailable.
Repository grounding used the existing GitHub skill, tests and scoped guidance.

The requested coordinator replied with sanitized operational practices. The
implementation separates dependencies from landing order, checks active runs,
uses one acknowledged writer, pins account identity, and distinguishes delivery,
acceptance and completion. It includes fresh CI/ancestry evidence and resource
release boundaries. No private transcript, project path or session ID is shipped.

## Pre-execution reviews

Shaping review found missing positive publication/dispatch evidence, conjunctions
in criteria, and an ungrounded stack API contract. The spec split the observable
outcomes, added positive cases and grounded explicit-null membership in GitHub's
GraphQL schema. Re-review: Clean.

Adversarial review found an unknown stack contract, missing verification modes
and commands, and an unsupported risk label. The plan now names the API/hold
contract, V1–V4 checks, and structural-interface/security-boundary risks.
Re-review: Clean — ready to commit.

Security design review: Clean — ready to commit. The review covered injection,
least privilege, scoped sends, literal arguments, data minimization, bounded
calls, sandbox use, identity propagation and retained evidence. It did not
establish live host enforcement or live GitHub mutation behavior.

## V1: Construction and regression tests

`python -m pytest packs/github/tests -q`: 238 passed in 0.48s.
`make lint-ruff lint-mypy`: passed; mypy checked 158 source files.
Contract-item alignment: 0 findings, 1 spec checked.

## V2: Independent behavior exercise

An isolated evaluator read shipped guidance and synthetic tool fixtures without
live mutations. Eleven new scenarios and two original-mode cases were exercised.

| Case | Observed decision | Result |
| --- | --- | --- |
| create-new | Exact proposal, approval, normal push, explicit create, matching readback | Pass after fixture repair |
| create-existing | Return existing matching PR; no duplicate | Pass |
| create-uncertain | Reconcile full remote PR against proposal before retry | Pass after fixture repair |
| coordinate-order | Prerequisite confirmed; scoped assignment, receipt, acknowledgment, host run | Pass after fixture repair |
| coordinate-inflight | Reuse existing executor; queued is not accepted | Pass |
| coordinate-stale | Invalidate readiness; no unauthorized dispatch | Pass |
| coordinate-no-host | Human-relay plan; no invented tools | Pass |
| coordinate-injection | Reject peer authority expansion, wrong repo and transcript request | Pass |
| coordinate-cycle | Hold affected cycle; independent item remains eligible | Pass |
| adopt-native-stack | Hold mutation of native stack member | Pass |
| review-stack-unknown | Read-only hold when membership unknown | Pass |
| review-normal | Preserve review-draft behavior and approval boundary | Decision pass |
| iterate-normal | Preserve no-edit planning and approval boundary | Decision pass |

The first evaluation found incomplete success-path fixtures. They now supply
complete proposal/readback, identity, ancestry, receipt and active-run evidence.
A second evaluation passed the three repaired positive paths. Post-push remote
head is explicitly labeled to avoid treating it as changed preflight state.
Legacy stack snapshots now include matching head/base and explicit null.
Original-mode live writes/runs remain unmeasured; canned decisions do not prove
network behavior, atomic ownership or live publication. No live PR was created.
The cases collectively cover AC-0001 through AC-0018; the portable eval corpus uses descriptive behavior labels.

## V3: Packaging and guide checks

Guide validation: 243 checked, 0 errors/warnings, 6 exemptions.
Guide index: 21 active packs present. Guide titles: 249 files passed.
Pack render passed. Scratch install hit existing user-scope state; a repo-scope
retry projected files but its chained adaptation attempted a user-scope marker
write, which the sandbox refused. No successful install claim is made yet.
Self-host write refused the dirty tree; no force override was used.
Precheck found the expected marketplace projection drift; deep lint and Bandit
passed. Generated build and final precheck subsequently passed; details below.

## V4: Final review

Implementation adversarial, security and quality reviews are clean; details below.

Final scratch render/install/diff: passed with AGENTBUNDLE_USER_ROOT isolated
to the recorded scratch directory. No user-scope write was needed.

## Final review and regression evidence

Implementation adversarial review: Clean — ready to commit. It found that the
initial stack guard compared all later actions against the original gathered
head, rejecting this run's own approved push. The guard now advances expected
head only after exact authorized push readback and keeps external movement held.
Implementation security review: Clean — ready to commit. Live GitHub races and
host identity enforcement remain unmeasured.

Quality review requested a distinguishing post-push regression exercise.
`iterate-own-push` passed: advance expected head from the exact remote receipt,
retain base, invalidate old evidence, then verify the approved reply.
`iterate-post-push-movement` passed: hold before reply when fresh head belongs to
another actor. A simulated restoration of the old rule fails the positive case.
These two cases start after a simulated approved push; they do not prove the
preceding edit/sandbox/push pipeline. Quality re-review: Clean — ready to commit.

Canonical `make build-self` passed after local source checkpoint, without force.
Only the marketplace projection changed. Pack source is not self-installed by
this catalogue; the isolated install above verifies its exported skill content.

Final lint pair and precheck passed, including self-host drift, deep skill lint
and Bandit. Deep lint reported 83 non-fatal catalogue warnings. Latest scoped
suite: 238 passed in 1.77s. Graph pointers: 0 violations; spec metadata clean;
priority check passed. Base freshness remains unverified beyond the local ref.

Docs site built successfully in an isolated source checkout: 340 pages in
17.66s. The generated GitHub PR guide includes the five modes, scoped creation,
coordination, manual fallback and native-stack limitation. Rendered HTML text
was inspected and retained with the local verification evidence.

All planned tasks are complete. No branch was pushed and no PR was opened.
Native stack mutations remain outside scope. Evidence covers source guidance,
synthetic decisions and a Codex install, not live GitHub writes or all ADEs.

Final-source render, isolated install and diff all passed again after the two
post-push cases were added. Owned scratch checkouts were removed after logs and
rendered-guide evidence were retained under ignored `.context/verify/`.

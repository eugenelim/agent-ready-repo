# Verification ledger: work-loop session default

## Baseline

- Scope: new session execution, existing verification ledger, optional supervisor. User selected this direction in the current conversation.
- Repository grounding: source is `packs/core/.apm/skills/`; no active or ready spec overlaps this change. Supervisor runtime sources and record formats are outside the edit set.
- Source inventory: 18 documented state groups; 8 delivery JSONL families (including review anchors) and 3 local JSONL families, in addition to this established ledger format.
- Base freshness: remote host resolution failed; freshness was not verified.
- `test_supervisor_cutover_source_checks.py`: 16 passed in 0.83s on the unchanged source.
- Test tools run from an isolated temporary environment populated from the existing local cache; no repository dependency was added.

## Authority and limits

The user requested implementation, selected the simpler session default, and
asked to reuse the verification ledger. This records that provenance; it does
not independently grant authority or approve external publication. Existing
supervisor runs retain their original controls. No adopter repository is changed.

## Reviews

Pre-execution adversarial and security reviews are pending. Review reports and
subsequent verification observations append below with their target and stage.

### Pre-execution review — original spec and plan

Security reviewer: Clean — ready to commit. Not checked: implementation and
installed projections; actual host containment, signing and external-effect
recovery; retained execution outputs for secret exposure.

Adversarial reviewer:
- Blocker: T3 allowed unavailable checks to satisfy completion. Changed to
  require all required checks and reviews; missing checks leave work incomplete.
- Concern: ADR-0144 still applied to all full-mode runs. T2 now explicitly
  reconciles its applicability with the user-selected default.
- Concern: goal-based scenarios lacked an execution artifact. T1 names the
  existing evals.json, independent scenario review and runnable source checks;
  T2 uses the same artifact.

### Complete pre-execution security report — original spec and plan

Clean — ready to commit.

#### Not checked

- Implementation and installed projections: this review covers the proposed spec and plan.
- Actual host containment, signing configuration and recovery after external effects: these require implementation or runtime evidence.
- Secret exposure in retained outputs: no execution outputs or reviewer reports were supplied for inspection.

### Complete pre-execution adversarial report — original spec and plan

#### Blockers

**1. Unavailable checks can satisfy completion.** `docs/specs/work-loop-session-default/plan.md:60`. T3 permits completion when an environment limitation prevents required verification, contradicting AC-0004’s rule that missing evidence cannot count as success. Fix: keep the task incomplete when a required check or review cannot finish; report the limitation without treating it as completion.

#### Concerns

**2. The cited decision still mandates supervision for all full-mode runs.** `docs/specs/work-loop-session-default/spec.md:6`. The spec limits ADR-0144 to explicitly supervised runs, but that accepted decision’s applicability clause still covers every full-mode run, and no plan task reconciles it. Fix: record the authorized change in the governing decision’s applicability while preserving its controls for existing and explicitly supervised runs.

**3. Routing verification has no named execution artifact.** `docs/specs/work-loop-session-default/plan.md:45-46`. T1 and T2 name “goal-based scenarios” without identifying their scenario artifact or runnable check, although work-loop PLAN step 7 requires a concrete verification mechanism and goal-based completion command. Fix: name the existing scenario destination and the checks that establish each task’s result, using the verification ledger for observations.

### Complete pre-execution adversarial rereview — corrected plan

Clean — ready to commit.

### Implementation verification observations

- Targeted source/link suite: 16 passed in 0.96s after first source implementation.
- `make build-self FORCE=1`: passed after host-authorized access to generated .agents/.codex projections. FORCE skips only the dirty-tree check; source changes were deliberate.
- `make lint-mypy`: passed, 158 source files.
- `make lint-ruff`: failed on an unchanged file, `packs/core/.apm/skills/close-work/scripts/closure_index.py:1375`, collapsible-if. This file is outside the diff. The required gate is not recorded as passed; no unrelated change or gate weakening was made.
- `make precheck PRECHECK_ARGS="--base HEAD"`: passed, including self-host parity, deep lint and core release. Deep lint reported 83 warnings; no errors. Pack-wide tests were not selected.
- Temporary real Core render, Codex install and installed/source diff: all exited 0. Raw CLI output is ignored under `.context/verify/agentbundle-cli/session-default/`. This proves distribution, not model behavior.
- Supervisor scripts and review-rules policy: no diff against HEAD. No run state or record format migration was made.
- Independent adversarial instruction-path walkthrough: nine new session scenarios passed after moving the explicit-supervisor signing/recovery preflight into the main entry. This is a read-only instruction-path review, not a model execution or external-effects test.

### Implementation review corrections so far

The adversarial reviewer found the opt-in warning was only on the session route;
moved it before supervisor admission. The session-authoring route omitted the
shaping gate and loaded a shared lifecycle reference that still implied mandatory
supervisor transactions; retained content/shaping/validation steps and scoped
those transactions to supervised work. Source recheck found those gaps resolved.
Implementation and final verification remain in progress.

### Complete shaping review — spec packet, session_shaping

Clean

- Target path: Not supplied; reviewed the draft spec in the dispatch.
- Reviewed revision: No revision identifier supplied.
- Review context: Spec shaping. Accepted session-default execution and ADR0144 applicability decision treated as settled. Accompanying plan considered only as context.
- Consulted surfaces: Supplied objective, scope, outputs, constraints, AC1–8, testing strategy, completion boundary, repository facts, and owner decision.
- Grounding gaps: Path and revision absent; no consequential gap for this contract review. Repository files and implementation were not reviewed.

Controller attribution: the supplied packet represented this spec's eight
criteria, scope, rules and test strategy. It did not claim a code review.

### Complete implementation adversarial report — source diff and delivery artifacts

#### Concerns

**1. Delivery status still describes unstarted work.** `docs/specs/work-loop-session-default/spec.md:3`. Implementation is present, but the spec remains `Draft` and its plan remains `Drafting`, contrary to the required lifecycle transitions. Fix: make both statuses reflect implementation in progress, and mark completion only after the remaining checks and reviews pass.

**2. The verification ledger omits complete review reports.** `docs/specs/work-loop-session-default/notes/verification-ledger.md:24-37`. The ledger summarizes the initial adversarial findings and omits the subsequent clean report, contrary to AC-0003’s requirement to preserve complete attributed reports. Fix: append the complete reports and their reviewed subjects, preserving the existing entries, and record the current verification outcomes before closeout.

Disposition: corrected both statuses and appended the complete reports above.

### Complete implementation adversarial rereview — corrected source and delivery artifacts

Clean — ready to commit.

### Complete implementation security report — source diff and delivery artifacts

Clean — ready to commit.

#### Not checked

- Live-agent behavior under malicious input: this was a source review, not an adversarial runtime test.
- Host containment, deployed signing configuration and recovery from real external effects: runtime enforcement was not exercised.
- Ignored raw evidence storage: reviewed the committed ledger and changed guidance, not local raw outputs.

### Complete implementation quality report — source diff and eval corpus

#### Concerns

**1. Retained evaluations contradict the new evidence default.** `packs/core/.apm/skills/work-loop/evals/evals.json:603` and `:1222`. Unqualified session/light-review prompts still expect separate round artifacts or omission of clean reports, so the evaluation corpus rewards behavior the new session loop forbids. Fix: distinguish existing protocol runs from new session work throughout the affected cases, preserve supervisor coverage, and verify that default light work keeps complete review evidence without separate journals.

Disposition: corrected the direct-light clean-report case to preserve reports
in the session/ledger, with no newline-driven extra files or model call. Marked
retained round-artifact cases as existing protocol and the standalone new-spec
case as standalone; supervisor cases retain explicit supervised context.

### Complete implementation quality rereview — corrected eval corpus

Clean — ready to commit.

### Additional checks

- Spec metadata lint: passed for one changed spec; 116 existing warnings hidden.
- Contract item alignment: zero findings for this spec; plan reports no Owned by field, not a failure.
- Changed graph pointers: zero violations. Priority lint: exit 0.
- Initial combined source/runtime test invocation: 16 passed, 171 skipped because runtime integration is opt-in. Those skips are not runtime proof. Rerun with WORK_SUPERVISOR_INTEGRATION=1 is in progress.

### Final local verification and remaining gate

- Final source/link suite: 16 passed in 1.13s.
- Supervisor admission/Git regression suites: 169 passed and 2 failed in
  109.93s under the sandbox. Both failures returned gate-execution-invalid:
  supervisor process start time cannot be read. The two failed cases passed
  in 72.98s with host-authorized access, using temporary repositories. Across
  the original run and bounded rerun, all 171 selected runtime cases passed.
- Final `make build-self FORCE=1` and `make precheck --base HEAD`: passed.
- Final real Core render, Codex install and installed/source diff: all exit 0;
  installed session-loop.md is byte-identical to its source. Raw CLI transcripts
  remain ignored at the previously named location.
- `git diff --check`: passed. Supervisor runtime and policy files remain
  unchanged. No commits or publication were made in the working repository.
- Read-only adaptation check: the host notice belongs to other user-scope
  packs; no adaptation markers, user files or unrelated guidance were changed.
- T1 and T2 are implemented and reviewed. T3 retains one failed required gate:
  repository Ruff reports the unchanged close-work collapsible-if finding
  recorded above. The delivery remains Implementing/Executing; this ledger
  does not treat that failure as success or claim fully gated completion.

### Release completion — 2026-11-29

The user authorized fixing the Ruff error, updating the pack and /now/ changelog,
opening the PR, fixing CI and squash merging once green. The Ruff correction
combines two nested conditions without changing their logic.

- Core manifest and plugin versions: 5.0.8, not occupied on fetched main.
- Ruff: all checks passed. Mypy: 158 source files passed.
- Targeted closure refusal and work-loop source tests: 39 passed in 1.04s.
- Changelog tests: 52 passed in 2.99s.
- Final clean-tree self-host build and precheck against origin/main: passed,
  including Bandit on the corrected Python source and release parity.
- The real renderer-inputs build passed. Generated /now/ data contains Core
  5.0.8 and the one-verification-ledger highlight; that generated file stays
  ignored as required by repository policy.
- Incremental adversarial review of the Ruff fix and release highlight:

Clean — ready to commit.

The prior required Ruff failure is resolved. The local implementation is
complete; remote checks and publication are the separately authorized next step.

### CI correction — PR 1767

The work-loop root-validation job found that the spec's descriptive Contract
header was parsed as a producer pointer to a missing artifact. Corrected it to
none; no published contract file exists. The seven affected roster tests passed
in 11.26s. No runtime or gate was weakened.

ADR-0144's accepted body is restored. ADR-0187 records the already-authorized
session default with mirrored D1 supersession metadata and a regenerated index.
ADR shape and ordinal checks pass. Incremental adversarial review:

Clean — ready to commit.

### Release fixture correction

Catalogue CI found the registry-upgrade release fixture still pinned Core 5.0.7.
Updated its version and fragment pointer to this 5.0.8 release, retaining all
assertions. The module's 32 tests passed in 11.57s; Ruff passed for the changed
test. Incremental quality review:

Clean — ready to commit.

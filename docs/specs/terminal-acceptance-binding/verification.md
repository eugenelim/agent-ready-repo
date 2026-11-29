# Verification: Terminal acceptance binding

## Result

The real supervisor CLI regression passes after a spec-only adoption changes the acceptance fingerprint. Both status and next require gates, fresh reviews run, and the run completes without task correction. Repeated next calls leave HEAD unchanged.

## Diagnosis

| Candidate cause | Expected | Observed | Verdict |
| --- | --- | --- | --- |
| Adoption does not refresh acceptance identity | Acceptance fingerprint stays the same | It changes; all criteria become insufficient and gate evidence becomes stale | Ruled out |
| Completed tasks need correction after a docs adoption | A task becomes incomplete or a correction is required | Every task stays complete; no correction exists | Ruled out |
| Terminal receipt identity omits acceptance state | Tree and correction epoch match while the old receipt still short-circuits readiness | Permanent regression fails on status reporting terminal with readiness false | Supported |

The first divergence is the terminal shortcut in decide. The shared terminal identity helper binds product tree and correction count but omitted the acceptance fingerprint. delivery_subject already changes that fingerprint on adopted spec changes. The correction epoch helper dates to commit 7e0aa0b67; the terminal shortcut predates it. Existing coverage exercised corrections and adoption independently, but omitted adoption after completion with unchanged product bytes.

## Red proof

Before the production change, the scratch reproduction failed because next returned terminal while readiness was false (1 failed, 31.24 seconds). The permanent regression then failed at its intended assertion: status reported terminal despite a new fingerprint, insufficient criteria and no current gate evidence (1 failed, 27.87 seconds).

The exact removed property is acceptance binding in the shared terminal step key. The pre-fix key is the mutation; the failing permanent regression catches it. No supervisor state was patched.

## Passing checks

- Permanent real Git-backed lifecycle regression, including strict squash behavior: 1 passed, 56.80 seconds.
- Nearby spec-plan, owner correction, checkout reacquisition, historical terminal and readiness cases: 7 passed, 127.83 seconds.
- Cache-deletion lifecycle case with required process inspection available: 1 passed, 17.80 seconds.
- Regenerated installed-skill suite: 7 passed, 101.75 seconds. A full code run reaches readiness using only the copied installed supervisor and Python standard library, under an import fence.
- Ruff: passed with the repository-pinned version 0.16.10.
- Mypy: passed, 158 source files.
- Repository precheck against HEAD: passed self-host consistency, core release consistency and Bandit.
- Graph pointers: passed, zero violations.
- Priority-field lint: passed.

## Commands

Use the repository tool environment with pytest, pytest-xdist and tools/requirements.txt. Do not install repository packages.

```sh
WORK_SUPERVISOR_INTEGRATION=1 PYTHONPATH=packages/agentbundle:packages/credbroker python -m pytest packs/core/tests/skills/work-loop/test_supervisor_product_ref.py -q -k test_spec_only_adoption_after_terminal_requires_fresh_acceptance
WORK_SUPERVISOR_INTEGRATION=1 PYTHONPATH=packages/agentbundle:packages/credbroker python -m pytest packs/core/tests/skills/work-loop/test_supervisor_admission.py packs/core/tests/skills/work-loop/test_supervisor_step_loop.py packs/core/tests/skills/work-loop/test_supervisor_product_ref.py packs/core/tests/skills/work-loop/test_supervisor_readiness.py -q -n 2 -k 'test_spec_plan_run_ends_with_approval_then_terminal or test_owner_correction_reopens_task_and_invalidates_dependent_evidence or test_terminal_correction_reacquires_checkout or test_a_finished_run_squashed_into_its_terminal_commit_is_not_a_first_admission or test_row_ready or test_usage_error_exits_2_and_a_terminal_run_exits_0'
make lint-ruff lint-mypy
make precheck PRECHECK_ARGS="--base HEAD"
```

## Proof limits

The base freshness check could not resolve the configured remote host. It was not verified. The broad work-loop suite was interrupted after 427 passes and 257 skips; its one sandbox-limited process-inspection failure passed in the isolated rerun above. This is targeted verification, not a claim that the full corpus passed.

Existing admitted runs retain their pinned supervisor; this patch does not mutate those runs or their stores. No supervisor admission was performed for this repair. The implementation, release metadata and verification are complete; these records do not claim a supervised admission or authorize publishing.

## Review shape and dispositions

One independently reviewable behavior change: three added production statements, one end-to-end regression, guidance and eval updates, patch release metadata, and generated projections. No structural split is needed. Snapshot batching and admission binding are outside this request. No follow-on was created.

## Review disposition

Adversarial review found a compatibility change when an adopted, completed run is squashed into one commit that preserves its final terminal trailers. The squash removes the reanchor history used to derive the acceptance fingerprint. The strict key then stops recognizing the old completion receipt; task derivation and readiness already lost their history under that shape before this patch. The adoption-free squash case passes, but does not exercise this edge.

The owner answered “keep the strict check.” The compatibility concern is resolved by that explicit decision: no fallback reuses a terminal receipt across a changed acceptance fingerprint. The regression also checks this squash case. The raw review is retained under ignored session evidence at `.context/reviews/06f9003d-623b-42a0-8e54-cf0850f19afe/1-post-gates-adversarial-reviewer-raw.md`.

The owner-confirmed compatibility choice passed adversarial re-review: `Clean — ready to commit.` No production changes were needed after the initial acceptance-key fix.

Quality review also returned `Clean — ready to commit.` Both final raw reports were persisted, validated and classified clean. The security, experience, frontend and architecture reviewer conditions did not fire for this bounded receipt-identity repair.

## Completion evidence

Requested outcome: completion follows current acceptance after documentation-only adoption. Implemented scope: shared terminal-key binding, real CLI regression including owner-confirmed squash behavior, supervisor reference, eval case, core 5.0.7 metadata and regenerated adapters. All four criteria are verified. Durable behavior and release outputs are present. Snapshot batching, admission binding and pinned existing runs are unchanged. No independently scoped follow-on is required. Publishing and merge remain outside this local repair.

Pull-request capability probe: `probe-unavailable` (`gh api user` exited nonzero); no pull request was opened.

```json review-verdict.v1
{
  "schema_version": "review-verdict.v1",
  "state": "READY",
  "mode": "full",
  "review_unit": "terminal-acceptance-binding",
  "warranted_reviewers": [
    {
      "role": "adversarial-reviewer",
      "mandatory": true,
      "outcome": "clean",
      "report_ref": ".context/reviews/06f9003d-623b-42a0-8e54-cf0850f19afe/2-post-gates-adversarial-reviewer-raw.md"
    },
    {
      "role": "quality-engineer",
      "mandatory": true,
      "outcome": "clean",
      "report_ref": ".context/reviews/06f9003d-623b-42a0-8e54-cf0850f19afe/2-post-gates-quality-engineer-raw.md"
    }
  ],
  "named_skips": [],
  "findings": [
    {
      "id": "terminal-squash-compatibility",
      "source_role": "adversarial-reviewer",
      "severity": "concern",
      "effective_severity": "concern",
      "citation": "packs/core/.apm/skills/work-loop/scripts/_supervisor_loop.py:688",
      "text": "Squashing adopted history can change the fingerprint and invalidate completion. The owner explicitly chose strict checks; guidance and regression coverage record that behavior.",
      "status": "resolved"
    }
  ],
  "required_gates": [
    {
      "name": "targeted regression and compatibility tests",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    },
    {
      "name": "installed supervisor run",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    },
    {
      "name": "ruff",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    },
    {
      "name": "mypy",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    },
    {
      "name": "repository precheck",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    },
    {
      "name": "artifact lints",
      "outcome": "passed",
      "evidence": "docs/specs/terminal-acceptance-binding/verification.md"
    }
  ],
  "deferrals": [],
  "blind_spots": [],
  "human_gate_status": "pending",
  "non_authoritative_score": null
}
```

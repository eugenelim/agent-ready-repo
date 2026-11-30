# Verification ledger

## Scope and grounding

Session execution, full review depth. The user's request authorizes this bounded
fix. No existing active spec overlaps; the previous migration feature is shipped
in `supervisor-candidate-preservation`. No live retained run is being migrated.
Base freshness is unverified: the configured remote could not resolve. The local
base is `adc9efc0358f81b040b2e887683f88a5cc27bf26`.

The grounding probe found the core and root guidance, the prior migration ledger,
and the Makefile/CI gates. Phrase-pin input was unavailable. Provider discovery:
`knowledge provider unavailable`; repository source is the evidence basis.

## Diagnosis

| Candidate | Expected | Actual | Verdict |
| --- | --- | --- | --- |
| Run enumeration rejects reserved metadata | A real parked record causes the unknown-directory refusal | Both new CLI cases fail with that exact refusal | Supported |
| Idle/run pins or replacement installation are invalid | Setup or a later pin/install check refuses | Existing fixture completes installation and idle report; gate-free cases use the same fixture | Ruled out as this cause |
| Gate bytes are absent from the snapshot | Whole-store hashing excludes gates | `_snapshot()` hashes `_tree(ws, base)` without filtering | Ruled out |

`git blame` traces the run-only assumption to `5565644fd`, the original migration
implementation. A bounded source search found this run-name classifier only in
the migration scanner. Existing tests had no parked gate beside the run.

## Preimplementation reviews

Shaping reviewer, initial Draft spec/plan: one minor finding, invalid risk token
`persistent-state`. Disposition: corrected to `persistent-representation`.
Re-review of the corrected Draft: **Clean**. Criterion references resolve;
no grounding gaps. The reviewer consulted the request, spec/plan, migration and
gate sources, and metadata contract.

Security reviewer, Draft spec/plan: **Clean — ready to commit.** Implementation
behavior and platform-specific link rejection were not checked at this stage;
code and regression tests require a later pass. Scanner results were not checked;
Bandit is wired into precheck and belongs to implementation gates.

Contract item alignment: zero findings, one spec checked. The linter reports the
optional absent Owned by field; the plan has one task and no LLD subsections.

## Red proof

Command prefix: `WORK_SUPERVISOR_INTEGRATION=1 /private/tmp/work-loop-venv/bin/python`.
The default Python lacks pytest; an existing environment supplies pytest 9.2.0.

`-m pytest packs/core/tests/skills/work-loop/test_supervisor_migration.py -q
-k 'genuine_gate or changed_gate_record or reserved_metadata'`:
the two real CLI cases failed at preview with `unknown or oversized supervisor
store directory set`. The narrow bound test initially lacked a verified loader;
after using the harness's existing CLI loader, its isolated rerun also failed
with the intended directory-set refusal (one failure, 0.65 seconds).

Invariant: legitimate gate metadata must not prevent run enumeration.
Mutation: the pre-fix run-only name condition.
Catching tests: `test_migration_preserves_genuine_gate_records`,
`test_changed_gate_record_invalidates_preview`, and
`test_reserved_metadata_counts_toward_store_entry_limit`.
Expected and observed failure: preview/enumeration rejects `gates`.

## Verification and implementation reviews

- Migration suite: **35 passed in 100.96 seconds**. Integration cases enabled;
  no skips. Command: the prefix above plus `-m pytest
  packs/core/tests/skills/work-loop/test_supervisor_migration.py -q`.
- Installed artifact: **2 passed in 9.26 seconds**, selecting `genuine_gate or
  changed_gate_record` with the test module's `SCRIPTS` pointed to the regenerated
  `.agents/skills/work-loop/scripts`. The adopter fixture copies that built skill
  into its disposable installation and commits it before invoking preview/apply.
- Snapshot mutation: in an external temporary skill copy, replaced
  `history = _tree(ws, base)` with a comprehension omitting names starting with
  `gates/`. `test_changed_gate_record_invalidates_preview` failed as expected:
  apply returned 0 where the oracle requires refusal (one failure, 3.31 seconds).
  The workspace source was never mutated for this proof.
- `make lint-ruff lint-mypy`: passed; mypy checked 158 source files.
- `make precheck`: passed, including self-host drift, core release consistency,
  and Bandit. Broad pack tests were not selected; the targeted integration suite
  above supplies behavior evidence.
- `make build-self`: passed in a clean disposable build checkout containing the
  source changes. The workspace's dirty-tree guard was respected. Only the four
  generated adapter changes were copied back; no source/projection hand editing.
- `make bootstrap-sites`: passed.
- Contract alignment, spec status, graph pointers, priorities, and
  `git diff --check`: passed. Spec lint reports 116 existing hidden warnings;
  it proves metadata, not behavior. Graph pointers checked one selected artifact.

Review shape: one behavior change (three added production lines, one replaced
line), 97 added test lines, release/eval changes, and four generated projections.
These form one coherent bug fix; the projections repeat the reviewed source.
No independent feature warrants a separate delivery unit.

Adversarial implementation reviewer, current code/test/release/projection diff:
**Clean — ready to commit.** No findings.

Security implementation reviewer, same diff: **Clean — ready to commit.**
Windows junction/reparse-point behavior was reviewed in the shared validation
code, not exercised on Windows. Concurrent hostile filesystem mutation was not
stress-tested; the existing bounded reads and snapshot recheck remain unchanged.

Quality reviewer found one Concern: the initial mutation evidence did not reach
the gate-byte or entry-limit assertions required for AC-0002 and AC-0005.
Disposition: accepted; added the targeted experiments below without changing
production code or tests.

### Targeted preservation mutations

Both experiments copied the entire current skill to their own temporary
directories. A pytest collection hook pointed the migration test module's
`SCRIPTS` at that copy. The fixture then installed and committed those bytes.
The workspace source and generated adapters remained unchanged.

- **Gate-byte invariant (AC-0002):** after `_checkpoint("pins-replaced")`,
  the mutant appended one newline to each `gates/*.json` file:

  ```python
  for path in (store.parent / "gates").glob("*.json"):
      path.write_bytes(path.read_bytes() + b"\n")
  ```

  Catching test: `test_migration_preserves_genuine_gate_records`.
  Expected: apply succeeds, then the independent byte comparison fails.
  Observed: exactly that; `assert _files(gates) == before` failed at line 156,
  with the extra newline shown (one failure, 2.92 seconds).

- **Entry-limit invariant (AC-0005):** changed only `count > 1000` to
  `count > 1001` in `_runs()`.
  Catching test: `test_reserved_metadata_counts_toward_store_entry_limit`.
  Expected: the 1,000-child case passes but the 1,001-child refusal assertion fails.
  Observed: `pytest.raises(MigrationRefused, match="oversized")` failed at line
  218 with `DID NOT RAISE MigrationRefused` (one failure, 1.12 seconds).

Quality re-review of the current diff and added proof: **Clean — ready to commit.**
The sole quality concern is resolved.

## Completion handoff

All five criteria have passing evidence. The implementation, regression tests,
eval, core 5.0.11 manifests, release note, and generated adapters are current.
Changelog validation passes. No independent follow-on was admitted. Bootstrap
approval drift and CI budget failures remain outside scope.

The owner authorized PR creation, CI fixes, and squash merge once green.
A fresh fetch confirms the branch base equals origin/main before publication.
No live run migration was performed.

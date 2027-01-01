# Plan: Lean spec ceremony

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done <!-- Drafting | Approved | Executing | Done -->
- **Repository anchors:** none — non-structural

## Approach

Edit two shipped guidance sources under `packs/core/.apm/`, pin each rule with
one new content-pin suite, bump the core pack patch version, and regenerate the
self-hosted projections. The riskiest part is existing pins: new rules land
beside pinned text, never inside it.

## Constraints

- `packs/AGENTS.md`: version bump rule, eval-harness update, no internal-governance citations in shipped pack content, self-host after `.apm/` edits.

## Design (LLD)

Owned by: T1.

- **Classification.** A `## Proportionality` section in `new-spec/SKILL.md`, between `## Session authoring` and `## Procedure`. A spec is complex when its `Risk triggers:` names `security-boundary`, `structural-interface`, `persistent-representation`, `destructive-operation` or `data-transformation`, or its `Shape:` is written as `mixed`; otherwise standard. A missing `Risk triggers:` line makes a spec complex; a missing `Shape:` line does not, because most direct specs omit it. Undecidable means complex. The class is decided from the headers known when a relaxed step runs; a change to complex at any point before approval reruns skipped 3a/5a work and restores the three-round cap. Only the three relaxations below depend on the class; every other rule in this Design applies to every spec. These five tokens are the risk triggers that correspond to step 3's protected classes, so the decision reads an existing header and adds none.
- **Standard relaxations, and only these three.** Step 3a: skip the role-by-role assessment of the candidate roles and write one line `none — <rationale>` when no durable surface changes (the owner asked to drop the nine-role audit on routine specs; `none` itself is already allowed for every spec). Step 5a: run only when step 3 routed a `reaches-the-contract` claim. Step 7: surface after two unclean rounds instead of three. Step 5a's bytes and step 7's three-pass sentence stay unchanged; `## Proportionality` overrides them for standard specs, and step 7 points there after its three-pass sentence.
- **Traceability (step 4).** Every criterion traces to a behavior `Outcome` names, a protected-class property, or a shared-substrate consumer class; an internal invariant, helper or defensive edge case no user or caller observes goes to the plan's `Tests:`.
- **Pre-review prune (start of step 6, before dispatch).** Cut or move to the plan each criterion that fails the step 4 trace, or whose only check is that a sentence exists. It does not reuse the `cheap-with-an-oracle` claim-routing label, which would strip test-decidable criteria.
- **Review-repair limit (step 7, before the deletion pass; `## Session authoring` extends it and the deletion pass to session-route reviews).** A sustained finding adds a criterion only when it shows an uncovered `Outcome` behavior, protected-class property, or shared-substrate consumer class, the last so reviewer spec-stage check 6's preservation amendment stays admissible. Otherwise tighten the cited criterion, carry the fix in the plan, or take a cut or route answer from the `work-loop` DECIDE ladder.
- **Agent Rules.** Step 4 and the anti-pattern list: `Never do` needs a structural entry; `Always do` and `Ask first` may read `none beyond effective AGENTS.md`. The template's `Always do` and `Ask first` comments say the same; `Never do`'s does not.
- **Reviewer check 7 (spec stage), over-specification.** Flags a criterion with no `Outcome` / protected-class / consumer-class trace, one pinning unobserved internals, one restating effective `AGENTS.md`, and one adding unrequested abstraction, dependency or scope. `Fix:` cuts or moves; never asks for a new criterion; names an existing criterion to tighten when that closes a gap. The existing mechanical/judgement test sets severity.
- **Second read.** Required for mixed-mode review, a spec whose `Risk triggers:` is not `none`, or a diff that fires a `work-loop` risk trigger. Otherwise one thorough pass with no mechanical defect returns Clean; never manufacture a finding to justify another pass.
- **Premature extraction suppression.** Requests to extract a function-level helper or wrapper for fewer than three call sites in the diff and the code it touches. A structural extraction (shared module, interface, boundary) stays with architectural-fit check 7 and is surfaced, not suppressed.
- **Check 5(b)/(c).** (b): an unchecked criterion on a shipping spec is a Blocker, as `new-spec`'s ship-transition rule requires; a `(deferred: …)` marker the PR adds is a Blocker. (c): each `Follow-ons` entry names an owner and a resolving reference; a marker in a spec already `Shipped` on the base branch stays legal and must still resolve through its captured-item file or an open intent, brief or spec.

## Tasks

### T1: Guidance edits pinned

**Depends on:** none

**Touches:** packs/core/.apm/skills/new-spec/SKILL.md, packs/core/.apm/skills/new-spec/assets/spec.md, packs/core/.apm/agents/adversarial-reviewer.md, packs/core/tests/pack/test_lean_spec_ceremony.py

**Tests:**
- T1-V1: `packs/core/tests/pack/test_lean_spec_ceremony.py`, one test per Design bullet, each asserting every rule the bullet names and reading only its section. Red before the guidance edits.
- T1-V2: existing pins stay green unchanged — `test_load_bearing_claim_grounding.py` (step 5a digest), `test_acceptance_criteria_discipline.py`, `test_shaping_review_contract.py`, `test_wave4_durable_outputs.py` (template deferral text), `test_reviewer_project_knowledge_boundary.py` (closed suppressible list).

**Verification mode:** Goal-based (content pins).

**Done when:** T1-V1 and T1-V2 pass.

### T2: Release and projections

**Depends on:** T1

**Touches:** packs/core/pack.toml, packs/core/.claude-plugin/plugin.json, packs/core/.apm/skills/new-spec/evals/evals.json, core changelog fragment, self-hosted projections

**Tests:**
- T2-V1: `make lint-ruff lint-mypy; make precheck` passes (self-host drift, deep skill lint, core release bump).
- T2-V2: `new-spec` evals gain one standard-spec case.

**Verification mode:** Goal-based.

**Done when:** T2-V1 and T2-V2 pass.

## Changelog

- Drafted.

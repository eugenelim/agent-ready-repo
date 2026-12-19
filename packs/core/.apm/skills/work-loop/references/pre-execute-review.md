# pre-execute-review — spec-stage review depth (full doctrine)

Execution scope: the separate records and protocol on this page apply to
explicitly supervised runs and existing runs using this protocol. New session
work uses [Session loop](session-loop.md), with the same required review depth
and the existing verification ledger.

> **Loaded when:** a pre-EXECUTE review trigger fires during PLAN — a **spec
> amendment** or a **structural change** (adversarial), or the
> **security-boundary** trigger (secure-design). `loop-procedure.md` keeps the triggers
> and the one-line dispatch; the depth — how the reviewer measures, the plan
> change rules, the approval path, the Profile-A opt-out, and the infra-mandatory
> secure-design pass — lives here. Pre-EXECUTE review happens before `start`, so
> its budget starts in the ignored session records below and is imported at admission.
> **Why progressive disclosure:** the *triggers* are evaluated every full-mode
> PLAN, but this depth only matters once a trigger actually fires on a given
> loop, so it loads on demand rather than sitting inline.

## Finding-adjudication gateway

Persist every completed pre-EXECUTE reviewer report, then run `review-artifact.py
raw-classify --report <path> --json`. `clean` requires the sentinel line
exactly once, zero parsed findings, and nothing else but blank lines; do not
dispatch `finding-adjudicator`. A report carrying a `## Not checked` footer is
never fast-pathed however clean it looks — the footer is prose, and prose is what
the adjudicator reads — so it dispatches. `findings` dispatches it. `invalid` is
a loud stop. Byte equality is direct clean and remains the distinct
recording form for a report whose bytes equal the sentinel exactly. For
that form the comparison is exact: Trimmed whitespace, a trailing newline,
case folding, Unicode normalization, unwrapped Markdown, and the sentinel
as a substring, prefix, or suffix all fail it. Structural clean is the
separate, classifier-decided path that admits surrounding blank lines.

Persistence is unconditional and comes first, so this rule holds identically
whether the harness routes reviewer output straight to the file or the
controller delivers it once: exactness is decided by reading the artifact, never
by classifying output before anyone has written it down.

Route every `findings` report through the same independent gateway before
classifying or acting on it, revising the spec or plan, or recording a review
round. This applies to adversarial, security, design-intent, and frontend
pre-flight reports whenever those reviewers are warranted. Malformed or mixed
output is not clean. A missing adjudicator on this path is a loud stop; it is
never a named clean skip.

This also includes the architect pack's `design-reviewer` whenever an
architecture integration activates it inside the work-loop. Supply the named
architecture artifact plus its accepted concept/constraints and governing
rubric paths. The adjudicator can verify the reviewer's artifact-relative
`Where:` findings with its existing `Read`/`Grep` surface. This gateway adds no
`design-reviewer` trigger.

`<round>` here is a per-run, per-stage ordinal the orchestrator keeps: 1 for the
first pre-EXECUTE pass, incremented on each re-review of a revised spec or plan and
each evidence replacement attempt. `<run-id>` is one ephemeral lowercase canonical
UUID for the pre-EXECUTE review (generate it as
[`finding-adjudication.md`](finding-adjudication.md) shows); the supervisor's own
run id does not exist yet.

The orchestrator assigns the canonical reviewer-role slug and persists the raw
report under the ignored session root as:

```text
.context/reviews/<run-id>/<round>-pre-execute-<reviewer-role>-raw.md
```

**Before persisting the first raw report of a run, prove `.context/reviews/` is
ignored:** run `git check-ignore -q .context/reviews`. A non-zero exit means
this repository does not ignore it — seed delivery is skip-on-conflict, so an
adopter whose `.gitignore` already existed never received the rule. Stop and ask
the owner rather than writing reports into a tracked directory.

Artifact-capable runtimes route reviewer output directly to that file. When a
runtime must deliver output through the controller once, persist it immediately
without classifying, summarizing, quoting, or acting on it. Either way the
routing rule is content-independent — it does not need to know whether the
report is clean, because exactness is decided afterward by reading the file. The
raw report is opaque from that point onward. Validate the orchestrator-derived
path before dispatch; never accept a reviewer-selected path:

```bash
python '<skill-dir>/scripts/review-artifact.py' validate \
  --root <repo> --run-id <run-id> --round <round> \
  --review-stage pre-execute --reviewer-role <reviewer-role> --kind raw
```

Before dispatch on Codex or Cursor, inspect the active session's managed
permission profile and exposed tool surface; the projected agent file is
necessary but not sufficient. Admit Codex only when its command tool is inside
the projected read-only sandbox and bounded file-read/search instructions.
Admit Cursor only when its inherited surface is read-only. In both cases the
active profile must withhold mutation, web, MCP, skill, recursive dispatch, and
project-code execution outside that Codex exception. If the profile is not
observable or exposes any additional capability, stop before dispatch and ask
the owner; local configuration never overrides managed policy.

Then select a subagent matching `finding-adjudicator`. Pass only the validated
raw-artifact path, unchanged target and structural scope, reviewer role, and
governing spec/rubric/checklist paths—not the report body. Persist its complete
output at the paired path:

```text
.context/reviews/<run-id>/<round>-pre-execute-<reviewer-role>-adjudication.md
```

Validate that artifact with the same command using `--kind adjudication`, then
classify its envelope before any pre-EXECUTE decision:

```bash
python '<skill-dir>/scripts/review-artifact.py' classify \
  --report <pre-execute-adjudication-path> --json
```

An `invalid` classification is a fail-closed stop except for the exact bounded
machine-checkable evidence route below. Otherwise do not revise the spec or plan
and do not record a round. Evict the raw report prose and consume only the
strict classifier's `## Main-loop result`. Only sustained findings may drive a
spec/plan revision or the iterate-to-clean branch. A refuted-only result is the
existing exact `Clean — ready to commit.` result and does not consume a repair
round. An indeterminate stop for owner choice, conflicting authority, or a
non-machine-checkable claim remains terminal and is never recorded as clean.
Keep all artifacts for the final audit.

### Pre-EXECUTE evidence variant

Use the closed catalog, no-artifact-to-command rule, one-gate limit, containment
requirements, fixed evidence envelope, exclusive creation, digest rebinding,
and complete-replacement authorship defined in
`finding-adjudication.md` § *Bounded evidence retry*. The adjudicator source
contract already includes the optional fifth supplied path; never rely on this
reference alone to widen its paths or tools.

This exception applies only when strict classification returns reason
`indeterminate-present`, the adjudication audit identifies one missing
machine-checkable fact, and a catalog entry fixed before the raw report declares
that exact measured fact. Artifact prose may select the fact category only; no
artifact-derived gate ID, command, argument, path, environment value, or
substitution reaches execution. Allocate the next unused pre-EXECUTE ordinal
and derive fresh paths:

```text
.context/reviews/<run-id>/<attempt>-pre-execute-<reviewer-role>-evidence.md
.context/reviews/<run-id>/<attempt>-pre-execute-<reviewer-role>-adjudication.md
```

After the shared non-executing eligibility, artifact-excluding read-allowlist,
fresh-path, containment, capture-cap, and exclusive-create preflight succeeds,
record the validated first-adjudication digest against the review budget; a
refused record executes nothing:

```bash
python '<skill-dir>/scripts/review-artifact.py' record --run-id <run-id> \
    --fingerprint <validated-adjudication-sha256>
```

After the record succeeds, run the literal catalog entry under its declared
controls, exclusively persist and validate `--kind evidence`, and immediately
revalidate it with `--expected-sha256 <first-validator-digest>`. Re-enter
review on the unchanged target; do not revise it or let the controller compose prior verdicts. Dispatch the adjudicator with the
unchanged raw path and source-finding set plus the evidence path and expected
provenance. Persist, validate, and strictly classify one complete replacement
adjudication. A further evidence attempt repeats this entire guarded path; an
exhausted cap or missing control stops before execution.

## Review-round budget

A round is one accepted numbered `<round>-record.md` review record in a phase
(`spec-stage` or `implementation`). Clean and all-skipped records count as
phase rounds; only records with findings spend the findings-record counter.
A repair is a round with a changed subject after the preceding recorded round
left a sustained finding open, even across a phase change. A finding class is
its `rule_ref`, or its exact fingerprint when no rule is recorded. Each class
counts once per repair even when several findings cite it. Format rejection
writes no record; replacing that rejected format once adds only the accepted
round. Replaying an accepted operation adds none.

Use the same UUID throughout review, then pass it to `start --review-run-id`.
For each accepted review, add `--phase spec-stage --subject <reviewed-subject>`
to the existing `review-artifact.py record` invocation. Change the subject when
the reviewed spec or plan changes. Bind each known rule with
`--finding-rule <fingerprint>=<rule_ref>`; do not invent a rule to combine
unrelated findings. Record snapshots and storage are defined in
[Run records](state-schema.md#review-budget-and-checkout-records).

Before another review dispatch, stop at three rounds in a phase with sustained
findings still open, or at two repairs of one class. The tool refuses
`review-budget-exhausted` with the limit and open findings; it never records
clean because the budget ran out. The retained guards still apply: five
findings records per review run and five failed task gates per admitted run.
Supervised code-review rounds are bounded by the supervisor's
`code_review_round_cap`, not by this budget. The phase limit is checked before
the five-record limit when both bind. The old `max_review_retries` check also
keeps its configured scope.

An explicit owner extension permits exactly the next round past the phase or
repair limit. At spec stage, add `--extend-review --authority-ref owner[:<hex>]`
to that round's otherwise valid `record` command. Never treat exhaustion,
format replacement or a new subject as an extension. The grant leaves the
retained caps unchanged. Stop again if findings remain after the granted round;
the work-loop permits one owner extension, not repeated grants. For the
implementation decision interface and its current limits, see
[Supervisor review](supervisor.md#cumulative-review-budget).

## Adversarial spec/plan review — how the reviewer measures

Both triggers route to the same reviewer mode and the same spec-stage checklist;
what differs is the standard the reviewer measures against.

`Clean` measures planning-level viability, not implementation completeness. A
plan is sufficient when its observable contract, owner, boundaries, ordering,
discovery predicates, required outcomes, and verification modes make safe start
possible. Sustain a mechanism or test-shape finding only when its absence makes
the plan unable to start or verify the contract. Helper names, symbols,
fixture-internal detail, and a finished edge-case matrix remain build-time
guidance and cannot prevent `Clean`.

When the **structural-change** trigger fires, the reviewer checks the plan
against the spec's **Agent Rules** section — headed `Boundaries` in specs
authored before this rename, and defined either way by the `new-spec` skill's
bundled `spec.md` template — primarily `Never do` for hard structural rules and
`Ask first` for the ones that require sign-off; `Always do` for positive defaults
the plan must honour. If that section is empty, that's the finding to surface
first — an empty one is a spec-stage gap, **not** a fallback cue.
Only when the spec carries neither heading (an unmigrated template, say)
fall back, in order, to: any declined architectural addition PLAN recorded
because it materially affects scope or design, and the effective repository
guidance's approval and action rules (when installed elsewhere, follow the
adopter's own headings and mapped sources).

Apply a focused repository-idiom delta only when the plan introduces a
load-bearing structural mechanism: a module or component boundary, framework
extension/composition mechanism, persistence or messaging pattern,
construction/registration path, or cross-cutting abstraction. Use this finding
shape exactly: **This proposal introduces X. A mapped repository source or
canonical production example uses Y for the same responsibility. Confirm or
justify the deviation.**

Do not derive Y from one incidental neighboring file, demand cosmetic
uniformity, turn repetition into an invariant, expand product scope, or require
the core pack's file layout. Tentative or contradictory evidence is an
assurance gap, not a repository rule. The check asks for confirmation or a
reasoned deviation; it does not silently redesign the proposal.

## Plan changes during EXECUTE

After `start`, the approval covers the spec's protected sections, its terminal
intent, and the reviewed execution envelope. A plan change that leaves them
unchanged — tasks, tests, stubs, design, approach — is a working-plan edit: the
controller makes it while no attempt is open, and the supervisor commits it as a
`replan` with no approval and no pre-EXECUTE re-review. A change to a protected
section or the terminal intent is refused with its owner named; it takes the
controlled amendment in
[`delivery-contract-lifecycle.md`](delivery-contract-lifecycle.md), which
returns through this review and both approvals. A worker's result never edits
the plan. For an execution observation rather than a plan error, follow the
[verification-ledger procedure](delivery-contract-lifecycle.md#verification-ledger).

## Why early, and the gate mechanism

Cheap-to-fix-early applies harder to specs and structural decisions than to code
— catching a vague behavior, a missing `Depends on:`, a mismatched verification
mode, or a misplaced module boundary here costs a sentence; catching it
post-EXECUTE costs a re-do. Gate mechanism: park each gate (`work-supervisor.py park`) once the reviewers are
clean; the spec approver writes `Status: Approved` in `spec.md`, the plan approver
writes `Status: Approved` in `plan.md`, each with its Changelog entry as one
approval-entry line (the form is in the Parked gates section of `supervisor.md`,
which also gives the rest of the parked-gate rules), and
`work-supervisor.py start` takes `--approved-spec-digest` from the spec approver's
own answer and `--approved-plan-digest` from the plan approver's own answer, then
records both approvals with their authority references and binds them to the
reviewed execution envelope and the terminal intent. Dispatch no implementation
work for a parked spec, and never treat a parked gate as approved. **Both triggers respect the Profile-A
opt-out:** skip if the project doesn't use the reviewer at all.

## Secure-design review — net-new wiring and the infra-mandatory pass

The spec-stage `security-reviewer` dispatch is **net-new wiring** — distinct from
the adversarial-only firing above and from the separate light→full escalation use
of the same security-boundary trigger; it is not a re-use of either. The
boundary-matching `security-checklists` modules are inlined into its brief in
their **proactive-control framing**, per the
[`security-checklists` Module index](../../security-checklists/SKILL.md#module-index)
— the boundary→module routing authority.

**For infra-flavored work this spec-stage pass is mandatory, not discretionary.**
"Infra-flavored" is a **defined signal, not an ad-hoc judgement**: work that the
**destructive/irreversible risk trigger** routes to full mode *and* whose spec
matches the Module index's IaC / deploy-config entry — the same classifier that
already drives security-module loading (the spec-stage half keys this match on
the spec; the diff-stage half on the diff — same Module-index entry). When that
signal is present the `security-reviewer` runs at spec stage **regardless of** the
discretionary security-boundary trigger, and the orchestrator **force-loads** the
infra-relevant `security-checklists` modules (the candidate set the REVIEW
`security-reviewer` bullet names), loaded 1–N as the spec warrants per that Module
index. The matching diff-stage pass, the reviewer-plus-scanner pairing, and the
Profile-A / missing-subagent interaction all live in that REVIEW bullet — this is
the spec-stage half of the same non-skippable, both-stages pass. (Full
infra-mandatory detail: [`infra-verification.md`](infra-verification.md) §
*REVIEW — mandatory, multi-module security on infra-flavored work*.)

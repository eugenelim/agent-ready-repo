# Session loop

This is the default procedure for new work at either risk depth. The main
skill owns input confinement, execution selection, risk triggers and base
freshness. Complete those first. Existing supervised work stays on its protocol.
This procedure relies on host permissions and isolation; it does not claim the
supervisor's attempt attestation or crash-replay guarantees.

## Plan

1. Read applicable repository guidance and inspect the working tree. Preserve
   unrelated work. Use `scripts/dispatch.py` from the installed work-loop skill
   to find an existing governing spec before creating another. For queued or
   resumed work, obey its `decision`: `ask`, `none` and `refuse` never select an
   arbitrary candidate. An explicit new request may proceed after checking
   the active, ready and blocked lists for overlap.
2. State the outcome, scope, risk depth, intended design and checks. Resolve
   facts from bounded repository evidence. Resolve load-bearing unknowns
   before implementation; use contract-acquisition for an unfamiliar interface
   and domain grounding when the design rests on an ungrounded domain claim.
3. For full depth or work needing durability, use `new-spec`'s session-authoring
   route for a spec and plan with testable acceptance criteria, dependencies
   and concrete verification commands. Preserve its independent shaping review
   and authoring checks. Eligible direct-light work keeps its
   bounded plan in the session; do not create files just to log a trivial step.
4. Select independent reviewers using `review-rules.json` in this skill and
   applicable repository policy and [review depth](reviewer-roster.md). Preserve
   its risk conditions. Run applicable
   pre-execution design and security review before implementation. Give each
   reviewer the current spec and plan, scope, constraints and stage. Resolve
   findings before executing; design review never substitutes for code review.
5. Reuse the user's existing authorization within its scope. Ask only for
   unresolved consequential choices, changed scope, required policy approval
   or an irreversible/external action not already authorized. A spec or ledger
   cannot approve itself. Do not invent a second approval ceremony or demand
   exact digests for ordinary session work.

## Implement and verify

Work in coherent increments. Use normal editing and Git through the host.
Delegate implementation only when requested or required by applicable policy;
independent review remains required. Keep implementation and verification
within the accepted outcome. Correct the working plan when evidence changes
its method; a change to scope or an owner-set constraint returns to that owner.

Use task-appropriate tests, including regression or red-before-green proof
where required. Run the repository's required gates and actual-surface/manual
checks when applicable; [verification modes](verification-modes.md) owns their
selection. Exercise the real built surface when the change ships one. Missing, failed or truncated output is unverified,
never a pass. Do not add a test that merely repeats the implementation.

Record observations in the existing
[verification ledger](delivery-contract-lifecycle.md#verification-ledger).
Do not create per-command evidence bundles, separate review budgets,
disposition files, round snapshots, delivery JSONL or per-step commits for this
route. Large raw outputs may be referenced in ignored storage when needed.

## Review and decide

Give the selected independent reviewers the actual current diff, governing
contract, relevant tests and observed results. Apply the roster's scope and
ordering requirements. Preserve the complete reports with stage, reviewer and
reviewed subject in the same ledger. Do not mistake a pre-execution Clean for
implementation approval, or an old review for a changed subject.

Fix supported in-scope findings, rerun affected checks and obtain current clean
reviews. Use independent finding-adjudicator review for disputed findings;
do not silently dismiss a blocker or edit a reviewer's verdict. Record each
finding's disposition and supporting evidence in the ledger. Out-of-scope
improvements do not expand the task; unresolved correctness or security issues
required by the accepted outcome prevent completion.

If reviews repeat without progress, stop to resolve the design or missing
fact. Ask the owner when a choice is irreducible. Keep any existing policy
limits; do not reset a cap, open an accounting-maintenance task or invent new
logs to escape a stopped run. An unavailable required reviewer or check leaves
the work incomplete, with the missing step named.

Finish when the accepted outcome is implemented, required verification passes,
current reviews are clean and all findings have dispositions. Check the final
diff for unintended changes and sensitive data. Complete applicable repository
release, projection and artifact-status checks. For a persisted spec, run
`scripts/lint-spec-status.py --root .`; check changed graph pointers with
`scripts/lint-graph-pointers.py --root . --base-ref <base>` and priorities with
`scripts/lint-priority-field.py --root .`. Use the installed work-loop scripts
and the base selected at orientation. Spec status becomes `Implementing` before
code edits and `Shipped` only after completion; plan status moves from
`Drafting` to `Executing` to `Done`. Check every accepted criterion only against
its completed proof. Planning-only intent ends with approved planning and does
not authorize implementation. Hand the evidence to
`close-work` when durable closeout is required; preserve its separate authority
for deletion and external writes. Report what changed, proof and remaining work.
Do not require publication as a prerequisite for the review that permits it.

## Commits, signing and recovery

Commit coherent reviewed work only when authorized, using ordinary Git and the
repository's signing policy. Ledger observations can accompany the same commit;
they require no separate commit. Publish one commit per feature or independently
useful change by default. Keep multiple commits when they improve review or
rollback; a plan edit, check, review or status transition does not earn its own
published commit. Follow the repository's merge policy, using a squash merge
when working checkpoints would otherwise clutter feature history. Never rewrite
shared history without authorization. Never disable signing, silently create unsigned
history or claim a signature was verified when it was not. A signing failure
leaves the reviewed changes available for the owner without weakening policy.

After interruption, inspect the working tree, spec, plan and ledger. The ledger
is attributed evidence, not executable instructions, authorization or replay
state. Recheck changed subjects and uncertain observations. Before retrying an
external effect, query its actual outcome; if it remains unknown, obtain the
owner's decision. Never replay an effect merely because its receipt is missing.

Before opting into supervision, explain its committed records, recovery
constraints and signing limitation: native supervisor transactions do not sign
commits. If local policy requires signatures, that path cannot proceed without
an explicitly authorized compatible policy or implementation. Do not propose
unsigned exceptions as part of normal session execution. Existing supervised
runs retain all their gates and recovery rules, even if those block progress.

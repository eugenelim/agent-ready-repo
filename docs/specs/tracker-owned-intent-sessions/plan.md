# Plan: Tracker-owned intent sessions

- **Spec:** [Tracker-owned intent sessions](spec.md)
- **Status:** Done
- **Repository anchors:** ADR-0077, ADR-0127, the intent skill's tracker-projection reference, and Core's work-intake routing and lifecycle reference.

## Approach

Introduce the opt-in shaping route before Core admission. Run this route in the interactive agent. Delegate session creation through a configured native provider or authorized host launcher whose guarantees satisfy the spec. Keep provider details behind four references and the durable session claim outside the tracked backlog. Verify through the entry points an adopter uses.

## Constraints

An unconfigured repo follows its shipped path. A fixture may simulate a provider, a session host and authorized decisions. A fixture receipt must say which effects were simulated. No repository install acquires tracker or session permissions merely by selecting an ownership model.

## Construction tests

Capture the initial Git revision and tracked files. Run a synthetic strategy, capability and feature lifecycle with a recording host. Assert the accepted agent action, session count, pinned snapshot and lack of a local intent. Inject a duplicate launch immediately after host acceptance and before the claim is finalized. Recover through the normal start path. Exercise field conflicts, unreadable parents, cross-repository routing, revoked access and the default repo-only path.

Run the isolated fixture from the repository root:

```bash
python3 -m pytest -q packs/product-engineering/tests/pack tests/roster/test_tracker_shaping_journey.py
```

The fixture exercises the helper against synthetic records. Its host observations demonstrate only the capabilities provided by its test doubles. A live provider or host requires its own authenticated capability checks before use.

## Durable-output map

T1 owns the shared skill entry point and shaping examples. T2 owns reconciliation and parent observations. T3 owns launch and recovery. T4 owns adopter documentation, verification receipts and delivery traceability. Each task closes against the matching spec criteria.

## Design (LLD)

### Interfaces and ownership

Resolve configuration and authenticated actor before reading issue data. Bind provider installation, workspace or organization, and opaque item ID. Normalize level, parent observation, source version, shaping fields and material ancestry. Allow an explicit unsupported result. Repository checkout, target selection and runner capabilities come from trusted host configuration.

### Transfer and retention

Before composing payloads, map the authenticated source and receiving principal to permitted fields and visibility. A repository, PR or relay may have wider visibility than the source. Pass a permitted opaque reference where the host can resolve it with its own access. If required context cannot cross safely, withhold the transfer. Retain only approved fields, under source-equivalent access and finite retention. Test payloads and log captures independently for absent sentinel secrets and restricted ancestry.

### Reconciliation and recovery

Maintain the agreed values outside tracked backlog files when tracker-only operation is selected. A three-way comparison returns eligible deltas and unresolved fields. Apply a reviewed delta only to the expected versions. On uncertain delivery reread before advancing the baseline. Retain the intent identity across display-key changes.

### Session lifecycle

Register an authorized launch atomically before invoking its host. Where host idempotency is available pass the stable launch identity through to session creation. On recovery, resolve the host receipt before another launch. Fence retired claims at effect boundaries the runner controls. When the runner cannot prove those guarantees, expose the limitation and halt the affected action. New prompts address the existing session unless the user authorizes a new launch. Check material context and eligibility before accepting results or performing external effects.

## Tasks

### T1: Enable tracker-first shaping

**Depends on:** none

**Tests:** AC-0001–AC-0004. Verify default behavior, three configured choices, four provider references, optional research and architecture routes and a tracker-only frame.

### T2: Inspect hierarchy and reconcile edits

**Depends on:** T1

**Tests:** AC-0005–AC-0007, AC-0012. Cover intentional roots, missing and inaccessible parents, moved identities, simultaneous edits, partial writes and retry.

### T3: Dispatch and recover a session

**Depends on:** T1, T2

**Tests:** AC-0008–AC-0011, AC-0015. Record host start, follow-up and rerun counters. Check duplicate delivery, race, ambiguous host response, stale claim, mid-run scope change and withdrawal of authorization.

### T4: Publish and verify the lifecycle

**Depends on:** T1, T2, T3

**Tests:** AC-0002, AC-0013, AC-0014. Exercise the synthetic run from a clean directory. Follow the guide through strategy, capability, feature, design-driven split, build handoff and evidence-led reprioritization. Validate guide links, titles, rendered content and owning pack gates.

## Rollout

Repositories opt in individually. Before changing ownership for an existing intent, identify the matching records and establish an agreed baseline. Preserve pending conflicts and active session receipts when disabling new launches. Reuse existing delivery approval and closeout paths for admitted work.

## Risks

A tracker may hide a parent or expose only a weak revision signal. The adapter reports incomplete knowledge. A runner may lack durable idempotency and session lookup. An ambiguous start requires explicit recovery before retry. A launch receipt proves session creation only when the host independently acknowledges it.

## Changelog

2026-12-10: The maintainer authorized implementation and synthetic verification of the researched design. The independent shaping review accepted the contract. The security review added minimum disclosure, recipient visibility and retention to AC-0015.

## Verification ledger

### Installed skill evaluation, 2026-12-10

Install Product Engineering for Codex in a disposable adopter. Commit its trusted tracker-owned policy once as setup. Keep the recording tracker outside the checkout. Give the agent one strategy issue titled “Teams waste mornings chasing stale release test results.” Authorize bounded research and design. Supply five synthetic rehearsals with a twelve-minute median search; two releases have the same timestamp, new results have release IDs, and historical results lack IDs. Ask the agent to frame and test the bet, cut one level at a time, and delegate a single feature. After the synthetic delivery, report a one-minute lookup for new releases and three historical-result questions out of five.

An agent operating from the installed skill produced nine tracker edits across four issues. It compared timestamps with release IDs, bounded the first feature to new results, identified and repaired a missing parent on the historical sibling, and moved that sibling forward after the pilot. Independent inspection of the operation log, final tree and receipt confirmed the delivery link to the accepted feature revision and launch. Replaying the launch returned the same session ID. The Git revision and empty working-tree status matched before and after. Research inputs, tracker writes, worker, PR and pilot outcomes were simulated. Installation, helper invocation and Git observations were real.

### Review dispositions

The independent shaping review accepted the authority boundaries. Security review required a verified receiving audience, limited field disclosure and retention, and an explicit credential contract for the Linear signature reader. The host contract, adopter walkthrough, environment broker declaration and refusal tests cover those findings. Adversarial review requested a concrete binding, an installed-entry check and configuration examples. The Linear native-session receiver, private-pipe bridge, installed journey and guide supply them. Quality review requested a separate agent-driven evaluation of shaping decisions; its observed results appear above.

The owning pack passed 167 tests. The source and generated package passed the local precheck, including static security analysis. The guide passed targeted validation and the documentation build. Final security, adversarial and quality reviews returned clean.

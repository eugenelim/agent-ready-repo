# Verification ledger

## Contract authoring

The draft passed the spec metadata check and graph pointer check for one changed spec. The priority check exited zero. Commands used the installed work-loop scripts.

```sh
python3 .agents/skills/work-loop/scripts/lint-spec-status.py --root .
python3 .agents/skills/work-loop/scripts/lint-priority-field.py --root .
python3 .agents/skills/work-loop/scripts/lint-graph-pointers.py --root . --base-ref origin/main
```

### Shaping reviewer — draft spec with sibling plan

> Clean
>
> - Target `docs/specs/hosted-ref-freshness/spec.md`.
> - Reviewed revision is the Draft text supplied in the authoring packet.
> - Review context is spec shaping. The sibling plan supplied implementation context.
> - Consulted surfaces include the accepted provider-neutral scope, supplied spec and plan, and supplied new-spec contract guidance.
> - Grounding gaps affecting the contract are absent. Live file reads returned no output, so this verdict binds to the supplied draft.
>
> The criteria cover authorized fallback success, exact target identity, offline comparison, incomplete history, policy denial, and release outputs. Each admits a design that can satisfy it and an observable failing case.

Disposition: no findings.

## Implementation review and verification

The security reviewer cleared the draft contract. The design pass covered target binding, configuration authority, policy denials and offline comparison. It used the universal review method and a routed checklist summary. Deployed account permissions remain adopter-specific.

The adversarial reviewer found that a shallow checkout could hide a provable stale result and requested task-level verification artifacts. Both Git paths now preserve reverse-ancestry proof, and the plan names the artifacts. The reviewer checked the source and its installed projections and returned “Clean — ready to commit.”

The quality reviewer required a transport-sensitive partial-clone test and assertions on the helper’s eligibility signal. The new fixture snapshots Git metadata and confirms that an ordinary object lookup can reach its promisor. The comparison leaves the snapshot intact without contacting the promisor. The timeout and missing-repository cases check the eligibility field. The final quality verdict was “Clean — ready to commit.”

The implementation security pass tested missing objects with Git 2.56 and Git 2.50.1. Both returned unverified and preserved Git metadata. The compatibility probe removed lazy-fetch suppression and verified that the transport restriction still prevented remote access. The reviewer also confirmed that installed instructions, helper and evals match their sources.

### Installed surface and skill scenarios

An authorized read of the live repository default branch supplied its repository identity, branch name and full commit ID in one response. The installed helper reported current when invoked with the matching explicit target and observed ID. This exercised one live host integration.

Manual scenario review of the installed skill produced these decisions:

- Eligible transport failure and an exact authorized repository match permit one live lookup and local comparison.
- An explicit policy denial retains unverified status without another lookup.
- A response from a different fork cannot establish the target's identity. The branch stays unverified.
- An unavailable integration leaves the result unverified. Work may continue with notice.
- A proven stale result stops work for an approved update.

The focused suite passed all 59 tests in 52.24 seconds. Ruff, mypy and repository precheck passed, including the self-host check, deep skill lint, core release consistency and Bandit. The integration smoke check returned current. Spec metadata, graph pointers and priority checks passed. The runtime probes covered two Git versions on one operating system. Other deployed integrations and their access policies were outside the verification environment.

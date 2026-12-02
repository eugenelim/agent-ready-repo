# Plan: PR requalification and reviewer context

- **Spec:** [spec.md](spec.md)
- **Status:** Done

## Design (LLD)

Keep existing reference ownership: Coordinate owns priority, dependency cycles,
owner/run status and readiness. Writing owns reviewer context and publication
privacy. The entrypoint routes every publication through that privacy check;
Iterate routes stale-target preparation through Coordinate and re-gathers after
an owner-managed update. No executable synchronization or upstream integration
is added. GitHub's documented code-scanning rules differ from status checks;
read the repository's effective rules rather than infer a shared block.

External source material is implementation research only. Transfer bounded state/evidence
patterns when confirmed in source; do not inherit its command surface, runtime,
permissions, waiver semantics or storage. Lack of host acceptance capability
must be explicit and cannot be reported as a verified acceptance.

## Tasks

### T1: Extend guidance and behavior corpus

**Owned by:** current session
**Depends on:** none
**Touches:** GitHub skill references, entrypoint, evals and existing tests;
root research survey and release documentation.
**Done when:** AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007,
AC-0008, AC-0009, AC-0010, AC-0011, AC-0012 have source guidance and observed synthetic decisions.
**Tests:** V1 `python -m pytest packs/github/tests -q`; V2 independent scenario
exercise with positive and adverse outcomes recorded in the ledger.

### T2: Verify distribution and close reviews

**Owned by:** current session
**Depends on:** T1
**Touches:** pack/plugin version, changelog, generated marketplace, spec ledger.
**Done when:** V3 `make lint-ruff lint-mypy`, `make build-self`, `make precheck`,
scoped tests, `agentbundle render/install/diff` in isolated scratch pass; V4
required independent reviews are clean. Use `AGENTBUNDLE_USER_ROOT` for isolation.
Run `lint-contract-item-alignment.py`, `lint-spec-status.py`,
`lint-graph-pointers.py --base-ref origin/main` and `lint-priority-field.py`.

## Risks and limits

Natural-language decisions are sampled, not enforced scheduling. No live GitHub
writes, upstream runtime execution or new cross-ADE integration is claimed.
GitHub/ADE policy and support must be discovered at use time, never guessed.

## Durable-output map

T1 owns runtime, evaluation and research. T2 owns distribution and verification.

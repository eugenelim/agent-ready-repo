# Plan: GitHub PR creation and session coordination

- **Spec:** [spec.md](spec.md)
- **Status:** Executing
- **Repository anchors:** existing GitHub PR skill, mode references, construction
  tests and eval fixtures; root and packs guidance; existing GitHub how-to guide.

## Approach

Extend the existing router and preserve its security controls. Add conditional
references for creation, writing, coordination, and stack-aware decisions.
Use host-native discovery rather than a mandatory VelaTerm dependency.

## Constraints

No new executable scheduler, provider install, automatic history rewrite,
native-stack merge executor, live PR test mutation, or unrelated pack adaptation.
The shipped predecessor spec is historical and remains unchanged.

## Design (LLD)

Creation operates on committed local work, prepares exact text outside the
worktree, uses explicit `gh` repo/base/head arguments, and reads back results.
The existing approval gate remains the default for new GitHub mutations; host
instruction precedence and explicit existing authorization still govern.

Coordination maintains a small operator-readable table in the user-approved
project context. It records identity, owner, dependencies, expected revisions,
evidence and next action, not executable commands or transferable authority.
The coordinator alone releases shared work within its actual authorization;
owners acknowledge responsibility. Lack of atomic locking is explicit.

Session support is optional discovery/read/status/message capability. VelaTerm
is an example accessed through its installed skill contracts; other hosts use
their exposed equivalents. No guessed API or hidden endpoint is introduced.

Native stack membership uses a read-only GraphQL query for
`repository(owner:$owner,name:$repo){pullRequest(number:$number){headRefOid
baseRefName stack{number baseRefName}}}`. The
[primary schema](https://docs.github.com/en/graphql/reference/pulls) defines
`stack: PullRequestStack` as null for a nonmember. Require a successful response,
no GraphQL errors, a non-null repository/PR, and an explicit `stack` key.
Null permits existing procedures; an object identifies native membership;
missing fields, errors, or unavailable schema mean unknown and hold mutation.
Read-only review can continue. Dependency plans still support serial landing
without native stacks. Recheck the same snapshot before each remote mutation.

## Tasks

### T1: Creation and coordination contracts are usable and bounded

**Depends on:** none
**Touches:** packs/github/.apm/skills/github-pr/**
**Tests:** V1 goal-based: `python3 -m pytest packs/github/tests/skills/github-pr/ -q`.
V2 manual QA: an isolated agent follows shipped guidance against the new canned
cases; record per-case observed decisions and pass/fail in the ledger. Covers
AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0006, AC-0007, AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0013, AC-0014, AC-0015, AC-0016, AC-0017, AC-0018, including original mode regressions.
**Done when:** New modes route correctly; cold-context decisions preserve the
authorization, ownership, freshness, and fallback contracts.

### T2: Adopters receive the same feature through the pack

**Depends on:** T1
**Touches:** packs/github/**, guides/github/**, docs/product/changelog.d/**
**Tests:** V3 goal-based: `make build-self`, `make lint-ruff lint-mypy`,
`make precheck`, `python3 tools/validate_guides.py`,
`python3 tools/check-guide-index.py`, `python3 tools/lint-guide-titles.py`.
Exercise the local `agentbundle render` and repo-scope Codex install commands
from docs/VERIFICATION.md with `--pack github` in a fresh scratch directory.
**Done when:** Pack sources, metadata, guide, journey and projections agree.

### T3: Independent review closes the delivery

**Depends on:** T2
**Tests:** V4 manual QA plus reruns for supported fixes; installed new-spec
`lint-contract-item-alignment.py` and work-loop spec status/graph/priority checks.
**Done when:** Current reviews are clean and each acceptance criterion has
evidence in notes/verification-ledger.md.

## Durable-output map

T1 owns runtime guidance and sanitized research additions. T2 owns user guidance
and release history. T3 verifies all outputs against the spec.

## Risks

Natural-language tests are probabilistic. Cooperative message ownership is not
a lock. Native stacks remain a deliberate read-only boundary in this delivery.

## Rollout

Ship a patch release of the existing GitHub pack. No new primitive or dependency.

## Changelog

Implementation requested by the user; session route reuses that authorization.

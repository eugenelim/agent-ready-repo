# Plan: Hosted ref freshness

- **Spec:** [spec.md](spec.md)
- **Status:** Executing
- **Repository anchors:** Core work-loop skill, its base freshness helper and regression suite, and the repository verification entries.

## Approach

Keep provider selection and account authorization with the adopter. Keep local commit comparison in the shipped helper so each transport yields the same verdict.

## Constraints

Use only approved read-only access. No provider SDK, credential handling or execution of commands drawn from repository content is necessary.

## Construction tests

Exercise the shipped command against temporary Git repositories for equality, ancestry, missing history and invalid observations. Use skill scenarios for policy and identity decisions made outside the helper.

## Durable-output map

The core pack owns the skill, scripts and tests. Build the self-host projections, bump the core pack and add a product changelog fragment in the same change.

## Design (LLD)

### Interfaces & contracts

Preserve the helper's JSON statuses and exit behavior. Use a remote advertisement for the native path. For an authorized host observation, validate the target selector and full object ID before checking local history. The skill owns the provenance check before calling the helper. Only trusted adopter configuration or explicit user authorization selects an integration.

### Failure, edge cases & resilience

A valid ID alone does not establish its source. If the host, repository, target branch or live default branch cannot be resolved consistently, leave freshness unverified. Avoid lazy fetches during offline comparison. Distinguish an incomplete graph from a proven negative. Keep local update preparation and approval on the existing native route.

## Tasks

### T1: Resolve and compare the live target

**Depends on:** none

**Verification:** Regression tests in `packs/core/tests/skills/work-loop/test_check_base_freshness.py`.

**Tests:** Exercise AC1, AC3 and AC4 in the base freshness suite with full and shallow histories and malformed observations.

### T2: Route approved observations and ship the core pack

**Depends on:** T1

**Verification:** Scenario review of `packs/core/.apm/skills/work-loop/evals/evals.json` against the installed work-loop instructions.

**Tests:** Exercise AC2 through explicit policy, target binding and unavailable-provider scenarios. Verify AC5 through the self-host build, lint and precheck.

## Rollout

Ship the skill and helper together with the core pack version bump. Existing installations use their current instructions until updated.

## Risks

An account with access to a different fork can return a valid commit for the wrong repository. An incomplete clone can report a false negative if a missing ancestor is treated as stale. Both cases are covered by the target-binding and ancestry checks.

## Changelog

- Drafted for the authorized provider-neutral freshness change.

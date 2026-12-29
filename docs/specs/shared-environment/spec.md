# Spec: Shared environment skill

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0071
- **Brief:** none
- **Discovery:** none
- **Depends on:** none
- **Contract:** none
- **Shape:** mixed
- **Risk triggers:** security-boundary, structural-interface, persistent-representation

> **Spec contract:** this document defines what done means. Agent Rules,
> Testing Strategy, Acceptance Criteria and Durable Outputs are the completion
> contract. Outcome, What Changes, Follow-ons and Assumptions are working
> material.

## Outcome

A team that runs live work in a long-lived shared cloud account gets one installable skill, `shared-environment`, that any new agent session can pick up in a bound owner, observer or reviewer role, without depending on an earlier session's memory. Success means every live change is gated on the user's direct go in the owner's session, recorded in a hash-chained journal and an append-only decisions record, sealed write-once, isolated per person's lane, and reviewable from sealed evidence alone.

## What Changes

- New skill `shared-environment` (SKILL.md, role references, record formats, AWS provider reference, stdlib Python tools) — `packs/platform-engineering/.apm/skills/shared-environment/`.
- Redaction redacts every person and session name, with no prefix exemption — `scripts/envlib.py` in that skill.
- Activation queries for the skill, and the skill listed under `[pack.evals]` — `.apm/skills/shared-environment/evals/`, `packs/platform-engineering/pack.toml`.
- Test suite for the tools — `packs/platform-engineering/tests/skills/shared-environment/`, registered with CI in `.github/workflows/build-check.yml`, `Makefile`, `tools/lint-ci-parity.py` and `tools/test_local_ci_shared_test_deduplication.py`.
- Pack version 1.2.0 and the AWS CLI v2 prerequisite in `[pack.first-value]` — `pack.toml`, `.claude-plugin/plugin.json`; release note — `docs/product/changelog.d/`.
- Pack README skill list, a how-to guide and its sidebar entry — `packs/platform-engineering/README.md`, `guides/platform-engineering/how-to/operate-a-shared-environment.md`, `guides/platform-engineering/README.md`, `docs-site/astro.config.ts`, and the skills-catalogue entry in `docs-site/src/skills-catalogue.toml`.
- The Azure provider reference drops its maintainer name and dated deprecation promise; the owner asked for it to ship in this release — `packs/platform-engineering/.apm/skills/generate-iac/references/providers/azure.md`.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| User-facing promise | A new user-visible skill | `packs/platform-engineering/README.md` skill list; `guides/platform-engineering/how-to/operate-a-shared-environment.md` | platform-engineering pack | AC20, AC21, AC22, AC23 | README lists the skill; the guide names its three roles and its AWS-only, macOS/Linux scope, and the docs site builds |
| Interface compatibility | The journal, decisions, seal, profile, capture and inventory records are parsed by the tools and by adopters' records | `references/formats.md` (journal, decisions, seal, profile, capture run); `references/aws.md` § Sweep families (`inventory.json`) | platform-engineering pack | AC3; T2 content pin | Each record has exactly one defining section, in the file named here |
| Release history | A new primitive is a minor release | `docs/product/changelog.d/` fragment; `pack.toml` and `plugin.json` at 1.2.0 | platform-engineering pack | AC17, AC18 | Fragment names 1.2.0 and the new skill |
| Current architecture | none — the pack keeps no architecture record; the skill's SKILL.md states its structure | — | — | — | — |

## Agent Rules

### Always do

- Keep every tool Python 3 standard library only, invoked as `python3 -I -B scripts/<name>.py`.
- Keep the tools' behavior identical to the downstream source at commit `7d1ba663`, except the removal of the `nf-` session-name redaction exemption. Tool code changes beyond that one are limited to conforming to the repository's ruff rules.
- Write shipped skill text as portable guidance: name no adopter organization, repository, account, person, model, internal issue, internal path or dated decision.

### Ask first

- Any change to a record format's fields or rules beyond what the downstream source holds.
- Any change that weakens a floor in SKILL.md (user's direct go in the owner's session, relays never count, reviewer read-only except holds, teardown on exact journalled IDs only, observer read-only calls only, no provider call before preflight and identity match).
- Adding any provider call verb to the capture or records allowlists.

### Never do

- Add a third-party dependency, a new top-level directory, or an agent definition.
- Make a live cloud call, create a bucket, or put a real account identifier anywhere. Shipped skill text uses only AWS's documentation example `123456789012`. Tests use only `123456789012`, `000000000000`, `111111111111`, `444444444444` and `555555555555`.
- Ship the downstream repository's own features: the tracker-comment gated-run approval record, unconfirmed owner notes, the `nf-` session-name exemption, or lab-specific names and paths.

## Testing Strategy

- Tool behavior (journal, fencing, holds, caps, bookings, lanes, seals, decisions, redaction, records push/pull, capture runner, inventory, reviewer checks): TDD-shaped regression suite ported from the downstream suite, because each rule is a compressible invariant the downstream tests already pin. It also proves the lint conformance changed no behavior. Exercised through function calls and a fake CLI seam; no network.
- Redaction without the prefix exemption: TDD — the ported assertions that kept `nf-` names assert redaction instead.
- Shipped text stays portable and complete: goal-based checks — a scan for adopter-specific strings and IDs, content pins for every floor, and a resolver for cross-file section citations.
- Skill wiring (frontmatter, evals, pack metadata, version, changelog, guide, CI registration): goal-based checks — the catalogue linter, the changelog validator, the docs-site build and the CI parity and dedup gates.
- Activation: goal-based check with the headless activation runner over the skill's queries; run result recorded in the verification ledger.

## Acceptance Criteria

- [x] AC1 — `agentbundle catalogue lint --root . --deep` exits 0.
- [x] AC2 — `packs/platform-engineering/.apm/skills/shared-environment/SKILL.md` frontmatter `name` is `shared-environment`.
- [x] AC3 — `python3 -m pytest packs/platform-engineering/tests/skills/shared-environment -q` exits 0.
- [x] AC4 — `test_harvest_parity.py` holds the 422 node IDs the source suite collects at `7d1ba663`, each mapped to this suite's path or to a successor ID the file lists with its reason, and fails unless every mapped ID is collected.
- [x] AC5 — A suite test proves that redaction replaces the session name `nf-window-1` in `arn:aws:sts::123456789012:assumed-role/lab-role/nf-window-1` and in the `principalId` value `123456789012:nf-window-1`.
- [x] AC6 — A suite test fails if any file under `.apm/skills/shared-environment/` matches, case-insensitively, any of: `asset-factory`, `asset factory`, `aws-lab`, `lab-window`, `deliveryevidence`, `(?<![\w-])nf-`, `track session`, `tracker`, `binding session`, `opus`, `sonnet`, `user decision`, `owner note`, `\.work/`, `(?<![\w/])#\d{3,}`, or `\b20\d\d-\d\d-\d\d\b(?!T)` other than the IAM policy version `2012-10-17`.
- [x] AC7 — A suite test fails if any file under `.apm/skills/shared-environment/` contains a run of exactly 12 digits, bounded by non-digits, other than `123456789012`.
- [x] AC8 — A suite test fails if any file under `packs/platform-engineering/tests/skills/shared-environment/` contains a run of exactly 12 digits, bounded by non-digits, other than `123456789012`, `000000000000`, `111111111111`, `444444444444` or `555555555555`.
- [x] AC9 — A suite test fails if any file under `.apm/skills/shared-environment/` cites a step of another skill file by number: the file's name, with or without `.md`, a path or backticks, followed by `step` or `steps` and a number (`review step 15`, `` `review.md` step 10 ``, `` `references/review.md` step 12 ``).
- [x] AC10 — A suite test fails unless every cross-file section citation in the skill, written `` `<file>` § `<heading>` ``, names text equal to a whole heading of that file, every `§` in the skill belongs to such a citation (so `` `formats.md` § role-binding rows `` fails), no prose-form citation `` (`<file>`, <name>) `` remains, and at least one such citation into `references/review.md` exists.
- [x] AC11 — The SKILL.md frontmatter carries a `compatibility` value naming macOS and Linux.
- [x] AC12 — The SKILL.md body has a `## Prerequisites` section naming AWS CLI v2.
- [x] AC13 — `.apm/skills/shared-environment/evals/eval_queries.json` holds at least 10 `should_trigger: true` and at least 10 `should_trigger: false` queries.
- [x] AC14 — `[pack.evals].skills` in `packs/platform-engineering/pack.toml` includes `shared-environment`.
- [x] AC15 — In `agentbundle pack evals run --pack platform-engineering --runs 3`, every `shared-environment` query passes the runner's grading (`THRESHOLD` in `packages/agentbundle/agentbundle/commands/pack_evals.py`).
- [x] AC16 — `ruff check` with the repository configuration reports no violation under `packs/platform-engineering/.apm/skills/shared-environment/` or `packs/platform-engineering/tests/skills/shared-environment/`.
- [x] AC17 — `pack.toml` and `.claude-plugin/plugin.json` both carry version `1.2.0`.
- [x] AC18 — `python3 tools/changelog.py validate` exits 0 with a fragment for platform-engineering 1.2.0.
- [x] AC19 — `pack.toml` `[pack.first-value]` `prerequisites` names AWS CLI v2.
- [x] AC20 — `packs/platform-engineering/README.md` lists `shared-environment`.
- [x] AC21 — `guides/platform-engineering/how-to/operate-a-shared-environment.md` names the owner, observer and reviewer roles, AWS, macOS and Linux.
- [x] AC22 — That guide is linked from `guides/platform-engineering/README.md` and from the platform-engineering sidebar in `docs-site/astro.config.ts`.
- [x] AC23 — `npm run build --prefix docs-site` exits 0.
- [x] AC24 — `packs/platform-engineering/.apm/skills/generate-iac/references/providers/azure.md` contains neither `Named maintainer` nor `validated by v1.1`.
- [x] AC25 — `python3 tools/lint-ci-parity.py` exits 0.
- [x] AC26 — `python3 -m pytest tools/test_local_ci_shared_test_deduplication.py -q` exits 0.
- [x] AC27 — `make lint-ruff lint-mypy` exits 0.
- [x] AC28 — `make precheck` exits 0.

## Follow-ons

- eugenelim: downstream issue tracker, first live capture — confirms the AWS CLI `--debug` response-header format the request-ID extraction reads.
- eugenelim: downstream issue #1332 (remaining part) — exact per-verb flag allowlist for the capture runner.

## Assumptions

- Defaulted: Technical: the downstream source at `7d1ba663` (its IAM-user refusal included) is the reviewed baseline — default: harvest it; if wrong: a later downstream fix is folded in as a named change (settled by: eugenelim).

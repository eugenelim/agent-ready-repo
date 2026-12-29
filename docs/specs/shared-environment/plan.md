# Plan: Shared environment skill

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `packs/AGENTS.md` (export boundary, version bump, portable content; § Writing pack tests, with the recorded exception below); `guides/_shared/reference/catalogue-authoring-standards.md` (§ One test process per skill; subject-module loading; suite cost); `guides/_shared/reference/skill-authoring-standards.md` (frontmatter, prerequisites, evals); ADR-0071 (runtime export boundary and test placement); `pyproject.toml` `[tool.ruff]` (line length 99, selected rules).

## Approach

Harvest the downstream `aws-lab-environment` skill at commit `7d1ba663` into the pack as `shared-environment`. Copy the tools, remove the `nf-` exemption, and conform them to the repository's ruff rules. Port the downstream test suite and conform it the same way; it proves the conformance changed no behavior. Rewrite the prose files for portability. Register the suite with CI. Wire the pack metadata, evals, guide and release note. Close with gates and independent adversarial and security reviews of the full diff.

## Constraints

- Source is a read-only clone at `/tmp/af-src/repo`, commit `7d1ba663`; nothing is written back to it. Its suite collects 422 tests and passes (`422 passed, 41 subtests`).
- Ruff's unsafe fix `PTH100` (`os.path.abspath` → `Path.resolve`) removes the link refusal in `envlib.safe_path` (trial with unsafe fixes on the downstream source at its earlier commit `a12a097f`; `safe_path` is the same code at `7d1ba663`).
- Running the AC6 and AC7 patterns over the source `scripts/` matches only the `envlib.py` comment above the name pattern and the `nf-` exemption, both named changes below. No script handles a gated-run approval record. The local-folder default `~/.agentbundle/shared-environment/<env>/<lane>/` is already the source's (`envlib.py`).
- Tools are POSIX-only (`fcntl` journal lock) and need AWS CLI v2 for provider calls.
- No live cloud calls in any test or check; provider calls go through the executor seam with a fake.

## Construction tests

- `packs/platform-engineering/tests/skills/shared-environment/`: the ten ported suites (`test_capture.py`, `test_capture_hardening.py`, `test_envlib.py`, `test_iam_user.py`, `test_inventory.py`, `test_lanes.py`, `test_owner_tools.py`, `test_parity.py`, `test_records.py`, `test_roles.py`), plus `test_portable_content.py` (AC6–AC8), `test_skill_text.py` (AC9–AC12 and the floor and format content pins), and `test_harvest_parity.py` (AC4).

## Durable-output map

| Output | Task |
| --- | --- |
| README skill entry, how-to guide, guide index, sidebar | T5 |
| `formats.md` and `aws.md` § Sweep families record definitions | T2 |
| Changelog fragment, version 1.2.0, first-value prerequisite | T5 |

## Design (LLD)

### Design decisions

- **Harvest, then conform.** Behavior stays the downstream source's; the ported suite proves it. The pack copy is the one maintained from here, since the downstream repository deletes its local copy once it installs the pack.
- **One skill, three role modes.** Role comes from the recorded role binding; per-role references load only for the bound role.
- **Profile through `AGENT_RULES.md`.** The skill reads the profile path from the adopter's `AGENT_RULES.md` row. The guide suggests `docs/environments/<env>.md` as the adopter's location; the skill text names no path of its own.
- **Local folder.** Default `~/.agentbundle/shared-environment/<env>/<lane>/`, following the `~/.agentbundle/` user-scope home that credbroker, the atlassian write-back and catalogue-curation already use.
- **Cross-file citations by section name.** References cite each other as `` `<file>` § `<heading>` `` with the whole heading text in backticks, never by step number and never in prose form such as `(aws.md, Sweep families)`, so renumbering a list cannot silently retarget a citation and the resolver knows where the name ends.

### Data & schema

`references/formats.md` defines format 1 for the journal, decisions record, seal, profile and local profile, lanes, booking rows and capture run folder. `references/aws.md` § Sweep families defines `inventory.json`.

### Component / module decomposition

`scripts/` keeps the downstream module set: `envlib`, `envappend`, `envwrite` (shared core); owner tools; shared verifiers; observer `capture`, `capture_verify`, `aws_adapter`; reviewer tools; `records*`; `inventory*`. Scripts import siblings by bare name after inserting their own directory.

### Test loading (recorded exception to `packs/AGENTS.md` § Writing pack tests)

That rule forbids putting a skill's `scripts/` on `sys.path` in tests. These scripts import their siblings by bare name, so a unique-name loader would create a second module object and the ported `patch.object` targets would patch a copy the scripts never use. The suite instead relies on the isolation clause in the catalogue authoring standards (§ One test process per skill): it runs in its own pytest process, and a `conftest.py` puts the skill's `scripts/` on `sys.path`, as the atlassian, converters and catalogue-curation suites already do. A guard test asserts each loaded subject module's `__file__` resolves inside this skill's `scripts/`.

### Behavior & rules

Named changes from the downstream source:
- `envlib.py`: the redaction exemption for names starting `nf-` is removed (the `startswith` tuple keeps only `'<redacted-'`); the comment above the name pattern drops the `nf-` clause.
- `test_capture_hardening.py`: `test_lab_sessions_issuer_role_and_role_arns_are_kept` becomes `test_issuer_role_and_role_arns_are_kept`, and its `nf-` inputs move to assertions that the session name is redacted. `test_other_principal_ids_and_iam_user_resources` asserts the `nf-` `principalId` is redacted instead of kept. `test_harvest_parity.py` lists the rename with its reason.
- `test_records.py`: the account-shaped number in a fake error string becomes the synthetic `444444444444`. Its `shared_pull` helper writes every later journal from the first journal's bytes instead of starting each one, so journals meant to share a start cannot land in different seconds (the source test failed about one run in five).
- Scripts and tests are conformed to the repository's ruff rules after the named edits above. The rule-by-rule method is the implementer's; these bind it:
  - Ruff's unsafe fixes are not applied wholesale.
  - A line whose conforming edit would change behavior keeps its code with `# noqa: <rule>` and a reason true at that site. The link refusal in `envlib.safe_path` is the known case.
  - No per-file ignore.
  - Test edits keep every assertion's meaning. The source parity test that scans for the single-quoted `allowed_kinds={'hold'}` is updated to the formatted literal.
  - Behavior evidence is two checks against the pack copy taken after the named edits and before conformance. The ported suite passes. Every module-level name of every script that is not a function, class or module and does not start with `__` has an equal value in both copies. Each copy is loaded in its own `python3 -I` subprocess with only that copy's `scripts/` on the path and prints those values in a stable form (a compiled pattern as its pattern and flags, a set sorted); values built from `__file__` and objects that print a memory address are excluded; the two outputs are compared. This covers `aws_adapter.py` `ALLOW` and `GLOBAL_DENY`, and `envlib.py` `REQUIRED`, the IAM-user verbs and the redaction patterns.
- Skill references: the dangling `` `formats.md` § role-binding rows `` and the partial `` `references/review.md` § Who sends the reviewer `` are repaired to whole headings; every prose-form section citation (in `formats.md`, `owner.md`, `observe.md` and `review.md`) becomes a `§` citation; the LookupEvents bullet in `aws.md` moves under `## API gotchas`, and `` (`aws.md`, LookupEvents) `` cites `` `aws.md` § `API gotchas` ``.
- `SKILL.md` rewritten: name `shared-environment`, the description measured 21/21 on 2026-12-19, `compatibility`, `## Prerequisites`, the floors, role selection, tool list, profile lookup through `AGENT_RULES.md`.
- `formats.md`: the `Gated-run approval record` section is removed, with every reference to it.
- `review.md`: the tracker-comment step is removed; steps cited from other files gain headings, cited in the form AC10 states.
- `owner.md`, `observe.md`, `verdict.md`, `aws.md`: track-session, tracker-comment, Binding-session, dated user-decision, owner-note, model-name, methodology-file, issue-number, internal-path and lab-name references are removed; every other rule stays.

### Failure, edge cases & resilience

Unchanged from the source; the ported suite is the evidence.

### Dependencies & integration

AWS CLI v2 (detected by `capture.py check`, exit 2 with install guidance when absent). No Python packages.

## Tasks

### T1: Copy the skill

- **Spec mapping:** Outcome; AC5.
- **Verification mode:** goal-based.
- **Depends on:** none
- **Tests:** the whole source skill folder (`SKILL.md`, `references/`, `scripts/`) is copied; before conformance and prose rewrite, `diff -r` of the source folder against the pack copy shows only the two `envlib.py` edits. That copy is kept in a scratch folder as the conformance baseline, and the T3 baseline run reads its prose.
- **Done when:** Tests hold.

### T2: Portable skill prose

- **Spec mapping:** AC1, AC2, AC6, AC7, AC9–AC12; Durable Outputs (record formats).
- **Verification mode:** goal-based.
- **Depends on:** T1, T3
- **Tests:** `test_portable_content.py` and `test_skill_text.py` pass, and the ported suite still passes after the rewrite (its `test_iam_user.py` reads the `aws.md` § `Lane isolation policy template (abac)` JSON block and `test_parity.py` reads `SKILL.md` and the role references). `test_skill_text.py` pins each of the six SKILL.md floors, and pins one defining heading per record: `formats.md` for journal, decisions, seal, profile and capture run; `aws.md` § Sweep families for `inventory.json`.
- **Done when:** Tests pass and `agentbundle catalogue lint --root . --deep` exits 0.

### T3: Port and conform

- **Spec mapping:** AC3, AC4, AC5, AC8, AC16.
- **Verification mode:** TDD-shaped regression (ported).
- **Depends on:** T1
- **Tests:** the ported suite passes before conformance (baseline), then after conformance; the module-level value comparison against the T1 baseline holds for every script; `test_harvest_parity.py` passes; `ruff check` clean on both paths; `tools/lint-pack-test-boundary.py` passes.
- **Done when:** Tests pass.

### T4: Evals

- **Spec mapping:** AC13, AC14, AC15.
- **Verification mode:** goal-based.
- **Depends on:** T2
- **Tests:** `eval_queries.json` authored from the 21 queries used in the 2026-12-19 name test (10 positive, 11 negative); the activation run's per-query result recorded in `notes/verification-ledger.md`.
- **Done when:** every query passes in the recorded run.

### T5: Pack wiring, guide and release

- **Spec mapping:** AC17–AC24; Durable Outputs.
- **Verification mode:** goal-based.
- **Depends on:** T2
- **Tests:** version strings at 1.2.0; `[pack.first-value]` prerequisite and recovery name AWS CLI v2; fragment from `python3 tools/changelog.py new --package platform-engineering --version 1.2.0`; `python3 tools/changelog.py validate` exits 0; README entry, guide page, guide index and sidebar entry present; azure.md phrase check; `npm ci --prefix docs-site && npm run build --prefix docs-site` exits 0.
- **Done when:** Tests pass.

### T6: CI registration

- **Spec mapping:** AC25, AC26.
- **Verification mode:** goal-based.
- **Depends on:** T3
- **Tests:** the suite path added beside the other platform-engineering skill suites in `.github/workflows/build-check.yml` and `Makefile`; a disposition in `tools/lint-ci-parity.py`; `tools/test_local_ci_shared_test_deduplication.py` membership and digest re-pinned; both gates exit 0.
- **Done when:** Tests pass.

### T7: Gates and review

- **Spec mapping:** AC27, AC28.
- **Verification mode:** goal-based.
- **Depends on:** T1–T6
- **Tests:** `make lint-ruff lint-mypy` and `make precheck` exit 0; adversarial and security reviewers return clean on the full diff, recorded in `notes/verification-ledger.md`.
- **Done when:** Tests pass.

## Rollout

- **Delivery:** ships in platform-engineering 1.2.0; adopters opt in by installing or updating the pack.
- **Infrastructure:** none created by the pack; the records bucket is an adopter steward action.

## Risks

- The capture runner has never run against a live account; the request-ID header parse may need adjustment after the first live capture (Follow-on).
- Literals inside functions, such as the `startswith` tuple the redaction reads in `envlib.py`, are checked only by the ported suite, which does not exercise every branch.

## Changelog


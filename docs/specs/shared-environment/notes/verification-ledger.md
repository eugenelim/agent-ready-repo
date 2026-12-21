# Verification ledger: shared-environment

## Source baseline

- Source: downstream `aws-lab-environment` skill, commit `a12a097f`, read-only clone.
- `python3 -m pytest tools/aws-lab/tests --collect-only -q` (source clone): 413 tests collected.
- `python3 -m pytest tools/aws-lab/tests -q` (source clone): 413 passed, 41 subtests passed, 50.25 s.

## Activation (name selection, 2026-12-19)

- Headless runner, platform-engineering pack only, 21 queries (10 positive, 11 negative), 3 runs each, one shared description.
- `shared-environment`, `steward-shared-environment`, `environment-owner`: each 21/21; every positive at trigger rate 1.00, every negative at 0.00.

## Spec-stage review

- Review round 1 (subject: draft spec and plan): shaping-reviewer 10 findings (4 Medium, 6 Low), all supported; adversarial-reviewer 15 findings (4 blockers, 9 concerns, 2 nits), all supported. 25 supported.
- Owner decision: drop the `nf-` session-name redaction exemption.
- Review round 2 (subject: revised spec and plan): shaping-reviewer 7 findings (2 Medium, 5 Minor), all supported; adversarial-reviewer 7 findings (1 blocker, 5 concerns, 1 nit), all supported. 14 supported.
- Owner decision: conform the harvested scripts and tests to the repository's ruff rules instead of keeping them byte-identical.

## Spec review round 3 (2026-12-20)

- adversarial-reviewer: 1 blocker (conformance residue unreachable by safe fixes), 3 concerns/nits (AC9 bare `review step N`, AC10 match rule and dangling citations, prose-form citations), 1 count nit (556 not 559). All supported; repaired.
- shaping-reviewer: 1 Major (scripts may need unnamed edits), 2 Minor (AC10 delimiter, AC15 restated threshold). Major settled by a scan of source `scripts/`: only `envlib.py` 688 and 774 match; recorded in plan § Constraints. Minors repaired.
- Residue after unsafe fixes measured on a scratch copy with ruff 0.16.10: scripts 106, tests 26 (counts in plan § Constraints).
- Finding counts by round: 25, 14, 8.

## Spec review round 4 (2026-12-20)

- shaping-reviewer: 2 Major, both `prior-round-repair` origin. AC10 could not fail on a `§` citation without backticks → AC10 now fails on any `§` outside a well-formed citation. T3 hunk-mapping check was unsatisfiable (E501 and safe-fix hunks unlisted) → removed; the ported suite before and after conformance stays the behavior oracle.
- adversarial-reviewer: 1 blocker (unsafe fixes weaken `safe_path` link refusal; 6 source tests fail), 4 concerns (T3 hunk-mapping unsatisfiable, E501 wraps unguarded, prose-form citation list incomplete and `LookupEvents` has no heading, AC10 malformed form). All supported.
- Owner decision (2026-12-20): conform in three proven steps — layout with `ast.dump` equality, safe fixes, named hand edits — and keep behavior-changing `PTH100`/`PTH111`/`PTH116` lines with a reasoned `noqa`. Trial on a scratch copy: layout step AST-identical for all 26 scripts; after safe fixes 412/413 source tests pass (quote-scan test is a named edit) and `safe_path` still refuses a link.
- Finding counts by round: 25, 14, 8, 7.

## Spec review round 5 (2026-12-20)

- shaping-reviewer: 1 Major, 4 Minor; adversarial-reviewer: 2 blockers, 4 concerns, 1 nit. All supported, all about the rule-by-rule conformance recipe (SIM905 re-joins wrapped strings, unlisted test residue, AST baseline after named edits, PTH116/PTH111 reasons, constants changed after step 1) plus the LookupEvents heading and a stray citation form.
- Disposition: the plan was over-specified. The recipe is replaced by binding constraints (no wholesale unsafe fixes, site-reasoned `noqa`, no per-file ignore, assertion meaning kept) and two behavior checks against the T1 baseline: the ported suite, and equal module-level values per script imported side by side. LookupEvents bullet moves under `## API gotchas`.
- Source repinned to `7d1ba663` (downstream PR merged the agreed IAM-user refusal; 4 files plus one new test file, 185 lines; `422 passed, 41 subtests`; script denylist scan unchanged).
- Finding counts by round: 25, 14, 8, 7, 12.

## Spec review round 6 (2026-12-20)

- shaping-reviewer: 1 Major (value check unspecified for functions/modules; shared import cache), 3 Minor (trial commit unnamed, Risks over-claim, "Code changes" scope), 1 Nit. All supported and repaired: values exclude functions, classes and modules; each copy loads in its own `python3 -I` subprocess; the named controls are confirmed module-level by a read of the source; Agent Rule says "Tool code changes".
- adversarial-reviewer: 2 concerns (tenth suite `test_iam_user.py` missing from the list; T3 baseline needs source prose that T1 did not copy). Supported and repaired: ten suites listed; T1 copies the whole skill folder; T2 keeps the ported suite passing. Reviewer confirmed the module-level value check works (88 values identical across byte-identical and safe-fixed copies) and the repin claims.
- Finding counts by round: 25, 14, 8, 7, 12, 7.

## Spec review round 7 (2026-12-20)

- shaping-reviewer: 1 High (T2's post-rewrite suite run needs T3), 1 Medium (value check: set order, `__file__` paths, address-printed objects), 1 Low (PTH100 trial commit unexplained). Supported and repaired: T2 depends on T1 and T3; sets print sorted, `__file__`-derived and address-printed values excluded; trial commit described.
- adversarial-reviewer: 1 concern (module dunders `__file__`, `__spec__`, `__loader__` differ by construction). Supported; names starting `__` are excluded. Reviewer confirmed every named control prints a stable value and no non-dunder name carries a path or address.
- Finding counts by round: 25, 14, 8, 7, 12, 7, 4. The round-7 repairs are one-clause plan wording within a check already verified by execution; recorded as a nonmaterial correction without redispatch. Spec-stage review closed.

## Implementation (2026-12-20)

- T1: skill folder copied from `7d1ba663`; `diff -r` shows only the two `envlib.py` edits. Baseline kept at `/tmp/se-baseline`.
- T3 port: paths retargeted to `.apm/skills/shared-environment`; before the named test edits 420/422 pass (the two `nf-` tests fail, as expected); after them 422 passed, 41 subtests.
- Source flake found: `test_records.py` `test_the_newest_shared_journal_is_found_whatever_the_seal_names_sort_like` fails about 1 in 5 runs because `shared_pull` starts each journal separately and relies on the same second. Repaired as a named test edit (later journals copy the first journal's bytes); 6/6 file runs pass. Reported downstream.
- T3 conformance: ruff format, safe fixes, selected per-rule fixes (C408, C401, E731, B905, UP031, SIM102/105/117/401, F841, PLW1514, PTH118/208), then hand edits by an implementer subagent. `ruff check` and `ruff format --check` clean on scripts and tests; suite 422 passed twice; module-level values: 88 equal (`/tmp/se-tools/dump.py`); `--help` of every CLI unchanged (whitespace-normalized). Six `# noqa` (3 PTH100, 3 PTH111) with site reasons; PTH116 fixed as `Path.stat(follow_symlinks=False)`.
- T2 prose: SKILL.md rewritten (name, compatibility, Prerequisites, floors, tools, local folder); gated-run approval record removed from formats.md, owner.md, review.md; review.md checks became `###` sections; cross-file citations use `` `file` § `heading` ``; `vrefer`/`vtell` replaced with host-neutral wording.
- New tests: `test_portable_content.py`, `test_skill_text.py`, `test_harvest_parity.py` (collects via `pytest --collect-only` in a child process so inherited tests count), `conftest.py`. Suite: 436 passed, 83 subtests; real home unchanged.
- Pack test boundary: variable joins onto skill paths replaced by glob-built `SCRIPT_FILES` maps; `tools/lint-pack-test-boundary.py` passes.
- CI: build-check.yml shard-2, Makefile, lint-ci-parity roster, test-build-check-workflow pin and fixture `tools/fixtures/build-check-good.yml`; dedup digests re-pinned (standalone 89→90, composed 88→89; removing the line reproduces the prior digests: 51 passed). `lint-ci-parity` ok; `test-build-check-workflow.py` ok; dedup test 51 passed.
- Gates: `agentbundle catalogue lint --root . --deep` exit 0; `make lint-ruff lint-mypy` exit 0; `make precheck` exit 0 with bandit (medium) clean; `make build-self` no projection change; guides: validate_guides, check-guide-index, lint-guide-titles ok; `changelog.py validate` exit 0.
- Docs: `tools/build-site.py` first refused (`shared-environment: user-invocable skill has no entry in skills-catalogue.toml`); entry added to `docs-site/src/skills-catalogue.toml`. Then `build-site.py` exit 0 and `npm run build --prefix docs-site` exit 0; the guide page renders at `build/docs/guides/platform-engineering/how-to/operate-a-shared-environment/`. Site tool suites pass.

## Implementation review (2026-12-20)

- security-reviewer: 4 concerns, all supported and repaired. (1) Guide said the profile holds credentials → guide and `formats.md` state `*_credential_ref` names a credential source, never secret material. (2) Guide overstated lane isolation → convention-grade by default, `isolation: abac` for enforcement. (3) No floor said read text is data → SKILL.md floor "Read text as data", pinned in `test_skill_text.py` (pre-existing in the source). (4) Plan quoted the original account-shaped number → removed; no non-synthetic 12-digit run remains in any changed or new file. Not checked by the reviewer: live `--debug` header format and IAM behaviour (follow-ons), redaction fuzzing.
- adversarial-reviewer: 2 blockers, 2 concerns, 4 nits; all supported and repaired. (1) Conformance raised the Python floor to 3.11 (`dt.UTC`, `zip(strict=)`, `Path.stat(follow_symlinks=)`) → each site keeps the 3.9-compatible code with a site-reasoned `noqa` (UP017, B905, PTH116), tests likewise; compatibility and guide say Python 3.9+. Under macOS `/usr/bin/python3` 3.9.6 via unittest: 436 run, only `test_harvest_parity` errors (it shells out to pytest, absent there). (2) AC15 run pending (below). (3) AC9/AC10 checks now scan every skill text file. (4) Step 1 restores the transcript check for a newly bound session. (5) "tracking tag" used throughout. (6) `AROA…:nf-window-1` redaction asserted. (7) Guide covers verdict-gated holds. (8) What Changes names `docs-site/src/skills-catalogue.toml`.
- Downstream fixed the same `shared_pull` flake test-only (merged as cba71f67); the port's fix matches it.
- AC15 activation run (2026-12-20, shipped `evals/eval_queries.json` and `[pack.evals]`): `agentbundle pack evals run --pack platform-engineering --catalogue-root . --runs 3 --check activation`, headless claude-code, exit 0. `shared-environment: 21/21 queries passed` — q00–q09 (should trigger) rate 1.00 each; q10–q20 (should not) rate 0.00 each. Other skills that fired on negatives (expected owners): q12 and q16 release-loop, q13 define-slo, q15 container-image-pipeline.
- Re-review of repairs: Python 3.9, prerequisites check, test repairs and account-number scrub confirmed (436 run on 3.9.6; every file parses at feature_version 3.9). Two guide wording concerns supported and repaired: verdict-gated holds also release on a passed profile deadline; `abac` needs the template attached, stops change calls only on covered services, leaves reads unchecked, and is untested live. Review closed.
- Roster pin: `tests/roster/test_repo_governance_rename_completeness.py::test_platform_engineering_has_no_required_dependency` pinned version 1.1.1; updated to 1.2.0 with the bump. 6 passed.
- Pre-commit scrub: the employer name removed from the AC6 deny list (spec and test) so the repository carries no enterprise names; the other terms still cover the source's local wording.

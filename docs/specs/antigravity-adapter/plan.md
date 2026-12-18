# Plan: antigravity-adapter

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:** `contracts/adapter.toml` (`[adapter.gemini]`, `[adapter.cursor]`, `[adapter.copilot.scope]`, version history); analogous implementations `packages/agentbundle/agentbundle/build/adapters/gemini.py` and `cursor.py`, with tests `packages/agentbundle/tests/build_pipeline/test_adapter_gemini.py` and `test_adapter_cursor.py`; user-scope rewrite precedent `_rewrite_copilot_user_scope_paths` in `packages/agentbundle/agentbundle/commands/install.py`; release procedure `docs/guides/how-to/cut-a-package-release.md` (§ Files that move together, § Cut the next catalogue specification version); dependency spec `subagent-model-mapping-refresh` (AC-0007 and AC-0013 phrase its release checks). Deviation: unlike Copilot, the rewrite also runs in `upgrade` and `diff` (Copilot's own gap there stays out of scope).

> **Plan contract:** `Touches`, `Tests` and `Done when` are what a completion
> gate reads. `Design`, `Approach`, `Grounding` and `Risks` are working
> material. Execution observations go to
> `docs/specs/antigravity-adapter/notes/verification-ledger.md`.

## Approach

The adapter is the Cursor and Gemini shape with fewer primitives: skills copy
into the shared `.agents/skills/` home, agents copy as Markdown with a
frontmatter mapping, and every other primitive is `dropped`. No new projection
mode is needed. The new mechanism is the user-scope rewrite: the build adapter
emits repo-relative paths, and one helper swaps `.agents/agents/` for
`.gemini/config/agents/` before the path jail in every user-scope render
(install, upgrade, diff).

Order: T0 confirms the base, then the ADR, the contract (everything else reads
it), the build module, command wiring, the mechanical pack and release edits,
docs, and the real-wheel check. The riskiest parts are the rewrite's reach
across commands and the shared `~/.gemini/` and `~/.agents/skills/` folders
(AC-0017, AC-0020).

Only this spec, plan, probe notes and verification ledger exist before the
model-mapping change merges.

## Constraints

- ADR-0016 and RFC-0027 set the native-adapter pattern: contract table, frontmatter mapping, distribution-only, opt-in through `allowed-adapters`.
- ADR-0040 routes the skill primitive to the shared `.agents/skills/` home and requires the cohort entry in `[contract.shared-prefixes]`.
- ADR-0013 sets the scope-agnostic emission plus user-scope rewrite pattern.
- `CONTRIBUTING.md` § How decisions become changes routes a settled decision to an ADR rather than an RFC; the agentbundle commit therefore carries `Engine-Change-RFC: n/a — <reason>` for `tools/lint-catalogue-curation-guard.py`.
- `packs/AGENTS.md` requires matching `pack.toml` and `.claude-plugin/plugin.json` bumps; `packages/AGENTS.md` requires package tests to read only bundled data and fixtures.
- Published catalogue releases are immutable.
- New CI suites under `tests/build_pipeline/` gate only when wired into `build-check.yml` explicitly (the gemini and cursor steps are the precedent).

## Construction tests

**Integration tests:** T4's command tests drive install, upgrade, diff and uninstall into temporary repo and home folders (`HOME` and `AGENTBUNDLE_USER_ROOT` both set).

**Manual verification:** T8 installs `core` at repo scope and `architect` at user scope from the built wheel, per `docs/VERIFICATION.md`.

## Durable-output map

| Durable output | Tasks | Implementation evidence | Closeout evidence |
| --- | --- | --- | --- |
| Interface compatibility — contract, bundled copy, release snapshot | T2, T6 | `test_adapter_antigravity.py`; the four `tools/catalogue/` checks | Snapshot equals merged members and pages; row names the new contract version |
| Decision rationale — ADR | T1 | ADR file, `Accepted` | Spec `Constrained by:` cites its number |
| User-facing promise — guides | T7 | Guide diffs | Matrix row matches the contract table |
| Current architecture — architecture and package READMEs | T7 | Diffs | Every adapter and cohort list names `antigravity` |
| Release history — CHANGELOG, README-pypi, fragments | T5, T6 | `tools/changelog.py validate` | One entry per bumped version |
| Operations — operator probe | written with this plan | `notes/operator-probe.md` | Every spec Assumption maps to a probe step |

## Design (LLD)

### Design decisions

- **Separate adapter, not a retargeted `gemini`.** Gemini CLI still serves paid API keys and Enterprise; Antigravity differs in paths, model values, tool names, hooks layout and commands. Rests on: Gemini CLI remaining supported.
- **Skills and agents only.** `command` drops because Antigravity has no command files and `core`'s only command has no skill twin; hooks drop because `core`'s hook scripts print plain text and `agy` expects JSON. Rests on: the docs' description of commands and hook output.
- **Allowlisted tool names, failing closed.** Only names Google's docs or release notes give can be emitted, because a wrong name may hang a subagent. `grep_search`, `find_by_name` and `list_dir` come from release 1.2.7; `WebFetch` drops because no source names a fetch tool. Partial drops narrow an agent; a declared list that maps to nothing would widen it (omission reads as default tools), so the agent is skipped instead. Rests on: omission meaning default tools.
- **Tier map: `opus` inherits, `sonnet`/`haiku`→`flash`.** On a Google account `pro` is Hydrogen at higher effort, never Neon or Claude, so the most capable agents inherit the user's main model. Rests on: issue #1496 and release 1.5.0. `flash_lite` is accepted by the CLI but absent from the docs, so it is not used.
- **Narrow allowed prefixes.** `.agents/skills/` and `.agents/agents/` rather than `.agents/`, so the adapter cannot write `.agents/hooks.json`, `.agents/rules/` or `.agents/mcp_config.json`. At user scope, `.gemini/config/agents/` rather than `.gemini/`, so it cannot touch Gemini CLI's files.
- **No auto-detection.** `~/.gemini/` exists for both Gemini CLI and Antigravity users, so `antigravity` is chosen only by `--adapter` or a saved default, as `gemini` is.
- **Older agentbundle releases refuse the bumped packs.** `_resolve_target_adapter` refuses a pack whose `allowed-adapters` names an adapter the bundled contract lacks, at every adapter and scope; the remedy is upgrading agentbundle first, stated in the ADR, guide and fragments.

Owned by: T1, T2, T3, T4

### Interfaces & contracts

- `[adapter.antigravity]` projections and scope; `[frontmatter-mapping."antigravity-agent-frontmatter"]` with `name`/`description` renames, `tools` `normalize = "to-list"` plus the AC-0010 `values`, and `model` `values = { sonnet = "flash", haiku = "flash" }` (any other value, including `opus`, drops and so inherits).
- The bounded emitted field set lives in `antigravity.py` (the kiro `_IDE_AGENT_FIELDS` coupling rule in the contract comment applies).

Owned by: T2, T3

### Component / module decomposition

- `build/adapters/antigravity.py`: `project` and `project_packs` matching the gemini module's signatures; skill direct-directory copy and orphan sweep; agent Markdown projection. The module carries its own mapping and frontmatter helpers: `gemini._apply_mapping` logs with a `gemini:` prefix and logs every unmapped `model`, gemini's serializer leaves some scalars unquoted, and AC-0031 keeps `gemini.py` unchanged.
- Source reading has one value reader: the adapter's own line grammar (AC-0036 for the block, AC-0034 for each value), decided without PyYAML, which is not a runtime dependency. The grammar exists because the two candidate readers disagree on layouts PyYAML and Claude Code accept. `bounded_metadata._strip_unrecognised_keys` compares raw key text and skips indented lines; `_parse_subset` reads a one-space-indented block as top-level keys; the bounded parser keeps comments inside values, keeps quotes, splits on CR, U+0085 and U+2028, and reads an unindented block list as `{}`. Each of these can make a declared `tools` list or a restriction vanish, so the grammar accepts only a layout on which both readers agree and refuses the rest (owner decision, 2026-12-18). `bounded_metadata.py` still runs first, with `allowed_top_level_keys` set to the AC-0036 keys, for its tag, alias and size refusals. The grammar decodes YAML double-quoted escapes and single-quote doubling in `name` and `description`; `packs/core/.apm/agents/quality-engineer.md` carries `\"` inside a double-quoted description, so the first-party corpus exercises that decoding. `skills`, `metadata` and `color` are accepted and not projected (AC-0008). PyYAML is test-only: it is the agreement oracle for every accepted fixture and the first-party corpus. The grammar's entry point is `implementation-discovered`.
- Design spike: `notes/verification-ledger.md` § Design spike records the throwaway differential run that grounds AC-0034 and AC-0036. Its prototype's implicit-type check was a subset; the adapter uses YAML 1.1's full null and boolean resolver set, and AC-0034's indicator, digit, `+` and `.` rules cover every int, float and timestamp form.
- The serializer writes each string as a YAML double-quoted scalar. It escapes backslash (`\`), `"`, every character outside YAML's printable set (including U+FFFE and U+FFFF), tab, line feed, carriage return, U+0085, U+2028, U+2029 and U+FEFF, and leaves every other character as raw UTF-8.
- AC-0015's oracle is PyYAML (already in `tools/requirements.txt`, not a runtime dependency) in a repository-level test: it reads both the source frontmatter and the projected frontmatter, so the check compares two real YAML parses rather than the encoder's own inverse.
- `adapters/__init__.py`: `ADAPTERS["antigravity"]` and `registry["antigravity"]`.
- `commands/install.py`: a repo-scope dispatch branch beside `gemini`, and a user-scope one that applies `_rewrite_antigravity_user_scope_paths` inside `_render_for_user_scope`. Install, upgrade and diff all render through that function, so each sees user-scope paths before its jail or comparison, and `upgrade.py` and `diff.py` need no edit. `_ADAPTER_NATIVE_DIR["antigravity"] = {"repo": ".agents/agents/", "user": ".gemini/config/agents/"}` feeds the shared-prefix disclosure.
- `cli.py`: the `list-targets` help string.

Owned by: T3, T4

### Failure, edge cases & resilience

- A source tool with no mapping: logged and omitted (AC-0011); a declared list with no mapping skips the agent (AC-0016). Neither fails the build, so packs keep building as new Claude tool names appear.
- Both adapters installed: agents land in different folders, but skills share `.agents/skills/` at both scopes, so reinstall, upgrade and uninstall rely on footprint co-ownership (ADR-0039). Upgrade rewrites a shared skill to the upgrading row's content and updates only that row's digest (`upgrade.py` ~1091-1115, `safety.classify`), so AC-0020 pins presence and ownership of shared paths, not their bytes; uninstall keeps a path another row owns (`uninstall.py` ~252-256).
- A symlinked agent folder, parent folder or agent file: the existing jail (`safety.assert_projection_jailed`) resolves full paths and checks the declared prefixes for install and upgrade. `uninstall` checks the prefixes only at user scope; at repo scope it checks only that the resolved path stays under the repository root (`safety.assert_under`), so AC-0018 pins that narrower bound there. Tightening repo-scope uninstall would change every adapter's uninstall, which is an Ask-first change.
- Uninstall removes only a file whose on-disk digest equals the uninstalling row's recorded digest; any other file it alone owns is kept as adopter-edited, which is why AC-0021 states its removal set by digest.

Owned by: T3, T4

## Tasks

### T0: Implementation base contains the merged model-mapping change

**Depends on:** none
**Tests:**
- Goal-based: after `git fetch origin`, `origin/main` contains the merge of `fix/adapter-model-mapping` (`git merge-base --is-ancestor <merge commit> origin/main` exits 0).
- Record in the ledger the values later tasks step from: contract `version`; latest catalogue release; agentbundle version on `main` and on PyPI; the next free ADR number; the list of packs whose `allowed-adapters` names `gemini`, with each `pack.toml` version.

**Approach:** recreate `feat/antigravity-adapter` from the new `origin/main`, carrying this spec folder across as one commit.
**Done when:** both checks are recorded in the verification ledger.

### T1: An ADR records the antigravity adapter decisions

**Depends on:** T0
**Tests:**
- Goal-based: `docs/adr/<T0 next number>-antigravity-cli-distribution-adapter.md` exists with `Status: Accepted` and covers the decisions the spec's Decision rationale row names, and a search of the ADR finds both accepted least-privilege risks (default tools beside a listed set; the unverified `run_command` policy); the ADR index check the `new-adr` skill runs passes; the spec's `Constrained by:` names the number.

**Done when:** the ADR index check passes.

### T2: Contract declares the antigravity adapter

**Depends on:** T0, T1
**Touches:** `contracts/adapter.toml`, `packages/agentbundle/agentbundle/_data/adapter.toml`
**Tests:**
- TDD in `packages/agentbundle/tests/build_pipeline/test_adapter_antigravity.py`: parse the bundled contract and assert AC-0001, AC-0003 (against the T0-recorded version), AC-0004, AC-0005, AC-0009's map values and AC-0013 against a literal allowed-names set held in the test.
- AC-0002: schema validation through `tests/build_pipeline/test_contract.py`; byte identity of the two contract copies through `python3 tools/catalogue/check_contract_parity.py` (package tests cannot see `contracts/`).
- Anchor sweep, contract-version pins: every test under `packages/agentbundle/tests/` that a search for the T0 contract version string finds (today these include `test_adapter_gemini.py`, `test_adapter_cursor.py`, `test_contract.py` and `tests/unit/test_contract_v0_3_schema.py`).
- Anchor sweep, cohort pins: `tests/build_pipeline/test_shared_prefix_contract.py`, `tests/unit/test_shared_prefix_disclosure.py`.

**Done when:** `python3 -m pytest packages/agentbundle/tests/build_pipeline packages/agentbundle/tests/unit/test_contract_v0_3_schema.py packages/agentbundle/tests/unit/test_shared_prefix_disclosure.py -q` and `python3 tools/catalogue/check_contract_parity.py` pass.

### T3: Build adapter projects skills and mapped agents

**Depends on:** T2
**Touches:** `packages/agentbundle/agentbundle/build/adapters/antigravity.py`, `packages/agentbundle/agentbundle/build/adapters/__init__.py`, `packages/agentbundle/agentbundle/cli.py`
**Tests:**
- TDD at `antigravity.project` with temporary fixture packs: AC-0008, AC-0009, AC-0010, AC-0011, AC-0016, AC-0034 and AC-0036 (captured stderr), AC-0012, AC-0014, and the repo-relative half of AC-0006.
- TDD for AC-0015 in `tests/roster/test_antigravity_frontmatter_yaml.py`: project one fixture agent per AC-0015 class, assert one projected file per class, and compare PyYAML's read of each output's `name` and `description` with PyYAML's read of the fixture source; the fixtures live beside the test.
- Corpus check for AC-0014 in the same roster module: every first-party agent in `packs/*/.apm/agents/*.md` (19 at drafting) projects, and its `name`, `description` and pre-mapping `tools` equal PyYAML's read of its source. Roster tests may read `packs/`; package tests may not.
- TDD at `antigravity.project` for the refusals: one fixture per AC-0034 and AC-0036 condition. The fixtures include:
  - a BOM-prefixed file;
  - a quoted `"tools"` key, both at column 0 and in a one-space-indented block;
  - a quoted `'disallowedTools'` key, a flow-mapping block and an explicit `? tools` key;
  - a `permissionMode: default` agent with no `tools`;
  - a lone CR, and a U+2028, after a `model` line;
  - a tab before `#`, a tab-indented `metadata` child, and a plain `<<` description;
  - `tools` as an unindented block list and with a trailing comment, in both the bare and the `[ ]` form;
  - a bare `name:`, and plain `@foo`, `[x` and `=` descriptions;
  - a `.5` name, and `.5e+3` and `2026-12-18` descriptions;
  - `tools: Read, Bash` followed by a two-space `  - x` line, with and without an earlier `metadata:`;
  - under `metadata:`, a `key: value` line next to a `- value` line in either order, a repeated nested key, and the nested keys `[a, b]:`, `? x: y` and `<<: [Read]`.
- Differential test for AC-0014, AC-0034 and AC-0036 in the roster module, ported from the design spike. It drives `antigravity.project`, not the grammar function, so it observes the reader the adapter actually uses. It runs:
  - the spike's full hostile key × value × indent cross product, plus the nested-block, mixed-shape and duplicate-key cases;
  - a seeded random part (fixed seed, bounded count so the suite stays under a minute).

  It asserts:
  - PyYAML reads every accepted variant as the same keys, `name`, `description`, `tools`, `model` and `color`;
  - a floor on accepted variants, including some with mapped `tools`;
  - for a fixed subset, that the projected `tools` equal the AC-0010 mapping of PyYAML's read.
- TDD for the AC-0036 positives (each traced to AC-0036 and AC-0008): a blank line and a column-0 comment are accepted, and an agent carrying `skills`, `metadata` and `color` projects without those keys. The roster module asserts that PyYAML reads every accepted fixture as the same `name`, `description` and `tools` (AC-0014).
- For AC-0016, a `tools` list whose entries all fail to map; for AC-0034, `tools` as a bare key, `[]` and `null`; AC-0012 uses a source with no `tools` key.
- TDD: AC-0028 through `registry` and `list-targets`, updating `tests/unit/test_cli_list_targets_help.py` and the adapter list in `tests/_support.py`.

**Done when:** `test_adapter_antigravity.py`, `test_cli_list_targets_help.py` and `tests/roster/test_antigravity_frontmatter_yaml.py` pass, and `make lint-ruff lint-mypy` passes.

### T4: Install, upgrade, diff and uninstall handle both scopes

**Depends on:** T3
**Touches:** `packages/agentbundle/agentbundle/commands/install.py`
**Tests:**
- TDD integration in `tests/integration/test_install_antigravity.py`, driving the command entry points: AC-0006, AC-0007, AC-0017, AC-0035, AC-0018 (leaf-folder, parent-folder and per-file symlink fixtures through install, upgrade and uninstall, with repo-scope uninstall fixtures resolving outside the repository root; skipped where symlinks are unavailable), AC-0019 (captured stderr), AC-0020 (digests of each adapter's own files and state-row ownership of shared skill paths, both orders, both scopes), AC-0021 (matching-digest, edited-file, co-owned, and gemini-upgrade-then-uninstall cases).
- Anchor sweep: projection-layout, orphan-scanner and adapter-resolution tests parametrize over every adapter in the bundled contract (`packages/AGENTS.md`); fix any that fail for `antigravity`. `tests/unit/test_install_argparse_adapter_flag.py`, `tests/unit/test_orphan_sweep_guards.py` and `tests/unit/test_adapter_symlink_policy.py` also name adapters.
- AC-0022: `test_adapter_gemini.py` passes.
- AC-0031: `git diff --exit-code <T0 base> -- packages/agentbundle/agentbundle/build/adapters/gemini.py` exits 0, and a script comparing the parsed `[adapter.gemini]` table at the T0 base and at HEAD reports equal.
- AC-0032: `git diff <T0 base> -- packages/agentbundle/tests/build_pipeline/test_adapter_gemini.py` changes only lines holding the T0 contract version string.

**Done when:** `python3 -m pytest packages/agentbundle/tests -q` passes, with the AC-0031 and AC-0032 checks clean.

### T5: Gemini-enabled packs opt in to antigravity

**Depends on:** T2
**Touches:** `packs/*/pack.toml`, `packs/*/.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `docs/product/changelog.d/`, and the pinned tests below
**Tests:**
- Goal-based (WIDE, one uniform transform) for AC-0023 and AC-0025: a script adds `"antigravity"` after `"gemini"` in each T0-listed pack's `allowed-adapters` and bumps `pack.toml` and `plugin.json` one patch; re-running it yields a zero diff; `make build-self` refreshes the marketplace listing; `agentbundle validate packs/<pack>` passes for each.
- Goal-based for AC-0026: one fragment per pack through `python3 tools/changelog.py new …`, each naming the agentbundle upgrade requirement.
- Pinned tests to update and re-run: `tests/roster/test_registry_upgrade_notes.py`, `tests/roster/test_shipped_packs_v07_declarations.py`, `tests/roster/test_architect_design_reviewer_projection.py`, `packs/credential-brokers/tests/pack/test_pack_install.py`, `packs/desk-research/tests/pack/test_project_knowledge_boundaries.py`, `packs/frontend-engineering/tests/skills/frontend-engineering/test_visual_authority_release.py`, plus any other test a repository-wide search for a bumped version or for the gemini adapter list finds.

**Done when:** the zero-diff re-run, every validation, `python3 tools/changelog.py validate`, the pinned tests and `make precheck PRECHECK_ARGS="--with-tests --base origin/main"` pass.

### T6: The catalogue release and the agentbundle version ship together

**Depends on:** T2, T5
**Touches:** `contracts/*.json`, `packages/agentbundle/agentbundle/_data/`, `contracts/releases/catalogue/<N.M>/`, `contracts/catalogue-spec.toml`, every file in the release guide's § Files that move together
**Tests:**
- Goal-based for AC-0024, following § Cut the next catalogue specification version: `python3 tools/catalogue/rewrite_member_ids.py --version <N.M>`, member and page snapshot, `[[release]]` row with `[release.pages]`, `python3 tools/catalogue/sync_contract_inventory.py --write`; then the four AC-0024 checks against the repository.
- Goal-based for AC-0033: parse `contracts/catalogue-spec.toml` and compare the newest `[[release]]` row's `adapter_contract` with the bundled contract `version`.
- Goal-based for AC-0027: every listed file carries the version; `tests/roster/test_registry_upgrade_notes.py` and `tests/roster/test_okf_catalogue_discovery.py` pass.

**Done when:** the four catalogue checks, both roster suites and a second `make build-self` with no diff pass.

### T7: Docs and CI name the antigravity adapter

**Depends on:** T3
**Touches:** `guides/_shared/reference/adapter-support.md`, `guides/_shared/how-to/install-packs.md`, `guides/_shared/reference/agentbundle.md`, `docs/architecture/distribution-routes.md` (the "declares eight adapters" sentence and the Copilot user-prefix rewrite sentence), `docs/architecture/overview.md`, `packages/agentbundle/README.md`, `packages/agentbundle/README-pypi.md`, `.github/workflows/build-check.yml`, `tools/lint-ci-parity.py`
**Tests:**
- Goal-based for AC-0030, per `tests/AGENTS.md` § A new roster module needs a named step and a parity entry: `build-check.yml` names both `test_adapter_antigravity.py` and `test_antigravity_frontmatter_yaml.py`, the roster step carries the `!cancelled() && steps.python.conclusion == 'success'` guard, `tools/lint-ci-parity.py` has its `STEP_DISPOSITION` entry, and `python3 tools/lint-ci-parity.py` exits 0.
- Goal-based for the User-facing promise row: a search of `adapter-support.md` finds the unverified label, both accepted least-privilege risks, the never-auto-detected note and the upgrade-agentbundle-first note.
- Goal-based for the Durable Outputs rows: a repository search for the current adapter and cohort lists (`codex, cursor, gemini, copilot`; "declares eight adapters") finds none left without `antigravity`.

**Done when:** the lint, both searches and the docs build named in `docs/VERIFICATION.md` pass.

### T8: The built wheel installs core for antigravity

**Depends on:** T4, T5, T6
**Tests:**
- Manual QA per `docs/VERIFICATION.md` for AC-0029: build the wheel, install it into a fresh virtualenv, run `agentbundle install --pack core --adapter antigravity` in a temporary repo and `agentbundle install --pack architect --adapter antigravity --scope user` under a temporary `HOME` (`core` is repo-only), and record the file trees, the dropped-primitives warning and exit codes.

**Done when:** the observed trees and output are recorded in the verification ledger.

## Rollout

- **Delivery:** one PR after `fix/adapter-model-mapping` merges; reversible by reverting before release, but the catalogue release, agentbundle version and pack versions are immutable once published.
- **Deployment sequencing:** the model-mapping change lands first; the agentbundle tag follows merge, per the release guide. Adopters must upgrade agentbundle before installing the bumped packs.
- **External-system integration:** none at build time; runtime confirmation waits on the operator probe.

## Risks

- `main` moves between T0 and merge, so a version, release or ADR number is taken by another PR; re-run T0's reads and re-step from the new values.
- The dependency branch rewrites the same contract region or gemini tests; T0 bases on its merge before any contract edit.
- A roster or pack test outside T2–T5's sweeps fails only on CI; dispatch `test-corpus.yml` on the branch before review.

## Changelog

- 2026-12-18: plan approved by eugenelim (build strategy)

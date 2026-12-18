# Spec: antigravity-adapter

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** [ADR-0016](../../adr/0016-gemini-cli-full-parity-adapter.md), [ADR-0040](../../adr/0040-route-cohort-skills-to-shared-agents-skills-home.md), [ADR-0013](../../adr/0013-copilot-full-parity-user-scope-adapter.md), [ADR-0004](../../adr/0004-repo-scope-per-adapter-projection.md), and [ADR-0190](../../adr/0190-antigravity-cli-distribution-adapter.md)
- **Depends on:** spec:subagent-model-mapping-refresh
- **Contract:** `contracts/adapter.toml` (new `[adapter.antigravity]` table and `antigravity-agent-frontmatter` mapping)
- **Shape:** integration
- **Risk triggers:** security-boundary, structural-interface, multi-feature

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` define completion. `Durable Outputs` is also protected
> after approval. `Outcome`, `What Changes`, `Follow-ons` and `Assumptions` are
> working material.

## Outcome

A developer who runs Google's Antigravity CLI (`agy`) installs catalogue packs
with `--adapter antigravity` and gets the packs' skills and subagents in the
folders `agy` reads, at repo and user scope, and can upgrade, diff and uninstall
them there. No projected subagent names a tool or model value outside the sets
Google's documentation or release notes give, or holds more tools than its
source declaration grants.

## What Changes

- New `antigravity` adapter table and `antigravity-agent-frontmatter` mapping — `contracts/adapter.toml` and its bundled copy `packages/agentbundle/agentbundle/_data/adapter.toml`, at the next adapter-contract minor version.
- `antigravity` joins the `.agents/skills/` reader cohort — `[contract.shared-prefixes]` in the same contract.
- New build adapter module and registry entry — `packages/agentbundle/agentbundle/build/adapters/antigravity.py` and `adapters/__init__.py`.
- A user-scope path rewrite from `.agents/agents/` to `.gemini/config/agents/`, applied wherever user scope renders — `packages/agentbundle/agentbundle/commands/install.py`, `upgrade.py`, `diff.py`.
- Every pack that allows `gemini` also allows `antigravity`, with matching `pack.toml` and `.claude-plugin/plugin.json` patch bumps — `packs/*/`.
- The next catalogue specification release and the next `agentbundle` patch — a new `contracts/releases/catalogue/<N.M>/`, `contracts/catalogue-spec.toml`, and the agentbundle release files.
- An Antigravity row in the adapter support matrix, and `antigravity` in the architecture, package and reference adapter lists.
- The `gemini` adapter's behaviour is unchanged.

## Durable Outputs

| Semantic role | Applicability | Destination | Owner | Expected evidence | Closeout condition |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | The adapter contract is a published catalogue member | `contracts/adapter.toml`, bundled `_data/adapter.toml`, the new release snapshot | agentbundle maintainers | Contract tests; AC-0024's repository-tree catalogue checks; AC-0033 | The snapshot equals the merged members and pages, and its `[[release]]` row names the AC-0003 contract version |
| Decision rationale | A new adapter is a durable architectural decision | `docs/adr/0190-antigravity-cli-distribution-adapter.md` | repository owner | ADR `Accepted`, cited by this spec | The ADR records adapter identity, primitive set, tier map, tool-name policy, fail-closed tool rule, hooks deferral, user scope, pack opt-in, that older agentbundle releases refuse the bumped packs, and the two accepted least-privilege risks (default tools beside a listed set; the unverified `run_command` policy) |
| User-facing promise | Adopters choose an adapter from the support matrix | `guides/_shared/reference/adapter-support.md`, `guides/_shared/how-to/install-packs.md`, `guides/_shared/reference/agentbundle.md` | agentbundle maintainers | Matrix row and caveat note; adapter lists name `antigravity` | The row matches the contract table, labels docs-only facts unverified, names the two accepted least-privilege risks (default tools beside a listed set; the unverified `run_command` policy), says `antigravity` is never auto-detected, and says older agentbundle releases must upgrade first |
| Current architecture | Adapter roster and cohort appear in architecture and package docs | `docs/architecture/distribution-routes.md` (adapter sentence, user-prefix rewrite sentence), `docs/architecture/overview.md`, `packages/agentbundle/README.md`, `packages/agentbundle/README-pypi.md` | agentbundle maintainers | Each adapter or cohort list names `antigravity` | Every list matches the contract |
| Release history | agentbundle and every opted-in pack change version | `packages/agentbundle/CHANGELOG.md`, `README-pypi.md`, one product changelog fragment per bumped package | agentbundle maintainers | AC-0026 | One entry per bumped version; pack fragments name the agentbundle upgrade requirement |
| Operations | No host here has `agy`; docs-only facts need a probe | `docs/specs/antigravity-adapter/notes/operator-probe.md` | repository owner | Probe procedure with expected observations | Every § Assumptions item maps to a probe step |

## Agent Rules

### Always do

- Keep every tool name the adapter can emit inside the AC-0013 set.
- Regenerate the bundled `_data/adapter.toml` from `contracts/adapter.toml` in the same change, and keep the two byte-identical.
- Label every Antigravity behaviour that only Google's documentation, release notes or forum supports as unverified, in the guide and in the ADR.
- Take every version, release and ADR number from `main` (and PyPI for agentbundle) as recorded at plan task T0, never from an example in this spec.

### Ask first

- Emitting any Antigravity tool name, model value, or frontmatter field outside the sets this spec names, including `excludeDefaultComponents` or `commandExecutionPolicy`.
- Projecting `command`, `hook-body` or `hook-wiring` for `antigravity`.
- Any change to another adapter's projection, mapping, or install, upgrade or diff path, including Copilot's matching user-scope upgrade gap.
- Adding `antigravity` to `SELF_HOST_ADAPTERS`.

### Never do

- Edit `contracts/`, `packages/agentbundle/`, `packs/`, the guides, or any version or release file before `fix/adapter-model-mapping` has merged to `main`.
- Add a new projection mode, an `adapter.schema.json` structural change, a new top-level directory, or a new dependency.
- Change an already-published catalogue release snapshot.
- Write or delete a projected file outside the declared allowed prefixes at either scope, except through repo-scope `uninstall`'s existing repository-root bound (§ Accepted Risk).

## Testing Strategy

- **Contract shape and mapping values (AC-0001, AC-0002, AC-0003, AC-0004, AC-0005, AC-0013): TDD.** Projection rules, version, cohort, allowed prefixes and the tool allowlist are compressible invariants a contract-parse test pins.
- **Agent projection and registry (AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0014, AC-0015, AC-0016, AC-0028, AC-0034, AC-0036): TDD.** Field values, mapping, drop logging, the fail-closed skips, frontmatter quoting and registration are pure transforms checked at the adapter's `project` boundary and the registry; the AC-0014 and AC-0015 comparisons run PyYAML at repository level.
- **Install, upgrade, diff and uninstall at both scopes (AC-0006, AC-0007, AC-0017, AC-0018, AC-0019, AC-0020, AC-0021, AC-0035): TDD, exercised by integration tests.** The user-scope rewrite, path jail, symlink refusal, drop warning, diff report and cross-adapter coexistence only prove out through the command handlers writing into a temporary repo and home.
- **Unchanged gemini, pack opt-in, versions, release snapshot and CI wiring (AC-0022, AC-0023, AC-0024, AC-0025, AC-0026, AC-0027, AC-0030, AC-0031, AC-0032, AC-0033): goal-based check.** Each is proven by an existing suite, validator, lint, diff or grep run against the repository tree.
- **The shipped CLI (AC-0029): manual QA, exercised end to end.** The built wheel's `agentbundle install` runs against a temporary repo and home, per `docs/VERIFICATION.md`.
- **Runtime behaviour inside `agy`: outside this delivery's verification.** No host here has `agy`; the operator probe owns it.

## Acceptance Criteria

### Contract

- [x] **AC-0001.** `contracts/adapter.toml` declares `[adapter.antigravity]` with exactly these modes: `skill` → `direct-directory` to `.agents/skills/`; `agent` → `direct-file` to `.agents/agents/` with `frontmatter-mapping = "antigravity-agent-frontmatter"`; `command`, `hook-body`, `hook-wiring` and `kiro-ide-hook` → `dropped`.
- [x] **AC-0002.** The contract validates against `contracts/adapter.schema.json`, and `packages/agentbundle/agentbundle/_data/adapter.toml` is byte-identical to `contracts/adapter.toml`.
- [x] **AC-0003.** The contract `version` is one minor above the T0-recorded `main` value, and the version history names the antigravity adapter.
- [x] **AC-0004.** `[contract.shared-prefixes]` lists `antigravity` in the `.agents/skills/` cohort.
- [x] **AC-0005.** `[adapter.antigravity.scope]` declares `allowed-prefixes.repo = [".agents/skills/", ".agents/agents/", ".agentbundle/"]` and `allowed-prefixes.user = [".agents/skills/", ".gemini/config/agents/", ".agentbundle/"]`.
- [x] **AC-0013.** Every value in the `antigravity-agent-frontmatter` tools map is a member of `read_file`, `edit_file`, `write_file`, `run_command`, `search_web`, `grep_search`, `find_by_name`, `list_dir`.

### Agent projection

AC-0008, AC-0009, AC-0010, AC-0011, AC-0012, AC-0014, AC-0015 and AC-0016 apply only to an agent that neither AC-0034 nor AC-0036 skips.

- [x] **AC-0008.** A projected agent's frontmatter keys are a subset of `name`, `description`, `tools`, `model`, and its body is byte-identical to the source body.
- [x] **AC-0014.** A projected agent's `name`, `description` and pre-mapping `tools` list equal the values a YAML 1.1 reader (PyYAML `safe_load`) reads from the source, with `name` falling back to the file stem when the source omits it.
- [x] **AC-0015.** For each of these source `name` and `description` classes, the agent is projected and PyYAML `safe_load` reads each projected value back as exactly the string it reads from the source: quoted YAML indicator characters; quoted implicit-type words (`"null"`, `'yes'`, `"1.0"`); double-quoted values with escaped quotes, backslashes, control characters, line separators and noncharacters (`\"`, `\\`, `\t`, `\x07`, `\u2028`, `\uFFFE`); single-quoted values with doubled quotes; and characters outside the Basic Multilingual Plane.
- [x] **AC-0009.** Source `model` `sonnet` and `haiku` project to `flash`; source `opus`, an absent `model`, and any other value project no `model` key, so the agent inherits the parent's model.
- [x] **AC-0010.** Source tools map `Read`→`read_file`, `Edit`→`edit_file`, `MultiEdit`→`edit_file`, `Write`→`write_file`, `Bash`→`run_command`, `WebSearch`→`search_web`, `Grep`→`grep_search`, `Glob`→`find_by_name`, `LS`→`list_dir`, in source order with duplicates collapsed.
- [x] **AC-0011.** When at least one source tool maps, each source tool outside the AC-0010 map is omitted, and the build logs one line naming the agent and the omitted token.
- [x] **AC-0012.** An agent whose source has no `tools` key projects with no `tools` key.
- [x] **AC-0016.** An agent whose source `tools` holds no entry that maps is not projected, and the build logs one line naming the agent and the reason.
- [x] **AC-0034.** An agent is not projected, and the build logs one line naming the agent and the reason, when:
  - agentbundle's bounded metadata parser refuses its source frontmatter;
  - the source has no `description`;
  - a `name` or `description` value is not a double-quoted scalar using only YAML-defined escapes, a single-quoted scalar, or a plain scalar that starts with no YAML indicator character, digit, `+` or `.`, contains no ` #` or `: `, does not end in `:`, is not `=` or `<<`, and is not a word YAML 1.1 reads as null or boolean (so an empty value, `yes`, `true`, `null`, `123`, `.5` and `2026-12-18` are refused);
  - the `tools` value is not one line of tool words separated by commas, bare or inside `[ ]`, where a tool word starts with a letter, holds only letters, digits, `_` and `-`, and is not a word YAML 1.1 reads as null, boolean or number (so an empty `tools:`, `tools: yes`, a block list and a trailing comment are refused);
  - the `model` or `color` value is not one plain word that starts with a letter, holds only letters, digits, `_`, `.` and `-`, and is not a word YAML 1.1 reads as null, boolean or number.
- [x] **AC-0036.** An agent is not projected, and the build logs one line naming the agent and the reason, unless its source frontmatter block, read as lines ending in LF or CRLF, meets all of these:
  - the file opens with `---` and no byte-order mark, and the block holds no tab, lone CR, U+0085, U+2028, U+2029 or other character outside YAML's printable set;
  - every line is blank, a comment starting with `#` in column 0, a `key:` or `key: value` line starting in column 0 with no trailing whitespace, or a line indented by exactly two spaces whose nearest column-0 key line above it (blank and comment lines aside) is `metadata:` or `skills:` with no inline value;
  - the indented lines under one such key all share one shape, either all `key:` or `key: value` with no key repeated and each key a bare plain key that starts with a letter and holds only letters, digits, `_` and `-`, or all `- value`;
  - every non-empty value on an indented line is an AC-0034 `name` form or a bracketed list of tool words, and an inline `skills` or `metadata` value is a bracketed list of tool words (possibly empty) or one plain word with the AC-0034 `model` form;
  - every column-0 key is a bare plain key from `name`, `description`, `tools`, `model`, `skills`, `metadata` and `color`, followed directly by `:` and then a space or the line end, and appears once (so a quoted key, a flow mapping, an explicit `?` key, an indented root mapping, `permissionMode`, `disallowedTools`, `hooks` and `isolation` all skip the agent).

### Commands at both scopes

- [x] **AC-0006.** A repo-scope install of a fixture pack shipping a skill, an agent, a command, a hook body and hook wiring writes `.agents/skills/<skill>/` as the pack's skill folder ships it (`SKILL.md` and every other file in that folder) and `.agents/agents/<agent>.md`, and writes no other file except under `.agentbundle/`, the repo-scope state file `.agentbundle-state.toml`, the install marker `.adapt-install-marker.toml`, and the seed documents and `.gitignore` that the pack's seeds deliver for every adapter.
- [x] **AC-0007.** A user-scope install of the AC-0006 fixture without its hook body and hook wiring writes `~/.agents/skills/<skill>/` as the pack's skill folder ships it and `~/.gemini/config/agents/<agent>.md`, and writes no other file outside `~/.agentbundle/`.
- [x] **AC-0017.** A user-scope `upgrade` of an antigravity install writes `~/.gemini/config/agents/<agent>.md`, passes the path jail, and writes nothing under `~/.agents/agents/`.
- [x] **AC-0035.** A user-scope `diff` of an antigravity install reports no drift after a clean install, and reports drift naming `.gemini/config/agents/<agent>.md` (the home-relative form `diff` prints) after that file is edited.
- [x] **AC-0018.** When `.agents/agents`, `~/.gemini/config/agents`, a parent folder of either (`.agents`, `~/.gemini`, `~/.gemini/config`), or a projected agent file is a symlink resolving outside the declared prefixes, install and upgrade at either scope and uninstall at user scope neither write nor delete through it, and uninstall at repo scope neither writes nor deletes through one resolving outside the repository root.
- [x] **AC-0019.** Installing a pack that ships `command` or hook primitives with `--adapter antigravity` prints the dropped-primitives warning naming each dropped primitive type.
- [x] **AC-0020.** At either scope, with one fixture pack installed for both `gemini` and `antigravity` in either order, installing the second adapter over the first, or an upgrade or uninstall of either adapter, leaves every file only the other adapter installed byte-identical, and leaves each shared `.agents/skills/` path present and recorded in the other adapter's state row.
- [x] **AC-0021.** Uninstalling the antigravity install at either scope removes every file it alone owns whose on-disk bytes match its recorded digest, keeps every file it alone owns whose bytes differ, and keeps every path another installed adapter row of the same pack still owns; so after a `gemini` upgrade rewrote a shared skill and `gemini` was uninstalled, uninstalling `antigravity` keeps that skill.
- [x] **AC-0028.** `agentbundle list-targets` output and the `adapters` registry include `antigravity`.

### Unchanged gemini

- [x] **AC-0022.** `packages/agentbundle/tests/build_pipeline/test_adapter_gemini.py` passes.
- [x] **AC-0031.** Against the T0 base, `build/adapters/gemini.py` is byte-identical and the parsed `[adapter.gemini]` table is equal.
- [x] **AC-0032.** Against the T0 base, the diff of `test_adapter_gemini.py` changes only lines that carry the contract version string (the pin and its docstring).

### Packs and releases

- [x] **AC-0023.** Every pack whose `allowed-adapters` lists `gemini` at T0 also lists `antigravity`.
- [x] **AC-0025.** Each AC-0023 pack's `pack.toml` and `.claude-plugin/plugin.json` carry the same version, one patch above its T0 value, and, for each pack the root `.claude-plugin/marketplace.json` lists, that file lists that version.
- [x] **AC-0026.** `python3 tools/changelog.py validate` exits 0 with one fragment per bumped pack and one for agentbundle.
- [x] **AC-0024.** A new catalogue release one minor above the latest T0 release holds a byte copy of every member file and page source; its `[[release]]` row carries member and `[release.pages]` digests; and `tools/catalogue/check_spec_version.py`, `tools/catalogue/check_release_immutability.py`, `tools/catalogue/sync_contract_inventory.py --check` and `tools/catalogue/check_contract_parity.py` exit 0 against the repository.
- [x] **AC-0033.** The new `[[release]]` row's `adapter_contract` equals the AC-0003 contract version.
- [x] **AC-0027.** The agentbundle version is one patch above the greater of the T0 `main` and PyPI versions, and every file listed in `docs/guides/how-to/cut-a-package-release.md` § Files that move together carries it.

### CI and the shipped CLI

- [x] **AC-0030.** `.github/workflows/build-check.yml` runs `tests/build_pipeline/test_adapter_antigravity.py`, and runs `tests/roster/test_antigravity_frontmatter_yaml.py` in a guarded `gate-main` step that `tools/lint-ci-parity.py` lists in `STEP_DISPOSITION`; `python3 tools/lint-ci-parity.py` exits 0.
- [x] **AC-0029.** The built wheel's `agentbundle install --pack core --adapter antigravity` into a temporary repo produces the AC-0006 tree for every skill and agent `core` ships, and `agentbundle install --pack architect --adapter antigravity --scope user` into a temporary home produces the AC-0007 tree for every skill and agent `architect` ships, recorded in the verification ledger.

## Accepted Risk

- eugenelim, 2026-12-18: the adapter ships before the operator probe confirms that a listed `tools` set excludes `agy`'s default tools and that `run_command` runs sandboxed by default. Until then a projected read-only agent may hold default tools its source did not grant, and a `run_command` agent's execution policy is unverified. The ADR and the adapter-support guide state both risks.
- eugenelim, 2026-12-18: repo-scope `uninstall` keeps the repository-root bound every adapter has today, rather than checking the declared prefixes. A symlinked agent folder that resolves elsewhere inside the repository lets uninstall delete an in-repository file there, but only one whose bytes match the digest agentbundle recorded.

## Follow-ons

- eugenelim: `docs/specs/antigravity-adapter/notes/operator-probe.md` — run the probe on a host with `agy` and settle each assumption below.
- eugenelim: `docs/specs/antigravity-adapter/notes/operator-probe.md` § Hooks — a follow-on spec projects hooks once the probe settles stdout format, hook working directory and a `UserPromptSubmit` equivalent.
- eugenelim: `docs/specs/antigravity-adapter/notes/operator-probe.md` § Tools — map `WebFetch` and drop any AC-0013 name the probe rejects.

## Assumptions

- Technical: `agy` loads subagents from `.agents/agents/<name>.md` and `~/.gemini/config/agents/<name>.md`, and skills from `.agents/skills/` and `~/.agents/skills/` (docs only, unverified) — a different path moves AC-0001, AC-0005, AC-0006 and AC-0007 (settled by: operator probe).
- Technical: `agy` does not load Gemini CLI's `.gemini/agents/` or `~/.gemini/agents/` (unverified) — if it does, a user with both adapters gets gemini-projected agents with non-Antigravity tool names, and the guide warns against installing both (settled by: operator probe).
- Technical: the AC-0013 names are accepted in a subagent `tools` list without hanging (unverified: five come from the docs pages; `grep_search`, `find_by_name` and `list_dir` from release 1.2.7's note that they stay available to custom agents that list them) — a rejected name moves AC-0010 (settled by: operator probe).
- Technical: a listed `tools` set excludes unlisted default tools (unverified; the docs say `excludeDefaultComponents: false` keeps default tools) — if defaults are added on top, read-only agents gain tools their source did not grant, and emitting `excludeDefaultComponents` goes to the owner under Ask first (settled by: operator probe, then the owner).
- Technical: a subagent granted `run_command` runs commands under the documented default `commandExecutionPolicy: sandbox` (unverified) — if the effective default is looser, the `Bash` row of AC-0010 goes to the owner under Ask first (settled by: operator probe, then the owner).
- Technical: an agent with no `tools` key gets `agy`'s default tool set (unverified) — the same reach a Claude Code agent with no `tools` has, so AC-0012 stands either way; AC-0016 keeps a declared but unmappable list from reaching it.
- Technical: `flash` resolves to Gemini 4 Hydrogen (High) on Google Pro and Ultra accounts and to Gemini 3.8 Flash on a `GEMINI_API_KEY` connection, and `inherit` follows the parent's model (forum reply and issue google-antigravity/antigravity-cli#1496 for agy 1.5.11 on; releases 1.5.0 and 1.1.5; not in the docs) — if Google re-points the tiers or adds model IDs or effort to subagents (#1496, open on 2026-12-18), the AC-0009 map is revisited (settled by: operator probe, then the owner).
- Technical: `agy` reads `AGENTS.md` natively, so no context bridge ships (docs only, unverified) — if not, a rules-file bridge is added (settled by: operator probe).
- Defaulted: Product: user scope is supported through a Copilot-style path rewrite — default: `.agents/agents/` → `.gemini/config/agents/` at user scope; if wrong: the adapter becomes repo-only and AC-0005's user list, AC-0007, AC-0017 and AC-0020 drop (settled by: eugenelim).
- Defaulted: Security: a declared `tools` list with no mappable entry skips the agent — default: AC-0016; if wrong: the owner picks a verified no-tools form instead (settled by: eugenelim).
- Defaulted: Product: agentbundle takes a patch bump, matching the dependency spec — default: AC-0027; if wrong: a minor bump (settled by: eugenelim).

## Changelog

- 2026-12-18: spec approved by eugenelim (scope)
- 2026-12-18: AC-0006, AC-0007, AC-0020 and AC-0025 reworded to match install behaviour, approved by eugenelim
- 2026-12-18: AC-0006 and AC-0007 allow every file a pack's skill folder ships, approved by eugenelim

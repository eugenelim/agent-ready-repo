# Plan: Subagent model mapping refresh

- **Spec:** [`spec.md`](spec.md)
- **Status:** Done
- **Repository anchors:**
  - `contracts/adapter.toml`: the frontmatter-mapping tables, and the Codex agent-config correction note as the no-version-bump precedent.
  - Commit `7bdd03da0` (#1762): the analogue for a model-ID change that cut a catalogue release.
  - `docs/guides/how-to/cut-a-package-release.md`, § "Cut the next catalogue specification version".
  - `packages/agentbundle/agentbundle/build/projections/copilot_agent_md.py` and its tests.
  - `tests/AGENTS.md`, § "A new roster module needs a named step and a parity entry".
  - ADR-0013 D8, ADR-0016 D8, RFC-0024, and ADR-0012 (elaboration of D3).

## Approach

The order of the work:
1. Record the decision first.
2. Change the contract and its comments.
3. Change the one piece of code the Copilot mapping needs.
4. Update the guide.
5. Cut catalogue release 0.3 and the package release last, so the snapshot freezes final member bytes.

## Constraints

- Released snapshots under `contracts/releases/catalogue/0.1/` and `0.2/` are
  append-only (`check_release_immutability.py`).
- `packages/agentbundle/tests/` runs from the sdist with no `contracts/`, so the
  guide-versus-contract check lives in `tests/roster/`.
- A commit touching `packages/agentbundle/` carries an `Engine-Change-RFC:` trailer
  (`tools/lint-catalogue-curation-guard.py`), as #1762 did.

## Construction tests

**Integration tests:**
- `packages/agentbundle/tests/build_pipeline/test_self_host_check.py`: Codex projection drift.
- `packages/agentbundle/tests/build_pipeline/test_adapter_copilot.py`: a Copilot build from the bundled contract.

**Manual verification:** one `codex exec -m gpt-6.2-sol -c model_reasoning_effort=medium`
smoke on this account.

## Durable-output map

| Spec output | Task | Evidence |
| --- | --- | --- |
| Decision rationale | T0 | ADR file and supersession notes |
| Interface compatibility | T1, T2, T3 | AC-0001 to AC-0010 checks |
| User-facing promise | T4 | AC-0011 roster test |
| Release history | T3 | AC-0012 release-metadata test; AC-0013 ledger record |
| Reusable learning | T5 | Survey note committed |

## Design (LLD)

### Design decisions

- **Copilot gets `model` on the adapter route only.** Copilot's custom-agent
  frontmatter also has `models`, `modelPolicy` and `reasoningEffort`. Only `model`
  is mapped: Copilot falls back safely when a model is unavailable, and its docs
  spell the policy key two ways. The plugin route renders roles through its own
  field allowlist and keeps omitting `model`.
- **Unknown values drop.** The mapping's `values` table is the allowlist. A source
  value outside it emits no `model` line, matching Kiro and Gemini. Copilot then
  inherits the session model.
- **No adapter contract bump.** The change fills mapping values and adds one
  mapping key. It adds no mode, primitive or path.
  - #1762 changed Codex IDs at 0.18 without a bump, and so did the Codex agent-config correction (`adapter.toml` header).
  - The new ADR records this choice directly.
  - The `[contract]` header gains a dated "correction (no version bump)" note.
- **A superseding-in-part ADR, not edits to old ADRs.**
  - It supersedes ADR-0013 D8 in part. D8 is compound, so the ADR restates its unchanged `tools` alias-table and `target` rules alongside the new `model` rule.
  - It answers RFC-0024's reason, "the CLI ignores the field", with the current Copilot reference.
  - It supersedes ADR-0016 D8, and resolves ADR-0016's Gemini revisit trigger on the record.
  - It states the Kiro 5.5 IDs without superseding ADR-0012. Those IDs sit in D3's elaboration, and D3 itself is the v0.9 bump.
  - Each superseded ADR gets only the supersession field. RFC-0024 gets a mirror line after the ADR is Accepted.
- **Gemini CLI stays on the Gemini 4 line.** Google has deprecated the 2.5 IDs.
  The guide carries the Gemini CLI README's "isn't tuned for Gemini 4+" caveat.

Owned by: T0, T1, T2, T4

### Interfaces & contracts

- `copilot_agent_md._apply_mapping` reads each rule's optional `values` table.
  - With a table, the source value is looked up, and a miss omits the key.
  - Without a table, the value passes through as today.
  - `render_plugin_role` is unchanged.
- Catalogue 0.3 follows `cut-a-package-release.md` § "Cut the next catalogue
  specification version", steps 2–8, with `--version 0.3`. Beyond the guide, add
  the docs-site nav group, as #1762 did. Step 9's commit trailer is in T3.

Owned by: T2, T3

## Tasks

### T0: An ADR records the model-mapping decisions

**Depends on:** none

**Tests:**
- Goal-based check. Use the `new-adr` skill to create the next-numbered ADR. It
  supersedes ADR-0016 D8, supersedes ADR-0013 D8 in part, and states the Kiro 5.5
  IDs without superseding ADR-0012.
- Add the mirrored supersession field to ADR-0013 and ADR-0016, in the form
  `new-adr` prescribes.
- `packs/repo-governance/.apm/skills/new-adr/scripts/lint-adr-shape.py` passes,
  including its mirrored-supersession rules.
- After acceptance, add RFC-0024's mirror line in the form the repository uses
  for frozen RFCs.

**Done when:**
- The ADR is Accepted on owner approval.
- ADR-0013 and ADR-0016 carry the mirrored supersession fields.
- RFC-0024 carries its mirror line.
- `lint-adr-shape.py` passes.

### T1: Contract carries the new model values

**Depends on:** T0

**Tests:**
- Update the pinned IDs in:
  - `test_adapter_codex.py`
  - `test_contract_v08.py`
  - `test_codex_agent_toml.py`
  - `test_adapter_gemini.py`
  - `test_adapter_kiro.py`
  - `test_adapter_kiro_ide.py`
  - `test_self_host_check.py`
- In `test_adapter_kiro_cli.py`, add an assertion. It builds the `kiro-cli`
  adapter from the bundled contract and checks the three AC-0003 IDs.
- Add the `model` values table to `copilot-agent-frontmatter-v0.10`, in both
  contract copies.
- Use the AC-0001, AC-0002 and AC-0003 values. Run the suites red against the old contract, then green.
- Mode: goal-based check.

**Done when:**
- Those suites pass.
- The two `adapter.toml` copies compare equal, and `check_contract_parity.py` exits 0 (AC-0006).
- The Copilot, Gemini and Kiro mapping comments describe the new values. The
  `[contract]` header carries the dated correction note.
- `make build-self` regenerates `.codex/agents/` with only `model` and effort lines
  changed, then leaves them unchanged on a second run (AC-0010).

### T2: Copilot agent files carry a translated model

**Depends on:** T1

**Tests:**
- In `packages/agentbundle/tests/unit/test_copilot_agent_md.py`:
  - Write red tests first. A fixture mapping with `values` translates `opus` to its ID. A value outside `values` emits no `model` line. A rule without `values` still renames.
  - Rewrite `test_model_dropped` as the outside-the-map case.
  - Update the module docstring.
- In `packages/agentbundle/tests/build_pipeline/test_adapter_copilot.py`, add a
  test, red until the code change lands. It builds an `opus`, a `sonnet` and a `haiku` agent from the bundled
  contract and asserts the three `model:` lines (AC-0004). An unknown value builds
  with no `model` line (AC-0005).
- Mode: TDD.

**Done when:** both suites pass, and the `copilot_agent_md.py` module and function
docstrings describe the translation.

### T3: Catalogue 0.3 and the agentbundle patch release are releasable

**Depends on:** T1, T2, T4

**Tests:**
- Run the release steps in § Interfaces & contracts.
- Read the agentbundle version on `origin/main` and on PyPI, and record both in
  the verification ledger. Bump `version.py` and `pyproject.toml` to the next
  patch above the greater of the two (AC-0013).
- Add the `CHANGELOG.md` entry.
- Create the changelog fragment with `tools/changelog.py new`.
- Add a "What's new in" heading to `README-pypi.md`.
- Update the version pin in `tests/roster/test_okf_catalogue_discovery.py`, and the
  release-count assertion in `tools/test_build_a_catalogue_nav.py` (6 → 7 items).
- Mode: goal-based check.

**Done when:**
- `check_spec_version.py`, `check_release_immutability.py` and `sync_contract_inventory.py --check` each exit 0 (AC-0007).
- Every member `$id` names 0.3 (AC-0008).
- The 0.3 snapshot and its row digests match the members (AC-0009).
- `tests/roster/test_okf_catalogue_discovery.py` passes (AC-0012).
- The ledger holds both observed versions and the chosen one (AC-0013).
- `tools/test_build_a_catalogue_nav.py` and `tools/test_check_spec_version.py` pass.
- `make precheck` is clean.
- The commit carries an `Engine-Change-RFC:` trailer.

### T4: The guide states every adapter's models

**Depends on:** T1, T2

**Tests:**
- Create a new `tests/roster/test_adapter_model_guide.py`.
  - It parses each model table in `guides/_shared/reference/adapter-support.md`.
  - It compares each table with the `values`, and the Codex `related-values`, read from `contracts/adapter.toml` with `tomllib`.
- Register it as `tests/AGENTS.md` requires:
  - a named step in `gate-main` in `.github/workflows/build-check.yml`;
  - a `STEP_DISPOSITION` entry in `tools/lint-ci-parity.py`.
- Replace the guide's "Gemini 2.5 line" sentence. Add who Gemini CLI still serves, the Kiro ID caveat, and the Copilot fallback note.
- State that Copilot plugin-route agents carry no `model` and inherit the session model.
- Mode: TDD.

**Done when:**
- The roster test passes (AC-0011), and fails when one guide cell is edited.
- `tools/lint-ci-parity.py` exits 0.
- No guide sentence still names the 2.5 line.
- No guide sentence says Copilot adapter-route agents drop `model`.
- The guide says plugin-route agents carry no `model`.

### T5: The research note records the evidence

**Depends on:** none

**Tests:** goal-based check. `lint-graph-pointers.py` and the docs readability check
pass on `docs/product/research/subagent-model-mapping-survey.md`, and the spec's
`Discovery:` path resolves.

**Done when:** the note covers:
- the adjudicator test;
- the Codex effort test;
- the availability probes;
- the vendor-ID sources;
- the Kiro and Copilot assumptions;
- the Gemini CLI transition.

## Rollout

- **Delivery:** big bang through the next agentbundle release. Adopters pick up the
  models when they upgrade and reinstall packs. Reverting the contract values
  restores the old IDs.
- **Infrastructure:** none.
- **External-system integration:** model access depends on each adopter's account.
  The guide says so.

## Risks

- **A Kiro ID is wrong.** Kiro then fails the first prompt. Mitigation: the guide names the assumption.
- **An account lacks Astra or Gemini 4.** The vendor then refuses that model or falls back. The guide already explains that access depends on the account.

## Changelog

- 2026-12-18: spec approved by eugenelim
- 2026-12-18: plan approved by eugenelim

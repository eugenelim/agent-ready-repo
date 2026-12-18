# Spec: Subagent model mapping refresh

- **Status:** Shipped
- **Owner:** eugenelim
- **Plan:** [`plan.md`](plan.md)
- **Constrained by:** ADR-0012, ADR-0013, ADR-0016, RFC-0024
- **Brief:** none
- **Discovery:** docs/product/research/subagent-model-mapping-survey.md
- **Depends on:** none
- **Contract:** contracts/adapter.toml
- **Shape:** integration
- **Risk triggers:** structural-interface

> **Spec contract:** this document defines what "done" means. The implementing
> PR must match this spec, or update it. Verification must be derivable from it.
>
> **Not every section is contract.** `Agent Rules`, `Testing Strategy` and
> `Acceptance Criteria` define completion. `Durable Outputs` is also protected
> after approval. `Outcome`, `What Changes`, `Follow-ons` and `Assumptions` are
> working material.

## Outcome

Five adapters project the source tiers `opus`, `sonnet` and `haiku` to models
their vendors currently serve: `codex`, `gemini`, `kiro-ide`, `kiro-cli` and
`copilot` (adapter route). AC-0001 to AC-0004 hold the exact IDs and efforts.

A Copilot agent whose source value is outside the map gets no `model` line, so it
inherits the session model.

Unchanged:
- `claude-code` uses the tier aliases natively.
- `cursor` passes `model` through, and Cursor resolves an unknown value to inherit.
- The deprecated `kiro` alias resolves to `kiro-ide`.
- The Copilot plugin route (`render_plugin_role`) keeps omitting `model`.

## What Changes

- `contracts/adapter.toml` and its bundled copy
  `packages/agentbundle/agentbundle/_data/adapter.toml`:
  - new `values` in the Codex, Gemini, Kiro IDE and Kiro CLI `model` mappings;
  - a new `model` mapping in `copilot-agent-frontmatter-v0.10`;
  - mapping comments and a dated `[contract]` correction note that describe the new behaviour.
- `packages/agentbundle/agentbundle/build/projections/copilot_agent_md.py`
  applies a mapping rule's `values` table on the adapter route.
- A new ADR records the decisions:
  - It supersedes, in part, ADR-0013 D8 (Copilot drops `model`), and restates D8's unchanged `tools` alias-table and `target` rules.
  - It supersedes ADR-0016 D8 (the Gemini 2.5 map).
  - It answers RFC-0024's reason for dropping `model` ("the CLI ignores the field"). RFC-0024 gains a mirror line once the ADR is Accepted.
  - ADR-0012 is not superseded. Its Kiro IDs sit in elaboration text, and its D3 is the v0.9 contract bump.
- The catalogue specification advances to release 0.3:
  - a release row in `contracts/catalogue-spec.toml`;
  - the snapshot directory `contracts/releases/catalogue/0.3/`;
  - member `$id`s;
  - the bundled inventory;
  - the docs-site navigation.
- agentbundle moves to its next patch release, with a changelog entry, a changelog
  fragment and a PyPI readme note.
- The six `.codex/agents/*.toml` self-host projections are regenerated.
- `guides/_shared/reference/adapter-support.md` documents the models for each
  adapter. It also states who Gemini CLI still serves: paid Gemini API keys,
  Gemini Enterprise, and Code Assist Standard and Enterprise.
- `docs/product/research/subagent-model-mapping-survey.md` records the evidence.
- A new roster module checks the guide against the contract, registered in CI.

## Durable Outputs

| Role | Promise | Destination | Owner | Evidence | Closeout |
| --- | --- | --- | --- | --- | --- |
| Interface compatibility | Adapters project supported model IDs | `contracts/adapter.toml`, catalogue release 0.3 | repository owner | Release checks and adapter tests pass | AC-0001 to AC-0010 pass |
| Decision rationale | Why the Copilot, Gemini and Kiro model decisions changed | New ADR under `docs/adr/` | repository owner | ADR Accepted; `lint-adr-shape.py` passes | ADR merged |
| User-facing promise | Adopters see which model each tier gets on each tool | `guides/_shared/reference/adapter-support.md` | repository owner | Guide model tables match the contract | AC-0011 passes |
| Release history | The change is announced | `packages/agentbundle/CHANGELOG.md`, changelog fragment, `README-pypi.md` | repository owner | `tests/roster/test_okf_catalogue_discovery.py` passes; the verification ledger records both observed versions and the chosen one | AC-0012 and AC-0013 pass |
| Reusable learning | Why these models and efforts | `docs/product/research/subagent-model-mapping-survey.md` | repository owner | The note cites each probe and test | Note committed |

## Agent Rules

### Always do

- Change model IDs only in `contracts/adapter.toml`, then copy it to the bundled
  data file and regenerate the projections.
- Keep released catalogue snapshots `0.1` and `0.2` byte-identical.
- Bring every comment and guide sentence that describes a changed mapping up to
  date before the 0.3 snapshot is taken.

### Ask first

- Changing any agent's source tier (`model:` in a pack's `.apm/agents/*.md`).
- Adding `models`, `modelPolicy` or `reasoningEffort` to Copilot agents.
- Bumping the adapter contract version.
- Adding `model` to the Copilot plugin route.

### Never do

- Edit `.codex/agents/*.toml` or any other generated projection by hand.
- Add an `antigravity` adapter, a new projection mode, or a new dependency.
- Edit an Accepted ADR's decision text; supersession notes and Errata only.

## Testing Strategy

- **Copilot model translation (AC-0004, AC-0005)** uses TDD, because translating
  a `values` table is logic with a compact oracle, and both the mapped and the
  unmapped path need a red test first.
- **Adapter mappings and contract parity (AC-0001, AC-0002, AC-0003, AC-0006)**
  use goal-based checks. Each adapter's projection test builds from the bundled
  contract and asserts the emitted IDs. `tools/catalogue/check_contract_parity.py`
  proves the two contract copies match.
- **Release closure (AC-0007, AC-0008, AC-0009, AC-0010, AC-0012)** uses goal-based
  checks: the catalogue release scripts, the self-host check, and
  `tests/roster/test_okf_catalogue_discovery.py`.
- **Release version choice (AC-0013)** is a recorded manual check, because the
  published index can only be read at authoring time, over the network.
- **Guide accuracy (AC-0011)** uses TDD through a roster test that parses the
  guide's model tables and compares them with the contract.
- **Real-invocation smoke** is manual QA and backs no criterion alone: `codex exec`
  runs the projected Sol model and effort on this account. Astra is refused for
  ChatGPT sign-ins, so the Astra row rests on the published model lists.

## Acceptance Criteria

- [x] **AC-0001.** Building the Codex adapter projects `opus`, `sonnet` and `haiku` agents to `model` / `model_reasoning_effort` pairs `gpt-6.2-astra`/`high`, `gpt-6.2-sol`/`medium` and `gpt-6-luna`/`medium`.
- [x] **AC-0002.** Building the Gemini adapter projects `opus`, `sonnet` and `haiku` agents to `model` values `gemini-4-carbon`, `gemini-4-neon` and `gemini-4-hydrogen`.
- [x] **AC-0003.** Building the Kiro IDE adapter and the Kiro CLI adapter each projects `opus`, `sonnet` and `haiku` agents to `model` values `claude-opus-5.5`, `claude-sonnet-5.5` and `claude-haiku-5.5`.
- [x] **AC-0004.** Building the Copilot adapter from the bundled contract writes `model: claude-opus-5.5`, `model: claude-sonnet-5.5` and `model: claude-haiku-5.5` into the `.agent.md` frontmatter of `opus`, `sonnet` and `haiku` agents.
- [x] **AC-0005.** A Copilot source agent whose `model` value is outside the mapping projects to an `.agent.md` with no `model` line, and the build succeeds.
- [x] **AC-0006.** `tools/catalogue/check_contract_parity.py` exits 0, with `contracts/adapter.toml` and `packages/agentbundle/agentbundle/_data/adapter.toml` byte-identical.
- [x] **AC-0007.** `tools/catalogue/check_spec_version.py`, `tools/catalogue/check_release_immutability.py` and `tools/catalogue/sync_contract_inventory.py --check` each exit 0.
- [x] **AC-0008.** Every catalogue member's `$id` names specification version 0.3.
- [x] **AC-0009.** Each file in `contracts/releases/catalogue/0.3/` is byte-identical to its member, and the 0.3 release row's digests equal those files' SHA-256 values.
- [x] **AC-0010.** `make build-self` leaves `.codex/agents/` unchanged after the committed regeneration.
- [x] **AC-0011.** For every tier, the guide's model IDs equal the contract's mapped values for Codex, Gemini CLI, Kiro IDE, Kiro CLI and Copilot, and the guide's Codex effort values equal the contract's `model_reasoning_effort` values.
- [x] **AC-0012.** `packages/agentbundle/agentbundle/version.py`, `packages/agentbundle/pyproject.toml`, `packages/agentbundle/CHANGELOG.md`, `packages/agentbundle/README-pypi.md` and the newest agentbundle fragment in `docs/product/changelog.d/` all name the same agentbundle version.
- [x] **AC-0013.** The verification ledger records the agentbundle version on `origin/main` and on PyPI, each read the day the version is set, and the chosen version is the next patch above the greater of the two.

## Follow-ons

- A new `antigravity` adapter for Antigravity CLI. Owner: repository owner. Its own spec, written in a separate worktree.
- Work-loop cost reduction. Owner: repository owner. Its own spec, written in a separate worktree.

## Assumptions

- Defaulted: Technical: Kiro model IDs follow the existing dotted pattern (`claude-opus-4.6` → `claude-opus-5.5`). Kiro publishes display names only, and no host here has Kiro. If wrong: Kiro fails the first prompt, and the three Kiro values change. (settled by: a Kiro user)
- Defaulted: Technical: Copilot accepts the dotted Claude IDs and falls back to the session model when one is unavailable, as its CLI reference states. Copilot here refuses all prompts by policy, so this is not live-tested. If wrong: a Copilot agent errors instead of falling back, and the Copilot mapping is withdrawn. (settled by: a Copilot user with policy access)
- Defaulted: Technical: filling mapping values and adding one mapping key needs no adapter contract version bump, as with #1762 and the Codex agent-config correction. The new ADR records this choice. If wrong: the owner approves a bump, and the 0.3 release row's `adapter_contract` changes.

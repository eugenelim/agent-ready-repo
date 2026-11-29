# Architecture

Directory map: [`docs/architecture/overview.md`](docs/architecture/overview.md).
Normative golden path: `docs/architecture/reference.md`.

## 1. Systems

| System | Responsibility |
| --- | --- |
| Catalogue and pack authoring | Defines packs, profiles, primitives, seeds, and pack metadata. |
| Pack projection and distribution | Resolves declared distribution routes and renders pack sources into package artifacts and release outputs. |
| Installation and upgrade | Installs, upgrades, reconciles, or removes projected content under the file-safety contract. |
| Adapter and runtime integration | Applies the adapter contract to project primitives into each supported agent runtime. |
| Repository governance and context | Holds contributor context, decisions, proposals, specifications, and current-state documentation. |
| Work intake and coordination | Normalizes incoming work and routes it into the repository artifact lifecycle. |
| Execution harness and review | Runs supervised work, records its progress, invokes gates, and hands work to review. |
| Project knowledge | Captures observations, distils them into durable knowledge, and supports explicit enquiry. |
| Credentials and trust boundaries | Resolves credentials outside repository content and confines credentialed operations. |
| Documentation and site publishing | Authors and publishes current documentation; binder publishing is STATUS: PLANNED. |

## 2. Responsibilities

`packs/` owns portable authoring source. `profiles/` composes packs without
adding primitives. `contracts/` defines portable schemas, distribution-route
contracts, and direct-install adapter contracts.

`packages/agentbundle/` owns the catalogue CLI, build pipeline, adapters,
projection modes, install commands, and install state. `packages/credbroker/`
owns in-process credential resolution and local credential storage access.
`packages/jsonl-otlp-exporter/` owns the optional exporter for the harness
event stream.

`docs/`, `guides/`, and `web/` own authored documentation and site content.
`tools/` owns repository-only validation and publication support.

The core pack provides the session hooks and skills that connect adaptation,
work intake, knowledge capture, execution, and review in an installed repo.

## 3. Allowed dependency edges

- Pack and profile declarations → declared pack dependencies and `contracts/`.
- `agentbundle` commands → catalogue tooling and build orchestration.
- Build orchestration → distribution-route contract → named package projectors.
- Direct installation and an optional route adapter projector → adapter contract
  → adapter implementations → projection implementations.
- Install and upgrade commands → rendered artifacts and install-state writers.
- Adapter projections → target-runtime files. Target-runtime files do not
  depend on build internals.
- Credentialed primitives → `credbroker` public API and declared broker
  configuration. They do not read credential stores directly.
- Work-intake adapters → normalized intake → canonical repository artifacts.
- Execution and review workflows → canonical work artifacts and recorded run
  state.
- Site builders and repository tools → authored content and contracts.

The generated-file merge shortcut is local to a clone: `make bootstrap-git`
registers its driver in that clone's Git configuration. GitHub server merges and
merge queues do not inherit it. They can still report generated-file conflicts;
regeneration and the required gates remain necessary. A byte-identical rebuild
proves projection equality, not that all behavioural gates ran. `.gitattributes`
and its construction test own the exact generator-covered path set.

No generated projection is an authoring dependency. No pack may infer a
dependency from another pack's directory. No runtime adapter may become a
dependency of pack source or of a target runtime.

## 4. State ownership

| State | Location | Write authority | Readers |
| --- | --- | --- | --- |
| Pack source and metadata | `packs/<pack>/` | Owning pack maintainers | Catalogue tooling, builders, reviewers |
| Profile composition | `profiles/` | Profile maintainers | Catalogue and install commands |
| Portable contracts | `contracts/` | Contract maintainers | Builders, validators, package data projection |
| Release and self-host projections | `dist/`, `.claude/`, `.codex/`, `.agents/` | `agentbundle` build and self-host commands | Install routes, local agent runtimes, checks |
| Derivation state | `.agentbundle/self-host-state.json` | `agentbundle catalogue init --preset self-hosted` | `catalogue sync`, self-host checks |
| Catalogue configuration | `catalogue.toml` | Catalogue maintainers | Catalogue tooling and self-host build |
| Installed-content state | One file per scope: `<root>/.agentbundle-state.toml` (repo), `~/.agentbundle/state.toml` (user), `<root>/.agentbundle-local-state.toml` (local) | `agentbundle` install, upgrade, uninstall, and init-state commands | List, diff, reconcile, and upgrade commands |
| Adaptation marker | `.adapt-install-marker.toml` | `agentbundle install`; `install-marker.py` for plugin and APM routes | `core` session-start hook and `adapt-to-project` |
| Governance records | `docs/adr/`, `docs/rfc/`, and `docs/specs/` | `new-adr`, `new-rfc`, and `new-spec` | Contributors and reviewers |
| Canonical work artifacts | `docs/product/` and `docs/specs/` | The workflow that creates the artifact | Workflows, contributors, reviewers |
| Lifecycle state | The `Status:`, `Depends on:`, and `Priority:` headers of each canonical artifact, and a captured item's own file under `docs/product/captured/` | The workflow that owns the artifact (`work-intake`, `work-loop`, `close-work`) | `work-loop` dispatch, `navigate-intents`, review |
| Legacy work registry (being retired; the last slice deletes it) | `workspace.toml` | No intake route or workflow adds an entry. Only `workspace-status` repair (`repair-plan`, `repair-apply`) changes it | `workspace-status` repair and `dispatch.py`, which refuses while an entry remains |
| Tracker provenance | The `source-authority` block of the canonical artifact (its `tracker_profile` table) | The accepting intake workflow | Refresh and reconciliation workflows |
| Session evidence | `docs/specs/**/notes/verification-ledger.md`, or the active session for direct-light | Session controller | Reviewers and maintainers |
| Supervised delivery records | `docs/specs/**/delivery/` (committed) | `work-loop` `work-supervisor.py` | Supervisor re-derivation, pre-PR hooks, delivery fact feed, reviewers |
| Published completion | `delivery/completion.jsonl` beside supervised delivery records | Supervisor terminal transaction | Read-only status in fresh or shallow publication checkouts, without checkpoint ancestry |
| Supervised run store | Under the Git directory: attempt manifests, pinned supervisor digests, owed confirmations, the product ref's recorded value, and the made-commit list | `work-loop` `work-supervisor.py` | The supervisor only (attempt-security trust root) |
| Supervised product result | `refs/agentbundle/delivery/<run-id>/<token>/product`, moved with `HEAD` in one compare-and-swap per step | `work-loop` `work-supervisor.py` only | The delivery subject under `result_authority` `protected-product-ref`, readiness, and reviewers |
| Supervised run status | `docs/specs/**/.supervisor/` (self-ignoring, deletable) | `work-loop` `work-supervisor.py` | Harness operators and workspace MCP |
| Delivery lifecycle records | `docs/lifecycle/<delivery_id>.json` | `close-work` only | `close-work` and reviewers |
| Harness events | `.loop-run/events.jsonl` (ephemeral) | `work-loop` `work-supervisor.py` | Harness operators, workspace MCP, and the separately installed `jsonl-otlp-exporter` |
| Knowledge records | `docs/knowledge/` | `project-knowledge/scripts/knowledge_store.py` | Capture, enquiry, review, and research workflows |
| Credential material | OS credential store and `~/.agentbundle/credentials.env` | `credbroker` write API | Credential brokers in the invoking process |
| Authored site content | `guides/`, `web/`, and `docs-site/` | Content maintainers | Site build and documentation checks |
| Published site output | site build output | Site build | Link, contrast, and publication checks |

## 5. Major flows

1. **Pack source → projection → install.** A pack's `pack.toml`, `.apm/`,
   plugin metadata, and seeds are discovered by `agentbundle catalogue build`
   or `agentbundle render`. The build pipeline resolves explicit recipes against
   `contracts/distribution-routes.toml`, then applies its named package projector
   and any declared runtime-adapter projector. `agentbundle install`, APM, or a plugin route writes the
   projected content into its target scope.
2. **Install marker → adaptation.** An install route writes
   `.adapt-install-marker.toml`. The `core` `session-start.py` hook reads it on
   a later session and directs the agent to `adapt-to-project`. The
   `agentbundle adapt` command resolves adaptation markers and reports upstream
   companions.
3. **Work intake → context resolution → execution → handoff.** A tracker or
   local request enters `work-intake`, which classifies it into canonical
   artifacts whose own headers carry their lifecycle state. `work-loop` dispatch
   resolves context from those headers, `work-loop` performs approved work and gates, then
   hands the diff and evidence to reviewers or the requesting contributor. In
   either risk depth, session execution uses ordinary Git and one verification
   ledger. Explicitly supervised and existing supervisor runs retain
   `work-supervisor.py`, its per-step working commits and `delivery/` records.
   Squash publication retains content-bound completion evidence while omitting
   checkpoint ancestry from the target branch.
4. **Scratch → knowledge capture → enquiry.** `project-knowledge` capture
   admits a strict observation from scratch material. Its distill mode
   reconciles pending observations into topics under `docs/knowledge/`. Its
   enquire mode reads committed topics for an explicit question.
5. **Source change → lint/test/build → publication.** Maintainers change
   source or authored content. `make ci` lints, tests, and validates the
   repository. `make build-check` validates projections and repository gates.
   The site build renders publication output, which publication consumes.

## 6. Extension points

- A new pack adds a `packs/<pack>/pack.toml`, portable primitives, tests, and
  declared dependencies.
- A profile composes existing packs without owning new primitives.
- An adapter is declared in `contracts/adapter.toml` and implemented through
  the build adapter and projection interfaces.
- A distribution route is declared in `contracts/distribution-routes.toml` with
  package identity, layout, manifest projector, component capabilities,
  marketplace projector, and lifecycle trigger. Build orchestration looks the
  route's behavior up from that declaration; shared build-time code names no
  route. Route-specific code lives in a module serving exactly one route. See
  [`docs/architecture/agentbundle.md`](docs/architecture/agentbundle.md) for the
  dispatch shape and the steps to add a route.
- A projection mode is implemented under `agentbundle.build.projections` and
  selected by an adapter contract.
- A credential broker implements the credentialed-primitive contract without
  exposing secret material to repository source or agent context.
- A work-intake adapter may acquire a source, but it must route content through
  the normalized intake boundary before repository writes.
- A site surface is authored in `guides/` or `web/` and published through the
  existing site build.

## 7. Mechanically enforced invariants

- `agentbundle catalogue verify` verifies projected agent artifacts and adapter
  conformance.
- `make build-check` verifies that the self-host projection matches its source
  inputs.
- `tools/catalogue/check_contract_parity.py` reads the manifest
  `contracts/catalogue-spec.toml` and verifies that every member and bundled
  contract has a byte-identical `agentbundle/_data/` copy, that the packaged
  inventory matches the manifest, that no top-level contract lacks a row, and
  that `contracts/README.md` lists each row under its role. `agentbundle`
  loads contracts only from `_data/`, never from the repository `contracts/`
  folder.
- `tools/lint-pack-test-boundary.py` keeps pack test content out of projected
  runtime content and keeps pack tests in their owning pack tree.
- `tools/lint-plugin-membership.py` and `tools/lint-plugin-roster.py` enforce
  the user-scope plugin publication boundary.
- `tools/lint-sso-config.py` requires shipped SSO configuration to remain
  placeholder-shaped and opt-in.
- `tools/lint-agents-md.py` requires `CLAUDE.md` to remain a symlink to the
  canonical root `AGENTS.md`.
- `tools/check-rendered-site-links.py` validates internal links and fragments
  in rendered site output.
- `tools/lint-adapter-layer-boundary.py` enforces the section 3 edge direction
  for the build layers: a projection may not import an adapter, and neither
  layer may be imported by pack source or by a target-runtime file.
- `tools/lint-pack-dependency-declaration.py` requires a pack that reaches into
  another pack's directory from executable content to declare that pack, and
  fails a declared dependency whose owning pack contributes no referenced
  primitive.
- `tools/lint-generated-path-ownership.py` requires every canonical generated
  projection path to have exactly one declared producer, and refuses a
  hand-authored file occupying one.

## 8. Deeper current-state pages

- [Directory map](docs/architecture/overview.md)
- [Catalogue](docs/architecture/catalogue/README.md) and
  [pack layout](docs/architecture/pack-layout.md)
- [Skill and pack format](docs/architecture/skill-and-pack-format.md) and
  [pack manifest](docs/architecture/pack-manifest.md)
- [AgentBundle](docs/architecture/agentbundle.md)
- [Credentials](docs/architecture/credentials.md)
- [Work intake and artifact routing](docs/architecture/work-intake-and-artifact-routing.md)
- [Loop infrastructure](docs/architecture/loop-infrastructure.md),
  [execution supervisor](docs/architecture/work-loop-execution-supervisor.md),
  [product result integration](docs/architecture/work-loop-result-integration.md) (the sequential product ref ships; its parallel design is **STATUS: PLANNED**), and
  [workspace MCP](docs/architecture/workspace-mcp/design.md)
- [Distribution routes](docs/architecture/distribution-routes.md) and
  [catalogue specification](docs/architecture/catalogue/specification.md)
- [Repository grounding](docs/architecture/repository-grounding.md) and
  [code intelligence](docs/architecture/code-intelligence.md)
- [Site publishing](docs/architecture/site-publishing.md)
- [Acceptance-centered work loop](docs/architecture/acceptance-centered-work-loop.md) (all eight slices
  shipped; leases and the runtime adapter crosswalk are **STATUS: PLANNED**)
- [Knowledge capture](docs/architecture/knowledge-capture.md)
- [Telemetry](docs/architecture/telemetry.md)
- [Security architecture](docs/architecture/security.md)
- [Documentation architecture index](docs/architecture/README.md)

### Planned architecture

- **STATUS: § 1 IMPLEMENTED; §§ 2 AND 3 PLANNED** — [Loop concurrency and plan width](docs/architecture/loop-parallelism.md).
- **STATUS: PLANNED** — [Runtime adapter crosswalk](docs/architecture/runtime-adapter-crosswalk.md)
  and [on-demand remote verification](docs/architecture/remote-verification.md).
- **STATUS: PARTLY IMPLEMENTED** — [Agent skill engineering](docs/architecture/agent-skill-engineering.md);
  the runtime-package mode and self-host adaptation are planned.
- **STATUS: PARTLY IMPLEMENTED** — [Per-update changelog sources](docs/architecture/changelog-fragment-source.md)
  replace the shared changelog authoring surface with reviewed fragments and
  deterministic generated views.
- **STATUS: PLANNED** — [Binder publishing](docs/architecture/binder-publishing/README.md)
  is designed but not implemented. [ADR-0073](docs/adr/0073-zensical-as-the-v1-binder-renderer.md)
  governs its renderer decision.

## 9. Last verified against commit

`3fe5f2760`

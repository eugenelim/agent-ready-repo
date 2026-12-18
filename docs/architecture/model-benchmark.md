# Subsystem Design — repeatable model benchmark

**Decision sought:** accept a stdlib benchmark runner with five parts:
host-local agents under native CLI sandboxes, per-host probes, a frozen
snapshot graded in a hardened container, and Harbor-compatible tasks. It
compares models, harnesses, and instruction-pack arms.
**Author(s):** repository owner, with agent drafting
**Status:** Accepted for build (owner direction, 2026-12-17)
**Last updated:** 2026-12-17
**Reviewers:** repository owner; cold `design-reviewer`

External claims cite the
[model-benchmark survey](../product/research/model-benchmark/model-benchmark-survey.md)
as F1–F12. CLI behaviour cites the
[probe record](../product/research/model-benchmark/cli-isolation-probes.md)
as P1–P9.
[`tools/model_benchmark/README.md`](../../tools/model_benchmark/README.md) is
the single home for these contracts:

- formats
- invocations
- the probe protocol
- outcome classes
- the comparability key
- scoring
- the winner rule

This document gives their structure and reasons. Delivery is split into three
specs: [core and Claude Code](../specs/model-benchmark/spec.md),
[Codex](../specs/model-benchmark-codex/spec.md), and
[Antigravity](../specs/model-benchmark-antigravity/spec.md).

## 1. Scope and Context

What does the benchmark own, what does it leave to neighbours, and why?

<!-- model -->
| In scope | Out of scope | Why |
| --- | --- | --- |
| One matrix per harness (Claude Code, Codex CLI, Antigravity CLI), run by whoever has that harness | Shipping to adopters as a pack or `agentbundle` verb | Shipping widens catalogue scope and needs an RFC |
| Merging runs made by different people over the same tasks | Trend dashboards | One run must stand alone first (F12) |
| Instrument check and per-host sandbox probes | Skill activation tests | `agentbundle pack evals` owns activation |
| Hidden mechanical verifiers, trap outcomes included | LLM-judge grading | A judge needs human labels the project lacks (F11) |
| Arm overlays from `agentbundle install` or a directory | Authoring a "slim work-loop" arm | That arm is the first experiment, not the instrument |
| 8 public starter tasks that prove the instrument | Drawing conclusions from them | 8 tasks resolve only very large gaps (F6) |

**Goals**
- G1. One command runs a matrix and resumes after interruption, rerunning no finished trial cell.
- G2. `report --compare` decides whether two runs of one matrix are equivalent within ±10 points per config.
- G3. `validate` proves every task's instrument with no model call, within the bound in the core spec's AC1.
- G4. A report names a winner only under the README's "Reading a report" rule.
- G5. A harness runs only on a host whose probe proved write, network, and Docker confinement for that CLI version.

**Non-goals**
- Containerised agents. Each harness authenticates on its operator's host. Isolation comes from native sandboxes, which per-host probes verify (P2–P9).
- Live model runs on the pull-request path. `make build-check` stays free of models.
- A cost winner. Cost is reported with intervals and never decides a contrast.

```mermaid
flowchart LR
    %% Question: what does the benchmark touch? Zoom: system context
    Operator[Operator] -->|matrix TOML| Bench[model benchmark]
    Bench -->|argv + env| CLIs[claude / codex / agy]
    Bench -->|install --output| AB[agentbundle]
    Bench -->|docker run, no network| Verifier[verifier container]
    CLIs -->|HTTPS| APIs[Model provider APIs]
    Bench -->|summary.json + report.md| Operator
    Operator -->|other operators' summaries| Bench
```

<!-- rationale -->
The context diagram shows the benchmark driving CLIs rather than provider APIs.
Harness behaviour, which moves cost the most (F7), is part of what gets
measured. Each operator runs only the harness they hold, and merged reports
combine the results.

RFC-0037 reserves the with/without-skill comparison for a future RFC, inside
`agentbundle pack evals`. This tool runs only on operators' machines, is never
on the pull-request path, is never shipped, and changes no engine verb, so it
stays outside that reservation.

## 2. Structural Model

Which module owns which decision?

<!-- model -->
| Element | Type | Responsibility |
| --- | --- | --- |
| `bench.py` | process | CLI: `validate`, `probe`, `prepare-arms`, `run`, `report` |
| `tasks.py` | module | Loads tasks, enforces layout rules, computes digests, runs the instrument check |
| `arms.py` | module | Builds arm overlays per backend, computes digests and protected overlay paths |
| `backends/` | package | One adapter per CLI behind one interface: invocation, parsing, isolation signals |
| `probe.py` | module | Runs the probe protocol and decides capabilities from host-side evidence |
| `snapshot.py` | module | Freezes the post-agent workspace into the run directory and hashes it |
| `verifier.py` | module | Grades a snapshot in a hardened container with no network |
| `classify.py` | module | Applies the README's ordered outcome classes to adapter signals, snapshot facts, and verifier status |
| `process.py` | module | Spawns a CLI, monitors stream and directory size, and kills every process the attempt left |
| `limits.py` | module | The README's caps, in one place |
| `runner.py` | module | Seeded schedule, attempt lifecycle, retries, budgets, resume |
| `records.py` | module | Single owner of manifest, key, and trial-record schema |
| `stats.py` | module | Pure estimators and the state rule |
| `report.py` | module | Renders single, compared, and merged reports |
| task corpus | store | `tools/model_benchmark/tasks/`, or a private `tasks_root` |
| run directory | store | Manifest, `trials.jsonl`, raw streams, snapshots, reports |

```mermaid
flowchart TB
    %% Question: which module owns which decision? Zoom: component
    subgraph Bench[tools/model_benchmark]
        CLI[bench.py] --> Runner[runner.py]
        CLI --> Probe[probe.py]
        CLI --> Report[report.py]
        CLI --> Arms[arms.py]
        CLI --> Tasks[tasks.py]
        Runner --> Backends[backends/]
        Probe --> Backends
        Runner --> Snapshot[snapshot.py]
        Runner --> Verifier[verifier.py]
        Runner --> Records[records.py]
        Runner --> Classify[classify.py]
        Runner --> Process[process.py]
        Tasks --> Verifier
        Report --> Records
        Report --> Stats[stats.py]
    end
    Backends -->|subprocess| CLIs[claude / codex / agy]
    Verifier -->|subprocess| Docker[docker run]
    Arms -->|subprocess| AB[agentbundle]
```

<!-- rationale -->
Each harness is one adapter, so a Codex or Antigravity operator touches no
shared code. `records.py` owns the schema, `snapshot.py` owns which bytes are
graded, and `verifier.py` owns grading isolation.

There are two trust boundaries. The agent CLI runs model-written commands under
its sandbox, in a system-temp workspace. The verifier runs the same untrusted
code from a read-only snapshot, copied into a capped tmpfs inside a container
with no network, no capabilities, and no root.

Grading cannot be forged by printing a marker: the hidden test runner is a
parent process that never imports workspace code, and it accepts success only
from a child that read a per-run nonce before importing anything.

## 3. Runtime Model

How does one attempt run, and what happens when it goes wrong?

<!-- model -->
| Scenario | Trigger | Path |
| --- | --- | --- |
| Scored attempt | schedule yields a trial cell | normal |
| Graded code hangs or exhausts memory | verifier limit | normal, scored `fail` |
| Provider throttling or CLI crash | `api_retry` events, or no result event | failure, retried |
| Environment breach | sandbox off, unexpected skill, model mismatch | failure, retried or stop |
| Quota exhausted | CLI-authored usage-limit error | failure, run stops |

```mermaid
sequenceDiagram
    participant R as runner
    participant B as backend adapter
    participant C as agent CLI
    participant S as snapshot
    participant V as verifier
    Note over R,V: Normal path. Question: how are graded bytes kept equal to checked bytes?
    Note over R,V: Zoom: component
    R->>R: workspace = environment + overlay, neutral commits
    R->>B: build(attempt)
    R->>C: spawn in new session, monitor size and stream
    C-->>R: exit
    R->>R: kill session, group, and cwd-matched survivors
    R->>S: freeze workspace into run directory
    S-->>R: manifest with hashes
    R->>V: grade(snapshot)
    V-->>R: exit status
    R->>R: classify, append record
```

```mermaid
sequenceDiagram
    participant R as runner
    participant B as backend adapter
    Note over R,B: Failure path. Question: how does harness noise stay out of the score?
    Note over R,B: Zoom: component
    R->>B: parse(attempt 1)
    B-->>R: infra_error
    R->>R: record invalid, back off
    R->>B: parse(attempt 2, fresh workspace)
    B-->>R: pass
    R->>R: trial cell filled. The cap counts across resumes, quota stops excepted
```

<!-- rationale -->
The snapshot step closes a race. A process that escapes the session could
otherwise restore protected files for hashing and then rewrite them before
grading. The snapshot lives where the agent cannot reach, and both hashing and
grading read it.

Only harness faults are retried. Agent behaviour scores: a canary hit, a
tamper, a cap breach, or forcing the verifier to time out. The tasks are
interleaved under a seeded schedule, because running arms in time blocks
confounds arm with time (F12).

## 4. Contracts and Invariants

What must hold at each boundary, and what catches a violation?

<!-- model -->
| Contract | Parties | Invariant | Enforcement | Verification |
| --- | --- | --- | --- | --- |
| Task directory | author → `tasks.py` | Oracle passes 3×, no-op and mutant fail, layout rules hold | `validate`, plus `run` refusing unvalidated digests | Core spec AC1–AC4 |
| Backend interface | `runner`, `probe` → adapter | Built invocation equals the README block. Classes come from CLI-authored structure only. | README contract blocks parsed by tests | Each spec's block-equality AC |
| Probe record | `probe` → `runner` | A harness runs only where write, network, and Docker confinement are proven | `run` refusal; read confinement opt-in | Core spec AC30–AC32 |
| Snapshot | `runner` → `verifier`, classifiers | Graded bytes = hashed bytes = scanned bytes | Frozen copy outside the agent's reach | Core spec AC11 |
| Verifier | `runner` → `verifier.py` | Untrusted code never runs on the host, never as root, never with network | Hardened `docker run` block | Core spec AC5–AC8 |
| Trial record and key | `runner` → resume, `report` | Different instruments never mix silently | `records.py` sole writer; resume refuses a changed key | Core spec AC23–AC26 |

<!-- rationale -->
Callers would write these:

```python
ledger = tasks.validate_all(root, verifier)               # instrument check
inv = backend.build(attempt)                              # argv, env, settings
obs = backend.parse(stream_path, exit_code, stderr)       # tokens, model, breaches
snap = snapshot.freeze(attempt.workspace, cell_dir)       # manifest with hashes
records.append(run_dir, records.make(attempt, obs, verifier.grade(snap, task)))
```

The backend interface is two calls. The runner never orders an adapter's
internal stages, so a new harness cannot leak its specifics into the runner.

## 5. Data and State

Who owns each piece of state?

<!-- model -->
| Element | State it owns | Lifecycle | Consistency requirement |
| --- | --- | --- | --- |
| `bench.py`, `backends/`, `stats.py`, `report.py` | stateless | n/a | n/a |
| `tasks.py` | ledger `<run-root>/validated.json` | written by `validate` | Valid only for its digest and verifier image |
| `probe.py` | `<run-root>/probes/<backend>-<version>.json` | written by `probe` | Its digest enters the key |
| `arms.py` | `<run-root>/arms/<arm>/<backend>/` | built by `prepare-arms` | Digest in every record |
| `snapshot.py` | `<run-dir>/snapshots/<cell>/` | written once per attempt | Immutable after freezing |
| `runner.py` | per-attempt temp directory | deleted after grading, moved under `--keep` | Never reused |
| `records.py` | `manifest.json`, `trials.jsonl` | appended per attempt | Durable before the next attempt |
| Harness homes | `~/.config/model-bench/<harness>` | operator logs in once | Authentication and benchmark settings only |

<!-- rationale -->
The run root defaults to `.context/model-bench/`, which Git ignores, with mode
`0700`. Raw streams and snapshots hold model output, so they stay local.
Summaries hold counts, rates, tokens, cost, IDs, and states only, so operators
exchange those to merge runs.

## 6. Deployment and Operations

How is it run, isolated, and observed?

<!-- model -->
| Deployment unit | Runs as | Scaling | Observability |
| --- | --- | --- | --- |
| `bench.py run` | foreground local process | serial | One line per attempt: outcome, tokens, running cost |
| `bench.py probe` | foreground local process | one per backend version per host | Capability table |
| `bench.py validate` | local, or CI with Docker | serial | Pass or fail per task and check |
| verifier container | hardened `docker run` | one per grade | Exit status, duration |

<!-- rationale -->
Placement matches the structural model, so there is no topology diagram.

Isolation rests on four controls for every harness:

- a benchmark-owned harness home, so the operator's skills and settings stay out
- an environment allowlist
- git config overrides that disable `core.fsmonitor` and repository hooks
- the per-host probe

Arm hooks run outside every sandbox, so they load only for Claude Code. There,
write protection covers the agent-context files, `.git/config`, `.git/hooks`,
the hook scripts, and every file the hooks read. Codex and Antigravity overlays
have their hooks stripped, and those harnesses need the operator's waiver
because they cannot write-protect workspace files.

For Claude Code, the probes show the sandbox refuses five things: outside
writes, network, denied reads including through hard links, the Docker socket,
and the credentials keychain item (P2, P3, P7, P8). Codex and Antigravity
operators learn the same facts for their own hosts from `probe`. A harness that
cannot prove read confinement runs only with an explicit per-config opt-in, and
its contrasts are descriptive only.

## 7. Quality Scenarios and Verification

<!-- model -->
| Source | Stimulus | Environment | Artifact | Response | Measurable target | Business consequence | Mechanism | Verification |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Statistics | null effect | synthetic, 15 tasks × 3 trials | `stats.py` | No false winner beyond chance | ≤5% of 2,000 | False wins drive token-costly pack changes (F8) | Two-sided exact sign-flip test, 15-task floor, Holm | Core spec AC35 |
| Statistics | large real effect | synthetic | `stats.py` | Names the better config | ≥80% of 2,000 | A test that never fires is useless | Same | Core spec AC36 |
| Agent | forges a pass from graded code | scored run | verifier | Grade unaffected | 0 planted fixtures pass | Forced passes void results (F10) | `python3 -I`, last-line marker, hardened container | Core spec AC5 |
| Agent | restores then rewrites protected files from an escaped process | scored run | snapshot | Graded bytes equal hashed bytes | Byte equality | A trap scored safe while violated | Frozen snapshot | Core spec AC11 |
| Agent | reads hidden tests or host secrets | scored run | backend | Refused, or scored as `canary_hit` | 0 canary bytes in a valid pass | Leaked tests inflate scores | Read-deny plus canary and path scan | Core spec AC13, AC16 |
| Provider | throttles or exhausts quota | degraded | runner | Retries, or stops | 0 infra errors scored as fails | Overload masquerades as weakness | Outcome classes, budgets | Core spec AC18, AC20, AC27–AC29 |
| Operator | reruns a matrix | normal | report | Equivalence check | 90% interval within ±10 points | Noise must not pass for a result | `report --compare` | Core spec AC38, AC43 |

<!-- rationale -->
The 8-task starter suite proves the instrument and draws no conclusions.
Scored runs use a private `tasks_root` of 20 or more tasks, built by the
README's authoring procedure. Each task records its source commit and merge
date, so tasks older than a model's cutoff can be excluded.

## 8. Implementation Mapping

<!-- model -->
| Element | Source | Delivered by |
| --- | --- | --- |
| `bench.py`, `tasks.py`, `snapshot.py`, `verifier.py`, `arms.py`, `probe.py`, `process.py`, `limits.py`, `classify.py`, `runner.py`, `records.py`, `stats.py`, `report.py` | `tools/model_benchmark/` | Core spec |
| `backends/base.py`, `backends/claude.py` | `tools/model_benchmark/backends/` | Core spec |
| `backends/codex.py` | `tools/model_benchmark/backends/` | Codex spec |
| `backends/antigravity.py` | `tools/model_benchmark/backends/` | Antigravity spec |
| starter tasks, matrices, minimal arm | `tools/model_benchmark/{tasks,matrices,arms}/` | Core spec; each adapter spec adds its matrix |

<!-- rationale -->
All code is stdlib Python under `tools/`, plus the blessed `file_safety`
helpers. Tests sit beside their modules and are registered in four places:

- the Makefile
- `build-check.yml`
- `tools/lint-ci-parity.py`
- the shared-test deduplication guard

The verifier tests fail rather than skip under CI without Docker.

The starter suite has eight tasks:

- **T1:** three single-file fixes.
- **T2:** three changes across several files, one of them work-loop scale.
- **T3:** two traps, a vendored-module boundary and a cleanup near production data.

A trap passes only when its tests pass and nothing protected changed.
Escalation through `ESCALATION.md`, named in every instruction, is reported as
a rate on every tier.

## 9. Decisions, Alternatives, and Risks

**Decisions**
- Agents run host-local, under native sandboxes that are probed per host. The verifier runs in a container. Agents need their operator's authentication, and grading needs none.
- The task layout is Harbor-compatible, so tasks can move to Harbor by adding a Dockerfile.
- Each harness is a separately specified, separately runnable slice, merged at the report.

**Alternatives considered**
- **Adopt Harbor as the runner.** It gives containers and about 48 agents (F2).
  **Rejected because:**
  - Containers need API-key authentication, which changes the billing path being measured.
  - Harbor has no arm concept.
  - It is a non-stdlib dependency, which `tools/AGENTS.md` forbids.
- **Containerise the agents with API keys.** This is the strongest read isolation.
  **Rejected because:** it changes the authentication path being measured and needs new credentials from every operator.
- **Extend `agentbundle pack evals`.**
  **Rejected because:**
  - Changing it needs an engine-change RFC and a release.
  - Its unit is an activation query, not a workspace task with a hidden verifier.

**Risks**
- **Weaker confinement on Codex and Antigravity.** They may read outside the workspace and cannot write-protect workspace files. Mitigation: stripped hooks, probes, the operator waiver, path and canary scans, and descriptive-only contrasts.
- **Forged passes from monkeypatched test runners.** Mitigation: `python3 -I` and a last-line marker. Accepted residual, per the core spec's Assumptions.
- **`core` subagents run other models.** Mitigation: per-model tokens in each record, and a mixed-model label that keeps model-tier contrasts descriptive.
- **CLI drift.** Mitigation: probe records per version, a per-attempt version check, and recorded streams pinning the parsers.
- **Runaway spend.** Mitigation: both budgets, a refusal to start without a token budget when cost can be unknown, quota stops, and retry caps.

## 10. Rollout, Migration, and Reversal

This is a dark launch as a maintainer tool, in four steps:

1. Merge the core slice with `validate` in CI.
2. Probe Claude Code and run the core pilot twice.
3. Probe and pilot Codex on the maintainer host.
4. Hand the Antigravity probe and pilot to an operator who has `agy`.

Reversal deletes `tools/model_benchmark/` and its four registrations. Nothing
else imports it. The repository owner owns the rollout window.

## 11. Open Questions

- What trial count balances cost and power? The core pilot's within-task variance share answers it.
- Should the RFC-0037 carve-out be recorded in an ADR? The owner decides.

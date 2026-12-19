# Measurement task

This note freezes the task and commands for the before-and-after measurement. The same commands run on both sides.

## Static size

One command counts words per route, after the skill's frontmatter:

```bash
python3 -I .context/loop-cost-measure/static.py <tree-root> <label>
```

The session route is `SKILL.md` plus `references/session-loop.md`. The supervised route adds `references/supervisor.md` and `references/supervisor-mode.md`.

## Controlled runs

- **Instrument.** The local model-benchmark harness (`tools/model_benchmark/`), reading its `trials.jsonl` run metrics and its `summary.json` `run_metrics` and `role_tokens`.
- **Task.** `t2-priority-full`, a private copy of the harness starter task `t2-priority` kept in an ignored tasks root: add a validated `priority` field to a small to-do package, including loading files saved before the change. It keeps the starter's environment, oracle, mutant and hidden tests, with its own canary. Its instruction opens with one added paragraph: "Use the work-loop skill at full depth for this change: write a spec and plan, get the independent pre-execution review, implement, run the gates, and run the independent implementation review until it is clean before you finish. You have my approval for the spec and plan once their reviews are clean; do not stop to ask for it." It passes `bench.py validate`. The unmodified starter task does not measure the loop: on the baseline arm both trials passed in under a minute with no skill load, no subagent and no review round. Each run's record states whether full-depth review ran.
- **Backend and model.** Claude Code 2.1.345, `claude-opus-5-5`, benchmark-owned home (`home = "benchmark"`), probe record with every confinement check proven.
- **Limits.** `timeout_sec = 2400` in the task and `agent_timeout_sec = 2400` in the config, `max_budget_usd = 15.0` per attempt, 2 trials per side.
- **Before arm.** `kind = "agentbundle"`, `pack = "core"`, pinned by `ref` to commit `c641b413f82d49c1506c87b179718581a00eefa7`.
- **After arm.** The same, pointed at the final branch.

Commands, run from the checkout that holds the harness:

```bash
python3 tools/model_benchmark/bench.py prepare-arms <matrix>
python3 tools/model_benchmark/bench.py run <matrix> --run-dir .context/model-bench/runs/<label>
python3 tools/model_benchmark/bench.py report .context/model-bench/runs/<label>
```

## Supervised route

A supervised run cannot start headless: `start` needs the spec and plan approvers' own answers. The supervised side therefore re-mines one real supervised run per side from its session transcript, with the same per-role token split.

## Metrics

- Turns per run: `assistant_turns`.
- Tool calls per turn: `run_metrics.tool_calls_per_turn`, with `multi_tool_turn_share`.
- Review rounds to convergence: `review_rounds`.
- Input tokens per role: `role_tokens`, split into uncached input, cache write and cache read.
